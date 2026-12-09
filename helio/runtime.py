"""Arranque controlado del servidor de inferencia local, sin red externa."""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path
import secrets
import socket
import subprocess
import threading
import time
from urllib.request import ProxyHandler, build_opener


BASE = Path(__file__).resolve().parent.parent
ENDPOINT = "http://127.0.0.1:8766"
# Búsqueda por significado (helio/significado.py): bge-m3 en un llama-server aparte. Si el archivo no está, Helio
# busca solo por palabras. Elegido el 22-10-2026 con herramientas/comparar_embeddings.py.
EMBEDDINGS_MODEL = "runtime/models/embeddings/bge-m3-Q4_K_M.gguf"  # 417 MB; rinde como la Q8 con ~190 MB menos de RAM
EMBEDDINGS_PORT = 8770
# Clave aleatoria en cada arranque: los dos servidores solo atienden a Helio, no a otros programas de la PC ni a
# páginas web. Viaja en un archivo (no en la línea de comandos, visible en la lista de procesos).
_API_KEY = None
log = logging.getLogger("helio.runtime")


def api_key():
    """Current key of the local servers, or None (tools and tests start their own servers without one)."""
    return _API_KEY


def _stop_orphans(base, port):
    """A llama-server of this Helio left listening on `port` by a crash keeps it busy: stop it instead of failing to
    start. Only that port: test servers of herramientas/ (8767, 8768) are never touched."""
    try:
        import psutil
    except ImportError:
        return
    executable = str(base / "runtime/llama/llama-server.exe").lower()
    for process in psutil.process_iter(["name", "exe"]):
        try:
            if (process.info["name"] or "").lower() != "llama-server.exe" or (process.info["exe"] or "").lower() != executable:
                continue
            if not any(c.laddr and c.laddr.port == port and c.status == psutil.CONN_LISTEN
                       for c in process.net_connections(kind="tcp")):
                continue
            log.warning("Deteniendo un servidor huérfano de Helio en el puerto %s (proceso %s)", port, process.pid)
            process.terminate()
            process.wait(timeout=5)
        except (psutil.Error, OSError):
            continue


