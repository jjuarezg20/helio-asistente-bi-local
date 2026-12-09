"""HTML view adapter. Reuses the existing HelioApp conversation/audio controller.

JS actions are serialized on a small UI queue, as they previously were by Tk.
No engine, memory, prompt, knowledge, recognition or synthesis logic lives here.
"""
from __future__ import annotations

from concurrent.futures import Future
import csv
from datetime import datetime
import heapq
import io
import itertools
import json
import logging
import os
from pathlib import Path
import queue
import re
import subprocess
import sys
import threading
import time
import unicodedata

from .app import HelioApp
from .runtime import BASE, LocalRuntime
from .audio_meter import OutputMeter

# Full texts saved from the view. Kept outside fase5/conocimiento so they never reach memory.
RESULTS_DIR = BASE / 'fase5' / 'resultados'
RESULT_NAME = re.compile(r'^[\w\- .]{1,120}\.md$')
# Master knowledge base: listed and opened from Mis archivos, never written by the view.
MASTER_DIR = BASE / 'fase5' / 'conocimiento' / 'master_database'
MASTER_NAME = re.compile(r'^[\w\- .]{1,120}\.(?:md|csv)$', re.I)
# Excel/CSV with figures the engine computes over (helio/datos.py). Listed and opened, never written.
DATA_DIR = BASE / 'fase5' / 'conocimiento' / 'datos'
DATA_NAME = re.compile(r'^[\w\- .()]{1,120}\.(?:xlsx|csv)$', re.I)
# Questions Helio could not answer (written by the engine): shown in Mis archivos as «Por aprender».
UNANSWERED_PATH = RESULTS_DIR / 'preguntas_sin_respuesta.csv'
# Conversation kept across a restart. Read once by the next instance, then deleted.
SESSION_FILE = BASE / 'data' / 'sesion_reinicio.json'
SESSION_MAX_AGE = 600
SESSION_LIMIT = 4 * 1024 * 1024


def _slug(title):
    folded = unicodedata.normalize('NFKD', str(title)).encode('ascii', 'ignore').decode('ascii').lower()
    return re.sub(r'[^a-z0-9]+', '-', folded).strip('-')[:48].strip('-') or 'resultado'


def save_result(title, text, folder=None):
    """Write a new Markdown file; never overwrites an existing one."""
    folder = folder or RESULTS_DIR
    folder.mkdir(parents=True, exist_ok=True)
    title = ' '.join(str(title).split())[:120] or 'Resultado'
    body = text if text.lstrip().startswith('#') else f'# {title}\n\n{text}'
    stem = datetime.now().strftime('%Y-%m-%d_%H%M') + '_' + _slug(title)
    for index in range(1, 100):
        name = stem + ('' if index == 1 else f'-{index}') + '.md'
        try:
            with open(folder / name, 'x', encoding='utf-8', newline='\n') as handle:
                handle.write(body.rstrip() + '\n')
            return name
        except FileExistsError:
            continue
    raise OSError('No se pudo crear un nombre de archivo disponible.')


def list_results(folder=None, limit=50):
    folder = folder or RESULTS_DIR
    if not folder.is_dir():
        return []
    files = [p for p in folder.iterdir() if p.suffix == '.md' and p.is_file() and not p.is_symlink()]
    files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return [{'name': p.name, 'modified': p.stat().st_mtime, 'size': p.stat().st_size} for p in files[:limit]]


def _file_in(folder, name, pattern):
    """Resolve a bare file name inside folder; rejects paths, links and anything outside it."""
    folder = folder.resolve()
    if not isinstance(name, str) or not pattern.match(name) or name.startswith('.'):
        raise ValueError('Archivo no válido.')
    path = folder / name
    if path.is_symlink() or path.resolve().parent != folder or not path.is_file():
        raise ValueError('El archivo no existe en Mis archivos.')
    return path


