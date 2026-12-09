"""Observe only Helio's output session. Does not record or change volume."""
import threading
import time


class OutputMeter:
    def __init__(self, speaker_provider):
        self._speaker_provider = speaker_provider
        self.level = 0.0
        self.available = False
        self._stop = threading.Event()
        self._thread = None

    def start(self):
        self._thread = threading.Thread(target=self._run, daemon=True, name='helio-output-meter')
        self._thread.start()

    def stop(self):
        self._stop.set()

    def _run(self):
        try:
            import comtypes
            comtypes.CoInitialize()
            from pycaw.pycaw import AudioUtilities, IAudioMeterInformation
        except Exception:
            return
        meter = None
        current_pid = None
        last_scan = 0.0
        try:
            while not self._stop.wait(.055):
                speaker = self._speaker_provider()
                pid = speaker.output_process_id if speaker else None
                if pid != current_pid:
                    meter = None
                    current_pid = pid
                    self.level = 0.0
                    self.available = False
                    last_scan = 0
                if pid is None:
                    self._stop.wait(.2)
                    continue
                try:
                    if meter is None and time.monotonic() - last_scan > .25:
                        last_scan = time.monotonic()
                        for session in AudioUtilities.GetAllSessions():
                            if session.ProcessId == pid:
                                meter = session._ctl.QueryInterface(IAudioMeterInformation)
                                self.available = True
                                break
                    self.level = min(1.0, max(0.0, float(meter.GetPeakValue()) * 2)) if meter else 0.0
                except Exception:
                    meter = None
                    self.level = 0.0
                    self.available = False
        finally:
            self.level = 0.0
            comtypes.CoUninitialize()