class LocalRuntime:
    def __init__(self, base: Path = BASE):
        self.base = Path(base)
        self.process = None
        self.embedder = None
        self._log = None
        self._cancel = threading.Event()
        self._lock = threading.Lock()
        self.opener = build_opener(ProxyHandler({}))

    def _json(self, path):
        with self.opener.open(ENDPOINT + path, timeout=2) as response:
            return json.load(response)

    def is_ready(self):
        try:
            return self._json("/health").get("status") == "ok"
        except Exception:
            return False

    def start(self, status=lambda text: None):
        executable = self.base / "runtime/llama/llama-server.exe"
        model = self.base / "runtime/models/model.gguf"
        for path in (executable, model):
            if not path.is_file():
                raise RuntimeError("Faltan componentes locales. Ejecute Instalar-Helio.cmd y vuelva a abrir la aplicación.")
        if self.is_ready():
            # Un servidor de Helio que quedó abierto (cierre brusco) no conoce la clave nueva: se detiene y se arranca otro.
            _stop_orphans(self.base, 8766)
            time.sleep(.5)
            if self.is_ready():
                raise RuntimeError("El puerto 8766 está ocupado por otro motor. Cierre esa aplicación y vuelva a intentar.")
        probe = socket.socket()
        try:
            probe.bind(("127.0.0.1", 8766))
        except OSError as exc:
            raise RuntimeError("El puerto local 8766 está ocupado; cierre la otra instancia de Helio.") from exc
        finally:
            probe.close()
        logs = self.base / "runtime/logs"
        logs.mkdir(parents=True, exist_ok=True)
        status("Cargando el modelo local…")
        with self._lock:
            if self._cancel.is_set():
                return
            self._log = (logs / "motor.log").open("w", encoding="utf-8")
            global _API_KEY
            _API_KEY = secrets.token_urlsafe(24)
            key_file = self.base / "data" / ".clave_local"
            key_file.parent.mkdir(parents=True, exist_ok=True)
            key_file.write_text(_API_KEY + "\n", encoding="utf-8")
            # Medido el 20-10-2026 en el i7-1355U (llama-bench): leer el contexto 79 -> 127 tokens/s con 10 hilos
            # y lotes de 512. Se dejan 2 hilos libres para la voz, el micrófono y la interfaz.
            threads = max(2, min(10, (os.cpu_count() or 4) - 2))
            args = [str(executable), "-m", str(model), "--host", "127.0.0.1", "--port", "8766",
                    "--alias", "helio-local", "-c", "4096", "-t", str(threads),
                    "-b", "512", "-ub", "512", "-np", "1", "-ngl", "0", "--offline",
                    "--cors-origins", "localhost", "--no-webui", "--api-key-file", str(key_file)]
            self.process = subprocess.Popen(args, cwd=executable.parent, stdin=subprocess.DEVNULL,
                                            stdout=self._log, stderr=subprocess.STDOUT,
                                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            process = self.process
        deadline = time.monotonic() + 180
        while not self._cancel.wait(0.5):
            if process.poll() is not None:
                raise RuntimeError("El motor local se cerró al cargar. Consulte runtime/logs/motor.log; puede faltar memoria o una biblioteca de Windows.")
            if self.is_ready():
                status("Motor local listo")
                self._start_embeddings(executable)
                return
            if time.monotonic() >= deadline:
                self.stop()
                raise RuntimeError("El modelo tardó demasiado en cargar. Libere memoria y vuelva a abrir Helio.")

    def _start_embeddings(self, executable):
        """The meaning-search server starts after the main model and never blocks Helio: without the file, with the
        port taken or if it fails, the engine simply searches by words."""
        model = self.base / EMBEDDINGS_MODEL
        if not model.is_file():
            return
        def port_free():
            probe = socket.socket()
            try:
                probe.bind(("127.0.0.1", EMBEDDINGS_PORT))
                return True
            except OSError:
                return False
            finally:
                probe.close()
        if not port_free():
            _stop_orphans(self.base, EMBEDDINGS_PORT)  # uno huérfano de un cierre brusco
            time.sleep(.5)
            if not port_free():
                log.warning("El puerto %s está ocupado; Helio buscará solo por palabras", EMBEDDINGS_PORT)
                return
        args = [str(executable), "-m", str(model), "--host", "127.0.0.1", "--port", str(EMBEDDINGS_PORT),
                "--embedding", "-c", "2048", "-b", "2048", "-ub", "2048", "-t", "4", "-ngl", "0",
                "--offline", "--no-webui", "--cors-origins", "localhost",
                "--api-key-file", str(self.base / "data" / ".clave_local")]
        with self._lock:
            if self._cancel.is_set():
                return
            log_file = (self.base / "runtime/logs/significado.log").open("w", encoding="utf-8")
            try:
                self.embedder = subprocess.Popen(args, cwd=executable.parent, stdin=subprocess.DEVNULL, stdout=log_file,
                                                 stderr=subprocess.STDOUT,
                                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except OSError:
                log.exception("No se pudo lanzar el servidor de significado")
                self.embedder = None
            finally:
                log_file.close()  # el proceso hijo conserva su propio manejador

    def stop(self):
        self._cancel.set()
        with self._lock:
            process, self.process = self.process, None
            embedder, self.embedder = self.embedder, None
        for running in (embedder, process):
            if running is not None and running.poll() is None:
                running.terminate()
                try:
                    running.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    running.kill()
                    running.wait(timeout=5)
        if self._log:
            self._log.close()
            self._log = None


def diagnostic_report():
    import importlib.util
    import platform
    paths = {"motor": BASE / "runtime/llama/llama-server.exe",
             "modelo": BASE / "runtime/models/model.gguf",
             "voz_es": BASE / "runtime/vosk-model-small-es-0.42"}
    return {"python": platform.python_version(), "sistema": platform.platform(),
            "componentes": {key: path.exists() for key, path in paths.items()},
            "bibliotecas": {name: importlib.util.find_spec(name) is not None for name in ("tkinter", "vosk", "sounddevice")},
            "archivos": [p.name for p in (BASE / "fase5/conocimiento").glob("*.md")],
            "motor_activo": LocalRuntime().is_ready()}
