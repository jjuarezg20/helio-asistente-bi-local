"""Bridge helpers: saved results, master base listing, session restore and power actions.
Temporary folders and fake processes only; nothing touches the real model or audio."""
import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from helio import web_app
from helio.__main__ import wait_for_exit
from helio.web_app import (list_master, list_results, master_path, relaunch, result_path,
                                  save_result, take_session, write_session)


class SavedResultsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.folder = Path(self.temp.name) / 'resultados'

    def tearDown(self):
        self.temp.cleanup()

    def test_save_creates_markdown_with_title_and_never_overwrites(self):
        first = save_result('Propuesta: cobranza ñandú', 'Contenido.', self.folder)
        second = save_result('Propuesta: cobranza ñandú', 'Otro.', self.folder)
        self.assertNotEqual(first, second)
        self.assertRegex(first, r'^\d{4}-\d{2}-\d{2}_\d{4}_propuesta-cobranza-nandu\.md$')
        self.assertEqual((self.folder / first).read_text(encoding='utf-8'), '# Propuesta: cobranza ñandú\n\nContenido.\n')

    def test_existing_heading_is_kept(self):
        name = save_result('Título', '# Encabezado propio\n\nTexto', self.folder)
        self.assertTrue((self.folder / name).read_text(encoding='utf-8').startswith('# Encabezado propio'))

    def test_list_is_newest_first_and_only_markdown(self):
        self.assertEqual(list_results(self.folder), [])
        save_result('a', 'x', self.folder)
        (self.folder / 'nota.txt').write_text('x', encoding='utf-8')
        self.assertEqual([f['name'].endswith('.md') for f in list_results(self.folder)], [True])

    def test_result_path_rejects_escapes(self):
        name = save_result('a', 'x', self.folder)
        self.assertEqual(result_path(name, self.folder).name, name)
        for bad in ('../sobre_mi.md', '..\\x.md', 'C:\\x.md', '.oculto.md', 'x.txt', 'falta.md', None, 3):
            with self.assertRaises(ValueError):
                result_path(bad, self.folder)


class MasterListingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.folder = Path(self.temp.name) / 'master_database'
        self.folder.mkdir()
        (self.folder / '04_kpis.md').write_text('# KPIs\n\n## KPI-001 — A\nx\n\n## KPI-002 — B\ny\n', encoding='utf-8')
        (self.folder / '03_diccionario.csv').write_text('tabla,columna\nt,a\nt,"b, c"\n', encoding='utf-8')
        (self.folder / 'notas.txt').write_text('no se lista', encoding='utf-8')

    def tearDown(self):
        self.temp.cleanup()

    def test_lists_blocks_and_rows_only_for_md_and_csv(self):
        files = {f['name']: f['blocks'] for f in list_master(self.folder)}
        self.assertEqual(files, {'03_diccionario.csv': 2, '04_kpis.md': 2})
        self.assertEqual(list_master(Path(self.temp.name) / 'no_existe'), [])

    def test_master_path_only_opens_files_inside_the_folder(self):
        self.assertEqual(master_path('04_kpis.md', self.folder).name, '04_kpis.md')
        for bad in ('../x.md', 'notas.txt', '..\\04_kpis.md', 'falta.csv', None):
            with self.assertRaises(ValueError):
                master_path(bad, self.folder)

    def test_unanswered_list_shows_most_repeated_first(self):
        from helio.web_app import list_unanswered
        path = self.folder / 'preguntas_sin_respuesta.csv'
        self.assertEqual(list_unanswered(path), {'count': 0, 'top': []})
        path.write_text('primera_vez,ultima_vez,veces,pregunta,motivo,fichas_consultadas\n'
                        '2026-10-20 10:00,2026-10-20 10:00,1,¿Quién fundó?,No hay fichas sobre esto,\n'
                        '2026-10-20 09:00,2026-10-20 11:00,3,¿Margen de hoy?,Pidieron una cifra actual,KPI-006\n'
                        '2026-10-20 08:00,2026-10-20 12:00,1,¿Bodega de Marte?,No hay fichas sobre esto,\n', encoding='utf-8-sig')
        result = list_unanswered(path, limit=2)
        self.assertEqual(result['count'], 3)
        self.assertEqual([(row['question'], row['times']) for row in result['top']],
                         [('¿Margen de hoy?', 3), ('¿Bodega de Marte?', 1)])

    def test_data_files_listed_and_opened_only_inside_the_folder(self):
        from helio.web_app import data_path, list_data
        folder = self.folder / 'datos'
        folder.mkdir()
        (folder / 'ventas.xlsx').write_bytes(b'PK')
        (folder / '~$ventas.xlsx').write_bytes(b'lock')
        (folder / 'notas.md').write_text('x', encoding='utf-8')
        self.assertEqual([entry['name'] for entry in list_data(folder)], ['ventas.xlsx'])
        self.assertEqual(data_path('ventas.xlsx', folder).name, 'ventas.xlsx')
        for bad in ('../ventas.xlsx', 'notas.md', 'falta.csv', None):
            with self.assertRaises(ValueError):
                data_path(bad, folder)


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'data' / 'sesion.json'

    def tearDown(self):
        self.temp.cleanup()

    def test_session_survives_once_with_artifacts(self):
        entries = [{'who': 'EQUIPO', 'text': '¿Margen?', 'time': '2026-10-16T20:00:00Z'},
                   {'who': 'HELIO', 'text': 'Así.', 'artifact': {'title': 'KPI', 'meta': 'm', 'text': 'Completo'}},
                   {'who': 'INTRUSO', 'text': 'x'}, 'no es un dict']
        write_session(entries, self.path)
        restored = take_session(self.path)
        self.assertEqual([e['who'] for e in restored], ['EQUIPO', 'HELIO'])
        self.assertEqual(restored[1]['artifact']['text'], 'Completo')
        self.assertIsNone(take_session(self.path))  # read once, then deleted
        self.assertFalse(self.path.exists())

    def test_old_or_damaged_session_is_discarded(self):
        write_session([{'who': 'EQUIPO', 'text': 'viejo'}], self.path)
        data = json.loads(self.path.read_text(encoding='utf-8'))
        data['saved_at'] -= 3600
        self.path.write_text(json.dumps(data), encoding='utf-8')
        self.assertIsNone(take_session(self.path))
        self.path.write_text('{roto', encoding='utf-8')
        self.assertIsNone(take_session(self.path))
        with self.assertRaises(ValueError):
            write_session('no es una lista', self.path)


