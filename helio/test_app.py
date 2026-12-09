"""UI state tests with fake audio; no recording or model loading."""
import tkinter as tk
import unittest
from unittest.mock import Mock

from helio.app import HelioApp


class AppStateTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.app = HelioApp(self.root, autostart=False)
        self.app.ready = True
        self.app.mic = Mock()
        self.app.mic.start.return_value = True

    def tearDown(self):
        self.app.closed = True
        for identifier in self.root.tk.call('after', 'info'):
            self.root.after_cancel(identifier)
        self.root.destroy()

    def test_start_does_not_claim_listening_before_audio_ready(self):
        self.app.toggle_listen()
        self.assertIn('Activando', self.app.status.get())
        self.app._post('mic_status', 'Escuchando. Hable y haga una pausa al terminar.')
        self.app._drain()
        self.assertEqual(self.app.status.get(), 'Escuchando, equipo')

    def test_failed_start_returns_button_to_idle(self):
        self.app.mic.start.return_value = False
        self.app.toggle_listen()
        self.app._drain()
        self.assertFalse(self.app.listening)
        self.assertIn('Escuchar', self.app.listen_button.cget('text'))

    def test_disconnect_is_visible_and_ends_listening(self):
        self.app.listening = True
        self.app._post('mic_status', 'El micrófono se desconectó o dejó de enviar audio.')
        self.app._drain()
        self.assertFalse(self.app.listening)
        self.assertEqual(self.app.status.get(), 'Revise el micrófono')

    def test_speech_failure_survives_completion_event(self):
        self.app.speaking = True
        self.app._post('voice_status', 'No se pudo reproducir la voz local.')
        self.app._post('spoken', self.app.generation)
        self.app._drain()
        self.assertFalse(self.app.speaking)
        self.assertIn('No se pudo', self.app.detail.get())

    def test_voice_pause_stops_input_without_calling_engine(self):
        self.app.listening = True
        self.app.engine = Mock()
        self.app.submit('Y Helio, pausa')
        self.app.mic.stop.assert_called_once()
        self.app.engine.process.assert_not_called()
        self.assertFalse(self.app.listening)


if __name__ == '__main__':
    unittest.main()
