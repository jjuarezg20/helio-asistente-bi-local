from __future__ import annotations

import json
import sys
from .runtime import BASE, diagnostic_report


def wait_for_exit(pid, timeout=30.0):
    """After Reiniciar: wait until the previous instance has closed (and freed its mutex and port)."""
    if sys.platform != 'win32':
        return
    import ctypes
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.OpenProcess.restype = ctypes.c_void_p
    kernel.OpenProcess.argtypes = (ctypes.c_uint32, ctypes.c_bool, ctypes.c_uint32)
    kernel.WaitForSingleObject.argtypes = (ctypes.c_void_p, ctypes.c_uint32)
    kernel.CloseHandle.argtypes = (ctypes.c_void_p,)
    handle = kernel.OpenProcess(0x00100000, False, int(pid))  # SYNCHRONIZE
    if handle:  # no handle: the process has already exited
        try:
            kernel.WaitForSingleObject(handle, int(timeout * 1000))
        finally:
            kernel.CloseHandle(handle)


def configure_logging():
    """Errores en uso a runtime/logs/helio.log (1 MB, 3 copias), incluidos los no atrapados de hilos secundarios
    (motor, voz, puente), que antes se perdían sin rastro."""
    import logging
    import threading
    from logging.handlers import RotatingFileHandler
    folder = BASE / "runtime/logs"
    folder.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(folder / "helio.log", maxBytes=1024 * 1024, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(handler)
    logging.getLogger("helio").info("Helio iniciado")

    def thread_error(args):
        logging.getLogger("helio").error("Error no atrapado en el hilo %s", getattr(args.thread, "name", "?"),
                                         exc_info=(args.exc_type, args.exc_value, args.exc_traceback))
    threading.excepthook = thread_error


def web_main(preview=False):
    configure_logging()
    if '--tras-reinicio' in sys.argv:
        position = sys.argv.index('--tras-reinicio') + 1
        if position < len(sys.argv) and sys.argv[position].isdigit():
            wait_for_exit(sys.argv[position])
    mutex = None
    if sys.platform == 'win32' and not preview:
        import ctypes
        import hashlib
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.CreateMutexW.argtypes = (ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p)
        kernel.CreateMutexW.restype = ctypes.c_void_p
        name = 'Local\\HELIO-' + hashlib.sha256(str(BASE).encode()).hexdigest()[:16]
        mutex = kernel.CreateMutexW(None, False, name)
        if ctypes.get_last_error() == 183:
            from tkinter import messagebox
            messagebox.showinfo('Helio', 'Helio ya está abierto. Cierre su ventana actual antes de abrir la nueva interfaz.')
            return 0
    try:
        from .web_app import run
        run(preview=preview)
        return 0
    finally:
        if mutex:
            kernel.CloseHandle.argtypes = (ctypes.c_void_p,)
            kernel.CloseHandle(mutex)


def main():
    if "--diagnostico" in sys.argv:
        report = diagnostic_report()
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 0 if all(report["componentes"].values()) and all(report["bibliotecas"].values()) else 1
    if '--legacy' not in sys.argv and '--smoke-test' not in sys.argv:
        return web_main(preview='--preview' in sys.argv)
    import tkinter as tk
    from .app import HelioApp
    root = tk.Tk()
    if "--smoke-test" in sys.argv:
        root.withdraw()
        app = HelioApp(root, autostart=False)
        root.update_idletasks()
        assert app.tabs.index("end") == 2
        assert app.listen_button.cget("state") == "disabled"
        app.full_result = "Comprobación local de interfaz"
        app.artifact.configure(state="normal")
        app.artifact.insert("1.0", app.full_result)
        assert app.artifact.get("1.0", "end").strip() == app.full_result
        app.closed = True
        root.destroy()
        print("Interfaz OK; sin activar audio ni motor.")
        return 0
    mutex = None
    if sys.platform == "win32":
        import ctypes
        import hashlib
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateMutexW.argtypes = (ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p)
        kernel.CreateMutexW.restype = ctypes.c_void_p
        name = "Local\\HELIO-" + hashlib.sha256(str(BASE).encode()).hexdigest()[:16]
        mutex = kernel.CreateMutexW(None, False, name)
        if ctypes.get_last_error() == 183:
            from tkinter import messagebox
            root.withdraw()
            messagebox.showinfo("Helio", "Helio ya está abierto. Busque su ventana en la barra de tareas.")
            root.destroy()
            return 0
    app = HelioApp(root)
    root.mainloop()
    if mutex:
        kernel.CloseHandle.argtypes = (ctypes.c_void_p,)
        kernel.CloseHandle(mutex)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception:
        import traceback
        log = BASE / "runtime/logs/aplicacion.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text(traceback.format_exc(), encoding="utf-8")
        try:
            from tkinter import messagebox
            messagebox.showerror("Helio", "No se pudo iniciar. Consulte:\n" + str(log))
        except Exception:
            pass
        raise