def result_path(name, folder=None):
    return _file_in(folder or RESULTS_DIR, name, RESULT_NAME)


def master_path(name, folder=None):
    return _file_in(folder or MASTER_DIR, name, MASTER_NAME)


def list_master(folder=None):
    """Files of the master base with their block (or row) count, for Mis archivos."""
    folder = folder or MASTER_DIR
    if not folder.is_dir() or folder.is_symlink():
        return []
    files = []
    for path in sorted(folder.iterdir()):
        if not MASTER_NAME.match(path.name) or path.name.startswith('.') or path.is_symlink() or not path.is_file():
            continue
        try:
            text = path.read_text(encoding='utf-8-sig')
            if path.suffix.lower() == '.csv':
                blocks = max(0, sum(1 for _ in csv.reader(io.StringIO(text))) - 1)
            else:
                blocks = len(re.findall(r'(?m)^## ', text))
        except (OSError, UnicodeError, csv.Error):
            blocks = None
        files.append({'name': path.name, 'size': path.stat().st_size, 'blocks': blocks})
    return files


def list_unanswered(path=None, limit=8):
    """Most repeated questions without an answer, for Mis archivos; the whole list is the CSV."""
    path = path or UNANSWERED_PATH
    if not path.is_file() or path.is_symlink():
        return {'count': 0, 'top': []}
    with path.open(encoding='utf-8-sig', newline='') as handle:
        rows = [row for row in csv.DictReader(handle) if row.get('pregunta')]
    def times(row):
        try:
            return int(row.get('veces') or 0)
        except ValueError:
            return 0
    rows.sort(key=lambda row: row.get('ultima_vez') or '', reverse=True)
    rows.sort(key=times, reverse=True)  # más repetidas primero; entre iguales, la más reciente
    top = [{'question': row['pregunta'][:200], 'times': times(row), 'reason': (row.get('motivo') or '')[:120],
            'last': row.get('ultima_vez') or ''} for row in rows[:limit]]
    return {'count': len(rows), 'top': top}


def data_path(name, folder=None):
    return _file_in(folder or DATA_DIR, name, DATA_NAME)


def list_data(folder=None):
    """Excel and CSV files of the data folder, newest first, for Mis archivos."""
    folder = folder or DATA_DIR
    if not folder.is_dir() or folder.is_symlink():
        return []
    files = [p for p in folder.iterdir() if DATA_NAME.match(p.name) and not p.name.startswith(('.', '~$'))
             and p.is_file() and not p.is_symlink()]
    files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return [{'name': p.name, 'modified': p.stat().st_mtime, 'size': p.stat().st_size} for p in files]


def _clean_entries(entries):
    """Conversation entries from the view, reduced to plain validated text fields."""
    if not isinstance(entries, list):
        raise ValueError('Sesión no válida.')
    cleaned = []
    for entry in entries[-500:]:
        if not isinstance(entry, dict) or entry.get('who') not in {'EQUIPO', 'HELIO', 'SISTEMA'}:
            continue
        item = {'who': entry['who'], 'text': str(entry.get('text', ''))[:50000], 'time': str(entry.get('time', ''))[:40]}
        artifact = entry.get('artifact')
        if isinstance(artifact, dict) and isinstance(artifact.get('text'), str):
            item['artifact'] = {'title': str(artifact.get('title', 'Texto completo'))[:200],
                                'meta': str(artifact.get('meta', ''))[:200], 'text': artifact['text'][:200000]}
        cleaned.append(item)
    return cleaned


def write_session(entries, path=None):
    path = path or SESSION_FILE
    data = json.dumps({'saved_at': time.time(), 'entries': _clean_entries(entries)}, ensure_ascii=False)
    if len(data.encode('utf-8')) > SESSION_LIMIT:
        raise ValueError('La sesión es demasiado grande para conservarla.')
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.tmp')
    temporary.write_text(data, encoding='utf-8')
    os.replace(temporary, path)