class PowerTests(unittest.TestCase):
    def controller(self):
        root = web_app.UIScheduler()
        controller = web_app.WebController(root, preview=True)  # no model, mic or meter threads
        controller.preview = False
        controller.ready = True
        controller.runtime = Mock()
        controller.mic = Mock()
        controller.mic.start.return_value = True
        controller.speaker = Mock()
        return controller

    def test_suspend_stops_model_and_microphone_and_keeps_conversation(self):
        c = self.controller()
        c._chat('EQUIPO', 'pendiente')
        c.listening = True
        self.assertEqual(c.suspend(), {'ok': True})
        c._stopping.join(timeout=5)
        c.runtime.stop.assert_called_once()
        c.mic.stop.assert_called_once()
        self.assertFalse(c.listening)
        self.assertFalse(c.ready)
        self.assertTrue(c.snapshot()['suspended'])
        self.assertEqual(c.messages[0]['text'], 'pendiente')

    def test_suspend_waits_for_an_answer_in_progress(self):
        c = self.controller()
        c.busy = True
        self.assertIn('error', c.suspend())
        c.runtime.stop.assert_not_called()

    def test_resume_starts_a_new_model_server_and_restores_listening(self):
        c = self.controller()
        c.listening = True
        c.suspend()
        fresh = Mock()
        with patch.object(web_app, 'LocalRuntime', return_value=fresh):
            self.assertEqual(c.resume(), {'ok': True})
            deadline = time.monotonic() + 5
            while c.events.empty() and time.monotonic() < deadline:
                time.sleep(.02)
        fresh.start.assert_called_once()
        self.assertIs(c.runtime, fresh)
        self.assertEqual(c.events.get_nowait(), ('ready', None))
        self.assertFalse(c.suspended)
        self.assertTrue(c._resume_listening)  # applied once the ready event is processed

    def test_relaunch_waits_for_this_process(self):
        popen = Mock()
        relaunch(preview=True, popen=popen)
        args = popen.call_args.args[0]
        self.assertEqual(args[1:4], ['-m', 'helio', '--tras-reinicio'])
        self.assertEqual(args[4], str(__import__('os').getpid()))
        self.assertEqual(args[-1], '--preview')

    def test_restart_saves_session_relaunches_and_closes(self):
        with tempfile.TemporaryDirectory() as temp, \
                patch.object(web_app, 'SESSION_FILE', Path(temp) / 'sesion.json'), \
                patch.object(web_app, 'relaunch') as launch:
            bridge = web_app.Bridge(preview=True)
            with patch.object(bridge._root, 'call') as call:
                result = bridge.action('power', {'mode': 'restart', 'session': [{'who': 'EQUIPO', 'text': 'hola'}]})
                self.assertEqual(result, {'ok': True})
                launch.assert_called_once_with(True)
                call.assert_called_once_with(bridge._controller.close)
            self.assertEqual(take_session(Path(temp) / 'sesion.json')[0]['text'], 'hola')

    def test_failed_relaunch_does_not_close_or_leave_a_session(self):
        with tempfile.TemporaryDirectory() as temp, \
                patch.object(web_app, 'SESSION_FILE', Path(temp) / 'sesion.json'), \
                patch.object(web_app, 'relaunch', side_effect=OSError('sin permiso')):
            bridge = web_app.Bridge(preview=True)
            with patch.object(bridge._root, 'call') as call:
                result = bridge.action('power', {'mode': 'restart', 'session': []})
            call.assert_not_called()
            self.assertIn('No se pudo reiniciar', result['error'])
            self.assertFalse((Path(temp) / 'sesion.json').exists())

    def test_card_and_wrong_answer_go_to_the_engine_without_the_queue(self):
        from unittest.mock import Mock
        with tempfile.TemporaryDirectory() as temp, patch.object(web_app, 'SESSION_FILE', Path(temp) / 's.json'):
            bridge = web_app.Bridge(preview=True)
        self.assertEqual(bridge.action('card', {'id': 'KPI-006'}), {'preview': True})
        engine = Mock()
        engine.card.return_value = {'id': 'KPI-006', 'text': '## KPI-006'}
        engine.note_wrong.return_value = True
        bridge._controller.preview = False
        bridge._controller.engine = engine
        self.assertEqual(bridge.action('card', {'id': 'KPI-006'})['id'], 'KPI-006')
        engine.card.return_value = None
        self.assertIn('error', bridge.action('card', {'id': 'KPI-999'}))
        self.assertIn('error', bridge.action('card', {'id': 42}))
        self.assertEqual(bridge.action('report_wrong', {'question': '¿D9?', 'answer': 'Sí.', 'note': 'era no'}), {'ok': True})
        engine.note_wrong.assert_called_once_with('¿D9?', 'Sí.', 'era no')
        self.assertIn('error', bridge.action('report_wrong', {'question': ['no es texto']}))
        bridge._controller.engine = None
        self.assertIn('cargando', bridge.action('card', {'id': 'KPI-006'})['error'])

    def test_unexpected_action_failure_is_logged_and_answered(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(web_app, 'SESSION_FILE', Path(temp) / 's.json'):
            bridge = web_app.Bridge(preview=True)
        with patch.object(bridge, '_action', side_effect=RuntimeError('falla inesperada')), \
                self.assertLogs(level='ERROR') as logs:
            result = bridge.action('list_results', {})
        self.assertIn('runtime/logs/helio.log', result['error'])
        self.assertIn('falla inesperada', '\n'.join(logs.output))

    def test_orphan_cleanup_only_stops_the_helio_server_on_that_port(self):
        from unittest.mock import Mock
        import psutil
        from helio import runtime
        executable = str(runtime.BASE / 'runtime/llama/llama-server.exe')

        def server(port, exe=executable):
            process = Mock(info={'name': 'llama-server.exe', 'exe': exe})
            process.net_connections.return_value = [Mock(laddr=Mock(port=port), status=psutil.CONN_LISTEN)]
            return process
        helio_8766, tools_8767, other_8766 = server(8766), server(8767), server(8766, r'C:\otro\llama-server.exe')
        with patch('psutil.process_iter', return_value=[helio_8766, tools_8767, other_8766]):
            runtime._stop_orphans(runtime.BASE, 8766)
        helio_8766.terminate.assert_called_once()
        tools_8767.terminate.assert_not_called()
        other_8766.terminate.assert_not_called()

    def test_unknown_power_mode_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(web_app, 'SESSION_FILE', Path(temp) / 's.json'):
            bridge = web_app.Bridge(preview=True)
        self.assertIn('error', bridge.action('power', {'mode': 'formatear'}))

    @unittest.skipUnless(sys.platform == 'win32', 'Windows process handles')
    def test_new_instance_waits_for_the_previous_one_to_exit(self):
        child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(0.6)'])
        started = time.monotonic()
        wait_for_exit(child.pid, timeout=10)
        self.assertGreaterEqual(time.monotonic() - started, 0.4)
        self.assertIsNotNone(child.poll() if child.wait(timeout=1) is not None else None)
        started = time.monotonic()
        wait_for_exit(child.pid, timeout=10)  # already gone: returns at once
        self.assertLess(time.monotonic() - started, 1)


if __name__ == '__main__':
    unittest.main()
