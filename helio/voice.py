"""Offline microphone recognition and Windows speech output.

Audio stays in a bounded memory queue. Neither class downloads models or sends
audio over the network. Callbacks run on worker threads: UI callers must marshal
them to their own event queue, never call tkinter from a callback.
"""

from __future__ import annotations

import json
import logging
import math
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from typing import Any

from . import piper_voice


log = logging.getLogger(__name__)


def _notify(callback: Callable[..., Any] | None, *args: Any) -> None:
    """A client callback must not strand an audio worker or its cleanup."""
    if callback is not None:
        try:
            callback(*args)
        except Exception:
            pass


class VoiceInput:
    """Vosk ASR, opened only by an explicit start().

    model_path must name an already extracted local model directory. start()
    returns False if a prior session is still stopping. pause() drops microphone
    frames and partial recognition; resume() includes a brief echo tail guard.
    """

    def __init__(self, model_path: str | Path, sample_rate: int | None = None):
        self.model_path = Path(model_path).expanduser().resolve()
        self.sample_rate = sample_rate
        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._paused = threading.Event()
        self._thread: threading.Thread | None = None
        self._epoch = 0
        self._muted_until = 0.0
        self._model: Any = None
        # Optional read-only visual telemetry; never changes recognition frames.
        self.level_callback: Callable[[float], None] | None = None

    @property
    def is_running(self) -> bool:
        with self._lock:
            return self._thread is not None and self._thread.is_alive()

    @property
    def is_paused(self) -> bool:
        return self._paused.is_set()

    @staticmethod
    def list_devices() -> list[dict[str, Any]]:
        """Enumerate input devices without opening the microphone."""
        try:
            import sounddevice as sd
        except (ImportError, OSError) as exc:
            raise RuntimeError(
                "Falta sounddevice o su biblioteca de audio. Ejecute la instalación local."
            ) from exc
        try:
            return [
                {"index": index, "name": info["name"],
                 "channels": info["max_input_channels"],
                 "sample_rate": int(info["default_samplerate"])}
                for index, info in enumerate(sd.query_devices())
                if info["max_input_channels"] > 0
            ]
        except Exception as exc:
            raise RuntimeError(
                "No se pudieron consultar los micrófonos de Windows."
            ) from exc

    def start(
        self,
        callback: Callable[[str], None],
        status_callback: Callable[[str], None],
        device: int | str | None = None,
    ) -> bool:
        """Start asynchronous loading/listening; status reports setup failures."""
        with self._lock:
            if self.is_running:
                return False
            self._stop_event.clear()
            self._paused.clear()
            self._epoch += 1
            self._muted_until = 0.0
            self._thread = threading.Thread(
                target=self._listen,
                args=(callback, status_callback, device),
                name="helio-microphone", daemon=True,
            )
            self._thread.start()
            return True

    def pause(self) -> None:
        with self._lock:
            self._paused.set()
            self._epoch += 1
        _notify(self.level_callback, 0.0)

    def resume(self) -> None:
        with self._lock:
            self._epoch += 1
            self._muted_until = time.monotonic() + 0.25
            self._paused.clear()

    def stop(self, wait_timeout: float = 0.5) -> None:
        with self._lock:
            self._stop_event.set()
            self._epoch += 1
            thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=max(0.0, wait_timeout))
        _notify(self.level_callback, 0.0)

    def _listen(self, callback, status_callback, device) -> None:
        frames: queue.Queue[tuple[int, bytes]] = queue.Queue(maxsize=32)
        overflow = threading.Event()
        failed = False
        try:
            try:
                import sounddevice as sd
                from vosk import KaldiRecognizer, Model
            except (ImportError, OSError) as exc:
                raise RuntimeError(
                    "Falta el reconocimiento local (vosk/sounddevice) o una biblioteca "
                    "no es compatible. Ejecute la instalación local y reinicie Helio."
                ) from exc
            if not (self.model_path / "am" / "final.mdl").is_file():
                raise RuntimeError(
                    "No se encuentra el modelo de voz local extraído en: "
                    f"{self.model_path}. Revise la ruta del modelo en la configuración."
                )
            _notify(status_callback, "Cargando reconocimiento de voz local…")
            if self._model is None:
                # An explicit path prevents Vosk's language-based auto-download.
                self._model = Model(model_path=str(self.model_path))
            if self._stop_event.is_set():
                return
            try:
                info = sd.query_devices(device, "input")
                rate = int(self.sample_rate or info["default_samplerate"])
                sd.check_input_settings(
                    device=device, channels=1, dtype="int16", samplerate=rate
                )
            except Exception as exc:
                raise RuntimeError(
                    "No se puede usar ese micrófono. Revise el dispositivo de entrada "
                    "y el permiso de micrófono para aplicaciones de escritorio en Windows."
                ) from exc
            recognizer = KaldiRecognizer(self._model, rate)
            current_epoch = self._epoch

            def audio_callback(indata, frame_count, timing, status):
                if (self._stop_event.is_set() or self._paused.is_set()
                        or time.monotonic() < self._muted_until):
                    return
                if status:
                    overflow.set()
                raw = bytes(indata)
                if self.level_callback is not None:
                    samples = memoryview(raw).cast('h')
                    rms = math.sqrt(sum(sample * sample for sample in samples) / max(1, len(samples))) / 32768
                    _notify(self.level_callback, min(1.0, rms * 6.0))
                try:
                    frames.put_nowait((self._epoch, raw))
                except queue.Full:
                    overflow.set()

            with sd.RawInputStream(
                samplerate=rate, blocksize=max(1024, int(rate * 0.10)),
                device=device, dtype="int16", channels=1,
                callback=audio_callback,
            ) as stream:
                _notify(status_callback, "Escuchando. Hable y haga una pausa al terminar.")
                last_warning = 0.0
                while not self._stop_event.is_set():
                    try:
                        epoch, data = frames.get(timeout=0.15)
                    except queue.Empty:
                        if not stream.active:
                            raise RuntimeError(
                                "El micrófono se desconectó o dejó de enviar audio. "
                                "Vuelva a seleccionarlo e inicie la escucha."
                            )
                        continue
                    if epoch != self._epoch or self._paused.is_set():
                        continue
                    if current_epoch != epoch:
                        recognizer.Reset()
                        current_epoch = epoch
                    if overflow.is_set():
                        overflow.clear()
                        if time.monotonic() - last_warning > 5:
                            _notify(status_callback,
                                    "El audio se está retrasando; cierre otras aplicaciones "
                                    "y repita la frase si falta alguna palabra.")
                            last_warning = time.monotonic()
                    if recognizer.AcceptWaveform(data):
                        phrase = json.loads(recognizer.Result()).get("text", "").strip()
                        with self._lock:
                            if (phrase and epoch == self._epoch
                                    and not self._paused.is_set()
                                    and not self._stop_event.is_set()):
                                _notify(callback, phrase)
        except Exception as exc:
            failed = True
            message = str(exc) if isinstance(exc, RuntimeError) else (
                "No se pudo iniciar o mantener el reconocimiento local. "
                f"Revise el modelo y el micrófono. Detalle: {exc}"
            )
            _notify(status_callback, message)
        finally:
            # No FinalResult: stopping must not submit an unfinished utterance.
            while not frames.empty():
                try:
                    frames.get_nowait()
                except queue.Empty:
                    break
            if not failed:
                _notify(status_callback, "Micrófono detenido.")


