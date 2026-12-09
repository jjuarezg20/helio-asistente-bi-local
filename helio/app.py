"""Ventana nativa. Ninguna operación de audio/IA bloquea el hilo de Tk."""
from __future__ import annotations

import json
import os
import queue
import re
import threading
import tkinter as tk
from tkinter import ttk
import time
import unicodedata

from .runtime import BASE, LocalRuntime


BG = "#10151c"
CARD = "#18212b"
TEXT = "#e6edf3"
MUTED = "#95a7b7"
ACCENT = "#66dfc3"


class HelioApp:
    def __init__(self, root, autostart=True):
        self.root = root
        self.root.title("Helio · Local")
        self.root.geometry("1080x760")
        self.root.minsize(800, 600)
        self.root.configure(bg=BG)
        self.events = queue.Queue()
        self.runtime = LocalRuntime()
        self.engine = None
        self.mic = None
        self.speaker = None
        self.ready = False
        self.busy = False
        self.speaking = False
        self.voice_warning = ""
        self.listening = False
        self.closed = False
        self.generation = 0
        self.full_result = ""
        self.settings_path = BASE / "data/settings.json"
        self.settings = self._read_settings()
        self.speech_enabled = tk.BooleanVar(value=self.settings.get("speech_enabled", True))
        self.auto_listen = tk.BooleanVar(value=self.settings.get("auto_listen", False))
        self.status = tk.StringVar(value="Preparando Helio…")
        self.detail = tk.StringVar(value="Sus conversaciones se procesan en esta computadora.")
        self.mode = tk.StringVar(value="CONVERSACIÓN")
        self.state_label = "idle"
        self.started_at = 0.0
        self._build()
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.bind("<Escape>", lambda event: self.interrupt())
        self.root.after(60, self._drain)
        self.root.after(400, self._clock)
        self._chat("HELIO", "Bienvenidos, Equipo de BI. Esperen a que termine la preparación y activen Escuchar. Pueden decir «modo debate», «modo creación» o «qué sabes de KPI-006».")
        if autostart:
            threading.Thread(target=self._initialize, daemon=True).start()

    def _read_settings(self):
        try:
            value = json.loads(self.settings_path.read_text(encoding="utf-8"))
            return value if isinstance(value, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save_settings(self):
        self.settings.update(speech_enabled=self.speech_enabled.get(), auto_listen=self.auto_listen.get())
        try:
            self.settings_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.settings_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.settings, indent=2, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self.settings_path)
        except OSError as exc:
            self.detail.set("No se pudo guardar la configuración: " + str(exc))

    def _build(self):
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TFrame", background=BG)
        style.configure("TNotebook", background=BG, borderwidth=0)
        style.configure("TNotebook.Tab", background=CARD, foreground=TEXT, padding=(18, 10))
        style.map("TNotebook.Tab", background=[("selected", "#243543")])
        style.configure("TCheckbutton", background=BG, foreground=MUTED, font=("Segoe UI", 10))
        style.map("TCheckbutton", background=[("active", BG)])
        outer = tk.Frame(self.root, bg=BG, padx=28, pady=22)
        outer.pack(fill="both", expand=True)
        header = tk.Frame(outer, bg=BG)
        header.pack(fill="x")
        tk.Label(header, text="J A R V I S", bg=BG, fg=TEXT, font=("Segoe UI Semibold", 25)).pack(side="left")
        tk.Label(header, text="LOCAL  /  EQUIPO DE BI", bg=BG, fg=ACCENT, font=("Segoe UI", 10, "bold")).pack(side="right")
        hero = tk.Frame(outer, bg=CARD, padx=18, pady=14)
        hero.pack(fill="x", pady=(18, 16))
        self.orb = tk.Canvas(hero, width=78, height=78, bg=CARD, highlightthickness=0)
        self.orb.pack(side="left", padx=(0, 16))
        self.orb.create_oval(3, 3, 75, 75, outline="#35504f", width=1)
        self.orb.create_oval(14, 14, 64, 64, outline=ACCENT, width=2)
        self.orb.create_oval(29, 29, 49, 49, fill=ACCENT, outline="", tags="core")
        status_area = tk.Frame(hero, bg=CARD)
        status_area.pack(side="left", fill="both", expand=True)
        tk.Label(status_area, textvariable=self.status, bg=CARD, fg=TEXT, font=("Segoe UI Semibold", 18), anchor="w").pack(fill="x", pady=(4, 5))
        detail_label = tk.Label(status_area, textvariable=self.detail, bg=CARD, fg=MUTED, font=("Segoe UI", 10), anchor="w", wraplength=690, justify="left")
        detail_label.pack(fill="x")
        detail_label.bind("<Configure>", lambda event: detail_label.configure(wraplength=max(200, event.width)))
        action = tk.Frame(outer, bg=BG)
        action.pack(fill="x", pady=(0, 15))
        self.listen_button = self._button(action, "▶  Escuchar", self.toggle_listen, primary=True)
        self.listen_button.pack(side="left")
        self.listen_button.configure(state="disabled")
        self._button(action, "Interrumpir · Esc", self.interrupt).pack(side="left", padx=8)
        self._button(action, "Mis archivos", self.open_knowledge).pack(side="right")
        self._button(action, "Audio", self.audio_settings).pack(side="right", padx=8)
        self.tabs = ttk.Notebook(outer)
        self.tabs.pack(fill="both", expand=True)
        self.chat_tab = tk.Frame(self.tabs, bg=CARD)
        self.artifact_tab = tk.Frame(self.tabs, bg=CARD)
        self.tabs.add(self.chat_tab, text="Conversación")
        self.tabs.add(self.artifact_tab, text="Texto completo")
        self.transcript = self._text_area(self.chat_tab)
        self.transcript.tag_configure("user", foreground=ACCENT, font=("Segoe UI", 10, "bold"))
        self.transcript.tag_configure("helio", foreground="#99bfff", font=("Segoe UI", 10, "bold"))
        self.transcript.tag_configure("system", foreground=MUTED, font=("Segoe UI", 10, "italic"))
        artifact_tools = tk.Frame(self.artifact_tab, bg=CARD, padx=12, pady=8)
        artifact_tools.pack(fill="x")
        tk.Label(artifact_tools, text="Último resultado o ficha", bg=CARD, fg=MUTED, font=("Segoe UI", 10)).pack(side="left")
        self._button(artifact_tools, "Copiar", self.copy_result).pack(side="right")
        self.artifact = self._text_area(self.artifact_tab, font=("Consolas", 11))
        bottom = tk.Frame(outer, bg=BG)
        bottom.pack(fill="x", pady=(14, 0))
        self.entry = tk.Entry(bottom, bg=CARD, fg=TEXT, insertbackground=ACCENT, relief="flat", font=("Segoe UI", 12))
        self.entry.pack(side="left", fill="x", expand=True, ipady=11, padx=(0, 8))
        self.entry.bind("<Return>", lambda event: self.send_typed())
        self.send_button = self._button(bottom, "Enviar", self.send_typed)
        self.send_button.pack(side="right")
        self.send_button.configure(state="disabled")
        footer = tk.Frame(outer, bg=BG)
        footer.pack(fill="x", pady=(10, 0))
        tk.Label(footer, textvariable=self.mode, bg=BG, fg=MUTED, font=("Segoe UI", 9)).pack(side="left")
        ttk.Checkbutton(footer, text="Responder con voz", variable=self.speech_enabled, command=self._speech_toggle).pack(side="right")

    def _button(self, parent, text, command, primary=False):
        return tk.Button(parent, text=text, command=command, bg=ACCENT if primary else "#263442",
                         fg=BG if primary else TEXT, activebackground="#8bf0d8" if primary else "#374b5e",
                         activeforeground=BG if primary else TEXT, relief="flat", borderwidth=0,
                         padx=16, pady=10, cursor="hand2", font=("Segoe UI", 10, "bold"))

    def _text_area(self, parent, font=("Segoe UI", 11)):
        frame = tk.Frame(parent, bg=CARD)
        frame.pack(fill="both", expand=True)
        scroll = ttk.Scrollbar(frame)
        scroll.pack(side="right", fill="y")
        area = tk.Text(frame, bg=CARD, fg=TEXT, insertbackground=ACCENT, relief="flat", wrap="word",
                       font=font, padx=18, pady=14, spacing3=7, yscrollcommand=scroll.set, state="disabled")
        area.pack(fill="both", expand=True)
        scroll.configure(command=area.yview)
        return area

    def _post(self, kind, payload=None):
        if not self.closed:
            self.events.put((kind, payload))

    def _initialize(self):
        try:
            from .engine import Engine
            from .voice import Speaker, VoiceInput
            self.engine = Engine(base_dir=BASE, model="helio-local")
            self.speaker = Speaker(status_callback=lambda text: self._post("voice_status", text),
                                   voice_name=self.settings.get("voice_name"))
            if not self.closed and self.speech_enabled.get():
                self.speaker.warm()
            self.mic = VoiceInput(BASE / "runtime/vosk-model-small-es-0.42")
            self.runtime.start(lambda text: self._post("loading", text))
            self._post("ready")
        except Exception as exc:
            self._post("init_error", str(exc))

    def _drain(self):
        if self.closed:
            return
        for _ in range(40):
            try:
                kind, value = self.events.get_nowait()
            except queue.Empty:
                break
            if kind == "loading":
                self.status.set(value)
            elif kind == "ready":
                self.ready = True
                self.listen_button.configure(state="normal")
                self.send_button.configure(state="normal")
                self._idle()
                if self.auto_listen.get():
                    self.toggle_listen()
            elif kind == "init_error":
                self.status.set("Falta completar la preparación")
                self.detail.set(value)
                self._chat("SISTEMA", value)
            elif kind == "heard":
                if self.listening and not self.busy and not self.speaking:
                    self.submit(value)
            elif kind == "mic_status":
                self.detail.set(str(value))
                if str(value).startswith("Escuchando") and self.listening and not self.busy and not self.speaking:
                    self.status.set("Escuchando, equipo")
                elif str(value).lower().startswith(("error", "no se", "no pude", "falta", "el micrófono se desconectó")):
                    self.listening = False
                    self.listen_button.configure(text="▶  Escuchar")
                    self.status.set("Revise el micrófono")
                    self._chat("SISTEMA", str(value))
            elif kind == "voice_status":
                if value:
                    self.voice_warning = str(value)
                    self.detail.set(str(value))
                    self._chat("SISTEMA", str(value))
            elif kind == "result":
                generation, result = value
                self.busy = False
                self.send_button.configure(state="normal")
                if generation == self.generation:
                    self._show_result(result)
                else:
                    self._idle()
                    self._resume_mic()
            elif kind == "spoken":
                if value == self.generation:
                    self.speaking = False
                    self._idle()
                    if self.voice_warning:
                        self.detail.set(self.voice_warning)
                    self._resume_mic()
            elif kind == "audio_choices":
                self._fill_audio_choices(value)
        self.root.after(60, self._drain)

    def _chat(self, who, text):
        self.transcript.configure(state="normal")
        self.transcript.insert("end", who + "\n", "user" if who == "EQUIPO" else "helio" if who == "HELIO" else "system")
        self.transcript.insert("end", str(text).strip() + "\n\n")
        self.transcript.configure(state="disabled")
        self.transcript.see("end")

    def _idle(self):
        self.status.set("Escuchando, equipo" if self.listening else "A su disposición, Equipo de BI")
        self.detail.set("Digan su petición. «Helio, pausa» detiene la escucha." if self.listening else "Activen Escuchar para hablar. También pueden escribir una petición.")
        self.orb.itemconfigure("core", fill=ACCENT if self.listening else "#54746f")

    def toggle_listen(self):
        if not self.ready:
            return
        if self.listening:
            self.listening = False
            if self.mic:
                self.mic.stop()
            self.listen_button.configure(text="▶  Escuchar")
            if not self.busy and not self.speaking:
                self._idle()
        else:
            self.listening = True
            self.listen_button.configure(text="■  Pausar escucha")
            self.status.set("Activando micrófono…")
            self._start_mic()

    def _start_mic(self):
        try:
            started = self.mic.start(lambda text: self._post("heard", text), lambda text: self._post("mic_status", text),
                                     device=self.settings.get("device"))
            if not started:
                self._post("mic_status", "No se pudo activar todavía. Espere un momento y pulse Escuchar.")
                return
            if self.busy or self.speaking:
                self.mic.pause()
        except Exception as exc:
            self._post("mic_status", "Error de micrófono: " + str(exc))

    def _resume_mic(self):
        if self.listening and self.mic:
            # Breve margen para que el final de la voz no vuelva a entrar por el micrófono.
            self.root.after(350, self._resume_if_idle)

    def _resume_if_idle(self):
        if not self.closed and self.listening and not self.busy and not self.speaking and self.mic:
            self.mic.resume()

    def send_typed(self):
        text = self.entry.get().strip()
        if text and self.ready and not self.busy:
            self.entry.delete(0, "end")
            self.submit(text)

    def submit(self, text):
        if self.busy or not self.ready:
            return
        normalized = "".join(c for c in unicodedata.normalize("NFD", text.lower()) if not unicodedata.combining(c))
        normalized = re.sub(r"[^a-z ]", "", normalized).strip()
        normalized = re.sub(r"^(?:(?:y|oye|hey|hola)\s+)?helio\s*", "", normalized).strip()
        if normalized in ("pausa", "pausa la escucha", "deja de escuchar"):
            if self.listening:
                self.toggle_listen()
            self._chat("EQUIPO", text)
            self._chat("HELIO", "Escucha pausada.")
            return
        if self.speaker:
            self.speaker.stop()
        self.speaking = False
        if self.mic:
            self.mic.pause()
        self.busy = True
        self.generation += 1
        generation = self.generation
        self.started_at = time.monotonic()
        self.status.set("Pensando…")
        self.detail.set("Procesando en esta computadora; el micrófono está en pausa.")
        self.orb.itemconfigure("core", fill="#e9c879")
        self.send_button.configure(state="disabled")
        self._chat("EQUIPO", text)
        def run():
            try:
                result = self.engine.process(text)
            except Exception as exc:
                result = {"spoken": "No pude completar la petición.", "text": str(exc), "error": str(exc)}
            self._post("result", (generation, result))
        threading.Thread(target=run, daemon=True).start()

    def _show_result(self, result):
        spoken = str(result.get("spoken") or result.get("text") or "No se recibió una respuesta.")
        self._chat("HELIO", spoken)
        self.mode.set(str(result.get("mode", "conversación")).upper())
        if result.get("version"):
            self.mode.set(self.mode.get() + " · v" + str(result["version"]))
        self.full_result = str(result.get("text") or spoken)
        self.artifact.configure(state="normal")
        self.artifact.delete("1.0", "end")
        self.artifact.insert("1.0", self.full_result)
        self.artifact.configure(state="disabled")
        if result.get("saved_to"):
            self._chat("SISTEMA", "Archivo actualizado: " + str(result["saved_to"]))
        if self.full_result.strip() != spoken.strip():
            self.tabs.select(self.artifact_tab)
        if self.speech_enabled.get() and self.speaker:
            self.speaking = True
            self.voice_warning = ""
            generation = self.generation
            self.status.set("Hablando…")
            self.detail.set("Esc para interrumpir. Después volveré a escuchar.")
            self.orb.itemconfigure("core", fill="#99bfff")
            try:
                self.speaker.speak(spoken, on_done=lambda: self._post("spoken", generation))
            except Exception as exc:
                self.speaking = False
                self._idle()
                self.detail.set("No se pudo iniciar la voz: " + str(exc))
                self._resume_mic()
        else:
            self._idle()
            if result.get("error"):
                self.detail.set(str(result["error"]))
            self._resume_mic()

    def interrupt(self):
        if self.closed:
            return
        if self.busy:
            self.detail.set("El cálculo local sigue en curso; podrá hablar cuando termine.")
            return
        if self.speaker:
            self.speaker.stop()
        self.speaking = False
        self.generation += 1
        if self.ready:
            self._idle()
            self._resume_mic()

    def _speech_toggle(self):
        self._save_settings()
        if not self.speech_enabled.get():
            if self.speaker:
                self.speaker.stop(release=True)
            self.interrupt()
        elif self.speaker and not getattr(self, "suspended", False):
            self.speaker.warm()

    def _clock(self):
        if self.closed:
            return
        if self.busy:
            seconds = int(time.monotonic() - self.started_at)
            self.status.set(f"Pensando… {seconds} s")
        self.root.after(500, self._clock)

    def copy_result(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(self.full_result)
        self.detail.set("Texto completo copiado.")

    def open_knowledge(self):
        os.startfile(str(BASE / "fase5/conocimiento"))

    def audio_settings(self):
        if getattr(self, "audio_window", None) and self.audio_window.winfo_exists():
            self.audio_window.lift()
            return
        window = self.audio_window = tk.Toplevel(self.root)
        window.title("Helio · Audio")
        window.geometry("560x350")
        window.configure(bg=BG)
        window.transient(self.root)
        area = tk.Frame(window, bg=BG, padx=24, pady=22)
        area.pack(fill="both", expand=True)
        tk.Label(area, text="Micrófono y voz", bg=BG, fg=TEXT, font=("Segoe UI", 16, "bold")).pack(anchor="w")
        tk.Label(area, text="Reconocimiento local en español. La escucha se pausa al responder.", bg=BG, fg=MUTED, wraplength=490, justify="left").pack(anchor="w", pady=(8, 16))
        self.device_combo = ttk.Combobox(area, state="readonly", values=["Predeterminado de Windows"])
        self.device_combo.current(0)
        self.device_combo.pack(fill="x", pady=5)
        self.voice_combo = ttk.Combobox(area, state="readonly", values=["Español automático"])
        self.voice_combo.current(0)
        self.voice_combo.pack(fill="x", pady=5)
        self.device_ids = [None]
        self.voice_ids = [None]
        ttk.Checkbutton(area, text="Escuchar automáticamente al abrir Helio", variable=self.auto_listen).pack(anchor="w", pady=12)
        def save():
            self.settings["device"] = self.device_ids[max(0, self.device_combo.current())]
            self.settings["voice_name"] = self.voice_ids[max(0, self.voice_combo.current())]
            if self.speaker:
                self.speaker.voice_name = self.settings["voice_name"]
            if self.listening:
                self.toggle_listen()
            self._save_settings()
            window.destroy()
            self.detail.set("Audio actualizado. Active Escuchar para usarlo.")
        self._button(area, "Guardar", save, primary=True).pack(anchor="e", pady=12)
        def get_choices():
            devices, voices, errors = [], [], []
            try:
                import sounddevice as sd
                devices = [(i, x["name"]) for i, x in enumerate(sd.query_devices()) if x["max_input_channels"] > 0]
            except Exception as exc:
                errors.append(str(exc))
            try:
                from .voice import Speaker
                voices = Speaker().list_voices()
            except Exception as exc:
                errors.append(str(exc))
            self._post("audio_choices", (devices, voices, errors))
        threading.Thread(target=get_choices, daemon=True).start()

    def _fill_audio_choices(self, data):
        if not getattr(self, "audio_window", None) or not self.audio_window.winfo_exists():
            return
        devices, voices, errors = data
        self.device_ids = [None] + [x[0] for x in devices]
        self.voice_ids = [None] + [x["name"] for x in voices]
        self.device_combo["values"] = ["Predeterminado de Windows"] + [f"{i}: {name}" for i, name in devices]
        self.voice_combo["values"] = ["Español automático"] + [x["name"] for x in voices]
        for combo, ids, key in ((self.device_combo, self.device_ids, "device"), (self.voice_combo, self.voice_ids, "voice_name")):
            selected = self.settings.get(key)
            combo.current(ids.index(selected) if selected in ids else 0)
        if errors:
            self.detail.set("Audio: " + "; ".join(errors))

    def close(self):
        if self.closed:
            return
        self._save_settings()
        self.closed = True
        self.status.set("Cerrando Helio…")
        self.root.update_idletasks()
        # Esperar fuera de Tk evita congelar la ventana al cerrar el audio/motor.
        def cleanup():
            try:
                if self.mic:
                    self.mic.stop()
                if self.speaker:
                    self.speaker.shutdown()
                self.runtime.stop()
            finally:
                done.set()
        done = threading.Event()
        threading.Thread(target=cleanup, daemon=True).start()
        def finish():
            if done.is_set():
                self.root.destroy()
            else:
                self.root.after(100, finish)
        finish()