def take_session(path=None, max_age=SESSION_MAX_AGE):
    """Entries saved by the previous instance, once. Old or damaged files are discarded."""
    path = path or SESSION_FILE
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    finally:
        try:
            path.unlink()
        except OSError:
            pass
    if not isinstance(data, dict) or time.time() - float(data.get('saved_at', 0)) > max_age:
        return None
    try:
        return _clean_entries(data.get('entries'))
    except ValueError:
        return None


def relaunch(preview=False, popen=subprocess.Popen):
    """Start a new Helio that waits for this process to exit before opening."""
    executable = Path(sys.executable)
    windowless = executable.with_name('pythonw.exe')
    args = [str(windowless if windowless.is_file() else executable), '-m', 'helio',
            '--tras-reinicio', str(os.getpid())] + (['--preview'] if preview else [])
    flags = (0x00000008 | 0x00000200) if os.name == 'nt' else 0  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    popen(args, cwd=str(BASE), creationflags=flags, close_fds=True,
          stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class Value:
    def __init__(self, value):
        self.value = value

    def set(self, value):
        self.value = value

    def get(self):
        return self.value


class Element:
    """Small adapter for existing controller operations on view-only widgets."""
    def __init__(self, **options):
        self.options = options
        self.value = ''

    def configure(self, **options):
        self.options.update(options)

    def delete(self, *args):
        self.value = ''

    def insert(self, index, text):
        self.value = str(text)

    def itemconfigure(self, *args, **options):
        pass


class Tabs:
    def __init__(self):
        self.selected = None

    def select(self, name):
        self.selected = name


class UIScheduler:
    def __init__(self):
        self.tasks = queue.Queue()
        self.timers = []
        self.counter = itertools.count()
        self.done = False
        self.on_destroy = lambda: None

    def after(self, milliseconds, callback):
        self.tasks.put(('timer', (time.monotonic() + milliseconds / 1000, next(self.counter), callback)))

    def call(self, callback):
        future = Future()
        self.tasks.put(('call', (callback, future)))
        return future

    def update_idletasks(self):
        pass

    def destroy(self):
        self.done = True
        self.on_destroy()

    def run(self, tick):
        while not self.done:
            try:
                kind, value = self.tasks.get(timeout=.035)
                if kind == 'timer':
                    heapq.heappush(self.timers, value)
                else:
                    callback, future = value
                    try:
                        future.set_result(callback())
                    except Exception as exc:
                        future.set_exception(exc)
            except queue.Empty:
                pass
            while self.timers and self.timers[0][0] <= time.monotonic():
                _, _, callback = heapq.heappop(self.timers)
                try:
                    callback()
                except Exception:
                    logging.exception('Error en evento visual')
            tick()


class WebController(HelioApp):
    def __init__(self, root, preview=False):
        # Same controller fields as the Tk view, with non-widget value holders.
        self.root = root
        self.preview = preview
        self.events = queue.Queue()
        self.runtime = LocalRuntime()
        self.engine = self.mic = self.speaker = None
        self.ready = preview
        self.busy = self.speaking = self.listening = self.closed = False
        self.voice_warning = ''
        self.generation = 0
        self.full_result = ''
        self.started_at = 0.0
        self.latency_ms = None
        self.mic_level = 0.0
        self.settings_path = BASE / 'data/settings.json'
        self.settings = self._read_settings()
        self.speech_enabled = Value(self.settings.get('speech_enabled', True))
        self.auto_listen = Value(self.settings.get('auto_listen', False))
        self.status = Value('Preparando Helio…')
        self.detail = Value('Cargando el motor local.')
        self.mode = Value('CONVERSACIÓN')
        self.listen_button = Element(state='disabled')
        self.send_button = Element(state='disabled')
        self.artifact = Element()
        self.orb = Element()
        self.tabs = Tabs()
        self.artifact_tab = 'text'
        self.messages = []
        self._message_counter = 0
        self.suspended = False
        self._resume_listening = False
        self._stopping = None
        self.output_meter = OutputMeter(lambda: self.speaker)
        root.after(60, self._drain)
        root.after(400, self._clock)
        if preview:
            self._idle()
        else:
            self.output_meter.start()
            threading.Thread(target=self._initialize, daemon=True).start()

    def _initialize(self):
        super()._initialize()
        if self.mic:
            self.mic.level_callback = self._set_mic_level
        if self.engine and hasattr(self.engine, 'warm'):
            # Index the knowledge base now, so the first question does not pay for it.
            threading.Thread(target=self._warm_engine, daemon=True, name='helio-index').start()

    def _warm_engine(self):
        try:
            self.engine.warm()
        except Exception:
            logging.exception('No se pudo preparar el índice de conocimiento')

    def _set_mic_level(self, level):
        self.mic_level = level

    def _chat(self, who, text):
        self._message_counter += 1
        self.messages.append({'id': self._message_counter, 'who': who, 'text': str(text)})

    def _show_result(self, result):
        self.latency_ms = round((time.monotonic() - self.started_at) * 1000)
        super()._show_result(result)

    def _save_settings(self):
        if not self.preview:
            super()._save_settings()

    def close(self):
        self.output_meter.stop()
        super().close()

    def suspend(self):
        """Stop the model server and the microphone; conversation, modes and versions stay in memory."""
        if self.suspended:
            return {'ok': True}
        if not self.ready or self.busy:
            return {'error': 'Esperen a que Helio termine antes de pausarlo.'}
        if self.speaking:
            self.interrupt()
        if self.speaker:
            self.speaker.stop(release=True)
        self._resume_listening = self.listening
        if self.listening:
            self.toggle_listen()
        self.suspended = True
        self.status.set('Helio en pausa')
        self.detail.set('Pulsen Reanudar para continuar.')
        if not self.preview:
            self.ready = False
            self._stopping = threading.Thread(target=self.runtime.stop, daemon=True, name='helio-suspend')
            self._stopping.start()
        return {'ok': True}

    def resume(self):
        """Load the model server again and continue where the conversation was left."""
        if not self.suspended:
            return {'ok': True}
        self.suspended = False
        if self.preview:
            self._idle()
            return {'ok': True}
        self.status.set('Reanudando Helio…')
        self.detail.set('Cargando el motor local.')
        runtime = self.runtime = LocalRuntime()
        stopping = self._stopping

        def start():
            try:
                if self.speaker and self.speech_enabled.get():
                    self.speaker.warm()
                if stopping:
                    stopping.join(timeout=15)  # the previous server must free port 8766 first
                runtime.start(lambda text: self._post('loading', text))
                self._post('ready')
            except Exception as exc:
                self._post('init_error', str(exc))
                return
            if self.engine and hasattr(self.engine, 'warm'):
                self._warm_engine()  # el servidor nuevo no tiene en caché las instrucciones fijas
        threading.Thread(target=start, daemon=True, name='helio-resume').start()
        if self._resume_listening:
            self.root.after(300, self._restore_listening)
        return {'ok': True}

    def _restore_listening(self):
        if self.closed or self.suspended or not self._resume_listening:
            return
        if self.status.get() == 'Falta completar la preparación':
            self._resume_listening = False
            return
        if not self.ready:
            self.root.after(300, self._restore_listening)
            return
        self._resume_listening = False
        if not self.listening:
            self.toggle_listen()

    def snapshot(self):
        error = (not self.ready and self.status.get() == 'Falta completar la preparación') or self.status.get() == 'Revise el micrófono' or bool(self.voice_warning)
        state = 'thinking' if self.busy else 'speaking' if self.speaking else 'error' if error else 'listening' if self.listening else 'idle'
        level = self.output_meter.level if self.speaking else self.mic_level if self.listening and not self.busy else 0
        selected, self.tabs.selected = self.tabs.selected, None
        return {'state': state, 'status': self.status.get(), 'detail': self.detail.get(),
                'ready': self.ready, 'busy': self.busy, 'speaking': self.speaking, 'listening': self.listening,
                'mode': self.mode.get(), 'speech_enabled': self.speech_enabled.get(), 'preview': self.preview,
                'audio_level': level, 'output_meter_available': self.output_meter.available,
                'latency_ms': self.latency_ms, 'elapsed': int(time.monotonic()-self.started_at) if self.busy else 0,
                'artifact': self.full_result, 'selected_tab': selected, 'suspended': self.suspended}


class Bridge:
    """Only these public methods are exposed to the local HTML view."""
    def __init__(self, preview=False):
        self._root = UIScheduler()
        self._controller = WebController(self._root, preview)
        self._lock = threading.Lock()
        self._snapshot = self._controller.snapshot()
        self._messages = []
        self._pending_tab = None
        self._window = None
        self._thread = None
        self._restored = take_session()

    def _tick(self):
        controller = self._controller
        snapshot = controller.snapshot()
        with self._lock:
            self._snapshot = snapshot
            if snapshot.get('selected_tab'):
                self._pending_tab = snapshot['selected_tab']
            self._messages = list(controller.messages)

    def _start(self, window):
        self._window = window
        self._root.on_destroy = window.destroy
        self._thread = threading.Thread(target=self._root.run, args=(self._tick,), daemon=True, name='helio-ui-controller')
        self._thread.start()

    def _closing(self):
        if self._root.done:
            return True
        self._root.call(self._controller.close)
        return False

    def get_updates(self, after_id=0):
        after_id = max(0, int(after_id))
        with self._lock:
            snapshot = dict(self._snapshot)
            snapshot['selected_tab'], self._pending_tab = self._pending_tab, None
            update = {'snapshot': snapshot, 'messages': [m for m in self._messages if m['id'] > after_id]}
            if self._restored is not None:
                update['restored'], self._restored = self._restored, None
            return update

    def action(self, name, payload=None):
        """Every view action; an unexpected failure is logged (runtime/logs/helio.log) and answered, never lost."""
        try:
            return self._action(name, payload)
        except Exception:
            logging.exception('Falló la acción %r de la interfaz', name)
            return {'error': 'Ocurrió un error inesperado; quedó anotado en runtime/logs/helio.log.'}

    def _action(self, name, payload=None):
        if not isinstance(payload, (dict, type(None))):
            return {'error': 'Acción visual no válida.'}
        payload = payload or {}
        if name == 'audio_options':
            try:
                from .voice import VoiceInput, Speaker
                return {'devices': VoiceInput.list_devices(), 'voices': Speaker().list_voices(),
                        'settings': dict(self._controller.settings)}
            except Exception as exc:
                return {'devices': [], 'voices': [], 'settings': dict(self._controller.settings), 'error': str(exc)}
        if name == 'list_results':
            try:
                return {'files': list_results()}
            except OSError as exc:
                return {'files': [], 'error': 'No se pudo leer la carpeta de resultados: ' + str(exc)}
        if name == 'list_master':
            try:
                return {'files': list_master()}
            except OSError as exc:
                return {'files': [], 'error': 'No se pudo leer la base maestra: ' + str(exc)}
        if name == 'list_data':
            try:
                return {'files': list_data()}
            except OSError as exc:
                return {'files': [], 'error': 'No se pudo leer la carpeta de datos: ' + str(exc)}
        # Fuentes que se abren («Fuente: KPI-006») y «Esto está mal»: sin cola, para no esperar a que el motor responda.
        if name in ('card', 'report_wrong'):
            engine = getattr(self._controller, 'engine', None)
            if self._controller.preview:
                return {'preview': True}
            if engine is None:
                return {'error': 'Helio todavía está cargando; inténtenlo en unos segundos.'}
            if name == 'card':
                card_id = payload.get('id')
                found = engine.card(card_id) if isinstance(card_id, str) and len(card_id) <= 80 else None
                return found or {'error': 'No encontré esa ficha en la base.'}
            fields = [payload.get(key) or '' for key in ('question', 'answer', 'note')]
            if not all(isinstance(value, str) and len(value) <= 20000 for value in fields):
                return {'error': 'No hay una respuesta válida para anotar.'}
            try:
                noted = engine.note_wrong(*fields)
            except OSError as exc:
                return {'error': 'No se pudo anotar: ' + str(exc)}
            return {'ok': True} if noted else {'error': 'No encontré la pregunta de esa respuesta.'}
        if name == 'list_unanswered':
            try:
                return list_unanswered()
            except (OSError, csv.Error, UnicodeError) as exc:
                return {'count': 0, 'top': [], 'error': 'No se pudo leer la lista: ' + str(exc)}
        if name == 'power':
            return self._power(payload)
        if name not in {'listen', 'send', 'interrupt', 'files', 'speech', 'audio_save', 'save_result',
                        'open_result', 'open_master', 'open_data', 'open_unanswered'}:
            return {'error': 'Acción no disponible.'}
        if self._controller.preview:
            return {'preview': True}
        if name == 'open_unanswered':
            try:
                if not UNANSWERED_PATH.is_file():
                    return {'error': 'Todavía no hay preguntas sin respuesta.'}
                os.startfile(str(UNANSWERED_PATH))
                return {'ok': True}
            except OSError as exc:
                return {'error': 'No se pudo abrir: ' + str(exc)}
        if name == 'open_data':
            try:
                os.startfile(str(data_path(payload.get('name'))))
                return {'ok': True}
            except (ValueError, OSError) as exc:
                return {'error': str(exc)}
        if name == 'files' and payload.get('folder') == 'datos':
            try:
                DATA_DIR.mkdir(parents=True, exist_ok=True)
                os.startfile(str(DATA_DIR))
                return {'ok': True}
            except OSError as exc:
                return {'error': 'No se pudo abrir la carpeta: ' + str(exc)}
        if name == 'open_master':
            try:
                os.startfile(str(master_path(payload.get('name'))))
                return {'ok': True}
            except (ValueError, OSError) as exc:
                return {'error': str(exc)}
        if name == 'files' and payload.get('folder') == 'master':
            try:
                if not MASTER_DIR.is_dir():
                    return {'error': 'Todavía no hay base maestra en fase5/conocimiento/master_database.'}
                os.startfile(str(MASTER_DIR))
                return {'ok': True}
            except OSError as exc:
                return {'error': 'No se pudo abrir la carpeta: ' + str(exc)}
        # Saved results live outside the controller; these do not touch its state.
        if name == 'save_result':
            title, text = payload.get('title', ''), payload.get('text', '')
            if not isinstance(title, str) or not isinstance(text, str) or not text.strip() or len(text) > 200000:
                return {'error': 'No hay un texto válido para guardar.'}
            try:
                return {'ok': True, 'name': save_result(title, text)}
            except OSError as exc:
                return {'error': 'No se pudo guardar: ' + str(exc)}
        if name == 'open_result':
            try:
                os.startfile(str(result_path(payload.get('name'))))
                return {'ok': True}
            except (ValueError, OSError) as exc:
                return {'error': str(exc)}
        if name == 'files' and payload.get('folder') == 'resultados':
            try:
                RESULTS_DIR.mkdir(parents=True, exist_ok=True)
                os.startfile(str(RESULTS_DIR))
                return {'ok': True}
            except OSError as exc:
                return {'error': 'No se pudo abrir la carpeta: ' + str(exc)}
        def apply():
            c = self._controller
            if c.closed:
                return {'error': 'La aplicación se está cerrando.'}
            if name == 'listen':
                c.toggle_listen()
            elif name == 'send':
                text = payload.get('text', '')
                if not isinstance(text, str) or len(text) > 20000:
                    return {'error': 'El mensaje es demasiado largo o no es válido.'}
                if not c.ready or c.busy:
                    return {'error': 'Esperen a que Helio esté disponible.'}
                c.submit(text)
            elif name == 'interrupt':
                c.interrupt()
            elif name == 'files':
                c.open_knowledge()
            elif name == 'speech':
                c.speech_enabled.set(bool(payload.get('enabled')))
                c._speech_toggle()
            elif name == 'audio_save':
                device = payload.get('device')
                voice = payload.get('voice_name')
                if device is not None and (not isinstance(device, int) or device < 0):
                    return {'error': 'Micrófono no válido.'}
                if voice is not None and (not isinstance(voice, str) or len(voice) > 200):
                    return {'error': 'Voz no válida.'}
                c.settings.update(device=device, voice_name=voice)
                c.auto_listen.set(bool(payload.get('auto_listen')))
                if c.speaker:
                    c.speaker.voice_name = voice
                    if c.speech_enabled.get() and not c.suspended:
                        c.speaker.warm()
                if c.listening:
                    c.toggle_listen()
                c._save_settings()
                c.detail.set('Audio actualizado. Activen Escuchar para usarlo.')
            return {'ok': True}
        try:
            return self._root.call(apply).result(timeout=8)
        except Exception as exc:
            return {'error': str(exc)}

    def _power(self, payload):
        """Pausar, reanudar, reiniciar o apagar. Knowledge, settings and saved files are never touched."""
        mode = payload.get('mode')
        controller = self._controller
        if mode in {'suspend', 'resume'}:
            try:
                return self._root.call(controller.suspend if mode == 'suspend' else controller.resume).result(timeout=8)
            except Exception as exc:
                return {'error': str(exc)}
        if mode == 'restart':
            try:
                write_session(payload.get('session') or [])
                relaunch(controller.preview)
            except (ValueError, OSError) as exc:
                try:
                    SESSION_FILE.unlink()
                except OSError:
                    pass
                return {'error': 'No se pudo reiniciar: ' + str(exc)}
            self._root.call(controller.close)
            return {'ok': True}
        if mode == 'shutdown':
            self._root.call(controller.close)
            return {'ok': True}
        return {'error': 'Acción no disponible.'}


def create_site():
    from bottle import Bottle, static_file, response, abort
    site = Bottle()

    @site.get('/')
    def index():
        return static_file('index.html', root=str(BASE / 'ui'))

    @site.get('/<name>')
    def interface_file(name):
        if name not in {'styles.css', 'app.js'}:
            abort(404)
        return static_file(name, root=str(BASE / 'ui'))

    @site.get('/assets/<name>')
    def asset(name):
        if name not in {'helio_logo.svg', 'SpaceGrotesk.ttf', 'SpaceGrotesk-OFL.txt'}:
            abort(404)
        return static_file(name, root=str(BASE / 'assets'))

    @site.hook('after_request')
    def headers():
        response.set_header('X-Content-Type-Options', 'nosniff')
        response.set_header('Cache-Control', 'no-store')
    return site


def run(preview=False):
    import webview
    bridge = Bridge(preview=preview)
    window = webview.create_window('Helio · Asistente de BI' + (' · Vista previa' if preview else ''),
                                  url=create_site(), js_api=bridge, width=1440, height=900,
                                  min_size=(1000, 680), background_color='#080e18', text_select=True)
    window.events.closing += bridge._closing
    window.events.loaded += lambda: bridge._start(window)
    try:
        webview.start(gui='edgechromium', private_mode=True, debug=False)
    finally:
        bridge._controller.output_meter.stop()
        if not bridge._controller.closed:
            bridge._controller.close()