class Speaker:
    """Cancelable local Piper or System.Speech output in a hidden Windows process.

    speak() replaces any previous utterance. on_done is invoked on success,
    failure, or stop(), but not for a superseded request. Callbacks may originate
    from workers or the caller of stop(); use thread-safe callbacks/event queues.
    list_voices() only enumerates voices and does not produce sound.
    """

    def __init__(
        self, status_callback: Callable[[str], None] | None = None,
        language: str = "es", voice_name: str | None = None,
        rate: int = 0, volume: int = 100,
    ):
        self.status_callback = status_callback
        self.language = language
        self._voice_name = voice_name
        self.rate = max(-10, min(10, int(rate)))
        self.volume = max(0, min(100, int(volume)))
        self._lock = threading.RLock()
        self._generation = 0
        self._process: subprocess.Popen | None = None
        self._piper: subprocess.Popen | None = None
        self._thread: threading.Thread | None = None
        self._on_done: Callable[[], None] | None = None
        self._closed = False

    @property
    def is_speaking(self) -> bool:
        with self._lock:
            return self._thread is not None

    @property
    def output_process_id(self) -> int | None:
        """Read-only identifier for the interface's Windows output-level meter."""
        with self._lock:
            return self._process.pid if self._process is not None else None

    @property
    def voice_name(self) -> str | None:
        with self._lock:
            return self._voice_name

    @voice_name.setter
    def voice_name(self, name: str | None) -> None:
        with self._lock:
            self._voice_name = name
            # A current response can finish in its original voice.
            if name != piper_voice.VOICE_NAME and self._piper is not self._process:
                self._discard_piper()

    @staticmethod
    def _command() -> list[str]:
        if os.name != "nt":
            raise RuntimeError("La voz local de esta aplicación requiere Windows.")
        executable = (Path(os.environ.get("SystemRoot", r"C:\Windows"))
                      / "System32/WindowsPowerShell/v1.0/powershell.exe")
        if not executable.is_file():
            raise RuntimeError("No se encuentra Windows PowerShell para la voz local.")
        return [str(executable), "-NoLogo", "-NoProfile", "-NonInteractive",
                "-WindowStyle", "Hidden", "-ExecutionPolicy", "Bypass", "-File",
                str(Path(__file__).with_name("voice_helper.ps1"))]

    @staticmethod
    def _payload(**values) -> bytes:
        return json.dumps(values, ensure_ascii=False).encode("utf-8")

    @staticmethod
    def _terminate(process: subprocess.Popen | None) -> None:
        if process is not None:
            try:
                if process.poll() is None:
                    process.terminate()
            except OSError:
                pass

    def list_voices(self) -> list[dict[str, Any]]:
        voices = []
        if piper_voice.is_installed():
            voices.append({"name": piper_voice.VOICE_NAME, "culture": "es-ES",
                           "gender": "Male", "engine": "Piper"})
        try:
            result = subprocess.run(
                self._command(), input=self._payload(action="voices"),
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                timeout=15, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if result.returncode:
                raise RuntimeError(self._error_text(result.stderr))
            data = json.loads(result.stdout.decode("utf-8-sig"))
            return voices + (data if isinstance(data, list) else [data])
        except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as exc:
            if voices:
                log.warning("No se pudieron enumerar las voces de Windows: %s", exc)
                return voices
            raise RuntimeError("No se pudieron consultar las voces locales de Windows.") from exc

    @staticmethod
    def _error_text(stderr: bytes) -> str:
        try:
            return json.loads(stderr.decode("utf-8-sig")).get("error", "Error de voz local.")
        except (ValueError, UnicodeError):
            return "No se pudo reproducir la voz local. Revise las voces y el audio de Windows."

    def speak(self, text: str, on_done: Callable[[], None] | None = None,
              language: str | None = None) -> None:
        with self._lock:
            if self._closed:
                _notify(on_done)
                return
            self._generation += 1
            generation = self._generation
            self._stop_output()
            self._on_done = on_done
            self._thread = threading.Thread(
                target=self._speak, args=(generation, text, language or self.language),
                name="helio-speaker", daemon=True,
            )
            self._thread.start()

    def _speak(self, generation: int, text: str, language: str) -> None:
        try:
            if not text.strip():
                return
            with self._lock:
                if generation != self._generation or self._closed:
                    return
                voice_name = self.voice_name

            if voice_name == piper_voice.VOICE_NAME:
                if piper_voice.is_installed():
                    result = self._speak_piper(generation, text)
                    if result is None:
                        return
                    code = result["code"]
                    if code != piper_voice.SYNTHESIS_FAILED:
                        if code:
                            with self._lock:
                                if generation == self._generation:
                                    _notify(self.status_callback, result["error"])
                        return
                    log.warning("Piper no pudo sintetizar: %s", result["error"])
                else:
                    log.warning("La voz Dave no está instalada en runtime/tts.")
                voice_name = None

            result = self._run_voice(
                generation, self._command(),
                self._payload(action="speak", text=text, language=language,
                              voice=voice_name, rate=self.rate, volume=self.volume),
            )
            if result is None:
                return
            code, output, errors = result
            with self._lock:
                if generation == self._generation:
                    if code:
                        _notify(self.status_callback, self._error_text(errors))
                    elif output:
                        result = json.loads(output.decode("utf-8-sig"))
                        if result.get("warning"):
                            _notify(self.status_callback, result["warning"])
        except Exception as exc:
            with self._lock:
                if generation == self._generation:
                    _notify(self.status_callback, f"Voz local no disponible: {exc}")
        finally:
            with self._lock:
                if generation == self._generation:
                    self._process = None
                    self._thread = None
                    if self._voice_name != piper_voice.VOICE_NAME:
                        self._discard_piper()
                    callback, self._on_done = self._on_done, None
                    _notify(callback)

    def warm(self) -> None:
        """Start loading the selected neural voice in the child process."""
        with self._lock:
            if self._closed or self._voice_name != piper_voice.VOICE_NAME or not piper_voice.is_installed():
                return
            try:
                self._piper_worker()
            except OSError as exc:
                log.warning("No se pudo preparar la voz de Piper: %s", exc)

    def _piper_worker(self) -> subprocess.Popen:
        if self._piper is None or self._piper.poll() is not None:
            # Bypass the Windows venv redirector so the meter sees the real audio PID.
            executable = Path(sys.base_prefix) / "python.exe"
            self._piper = subprocess.Popen(
                [str(executable), str(piper_voice.__file__)],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        return self._piper

    def _speak_piper(self, generation: int, text: str) -> dict | None:
        with self._lock:
            if generation != self._generation or self._closed:
                return None
            try:
                process = self._piper_worker()
            except OSError as exc:
                return {"code": piper_voice.SYNTHESIS_FAILED, "error": str(exc)}
            self._process = process

        try:
            process.stdin.write(self._payload(text=text, rate=self.rate, volume=self.volume) + b"\n")
            process.stdin.flush()
            return json.loads(process.stdout.readline())
        except (OSError, ValueError) as exc:
            with self._lock:
                if generation != self._generation:
                    return None
                self._discard_piper()
            log.warning("Se perdió la conexión con Piper: %s", exc)
            return {"code": 1, "error": "La voz de Piper se detuvo antes de terminar."}

    def _discard_piper(self) -> None:
        self._terminate(self._piper)
        self._piper = None

    def _stop_output(self) -> None:
        if self._process is not None:
            if self._process is self._piper:
                self._discard_piper()
            else:
                self._terminate(self._process)
        self._process = None

    def _run_voice(self, generation: int, command: list[str], payload: bytes):
        with self._lock:
            if generation != self._generation or self._closed:
                return None
            process = subprocess.Popen(
                command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            self._process = process
        try:
            output, errors = process.communicate(payload)
            return process.returncode, output, errors
        finally:
            self._terminate(process)
            try:
                process.wait(timeout=2)
            except (OSError, subprocess.TimeoutExpired):
                try:
                    process.kill()
                    process.wait(timeout=2)
                except (OSError, subprocess.TimeoutExpired):
                    pass

    def stop(self, *, release: bool = False) -> None:
        with self._lock:
            self._generation += 1
            self._stop_output()
            if release:
                self._discard_piper()
            self._thread = None
            callback, self._on_done = self._on_done, None
            _notify(callback)

    def shutdown(self) -> None:
        with self._lock:
            self._closed = True
        self.stop(release=True)
