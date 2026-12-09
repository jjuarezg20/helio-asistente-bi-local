"""Offline tests: python -m unittest helio.test_engine -v."""

import csv
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from helio.engine import (CURRENT_CRITERION, Engine, EngineError, KNOWLEDGE_FILES, _backed_sentences, _clean_spoken, _command,
                          _boilerplate, _csv_text, _formal, _plain_math, _terms, _unsupported_figures, _written_denial)


def completion(text="Respuesta completa.", spoken="Respuesta breve.", finish_reason="stop"):
    return {"choices": [{"message": {"content": json.dumps({"spoken": spoken, "text": text})},
                          "finish_reason": finish_reason}]}


def artifact(text):
    return {"choices": [{"message": {"content": text}, "finish_reason": "stop"}]}


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name).resolve()
        knowledge = self.root / "fase5/conocimiento"
        knowledge.mkdir(parents=True)
        for name in KNOWLEDGE_FILES:
            (knowledge / name).write_text(
                f"Tema: Inicialización {name}\nFuente: prueba\nFecha: 2026-10-15\n"
                "Puntos clave: Sin datos registrados.\nCómo usarlo: Como referencia.\n", encoding="utf-8")
        (knowledge / "referencias.md").write_text(
            "Tema: Identidad\nFuente: usuario\nFecha: 2026-10-15\n"
            "Puntos clave:\n- Nombre: Equipo de BI.\n- Trabaja en Ciudad Ejemplo.\nCómo usarlo: Personalizar el trato.\n", encoding="utf-8")
        self.engine = Engine(self.root)

    def tearDown(self):
        self.temporary.cleanup()

    def test_local_endpoint_allowlist(self):
        for endpoint in ("http://127.0.0.1:8766", "http://localhost:8766/v1", "http://[::1]:8766/v1/chat/completions"):
            Engine(self.root, endpoint=endpoint)
        for endpoint in ("https://example.com/v1", "http://192.168.1.3:8766", "http://localhost.evil/v1",
                         "http://user:secret@127.0.0.1/v1", "file:///tmp/x", "http://127.0.0.1/v1?q=1",
                         "http://127.0.0.1/other", "http://127.0.0.1/v1#fragment"):
            with self.subTest(endpoint=endpoint), self.assertRaises(ValueError):
                Engine(self.root, endpoint=endpoint)

    def test_save_is_real_and_backed_up_without_model(self):
        target = self.root / "fase5/conocimiento/proyectos.md"
        before = target.read_bytes()
        with patch.object(self.engine, "_http") as request:
            result = self.engine.process("Helio, aprende esto: Mi proyecto Atlas busca reducir errores.")
        request.assert_not_called()
        self.assertEqual(result["saved_to"], str(target))
        self.assertIn("Mi proyecto Atlas", target.read_text(encoding="utf-8"))
        backups = list((self.root / "data/knowledge_backups").glob("*.md"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_bytes(), before)
        self.assertIn("Cómo usarlo:", result["text"])

    def test_save_destination_and_path_traversal(self):
        good = self.engine.process("Helio, guarda esto en glosario.md: API significa interfaz.")
        self.assertTrue(good["saved_to"].endswith("glosario.md"))
        for destination in ("../escape.md", "..\\escape.md", "secret.md", "C:\\other.md"):
            with self.subTest(destination=destination):
                result = self.engine.process(f"Helio, guarda esto en {destination}: dato")
                self.assertIn("error", result)
                self.assertNotIn("saved_to", result)
        with self.assertRaises(EngineError):
            self.engine._append_card("../evil.md", "bad")

    def test_symlink_destination_is_rejected(self):
        target = self.root / "fase5/conocimiento/referencias.md"
        external = self.root / "other.md"
        external.write_text("Original", encoding="utf-8")
        target.unlink()
        try:
            target.symlink_to(external)
        except OSError:
            self.skipTest("Symlink creation needs Windows permission")
        result = self.engine.process("guarda esto: dato")
        self.assertIn("error", result)
        self.assertEqual(external.read_text(encoding="utf-8"), "Original")

    def test_failed_atomic_write_never_claims_success(self):
        target = self.root / "fase5/conocimiento/referencias.md"
        before = target.read_bytes()
        with patch("helio.engine.os.replace", side_effect=PermissionError("blocked")):
            result = self.engine.process("guarda esto: prueba")
        self.assertIn("error", result)
        self.assertNotIn("saved_to", result)
        self.assertEqual(target.read_bytes(), before)
        self.assertFalse(list(target.parent.glob(".helio-*")))

    def test_knowledge_is_base_only_with_deterministic_sources(self):
        with patch.object(self.engine, "_http") as request:
            result = self.engine.process("Y Helio, ¿qué sabes del equipo?")
        request.assert_not_called()
        self.assertEqual(result["sources"][0], {"file": "referencias.md", "topic": "Identidad", "date": "2026-10-15"})
        self.assertIn("Equipo de BI", result["text"])
        result = self.engine.process("qué sabes de astrofísica")
        self.assertIn("Eso no está en la base", result["spoken"])

    def test_personal_file_is_never_read_and_only_helio_wakes(self):
        (self.root / "fase5/conocimiento/sobre_mi.md").write_text(
            "Tema: Datos personales\nFuente: usuario\nFecha: 2026-10-14\nPuntos clave:\n- Flor favorita: girasol.\n", encoding="utf-8")
        with patch.object(self.engine, "_http") as request:
            result = self.engine.process("Helio, qué sabes de girasol")
            self.assertIn("Eso no está en la base", result["spoken"])
            self.assertEqual(self.engine.process("Helio, modo debate")["mode"], "debate")
            self.assertEqual(self.engine.process("Jarvis, sal del modo")["mode"], "debate")  # ya no es palabra de activación
            self.assertEqual(self.engine.process("Helio, sal del modo")["mode"], "normal")
        request.assert_not_called()

    def test_unreadable_base_is_not_reported_as_absence(self):
        (self.root / "fase5/conocimiento/decisiones.md").unlink()
        result = self.engine.process("qué sabes de astrofísica")
        self.assertIn("error", result)
        self.assertNotIn("Eso no está en la base", result["spoken"])

    def test_versions_iteration_combination_and_save(self):
        answers = [artifact("Correo inicial."), artifact("Correo corto."),
                   artifact("Correo formal."), artifact("Correo combinado.")]
        with patch.object(self.engine, "_http", side_effect=answers) as request:
            self.assertEqual(self.engine.process("modo creación: redacte un correo")["version"], 1)
            self.assertEqual(self.engine.process("más corto")["version"], 2)
            self.assertEqual(self.engine.process("más formal")["version"], 3)
            combined = self.engine.process("combina uno y tres")
            self.assertEqual(combined["version"], 4)
            sent = request.call_args.args[2]["messages"][-1]["content"]
            self.assertIn("Correo inicial.", sent)
            self.assertIn("Correo formal.", sent)
            full = self.engine.process("Helio, dámelo en texto")
            self.assertEqual(full["text"], "Correo combinado.")
            self.assertEqual(full["version"], 4)
            saved = self.engine.process("guarda esta versión")
        self.assertEqual(request.call_count, 4)
        self.assertIn("Contenido completo:\nCorreo combinado.", saved["text"])
        self.assertTrue(saved["saved_to"].endswith("proyectos.md"))

    def test_missing_versions_are_not_invented(self):
        with patch.object(self.engine, "_http", return_value=artifact("v1")) as request:
            self.engine.process("crea un correo")
            result = self.engine.process("combina 1 y 3")
        self.assertEqual(request.call_count, 1)
        self.assertEqual(result["version"], 1)
        self.assertIn("No tengo ambas", result["spoken"])

    def test_failed_creation_does_not_increment_version(self):
        with patch.object(self.engine, "_http", return_value=artifact("v1")):
            self.engine.process("crea un correo")
        with patch.object(self.engine, "_http", side_effect=EngineError("Sin servidor local")):
            result = self.engine.process("más corto")
        self.assertEqual(result["version"], 1)
        self.assertIn("error", result)
        self.assertEqual(self.engine.process("dámelo en texto")["text"], "v1")

    def test_incomplete_generation_is_not_a_completed_version(self):
        with patch.object(self.engine, "_http", return_value=completion("partial", "Listo.", "length")):
            result = self.engine.process("crea un programa")
        self.assertIn("error", result)
        self.assertNotIn("version", result)

    def test_creation_preserves_json_as_an_artifact(self):
        raw = '{"spoken": "dato literal", "text": "también literal"}'
        with patch.object(self.engine, "_http", return_value=artifact(raw)) as request:
            result = self.engine.process("crea un objeto JSON")
        self.assertEqual(result["text"], raw)
        self.assertNotIn("response_format", request.call_args.args[2])

    def test_socratic_only_one_question_and_close_prepares_not_saves(self):
        answers = [completion("Texto extra", "Mi opinión. ¿Qué evidencia tiene? ¿Qué hará después?"),
                   completion("Conclusión pendiente. Revisar evidencia.", "Vimos dudas. Falta evidencia. Revisemos los datos.")]
        with patch.object(self.engine, "_http", side_effect=answers):
            self.engine.process("modo socrático")
            result = self.engine.process("Quiero mudarme de Ciudad Ejemplo")
            self.assertEqual(result["spoken"], "¿Qué evidencia tiene?")
            self.assertEqual(result["text"], result["spoken"])
            closed = self.engine.process("cierra la discusión")
        self.assertEqual(closed["mode"], "normal")
        self.assertEqual(closed["prepared_for"], "decisiones.md")
        self.assertNotIn("saved_to", closed)
        self.assertFalse((self.root / "data").exists())
        saved = self.engine.process("guarda esto")
        self.assertTrue(saved["saved_to"].endswith("decisiones.md"))

    def test_explicit_ingest_prompt_applies_to_next_answer_only(self):
        self.engine.process("aprende esto")
        result = self.engine.process("Nuestro equipo es el Equipo de BI")
        self.assertTrue(result["saved_to"].endswith("referencias.md"))
        self.engine.process("aprende esto")
        self.engine.process("qué sabes del equipo")
        with patch.object(self.engine, "_http", return_value=completion()):
            result = self.engine.process("Hola")
        self.assertNotIn("saved_to", result)

    def test_requests_carry_the_local_key_only_when_there_is_one(self):
        response = Mock(status=200)
        response.read.return_value = json.dumps({"status": "ok"}).encode()
        connection = Mock()
        connection.getresponse.return_value = response
        with patch("helio.engine.http.client.HTTPConnection", return_value=connection), \
                patch("helio.engine.api_key", return_value="clave-de-prueba"):
            self.engine.health()
        self.assertEqual(connection.request.call_args.args[3]["Authorization"], "Bearer clave-de-prueba")
        with patch("helio.engine.http.client.HTTPConnection", return_value=connection), \
                patch("helio.engine.api_key", return_value=None):
            self.engine.health()
        self.assertNotIn("Authorization", connection.request.call_args.args[3])

    def test_direct_http_and_health_do_not_follow_redirects(self):
        response = Mock(status=200)
        response.read.return_value = json.dumps({"status": "ok"}).encode()
        connection = Mock()
        connection.getresponse.return_value = response
        with patch("helio.engine.http.client.HTTPConnection", return_value=connection) as factory:
            self.assertTrue(self.engine.health()["ok"])
        factory.assert_called_once_with("127.0.0.1", 8766, timeout=2)
        self.assertEqual(connection.request.call_args.args[:2], ("GET", "/health"))
        response.status = 302
        with patch("helio.engine.http.client.HTTPConnection", return_value=connection):
            result = self.engine.process("¿Dónde trabaja el equipo?")
        self.assertIn("HTTP 302", result["error"])
        self.assertNotIn("saved_to", result)

    def test_no_server_produces_clear_failure(self):
        connection = Mock()
        connection.request.side_effect = ConnectionRefusedError()
        with patch("helio.engine.http.client.HTTPConnection", return_value=connection):
            result = self.engine.process("¿Dónde trabaja el equipo?")
            health = self.engine.health()
        self.assertIn("motor local", result["error"])
        self.assertFalse(health["ok"])
        self.assertNotIn("saved_to", result)

    def test_context_budget_and_reset(self):
        with patch.object(self.engine, "_http", return_value=completion("Texto", "Una. Dos. Tres. Cuatro.")) as request:
            result = self.engine.process("¿Dónde trabaja el equipo?")
            self.assertEqual(result["spoken"], "Una. Dos. Tres. Fuente: Identidad.")
            messages = request.call_args.args[2]["messages"]
            self.assertLessEqual(sum(len(item["content"]) for item in messages), self.engine.context_chars)
            self.engine.process("crea un plan")
        before = (self.root / "fase5/conocimiento/referencias.md").read_bytes()
        result = self.engine.reset()
        self.assertEqual(result["mode"], "normal")
        self.assertIsNone(self.engine.version)
        self.assertEqual(before, (self.root / "fase5/conocimiento/referencias.md").read_bytes())


MASTER_KPIS = """# KPIs y métricas

## KPI-006 — Margen y margen porcentual
**Fuente:** `README.md`, sección: 11.2
**Fecha:** 2026-10-16

[HECHO] **Definición de negocio:** Diferencia entre ingreso y costo sobre bases comparables. [CÁLCULO] **Fórmula:** `margen = ingreso - costo; margen_pct = margen / ingreso`.

[HECHO] **Errores comunes:** mezclar monedas.

## KPI-007 — Facturas con margen negativo
**Fuente:** `README.md`, sección: 12
**Fecha:** 2026-10-16

[HECHO] Conteo de facturas cuyo margen comparable es menor que cero.
"""
MASTER_RULES = """# Reglas

## REGLA-D09 — Margen 100% por ítem sin costo
**Fuente:** `README.md`, sección: 13
**Fecha:** 2026-10-16

[HECHO] Detecta ítems facturados sin costo asociado, cuyo margen aparece como 100%.
"""
MASTER_DICTIONARY = ("archivo,tabla,columna,tipo,descripcion,origen_netsuite,ejemplo,admite_nulos,notas\n"
                     "README.md,transaction,tranid,texto,Número visible del documento,transaction.tranid,SO-1,Sí,No usar como llave\n")


class MasterDatabaseTests(EngineTests):
    """Read-only master folder and answers limited to the knowledge base."""

    def setUp(self):
        super().setUp()
        self.master = self.root / "fase5/conocimiento/master_database"
        self.master.mkdir()
        (self.master / "04_kpis.md").write_text(MASTER_KPIS, encoding="utf-8")
        (self.master / "05_reglas.md").write_text(MASTER_RULES, encoding="utf-8")
        (self.master / "03_diccionario_de_datos.csv").write_text(MASTER_DICTIONARY, encoding="utf-8")

    def test_blocks_are_found_by_id_without_model(self):
        with patch.object(self.engine, "_http") as request:
            kpi = self.engine.process("Helio, qué sabes de KPI-006")
            rule = self.engine.process("qué sabes de la regla D9")
            column = self.engine.process("qué sabes de la columna tranid")
        request.assert_not_called()
        self.assertEqual(kpi["sources"][0]["id"], "KPI-006")
        self.assertIn("margen_pct = margen / ingreso", kpi["text"])
        self.assertIn("KPI-006", kpi["spoken"])
        self.assertNotIn("[HECHO]", kpi["spoken"])
        self.assertEqual(rule["sources"][0]["id"], "REGLA-D09")
        self.assertEqual(column["sources"][0]["id"], "DIC-transaction.tranid")

    def test_question_outside_the_base_never_reaches_the_model(self):
        with patch.object(self.engine, "_http") as request:
            for question in ("¿Cuál es la capital de Francia?", "¿Qué tasa de interés cobra el banco central?"):
                with self.subTest(question=question):
                    result = self.engine.process(question)
                    self.assertEqual(result["spoken"], "No está en la base.")
            debate = self.engine.process("modo debate: conviene comprar bitcoin")
        request.assert_not_called()
        self.assertEqual(debate["spoken"], "No está en la base.")

    def test_grounded_answer_uses_only_base_blocks_and_cites_them(self):
        with patch.object(self.engine, "_http", return_value=completion("Margen sobre ingreso.", "Margen sobre ingreso.")) as request:
            result = self.engine.process("¿Cómo se calcula el margen porcentual sobre bases comparables?")
        payload = request.call_args.args[2]
        system = payload["messages"][0]["content"]
        question = payload["messages"][-1]["content"]
        self.assertIn("REGLA ABSOLUTA DE CONOCIMIENTO", system)
        self.assertNotIn("KPI-", system)  # fixed prefix stays cacheable and names no block
        self.assertIn("KPI-006 — Margen y margen porcentual", question)
        self.assertTrue(question.endswith("PETICIÓN DEL EQUIPO:\n¿Cómo se calcula el margen porcentual sobre bases comparables?"))
        self.assertNotIn("**Fuente:**", question)
        self.assertEqual(payload["temperature"], 0.2)
        self.assertLessEqual(sum(len(item["content"]) for item in payload["messages"]), self.engine.context_chars)
        self.assertEqual(result["spoken"], "Margen sobre ingreso. Fuente: KPI-006.")
        self.assertNotIn("KPI-007", question)
        self.assertEqual(result["text"], result["spoken"])

    def test_long_answer_lists_sources_in_text(self):
        reply = completion("Diferencia entre ingreso y costo [KPI-006].\nMargen entre ingreso, sin mezclar monedas.", "El margen es la diferencia entre ingreso y costo [KPI-006].")
        with patch.object(self.engine, "_http", return_value=reply):
            result = self.engine.process("¿Cómo se calcula el margen porcentual sobre bases comparables?")
        self.assertNotIn("Fuente:", result["spoken"])
        self.assertIn("Fuentes consultadas:\n- KPI-006 — Margen y margen porcentual (master_database/04_kpis.md)", result["text"])

    def test_greetings_are_local_and_short(self):
        with patch.object(self.engine, "_http") as request:
            self.assertIn("A su disposición", self.engine.process("Hola")["spoken"])
            self.assertIn("Con gusto", self.engine.process("Helio, muchas gracias")["spoken"])
        request.assert_not_called()

    def test_master_folder_is_read_only(self):
        before = {path.name: path.read_bytes() for path in self.master.iterdir()}
        result = self.engine.process("guarda esto en master_database/04_kpis.md: dato")
        self.assertIn("error", result)
        self.engine.process("aprende esto: Mi proyecto Atlas busca reducir errores.")
        self.assertEqual(before, {path.name: path.read_bytes() for path in self.master.iterdir()})

    def test_oversized_master_file_is_reported_not_ignored(self):
        (self.master / "grande.md").write_bytes(b"x" * (4 * 1024 * 1024 + 1))
        result = self.engine.process("qué sabes de KPI-006")
        self.assertIn("error", result)
        self.assertIn("grande.md", result["error"])

    def test_plain_questions_do_not_carry_previous_answers(self):
        with patch.object(self.engine, "_http", return_value=completion("Respuesta A.", "Respuesta A.")) as request:
            self.engine.process("¿Qué detecta la regla D9?")
            self.engine.process("¿Cómo se calcula el margen porcentual sobre bases comparables?")
            alone = request.call_args.args[2]["messages"]
            self.engine.process("¿Y eso aplica a la regla D9?")
            follow = request.call_args.args[2]["messages"]
            self.engine.process("modo debate: el margen porcentual debe usar el costo")
            debate = request.call_args.args[2]["messages"]
        self.assertEqual([item["role"] for item in alone], ["system", "user"])
        self.assertEqual([item["role"] for item in follow], ["system", "user", "assistant", "user"])
        self.assertEqual(follow[1]["content"], "¿Cómo se calcula el margen porcentual sobre bases comparables?")
        self.assertEqual([item["role"] for item in debate], ["system", "user"])

    def test_follow_up_that_repeats_the_previous_answer_says_there_is_nothing_more(self):
        first = completion("El margen se divide entre el ingreso.", "El margen se divide entre el ingreso.")
        echo = completion("El margen se divide entre el ingreso [KPI-006].", "El margen se divide entre el ingreso.")
        new = completion("Además, hay que excluir bases no comparables.", "Además, hay que excluir bases no comparables.")
        with patch.object(self.engine, "_http", side_effect=[first, echo, new]) as request:
            self.engine.process("¿Cómo se calcula el margen porcentual sobre bases comparables?")
            repeated = self.engine.process("¿Y eso aplica al margen porcentual de proyectos?")
            self.assertIn("no repita su respuesta anterior", request.call_args.args[2]["messages"][-1]["content"])
            fresh = self.engine.process("¿Y qué más dice del margen porcentual?")
        self.assertTrue(repeated["spoken"].startswith("No hay más información en la base sobre eso."))
        self.assertTrue(fresh["spoken"].startswith("Además, hay que excluir"))

    def test_files_are_read_again_only_when_they_change(self):
        kpis = self.master / "04_kpis.md"
        self.engine._read_knowledge()
        with patch("pathlib.Path.read_text", side_effect=AssertionError("releído")):
            self.engine._read_knowledge()  # unchanged: served from cache
        kpis.write_text(MASTER_KPIS.replace("KPI-007", "KPI-008"), encoding="utf-8")
        result = self.engine.process("qué sabes de KPI-008")
        self.assertEqual(result["sources"][0]["id"], "KPI-008")

    def test_questions_about_the_base_get_a_summary_or_a_list_without_model(self):
        with patch.object(self.engine, "_http") as request:
            overview = self.engine.process("Helio, ¿qué tienes en la base que nos puedes mencionar?")
            kpis = self.engine.process("¿Qué KPIs tenemos?")
            rules = self.engine.process("¿qué detecciones existen?")
        request.assert_not_called()
        self.assertTrue(overview["spoken"].startswith("En la base tengo 2 KPIs"))
        self.assertIn("| KPIs | 2 |", overview["text"])
        self.assertTrue(kpis["spoken"].startswith("Hay 2 KPIs en la base"))
        self.assertIn("- **KPI-006** — Margen y margen porcentual", kpis["text"])
        self.assertIn("**REGLA-D09**", rules["text"])

    def test_a_definition_or_a_specific_topic_is_searched_not_listed(self):
        with patch.object(self.engine, "_http", return_value=completion("Definición.", "Definición.")) as request:
            definition = self.engine.process("¿Qué es un KPI de margen porcentual?")  # la ficha responde sola
            self.engine.process("háblanos del margen porcentual")  # relleno conversacional ignorado
            self.assertIn("KPI-006", request.call_args.args[2]["messages"][-1]["content"])
        self.assertEqual(request.call_count, 1)
        self.assertTrue(definition["spoken"].startswith("KPI-006, Margen y margen porcentual: Diferencia entre ingreso y costo"))

    def test_definitions_come_from_the_card_without_the_model(self):
        with patch.object(self.engine, "_http") as request:
            kpi = self.engine.process("Helio, ¿cómo se calcula el KPI seis?")
            term = self.engine.process("¿Qué es el margen porcentual?")
        request.assert_not_called()
        self.assertIn("Fórmula: margen es ingreso menos costo, margen porcentual es margen entre ingreso.", kpi["spoken"])
        self.assertTrue(kpi["spoken"].endswith("Fuente: KPI-006."))
        self.assertIn("## KPI-006 — Margen y margen porcentual", kpi["text"])
        self.assertNotIn("[HECHO]", kpi["text"])
        self.assertEqual(kpi["sources"][0]["id"], "KPI-006")
        self.assertTrue(term["spoken"].startswith("KPI-006"))
        with patch.object(self.engine, "_http", return_value=completion("Margen.", "Margen.")) as request:
            self.engine.process("¿Qué es el margen de una factura negativa?")  # el título no coincide: modelo
        request.assert_called_once()

    def test_broader_questions_and_detail_still_use_the_model(self):
        with patch.object(self.engine, "_http", return_value=completion("Margen sobre ingreso.", "Margen sobre ingreso.")) as request:
            self.engine.process("¿Qué es el margen y qué errores comunes tiene?")
            self.assertNotIn("response_format", request.call_args.args[2])  # una sola respuesta, en texto plano
            self.assertIn("80 palabras", request.call_args.args[2]["messages"][0]["content"])
            self.engine.process("Explíquenme en detalle qué errores comunes tiene el margen porcentual")
            self.assertIn("response_format", request.call_args.args[2])  # con detalle: hablado y texto completo
        self.assertEqual(request.call_count, 2)

    def test_detail_request_on_a_topic_with_its_own_card_reads_the_card(self):
        # 30-11-2026: el 1,5B, al detallar una ficha, cambiaba la condición («sin memo» → «sin monto») o perdía el
        # pendiente; si lo pedido tiene ficha propia, se lee la ficha y el texto completo la trae entera.
        self.add_faq()
        with patch.object(self.engine, "_http") as request:
            kpi = self.engine.process("Explíquenme en detalle el margen porcentual")
            faq = self.engine.process("Explíquenme paso a paso qué diferencia hay entre aprobación y timbrado")
        request.assert_not_called()
        self.assertTrue(kpi["spoken"].startswith("KPI-006"))
        self.assertIn("## KPI-006", kpi["text"])
        self.assertTrue(faq["spoken"].startswith("Son estados distintos"))
        self.assertIn("No usar 37", faq["text"])

    def test_statistics_of_the_base_are_the_overview(self):
        with patch.object(self.engine, "_http") as request:
            result = self.engine.process("dame estadísticos específicos de lo que hay en la base")
        request.assert_not_called()
        self.assertTrue(result["spoken"].startswith("En la base tengo 2 KPIs"))

    def test_tuteo_from_the_model_becomes_ustedes(self):
        from helio.engine import _formal
        self.assertEqual(_formal("Sí, puedes usar tu saldo; asegúrate de revisar. Te recomiendo ver tus cuentas."),
                         "Sí, pueden usar su saldo; asegúrense de revisar. Les recomiendo ver sus cuentas.")
        self.assertEqual(_formal("El sistema revisa el campo `tu_campo` y considera el costo."),
                         "El sistema revisa el campo `tu_campo` y considera el costo.")
        # Órdenes al empezar oración, paso o tras «:» (25-11-2026); en medio de una oración son tercera persona.
        self.assertEqual(_formal("Verificar los registros: Comprueba si hay asientos. Utiliza una consulta.\n2. revisa el corte"
                                 "\n- Calcula el saldo. La consulta utiliza transactionline y QRY-006 calcula el valor."),
                         "Verificar los registros: Comprueben si hay asientos. Utilicen una consulta.\n2. revisen el corte"
                         "\n- Calculen el saldo. La consulta utiliza transactionline y QRY-006 calcula el valor.")
        self.assertEqual(_formal("Primero deben asegurarte de esto si deseas un total."),
                         "Primero deben asegurarse de esto si desean un total.")
        self.assertEqual(_formal("Para crear la tabla, primero selecciona los datos y luego, revisa el tipo. Realiza una "
                                 "consulta. Asegúrese de la llave y tenga en cuenta el corte."),
                         "Para crear la tabla, primero seleccionen los datos y luego, revisen el tipo. Realicen una "
                         "consulta. Asegúrense de la llave y tengan en cuenta el corte.")
        self.assertEqual(_formal("Sigue pendiente la llave. Incluye conteo y mes."), "Sigue pendiente la llave. Incluye conteo y mes.")
        self.assertEqual(_plain_math(r"La fórmula es: \[ \text{Margen} = \frac{\text{ingreso} - \text{costo}}{\text{ingreso}} \times 100\% \]"),
                         "La fórmula es: Margen = (ingreso - costo) / (ingreso) × 100% ")
        self.assertEqual(_plain_math("Ruta sin fórmulas"), "Ruta sin fórmulas")
        plain = {"choices": [{"message": {"content": "Puedes dividir el margen entre el ingreso [KPI-006]."},
                              "finish_reason": "stop"}]}
        with patch.object(self.engine, "_http", return_value=plain):
            result = self.engine.process("háblanos del margen porcentual")
        self.assertTrue(result["spoken"].startswith("Pueden dividir el margen"))

    def test_more_tuteo_and_singular_usted_become_ustedes(self):
        # 26-11-2026: formas vistas con el modelo real que _formal dejaba pasar.
        from helio.engine import _formal
        self.assertEqual(_formal("1. **Agrupa las líneas:** Agrupa todas.\n2. **Busca enlaces:** Busca `OrdBill`."),
                         "1. **Agrupen las líneas:** Agrupen todas.\n2. **Busquen enlaces:** Busquen `OrdBill`.")
        self.assertEqual(_formal("Si tienen acceso a los datos, compara estos valores. No presentes la extracción."),
                         "Si tienen acceso a los datos, comparen estos valores. No presenten la extracción.")
        self.assertEqual(_formal("Primero debe seleccionar los registros que desea incluir. Luego, convierta esa lista y "
                                 "expande las columnas. Es importante que sepa esto. Debería documentar el uso."),
                         "Primero deben seleccionar los registros que desean incluir. Luego, conviertan esa lista y "
                         "expandan las columnas. Es importante que sepan esto. Deberían documentar el uso.")
        self.assertEqual(_formal("Con gusto puedo ayudarte."), "Con gusto puedo ayudarles.")
        self.assertEqual(_formal("Primero identificarás los registros. Luego, conviértelos a una tabla y expande las "
                                 "columnas. Quita 'links'. Pagina los resultados. Queda atrás el corte."),
                         "Primero identificarán los registros. Luego, conviértanlos a una tabla y expandan las "
                         "columnas. Quiten 'links'. Paginen los resultados. Queda atrás el corte.")
        self.assertEqual(_formal("Si no existe, crea una nueva. Crea una fila por línea. Espero que sepa que falta."),
                         "Si no existe, creen una nueva. Crea una fila por línea. Tengan en cuenta que falta.")
        # Tercera persona y descripciones de ficha quedan igual.
        for same in ("Cada importe debe tener moneda original. Se requiere que la extracción tenga cobertura.",
                     "Si dos fuentes difieren, debe conservar ambas. Debería revisarse el corte.",
                     "**Respuesta:** Identifica dos: `VendBill` con `job`. Esta carpeta conserva cortes.",
                     "El equipo desea un total. La consulta une y valida las líneas.",
                     "Debe existir la llave. Si tienen más de 5.000 filas, paginen."):
            self.assertEqual(_formal(same), same)

    def test_more_orders_file_mentions_and_grammar_from_the_model(self):
        # 30-11-2026: formas vistas con el modelo real en la revisión de errores.
        from helio.engine import _drop_filler, _formal
        self.assertEqual(_formal("Si la cobertura es baja, sigue estos pasos: Marque la cobertura como desconocida."),
                         "Si la cobertura es baja, sigan estos pasos: Marquen la cobertura como desconocida.")
        self.assertEqual(_formal("Para unirlas, primero agrupas las líneas. Luego, cree una consulta. Debería seguir el "
                                 "proceso. Eliminen 'links'; conserva la respuesta original."),
                         "Para unirlas, primero agrupan las líneas. Luego, creen una consulta. Deberían seguir el "
                         "proceso. Eliminen 'links'; conserven la respuesta original.")
        for same in ("Sigue pendiente la llave. Conserva la fecha de corte.", "Cree que falta un dato.",
                     "Debe seguir pendiente.", "Las sumas y las consultas se revisan."):
            self.assertEqual(_formal(same), same)
        self.assertEqual(_drop_filler("La respuesta está en el archivo 09_preguntas_frecuentes_bi.md. El inventario "
                                      "operativo no es el saldo GL."), "El inventario operativo no es el saldo GL.")
        self.assertEqual(_drop_filler("Deben cumplir los requisitos mencionados en el archivo 05_reglas_y_detecciones.md."),
                         "Deben cumplir los requisitos mencionados en la base.")
        self.assertEqual(_drop_filler("Se activa si el línea de JE no tiene memo; un línea basta."),
                         "Se activa si la línea de JE no tiene memo; una línea basta.")
        for same in ("Revisen el archivo de datos ventas.xlsx.", "La factura está en línea con el pedido."):
            self.assertEqual(_drop_filler(same), same)

    def test_intentas_and_reflexive_te_from_the_model(self):
        # «Si intentas sumar…» y «Deberían preocuparte por…» con el modelo real. La regla de «si» + presente en tú
        # (01-12-2026) se quitó el 02-12-2026: cambiaba sustantivos («si notas de crédito…» → «si notan de crédito…»).
        from helio.engine import _formal
        for said, formal in (
                ("Si intentas sumar ventas sin conversión, no es válido.", "Si intentan sumar ventas sin conversión, no es válido."),
                ("Deberían preocuparte por la tasa.", "Deberían preocuparse por la tasa."),
                ("Debes enfocarte en el corte.", "Deben enfocarse en el corte."),
                ("Pueden ponerte en contacto con el equipo.", "Pueden ponerse en contacto con el equipo.")):
            self.assertEqual(_formal(said), formal)
        for same in ("Revisen si notas de crédito posteriores cambian el saldo.", "Comprueben si consultas anteriores usaron otro corte.",
                     "Validen si cargas incrementales duplican filas.", "Verifiquen si pruebas adicionales lo confirman.",
                     "Comparen si sumas de control y marcas coinciden.", "Las cargas incrementales se registran.",
                     "Esto puede preocuparte.", "Los saldos pueden preocuparte."):
            self.assertEqual(_formal(same), same)

    def test_model_filler_and_step_labels_leave_the_answer(self):
        content = ("Para el margen porcentual, primero necesitaría:\n\n1. **Calcular el margen**: Calcula el ingreso menos "
                   "el costo [KPI-006].\n2. **Margen porcentual**: Se divide entre el ingreso.\n\nSi tiene más preguntas "
                   "o necesita ayuda, no dude en preguntar.")
        plain = {"choices": [{"message": {"content": content}, "finish_reason": "stop"}]}
        with patch.object(self.engine, "_http", return_value=plain):
            result = self.engine.process("háblanos del margen porcentual")
        self.assertIn("Para el margen porcentual, estos son los pasos:", result["spoken"])
        self.assertIn("Calculen el ingreso menos el costo", result["spoken"])
        self.assertNotIn("Calcular el margen", result["spoken"])  # la voz no lee la etiqueta y luego el paso
        self.assertIn("Calcular el margen", result["text"])      # el texto conserva la lista completa
        self.assertIn("Margen porcentual: Se divide", result["spoken"])  # una etiqueta que nombra algo se queda
        for text in (result["spoken"], result["text"]):
            self.assertNotIn("no dude", text)
            self.assertNotIn("necesitaría", text)

    def test_plain_text_answer_is_spoken_and_shown(self):
        plain = {"choices": [{"message": {"content": "El margen es ingreso menos costo [KPI-006]. Se divide entre el ingreso."},
                              "finish_reason": "stop"}]}
        with patch.object(self.engine, "_http", return_value=plain):
            result = self.engine.process("háblanos del margen porcentual")
        self.assertEqual(result["spoken"], "El margen es ingreso menos costo [KPI-006]. Se divide entre el ingreso.")
        self.assertEqual(result["text"], result["spoken"])

    def test_prime_reads_the_fixed_instructions_once(self):
        with patch.object(self.engine, "_http") as request:
            self.engine.prime()
        payload = request.call_args.args[2]
        self.assertEqual(payload["max_tokens"], 1)
        self.assertEqual(payload["messages"][0]["content"], self.engine._single_system())
        with patch.object(self.engine, "_http", side_effect=EngineError("sin servidor")):
            self.engine.prime()  # sin servidor no falla

    def test_cut_off_answer_from_the_base_is_salvaged_not_an_error(self):
        cut = {"choices": [{"message": {"content": '{"spoken": "El margen es ingreso menos costo.", "text": "Diferencia entre ingreso y costo sobre bases comparables, sin mezclar mon'},
                            "finish_reason": "length"}]}
        with patch.object(self.engine, "_http", return_value=cut) as request:
            result = self.engine.process("háblanos del margen porcentual")
        self.assertNotIn("error", result)
        self.assertTrue(result["spoken"].startswith("El margen es ingreso menos costo."))
        self.assertIn("sin mezclar mon… (respuesta recortada)", result["text"])
        self.assertEqual(request.call_args.args[2]["max_tokens"], 200)

    def test_looping_answer_is_deduplicated_and_ends_on_a_whole_sentence(self):
        loop = "El margen es ingreso menos costo. Se filtra por D5. Se filtra por D5. Se filtra por D5. Se calcula por fac"
        with patch.object(self.engine, "_http", return_value=completion(loop, loop)) as request:
            result = self.engine.process("¿Cómo se calcula el margen porcentual sobre bases comparables?")
        self.assertEqual(request.call_args.args[2]["repeat_penalty"], 1.12)
        self.assertEqual(result["text"].split(" Fuente:")[0], "El margen es ingreso menos costo. Se filtra por D5.")

    def test_answer_from_model_memory_is_blocked(self):
        invented = completion("El presidente actual es Nayib Bukele.", "El presidente actual es Nayib Bukele.")
        with patch.object(self.engine, "_http", return_value=invented):
            result = self.engine.process("¿Cómo se calcula el margen porcentual sobre bases comparables?")
        self.assertIn("No pude confirmar la respuesta", result["spoken"])
        self.assertIn("**KPI-006**", result["text"])
        self.assertNotIn("Bukele", result["text"])

    def test_model_refusal_with_sources_keeps_the_sources_and_records_the_question(self):
        with patch.object(self.engine, "_http", return_value=artifact("No está en la base.")):
            result = self.engine.process("¿Cómo se calcula el margen porcentual sobre bases comparables?")
        self.assertIn("No pude confirmar la respuesta", result["spoken"])
        self.assertIn("Fichas consultadas", result["text"])
        self.assertIn("**KPI-006**", result["text"])
        log_path = self.root / "fase5/resultados/preguntas_sin_respuesta.csv"
        self.assertIn("El modelo no encontró la respuesta", log_path.read_text(encoding="utf-8-sig"))

    def test_unsure_or_general_answer_from_the_model_is_not_said(self):
        # 30-11-2026: «No estoy seguro…, pero…» y «en términos generales» eran el modelo completando sin la base.
        for content in ("No estoy seguro de cómo validarlo, pero puedo decirles que puede ser correcta.",
                        "En términos generales, una factura sin costo puede ser correcta [KPI-006]."):
            with self.subTest(content=content), patch.object(self.engine, "_http", return_value=artifact(content)):
                result = self.engine.process("¿Cómo se calcula el margen porcentual sobre bases comparables?")
            self.assertIn("No pude confirmar la respuesta", result["spoken"])
            self.assertNotIn("correcta", result["text"])
        log = (self.root / "fase5/resultados/preguntas_sin_respuesta.csv").read_text(encoding="utf-8-sig")
        self.assertIn("sin seguridad o con conocimiento general", log)

    def test_absence_the_cards_do_not_state_is_not_said(self):
        # 02-12-2026: «La base no tiene definiciones…» con la definición entre las fichas, y no quedaba anotado.
        question = "¿Cómo se calcula el margen porcentual sobre bases comparables?"
        for content in ("La base no tiene definiciones específicas para el margen porcentual [KPI-006].",
                        "En la base no hay una fórmula de margen porcentual, pero se puede calcular [KPI-006]."):
            with self.subTest(content=content), patch.object(self.engine, "_http", return_value=artifact(content)):
                result = self.engine.process(question)
            self.assertIn("No pude confirmar la respuesta", result["spoken"])
            self.assertIn("**KPI-006**", result["text"])
        log = (self.root / "fase5/resultados/preguntas_sin_respuesta.csv").read_text(encoding="utf-8-sig")
        self.assertIn("El modelo no encontró la respuesta", log)

    def test_a_single_named_block_brings_the_faq_that_answers_the_rest(self):
        # 02-12-2026: con un solo ID la búsqueda daba solo su bloque y nunca la FAQ que respondía.
        self.add_faq()
        docs = self.engine._read_knowledge()
        ids = lambda question: [card["id"] for card in self.engine._search_cards(question, docs)]
        self.meaning([("FAQ-031", .70), ("FAQ-012", .64), ("FAQ-007", .50)])
        question = "¿Puedo presentar REGLA-D09 si la descarga quedó a medias?"
        self.assertEqual(ids(question), ["REGLA-D09", "FAQ-012"])  # FAQ-031 trata además de KPI-006
        self.assertEqual(ids("¿Qué ítems facturados sin costo detecta REGLA-D09?"), ["REGLA-D09"])  # el bloque ya la cubre
        self.assertEqual(ids("¿Qué es REGLA-D09?"), ["REGLA-D09"])
        self.assertNotIn("FAQ-012", ids("¿Puedo presentar REGLA-D09 y KPI-006 si la descarga quedó a medias?"))
        self.meaning([("FAQ-012", .54)])
        self.assertEqual(ids(question), ["REGLA-D09"])
        self.meaning([])  # sin servidor de significado, como antes
        self.assertEqual(ids(question), ["REGLA-D09"])

    def test_what_the_cards_back_after_not_in_base_is_said(self):
        # 02-12-2026: el 7B decía «No está en la base. …» y seguía con lo que sí decían las fichas.
        question = "¿Cómo se calcula el margen porcentual sobre bases comparables?"
        content = ("No está en la base. Sí, está bien sumarlas. Falta el tipo de cambio de la factura. El margen se "
                   "calcula como ingreso menos costo sobre bases comparables. Consulten al departamento de tesorería "
                   "para obtener una recomendación adecuada.")
        self.meaning([("KPI-006", .58), ("KPI-007", .5)])
        with patch.object(self.engine, "_http", return_value=artifact(content)):
            result = self.engine.process(question)
        self.assertTrue(result["spoken"].startswith("La base no responde eso directamente."))
        self.assertIn("El margen se calcula como ingreso menos costo sobre bases comparables.", result["spoken"])
        for dropped in ("está bien sumarlas", "Falta el tipo", "tesorería", "No está en la base"):
            self.assertNotIn(dropped, result["spoken"] + result["text"])
        self.assertIn("**KPI-006**", result["text"])  # las fichas consultadas, para comprobarlo
        log = (self.root / "fase5/resultados/preguntas_sin_respuesta.csv").read_text(encoding="utf-8-sig")
        self.assertIn("solo se leyó lo que respaldan las fichas", log)  # sigue en «Por aprender»
        for hits in ([("KPI-006", .5), ("KPI-007", .45)], []):  # fuera de tema o sin búsqueda por significado
            self.meaning(hits)
            with self.subTest(hits=hits), patch.object(self.engine, "_http", return_value=artifact(content)):
                self.assertTrue(self.engine.process(question)["spoken"].startswith("No pude confirmar"))
        self.meaning([("KPI-006", .58), ("KPI-007", .5)])
        for content in ("No está en la base.", "No está en la base. Puedo recomendar El Libro del Financiero.",
                        "No está en la base. El margen es 37% del ingreso sobre bases comparables."):
            with self.subTest(content=content), patch.object(self.engine, "_http", return_value=artifact(content)):
                self.assertTrue(self.engine.process(question)["spoken"].startswith("No pude confirmar"))

    def test_a_card_title_is_not_an_answer(self):
        # 03-12-2026: se leyó «FAQ-162 — ¿Cómo concilio una cuenta de inventario 113x?.» como respuesta.
        evidence = ("[09_preguntas_frecuentes_bi.md] FAQ-162 — ¿Cómo concilio una cuenta de inventario 113x?\n"
                    "[HECHO] **Respuesta:** Comparen la cuenta con el inventario operativo del mismo corte y subsidiaria.\n\n"
                    "[01_glosario.md] TERM-AGING — Antigüedad de saldos por vencimiento\n**Definición:** Días vencidos.")
        for title in ("FAQ-162 — ¿Cómo concilio una cuenta de inventario 113x?.",
                      "TERM-AGING — Antigüedad de saldos por vencimiento.", "Antigüedad de saldos por vencimiento."):
            self.assertEqual(_backed_sentences("No está en la base. " + title, evidence), [], title)
        answer = "Comparen la cuenta con el inventario operativo del mismo corte."
        self.assertEqual(_backed_sentences("No está en la base. FAQ-162 — ¿Cómo concilio una cuenta de inventario 113x? "
                                           + answer, evidence), [answer])

    def test_evidence_tags_and_fixed_wording_are_not_said(self):
        # 04-12-2026: se dijo «HECHO] **Impacto:** Bloquea…» y la frase fija de trazabilidad de los bloques.
        fixed = ("Para trazabilidad, cualquier uso de este bloque debe conservar el ID del registro o documento, "
                 "la fecha de corte, el alcance de subsidiaria y la fuente de origen.")
        cards = [{"id": f"TBL-0{n}", "topic": "t", "content": f"[HECHO] **Uso:** Tabla {n}.\n[HECHO] {fixed}"}
                 for n in (10, 11, 12)]
        evidence = ("[02_modelo.md] TBL-018 — Tasas\n[HECHO] **Impacto:** Bloquea totales consolidados de varias "
                    "subsidiarias sin tasa aprobada.\n[HECHO] " + fixed)
        said = "Bloquea totales consolidados de varias subsidiarias sin tasa aprobada."
        for answer in ("No está en la base. [HECHO] **Impacto:** " + said, "No está en la base. HECHO] **Impacto:** " + said):
            self.assertEqual(_backed_sentences(answer, evidence), ["Impacto: " + said], answer)
        self.assertEqual(_backed_sentences("No está en la base. [02_modelo.md] " + said, evidence), [said])
        self.assertEqual(_backed_sentences("No está en la base. [02_modelo.md] No bloquea totales consolidados.", evidence), [])
        self.assertEqual(_backed_sentences("No está en la base. " + fixed, evidence, _boilerplate(cards)), [])
        self.assertEqual(_backed_sentences("No está en la base. " + fixed, evidence, _boilerplate(cards[:2])), [fixed])

    def test_a_single_loose_word_with_no_resemblance_finds_nothing(self):
        # 04-12-2026: «¿Qué tiempo va a hacer mañana?» llegaba al modelo con FAQ-049 («…al mismo tiempo en D9 y D10?»).
        self.add_faq()
        docs = self.engine._read_knowledge()
        card = next(card for card in self.engine._index(docs)[0] if card["id"] == "FAQ-012")
        for coverage, hits, kept in ((.5, [("FAQ-007", .43)], False), (.5, [("FAQ-007", .43), ("FAQ-012", .36)], True),
                                     (.5, [("FAQ-007", .49)], True), (.7, [("FAQ-007", .43)], True)):
            self.meaning(hits)
            self.engine._last_ranking = [(5.0, coverage, 0)]
            with self.subTest(coverage=coverage, hits=hits):
                self.assertEqual(bool(self.engine._with_meaning("q", [card], docs)), kept)

    def write_quiz_sources(self):
        sources = self.root / "fase5/conocimiento/fuentes"
        sources.mkdir(parents=True, exist_ok=True)
        (sources / "cuestionario_pendientes_bi.md").write_text(
            "# Cuestionario\n\n## Ventas\n\n### 1. ¿Qué cuenta como «cuánto vendimos»?\nHay tres versiones.\n\n**Respuesta:**\n\n\n"
            "### 2. ¿Excluimos «Eliminación» del total?\n\n**Respuesta:** Sí, se excluye.\n\n---\n\n"
            "### 3. ¿Quién recibe las alertas?\n\n**Respuesta:**\n\n", encoding="utf-8")
        misses = self.root / "fase5/resultados/preguntas_sin_respuesta.csv"
        misses.parent.mkdir(parents=True, exist_ok=True)
        rows = [("1", "¿Cuánto vendimos hoy?", "Pidieron una cifra actual y no hay un Excel de datos que la tenga"),
                ("1", "¿Qué diferencia hay entre aprobación y timbrado?", "No hay fichas sobre esto"),
                ("1", "¿Qué es la llave de proyecto?", "No hay fichas sobre esto"),
                # No se pueden enseñar: sobre Helio, continuación sin su turno, catálogo, cifra.
                ("2", "te arreglaron?", "No hay fichas sobre esto"),
                ("2", "y esas que traen?", "El modelo no encontró la respuesta en las fichas consultadas"),
                ("2", "que ves en tu base", "No hay fichas sobre esto"),
                ("2", "cuantas facturas hay en margen 100?", "La respuesta del modelo no tenía respaldo en las fichas"),
                ("4", "¿Cuándo está facturada una OV?", "El modelo no encontró la respuesta en las fichas consultadas")]
        with misses.open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(("primera_vez", "ultima_vez", "veces", "pregunta", "motivo", "fichas_consultadas"))
            writer.writerows(("2026-12-01 10:00", "2026-12-01 10:00", times, question, reason, "") for times, question, reason in rows)
        return misses

    def test_questionnaire_mode_asks_written_questions_and_saves_answers(self):
        self.add_faq()
        misses = self.write_quiz_sources()
        before = misses.read_bytes()
        answers = self.root / "fase5/resultados/respuestas_cuestionario.csv"
        with patch.object(self.engine, "_http") as request:
            start = self.engine.process("Helio, modo cuestionario")
            # 1 y 3 del cuestionario (2 ya tiene respuesta escrita); de «Por aprender», la más preguntada primero y
            # sin la cifra ni la que ya es el título de una FAQ.
            self.assertEqual(self.engine.mode, "cuestionario")
            self.assertIn("2 del cuestionario del equipo y 2 de «Por aprender»", start["spoken"])
            self.assertIn("Pregunta 1 de 4: ¿Qué cuenta como «cuánto vendimos»?", start["spoken"])
            self.assertIn("Hay tres versiones.", start["text"])
            self.assertTrue(self.engine.process("Facturas menos notas de crédito, sin IVA")["spoken"].startswith("Entendí: «Facturas"))
            reply = self.engine.process("sí")
            self.assertIn("Guardado. Pregunta 2 de 4: ¿Quién recibe las alertas?", reply["spoken"])
            self.assertTrue(self.engine.process("No se puede saber todavía")["spoken"].startswith("Entendí"))
            self.assertEqual(self.engine.process("no")["spoken"], "Está bien. Díganme la respuesta de nuevo.")
            self.assertIn("Anotado como pendiente. Pregunta 3 de 4: ¿Cuándo está facturada una OV?",
                          self.engine.process("No sé todavía")["spoken"])
            self.assertIn("La salto. Pregunta 4 de 4", self.engine.process("siguiente")["spoken"])
            self.assertIn("4 de 4", self.engine.process("repite")["spoken"])
            end = self.engine.process("termina")
            request.assert_not_called()
        self.assertEqual(self.engine.mode, "normal")
        self.assertIn("Guardé 1 respuesta y 1 «no sé»", end["spoken"])
        with answers.open(encoding="utf-8-sig", newline="") as handle:
            saved = list(csv.DictReader(handle))
        self.assertEqual([(row["origen"], row["pregunta"], row["respuesta"], row["estado"]) for row in saved],
                         [("cuestionario", "¿Qué cuenta como «cuánto vendimos»?", "Facturas menos notas de crédito, sin IVA", "respondida"),
                          ("cuestionario", "¿Quién recibe las alertas?", "No sé todavía", "no sabe")])
        self.assertEqual(misses.read_bytes(), before)  # el cuestionario no escribe en «Por aprender»
        # Otro día: las contestadas no se repiten; la saltada y la que no se alcanzó, sí.
        again = self.engine.process("cuestionario")
        self.assertIn("2 de «Por aprender»", again["spoken"])
        self.assertIn("¿Cuándo está facturada una OV?", again["spoken"])
        self.engine.process("reinicia")
        self.assertEqual(self.engine.mode, "normal")

    def test_questionnaire_answer_waits_if_the_file_cannot_be_written(self):
        self.write_quiz_sources()
        answers = self.root / "fase5/resultados/respuestas_cuestionario.csv"
        answers.mkdir()  # como si Excel lo tuviera bloqueado
        self.engine.process("modo cuestionario")
        self.engine.process("Facturas menos notas de crédito")
        self.assertTrue(self.engine.process("sí")["spoken"].startswith("No pude guardar la respuesta"))
        answers.rmdir()
        self.assertTrue(self.engine.process("sí")["spoken"].startswith("Guardado."))
        self.assertIn("Facturas menos notas de crédito", answers.read_text(encoding="utf-8-sig"))
        self.engine.process("termina")
        (self.root / "fase5/conocimiento/fuentes/cuestionario_pendientes_bi.md").unlink()
        (self.root / "fase5/resultados/preguntas_sin_respuesta.csv").unlink()
        self.assertTrue(self.engine.process("modo cuestionario")["spoken"].startswith("No hay preguntas pendientes"))
        self.assertEqual(self.engine.mode, "normal")

    def test_entonces_is_not_a_search_word(self):
        self.assertEqual(_terms("entonces, ¿qué es el aging?"), {"aging"})

    def test_absence_written_in_a_card_is_kept(self):
        card = "**Alcance:** La base no fija un porcentaje a partir del cual la cobertura es baja; lo define el equipo."
        self.assertTrue(_written_denial("La base no define un porcentaje a partir del cual la cobertura es baja.", card))
        self.assertFalse(_written_denial("La base no tiene definiciones para órdenes de venta.", card))

    def test_tables_the_current_role_cannot_query_go_to_the_restrictions_faq(self):
        (self.master / "09_faq.md").write_text(
            "## FAQ-121 — ¿Qué tablas no se pueden consultar con el rol actual?\n\n"
            "**Respuesta:** El rol actual restringe la consulta de currency. Verifiquen el rol y la fecha de corte.\n",
            encoding="utf-8",
        )
        with patch.object(self.engine, "_http") as request:
            for question in ("¿Qué tablas no puedo consultar?", "¿Qué tablas están restringidas con este rol en NetSuite?"):
                with self.subTest(question=question):
                    result = self.engine.process(question)
                    self.assertEqual(result["sources"][0]["id"], "FAQ-121")
                    self.assertIn("restringe la consulta de currency", result["spoken"])
        request.assert_not_called()

    def add_faq(self):
        (self.master / "09_faq.md").write_text(
            "# FAQ\n\n## FAQ-007 — ¿Qué diferencia hay entre aprobación y timbrado?\n**Fuente:** `base`\n**Fecha:** 2026-10-16\n\n"
            "[HECHO] **Respuesta:** Son estados distintos. `status = D` es aprobación pendiente. [CÁLCULO] **Cómo reproducirlo:** No usar 37.\n\n"
            "## FAQ-015 — ¿Qué controla D1?\n**Fuente:** `base`\n**Fecha:** 2026-10-16\n\n"
            "[HECHO] **Respuesta:** Saldos WIP residuales después del cierre.\n\n"
            "## FAQ-012 — ¿Qué significa `partial`?\n**Fuente:** `base`\n**Fecha:** 2026-10-16\n\n"
            "[HECHO] **Respuesta:** Que la extracción no cubrió todos los campos.\n\n"
            "## FAQ-031 — ¿Cómo se relaciona D9 con KPI-006?\n**Fuente:** `base`\n**Fecha:** 2026-10-20\n\n"
            "[HECHO] **Respuesta:** D9 marca margen 100% por costo ausente; ese caso infla KPI-006.\n", encoding="utf-8")

    def test_faq_relating_two_named_ids_goes_first_to_the_model(self):
        self.add_faq()
        with patch.object(self.engine, "_http") as request:
            same = self.engine.process("Helio, ¿cómo se relaciona la detección nueve con el KPI seis?")
            single = self.engine.process("¿Qué significa partial?")
        request.assert_not_called()
        self.assertEqual(same["sources"][0]["id"], "FAQ-031")
        self.assertEqual(single["sources"][0]["id"], "FAQ-012")
        with patch.object(self.engine, "_http") as request:
            nearest = self.engine.process("¿La D9 contradice al KPI seis?")  # otra pregunta, misma relación
        request.assert_not_called()
        self.assertTrue(nearest["spoken"].startswith("Lo más cercano en la base es FAQ-031"))
        self.assertIn("D9 marca margen 100% por costo ausente", nearest["spoken"])
        self.assertIn("Ficha más cercana a su pregunta", nearest["text"])
        with patch.object(self.engine, "_http", return_value=completion("D9 infla KPI-006.", "D9 infla KPI-006.")) as request:
            self.engine.process("modo debate: la D9 contradice al KPI seis")  # en debate razona el modelo
        question = request.call_args.args[2]["messages"][-1]["content"]
        self.assertLess(question.index("FAQ-031"), question.index("REGLA-D09"))

    def test_faq_answer_keeps_every_sentence_of_its_field(self):
        (self.master / "09_faq.md").write_text(
            "# FAQ\n\n## FAQ-044 — ¿Qué diferencia hay entre movimiento contable y saldo histórico?\n**Fuente:** `base`\n"
            "**Fecha:** 2026-10-20\n\n[HECHO] **Respuesta:** El movimiento es el neto del rango. [HECHO] Un saldo necesita "
            "además los saldos iniciales. [CÁLCULO] **Cómo reproducirlo:** Sumar apertura y movimientos.\n", encoding="utf-8")
        with patch.object(self.engine, "_http") as request:
            result = self.engine.process("¿Qué diferencia hay entre movimiento contable y saldo histórico?")
        request.assert_not_called()
        self.assertEqual(result["spoken"], "El movimiento es el neto del rango. Un saldo necesita además los saldos iniciales. "
                                           "Fuente: FAQ-044.")

    def test_reviewed_faq_variants_use_the_answer_for_the_whole_question(self):
        (self.master / "09_faq.md").write_text(
            "## FAQ-044 — ¿Qué diferencia hay entre movimiento contable y saldo histórico?\n"
            "**Fecha:** 2026-10-20\n"
            "**Preguntas equivalentes:** ¿Basta con sumar los movimientos de junio? | ¿Sumo solo junio para cerrar?\n\n"
            "[HECHO] **Respuesta:** Para hallar el saldo también hace falta la apertura.\n", encoding="utf-8")
        with patch.object(self.engine, "_http") as request:
            for question in ("Helio, ¿basta con sumar los movimientos de junio?", "Sumo  solo junio para cerrar"):
                with self.subTest(question=question):
                    result = self.engine.process(question)
                    self.assertEqual(result["sources"][0]["id"], "FAQ-044")
                    self.assertIn("también hace falta la apertura", result["spoken"])
                    self.assertNotIn("Preguntas equivalentes", result["text"])
        request.assert_not_called()
        with patch.object(self.engine, "_ask", return_value=("[MODELO]", "[MODELO]")) as generate:
            self.engine.process("¿Basta con sumar los movimientos de junio y qué saldo tiene esa cuenta?")
        generate.assert_called_once()

    def test_a_question_about_a_criterion_is_not_a_current_figure(self):
        with patch.object(self.engine, "_http", return_value=completion("No.", "No.")) as request:
            result = self.engine.process("¿Puedo calcular el margen porcentual actual sin bases comparables?")
        request.assert_called_once()
        self.assertFalse(result["spoken"].startswith("La base no tiene cifras actuales"))
        for question in ("Quiero la cartera al cierre de junio pero solo tengo el saldo actual, ¿sirve?",
                         "¿Con el saldo actual puedo reconstruir la cartera de junio?",
                         "Me piden el aging de mayo y tengo el saldo actual, ¿qué hago?"):
            self.assertTrue(CURRENT_CRITERION.search(_command(question)), question)
        for question in ("¿Cuánto nos deben hoy y sirve para cobrar?", "El monto que debemos a la fecha",
                         "¿Qué total debemos usar este mes?", "Dame el saldo actual para ver si conviene cobrar",
                         "Muéstrame el saldo de hoy que nos sirve para el cierre", "Quiero el saldo actual de la cartera"):
            self.assertFalse(CURRENT_CRITERION.search(_command(question)), question)
        # Se lee una FAQ cercana o queda el aviso; nunca llega al modelo, que invertía el sí/no.
        self.add_faq()
        question = "Para un cierre pasado con el margen porcentual, ¿debo usar el total actual?"
        for hits, start in (([("FAQ-012", .62), ("FAQ-007", .6)], "Lo más cercano en la base es FAQ-012"),
                            ([("FAQ-012", .58), ("FAQ-007", .5)], "La base no tiene cifras actuales")):
            self.meaning(hits)
            with self.subTest(hits=hits), patch.object(self.engine, "_http") as request:
                said = self.engine.process(question)["spoken"]
                self.assertTrue(said.startswith(start), said)
                request.assert_not_called()

    def test_faq_answers_come_from_the_card_without_the_model(self):
        self.add_faq()
        with patch.object(self.engine, "_http") as request:
            approval = self.engine.process("Helio, ¿qué diferencia hay entre timbrado y aprobación?")
            d1 = self.engine.process("¿Qué controla la detección uno?")
        request.assert_not_called()
        self.assertEqual(approval["spoken"], "Son estados distintos. status = D es aprobación pendiente. Fuente: FAQ-007.")
        self.assertIn("## FAQ-007 — ¿Qué diferencia hay entre aprobación y timbrado?", approval["text"])
        self.assertNotIn("[HECHO]", approval["text"])
        self.assertEqual(d1["sources"][0]["id"], "FAQ-015")

    def test_a_follow_up_continues_the_topic_of_the_last_answer(self):
        self.add_faq()
        with patch.object(self.engine, "_http") as request:
            self.engine.process("¿Qué controla D1?")  # leída al instante: deja FAQ-015 como tema
        request.assert_not_called()
        for follow in ("¿Y por qué importa eso?", "¿Cómo se calcula?", "¿y cómo lo corrijo?", "¿Qué más?"):
            with self.subTest(follow=follow), patch.object(self.engine, "_http", return_value=completion("Más.", "Más.")) as request:
                self.engine.process(follow)
                messages = request.call_args.args[2]["messages"]
                self.assertEqual([item["role"] for item in messages], ["system", "user", "assistant", "user"])
                self.assertEqual(messages[1]["content"], "¿Qué controla D1?")  # la pregunta que abrió el tema
                self.assertIn("FAQ-015", messages[-1]["content"].split("PETICIÓN DEL EQUIPO")[0])
                self.assertIn("Es una continuación", messages[-1]["content"])

    def test_an_object_pronoun_or_a_hypothesis_continues_the_topic(self):
        # 02-12-2026: «entonces, ¿cómo se lo presento a gerencia?» tras D9 se respondía sin D9.
        self.add_faq()
        for follow, kind in (("entonces, ¿cómo se lo presento a gerencia?", "referencia"),
                             ("¿Cómo se lo explico a un auditor?", "referencia"),
                             ("¿y si la factura es de un servicio?", "referencia"),
                             ("¿y en qué moneda lo dejo?", "referencia"),
                             ("¿y qué hago con lo pendiente?", "suave"),  # «lo pendiente» no es un pronombre
                             ("¿Por qué lo vencido se separa por tramos?", None),
                             ("¿Es lo mismo aprobar que timbrar?", None)):
            with self.subTest(follow=follow):
                with patch.object(self.engine, "_http", return_value=completion("Más.", "Más.")):
                    self.engine.reset()
                    self.engine.process("¿Qué controla D1?")
                self.assertEqual(self.engine._follow_up(_command(follow), follow)[0], kind)

    def test_a_question_with_its_own_topic_is_not_a_continuation(self):
        self.add_faq()
        with patch.object(self.engine, "_http") as request:
            self.engine.process("¿Qué controla D1?")
            partial = self.engine.process("¿Y qué significa partial?")  # sin la «y» es una FAQ: se lee al instante
        request.assert_not_called()
        self.assertEqual(partial["sources"][0]["id"], "FAQ-012")
        self.engine.process("¿Qué controla D1?")
        with patch.object(self.engine, "_http", return_value=completion("Respuesta.", "Respuesta.")) as request:
            self.engine.process("¿Y las facturas con margen negativo?")
        question = request.call_args.args[2]["messages"][-1]["content"]
        self.assertLess(question.index("KPI-007"), question.index("FAQ-015"))  # primero su propio tema
        with patch.object(self.engine, "_http", return_value=completion("Respuesta.", "Respuesta.")) as request:
            self.engine.process("¿Qué es un margen negativo en proyectos grandes?")  # sin «y» ni referencia: va sola
        messages = request.call_args.args[2]["messages"]
        self.assertEqual([item["role"] for item in messages], ["system", "user"])
        self.assertNotIn("FAQ-015", messages[-1]["content"])

    def test_the_topic_expires_and_is_cleared_by_reset(self):
        from helio.engine import TOPIC_TTL
        self.add_faq()
        for clear in ("vence", "reinicia"):
            with self.subTest(clear=clear), patch.object(self.engine, "_http") as request:
                self.engine.process("¿Qué controla D1?")
                if clear == "vence":
                    self.engine._topic["at"] -= TOPIC_TTL + 1
                else:
                    self.engine.process("reinicia")
                result = self.engine.process("¿Y por qué?")
                request.assert_not_called()  # sin tema, «¿y por qué?» no tiene fichas
                self.assertEqual(result["spoken"], "No está en la base.")

    def test_faq_match_is_strict(self):
        self.add_faq()
        with patch.object(self.engine, "_http", return_value=completion("Respuesta.", "Respuesta.")) as request:
            self.engine.process("¿Qué controla la regla D9?")  # otra detección: no es la FAQ de D1
            self.engine.process("¿Qué diferencia hay entre aprobación, timbrado y margen negativo de proyectos?")
        self.assertEqual(request.call_count, 2)

    def test_unanswered_questions_are_counted_in_a_csv(self):
        log = self.root / "fase5/resultados/preguntas_sin_respuesta.csv"
        with patch.object(self.engine, "_http") as request:
            self.engine.process("Helio, ¿quién fundó la empresa?")
            self.engine.process("¿Quién fundó la empresa?")
            self.engine.process("¿Cuánto margen porcentual tenemos este mes?")
            self.engine.process("¿Qué KPIs tenemos?")  # respondida: no se anota
        request.assert_not_called()
        import csv
        with log.open(encoding="utf-8-sig", newline="") as handle:
            rows = list(csv.DictReader(handle))
        self.assertEqual([(row["pregunta"], row["veces"]) for row in rows],
                         [("¿quién fundó la empresa?", "2"), ("¿Cuánto margen porcentual tenemos este mes?", "1")])
        self.assertEqual(rows[1]["fichas_consultadas"], "KPI-006")
        self.assertIn("cifra actual", rows[1]["motivo"])

    def test_unanswered_csv_never_starts_a_cell_with_a_formula(self):
        log = self.root / "fase5/resultados/preguntas_sin_respuesta.csv"
        self.engine.note_wrong('=HIPERVINCULO("http://x";"ver")', "Respuesta.", note="-")
        self.engine.note_wrong('=HIPERVINCULO("http://x";"ver")', "Respuesta.")
        self.engine.note_wrong("@SUMA(A1)", "Respuesta.")
        self.engine.note_wrong("¿Qué es + o - en el margen?", "Respuesta.")
        import csv
        with log.open(encoding="utf-8-sig", newline="") as handle:
            rows = list(csv.DictReader(handle))
        self.assertEqual([(row["pregunta"], row["veces"]) for row in rows],
                         [("'=HIPERVINCULO(\"http://x\";\"ver\")", "2"), ("'@SUMA(A1)", "1"),
                          ("¿Qué es + o - en el margen?", "1")])
        for start in "=+-@":
            self.assertEqual(_csv_text(start + "1"), "'" + start + "1")
        self.assertEqual(_csv_text("Marcada como incorrecta"), "Marcada como incorrecta")
        self.assertEqual(_csv_text(""), "")

    def test_unanswered_note_waits_while_the_csv_is_open_in_excel(self):
        with patch("helio.engine.os.replace", side_effect=PermissionError("abierto en Excel")):
            self.engine.process("¿Quién fundó la empresa?")
        log = self.root / "fase5/resultados/preguntas_sin_respuesta.csv"
        self.assertFalse(log.exists())
        self.assertEqual(len(self.engine._pending_misses), 1)
        self.engine.process("¿Dónde está la bodega de Marte?")
        self.assertEqual(log.read_text(encoding="utf-8-sig").count("\n"), 3)  # encabezado + las dos
        self.assertEqual(self.engine._pending_misses, [])
        self.assertEqual([p.name for p in log.parent.iterdir()], ["preguntas_sin_respuesta.csv"])

    def meaning(self, hits):
        """Significado simulado: siempre devuelve estos (id, similitud)."""
        fake = Mock()
        fake.buscar.return_value = hits
        self.engine._significado = fake
        self.engine._meaning_cards = self.engine._index(self.engine._read_knowledge())[0]
        return fake

    def test_meaning_only_completes_the_third_place_and_rescues(self):
        docs = self.engine._read_knowledge()
        words = [card["id"] for card in self.engine._search_words("margen porcentual negativo facturas", docs)]
        self.meaning([("REGLA-D09", .70), ("KPI-006", .69)])
        found = [card["id"] for card in self.engine._search_cards("margen porcentual negativo facturas", docs)]
        self.assertEqual(found[:2], words[:2])  # las palabras mandan en los dos primeros lugares
        self.assertIn("REGLA-D09", found[:3])
        self.meaning([("REGLA-D09", .50)])  # por debajo del umbral: nada cambia
        self.assertEqual([c["id"] for c in self.engine._search_cards("margen porcentual negativo facturas", docs)], words)
        # Sin fichas por palabras: rescata solo con similitud alta (las preguntas fuera de tema no pasan de ~0,47).
        self.meaning([("KPI-006", .62), ("REGLA-D09", .40)])
        self.assertEqual([c["id"] for c in self.engine._search_cards("cuánto rinde el negocio en pesos dañados", docs)], ["KPI-006"])
        self.meaning([("KPI-006", .47)])
        self.assertEqual(self.engine._search_cards("cuánto rinde el negocio en pesos dañados", docs), [])
        # IDs nombrados: el bloque exacto, sin significado.
        self.meaning([("KPI-007", .90)])
        self.assertEqual([c["id"] for c in self.engine._search_cards("qué es el KPI-006", docs)], ["KPI-006"])

    def test_meaning_tie_keeps_the_third_card_by_words(self):
        docs = self.engine._read_knowledge()
        words = [card["id"] for card in self.engine._search_words("margen facturas costo comparables", docs)]
        if len(words) < 3:
            self.skipTest("la base de prueba no da tres fichas para esta pregunta")
        self.meaning([("OTRA-1", .63), (words[2], .62)])
        self.assertEqual([c["id"] for c in self.engine._search_cards("margen facturas costo comparables", docs)][:3], words[:3])

    def test_meaning_reads_a_clear_faq_directly(self):
        self.add_faq()
        self.meaning([("FAQ-007", .72), ("KPI-006", .60)])
        with patch.object(self.engine, "_http") as request:
            result = self.engine.process("¿Aprobada quiere decir lo mismo que timbrada en el sistema?")
        request.assert_not_called()
        self.assertTrue(result["spoken"].startswith("Lo más cercano en la base es FAQ-007"))
        self.meaning([("FAQ-007", .72), ("KPI-006", .70)])  # sin ventaja clara: no la lee
        with patch.object(self.engine, "_http", return_value=completion("Respuesta.", "Respuesta.")) as request:
            self.engine.process("¿Aprobada quiere decir lo mismo que timbrada en el sistema?")
        request.assert_called_once()

    def test_not_in_base_with_a_close_faq_reads_that_faq(self):
        # El 1,5B empezó con «No está en la base» aunque la FAQ estaba entre sus fichas (25-11-2026).
        self.add_faq()
        self.meaning([("FAQ-007", .66), ("KPI-006", .64)])  # sin ventaja: no se lee antes del modelo
        with patch.object(self.engine, "_http", return_value=artifact("No está en la base. Son cosas distintas.")) as request:
            result = self.engine.process("¿Aprobada quiere decir lo mismo que timbrada en el sistema?")
        request.assert_called_once()
        self.assertTrue(result["spoken"].startswith("Lo más cercano en la base es FAQ-007"))
        self.assertEqual(result["sources"][0]["id"], "FAQ-007")
        log = (self.root / "fase5/resultados/preguntas_sin_respuesta.csv").read_text(encoding="utf-8-sig")
        self.assertIn("se leyó la FAQ más cercana (FAQ-007)", log)  # queda en «Por aprender» para agregar la equivalente
        self.meaning([("FAQ-007", .58), ("KPI-006", .56)])  # llega al modelo, pero bajo 0,60: sigue «No pude confirmar»
        with patch.object(self.engine, "_http", return_value=artifact("No está en la base.")) as request:
            result = self.engine.process("¿Aprobada quiere decir lo mismo que timbrada en el sistema?")
        request.assert_called_once()
        self.assertTrue(result["spoken"].startswith("No pude confirmar"))

    def test_an_id_that_is_not_in_the_base_is_answered_without_model(self):
        with patch.object(self.engine, "_http") as request:
            rule = self.engine.process("¿Qué detecta REGLA-D20?")
            spoken = self.engine.process("¿Qué controla la detección veinte?")
            kpi = self.engine.process("¿Cómo se calcula el KPI 99?")
        request.assert_not_called()
        self.assertEqual(rule["spoken"], "No encontré REGLA-D20 en la base. Las detecciones documentadas van de D1 a D13.")
        self.assertTrue(spoken["spoken"].startswith("No encontré D20 en la base."))
        self.assertTrue(kpi["spoken"].startswith("No encontré KPI-99 en la base. Revisen el ID"))
        self.add_faq()  # D1 solo aparece en el título de FAQ-015: también cuenta como conocido
        for question in ("¿Qué detecta D9?", "¿Qué controla D1?", "¿Cómo se calcula el KPI-006?"):
            with self.subTest(question=question), \
                    patch.object(self.engine, "_http", return_value=artifact("Respuesta de la ficha [KPI-006].")):
                self.assertNotIn("No encontré", self.engine.process(question)["spoken"])
        log = (self.root / "fase5/resultados/preguntas_sin_respuesta.csv").read_text(encoding="utf-8-sig")
        self.assertIn("Nombraron un ID que no existe en la base: REGLA-D20", log)

    def test_card_returns_the_whole_card_even_while_the_engine_is_busy(self):
        import threading
        import time
        card = self.engine.card("kpi-006")
        self.assertEqual(card["id"], "KPI-006")
        self.assertIn("## KPI-006 — Margen y margen porcentual", card["text"])
        self.assertNotIn("[HECHO]", card["text"])
        self.assertIsNone(self.engine.card("KPI-999"))
        self.assertIsNone(self.engine.card("../secreto"))
        held, release = threading.Event(), threading.Event()

        def answering():  # el motor ocupado respondiendo otra pregunta
            with self.engine._lock:
                held.set()
                release.wait(5)
        worker = threading.Thread(target=answering)
        worker.start()
        held.wait(5)
        try:
            start = time.monotonic()
            self.assertEqual(self.engine.card("KPI-006")["id"], "KPI-006")
            self.assertLess(time.monotonic() - start, 3)
        finally:
            release.set()
            worker.join()

    def test_wrong_answer_is_noted_in_por_aprender(self):
        import csv
        self.assertTrue(self.engine.note_wrong("¿Qué detecta la D9?", "La D9 mide ventas. Fuente: REGLA-D09.", "es margen 100%"))
        self.assertFalse(self.engine.note_wrong("", "Respuesta sin pregunta."))
        log = self.root / "fase5/resultados/preguntas_sin_respuesta.csv"
        with log.open(encoding="utf-8-sig", newline="") as handle:
            rows = list(csv.DictReader(handle))
        self.assertEqual(rows[0]["pregunta"], "¿Qué detecta la D9?")
        self.assertIn("Marcada como incorrecta: «La D9 mide ventas.", rows[0]["motivo"])
        self.assertIn("Nota del equipo: es margen 100%", rows[0]["motivo"])
        self.assertEqual(rows[0]["fichas_consultadas"], "REGLA-D09")

    def test_current_figures_are_not_invented(self):
        with patch.object(self.engine, "_http") as request:
            result = self.engine.process("¿Cuánto margen porcentual tenemos este mes?")
        request.assert_not_called()
        self.assertTrue(result["spoken"].startswith("La base no tiene cifras actuales"))
        self.assertIn("KPI-006", result["spoken"])

    def test_spoken_text_keeps_technical_names_and_drops_markdown(self):
        self.assertEqual(_clean_spoken("Apunta a `custbody_ejemplo_proyecto` y usa TO_DATE."),
                         "Apunta a custbody_ejemplo_proyecto y usa TO_DATE.")
        self.assertEqual(_clean_spoken("Es _muy_ **importante** y __también__ esto: margen_pct_ _x."),
                         "Es muy importante y también esto: margen_pct x.")
        self.assertEqual(_clean_spoken("Campo | otro #1"), "Campo otro 1")

    def test_a_card_answer_keeps_the_field_name_it_cites(self):
        (self.master / "09_faq.md").write_text(
            "# FAQ\n\n## FAQ-113 — ¿A qué apunta custbody_ejemplo_proyecto?\n**Fuente:** `base`\n**Fecha:** 2026-11-04\n\n"
            "[HECHO] **Respuesta:** Al proyecto: `custbody_ejemplo_proyecto` no apunta a la OT.\n", encoding="utf-8")
        with patch.object(self.engine, "_http") as request:
            result = self.engine.process("¿A qué apunta custbody_ejemplo_proyecto?")
        request.assert_not_called()
        self.assertEqual(result["spoken"], "Al proyecto: custbody_ejemplo_proyecto no apunta a la OT. Fuente: FAQ-113.")

    def test_the_invented_top_five_is_never_shown(self):
        # Respuesta real del modelo (04-11-2026) a «dame el top 5 de margenes que tienes en tu base».
        invented = ("Top 5 de exposición de márgen negativo: Factura 001: -2,34% Moneda: SOLES Periodo: 2026-09-01 "
                    "Reversiones: N/A Factura 002: -1,85% Moneda: USD Factura 003: -1,47% Periodo: 2026-08-01")
        with patch.object(self.engine, "_http", return_value=artifact(invented)) as request:
            result = self.engine.process("¿Qué relación hay entre el margen negativo y las reversiones de una factura?")
        request.assert_called_once()
        self.assertIn("No pude confirmar la respuesta", result["spoken"])
        self.assertNotIn("2,34", result["text"])
        unanswered = (self.root / "fase5/resultados/preguntas_sin_respuesta.csv").read_text(encoding="utf-8-sig")
        self.assertIn("cifras que no están en las fichas", unanswered)

    def test_saying_it_is_not_in_the_base_does_not_excuse_invented_figures(self):
        with patch.object(self.engine, "_http", return_value=artifact("No está en la base. Pero la Factura 001 dejó -2,34% en SOLES.")):
            result = self.engine.process("¿Qué relación hay entre el margen negativo y las reversiones de una factura?")
        self.assertIn("No pude confirmar la respuesta", result["spoken"])
        self.assertNotIn("2,34", result["text"])

    def test_figures_must_come_from_what_the_model_was_given(self):
        evidence = ("GL USD 1,234,567.89 al 2026-06-30. Factor 12.34 de AB123. Rango de 45% a 100%. "
                    "Ingreso USD 500. Piloto de 20 SO. Ver KPI-006, REGLA-D09 y la cuenta 120303.")
        for grounded in ("El GL fue USD 1,234,567.89.", "En otro formato: 1.234.567,89 dólares.", "El factor es 12,34.",
                         "Entre 45 % y 100 %.", "Corte: 2026-06-30, es decir, junio de 2026.", "Revisen 2 meses y 3 pasos.",
                         "El KPI-006, la D9, la consulta 13 y la cuenta 120303.", "Un piloto de 20 SO.", "Ingreso de USD 500.00."):
            self.assertEqual(_unsupported_figures(grounded, evidence), [], grounded)
        for made_up, expected in (("El margen fue -2,34%.", ["2,34%"]), ("Factura 001 revisada.", ["001"]), ("Vendimos USD 12,500.", ["12,500"]),
                                  ("El corte es 2026-09-01.", ["2026-09-01"]), ("Hay 5 facturas con ese patrón.", ["5"]),
                                  ("En 2025 subió.", ["2025"]), ("Son 300 soles.", ["300", "soles"]), ("Moneda: SOLES.", ["soles"]),
                                  ("Un 7% del total.", ["7%"])):
            self.assertEqual(_unsupported_figures(made_up, evidence), expected, made_up)
        self.assertEqual(_unsupported_figures("USD 500", "Ingreso de 500."), ["USD"])  # la moneda tampoco se supone

    def test_a_zero_written_in_words_supports_a_lone_zero(self):
        evidence = "Ingreso en USD y costo asociado igual a cero o no recuperado."
        for grounded in ("El costo es 0 o no se recuperó.", "Costo = 0.", "Si el costo es igual a 0, revisen la factura."):
            self.assertEqual(_unsupported_figures(grounded, evidence), [], grounded)
        for made_up, expected in (("Hay 0 facturas.", ["0"]), ("El saldo es USD 0.", ["0"]), ("Son 0 dólares.", ["0"]),
                                  ("El margen es 0%.", ["0%"]), ("Factura 00.", ["00"]), ("Fueron 0,5 puntos.", ["0,5"])):
            self.assertEqual(_unsupported_figures(made_up, evidence), expected, made_up)
        # Sin «cero» en lo que recibió, el 0 se lo puso el modelo («asignar un valor de 0 días»).
        self.assertEqual(_unsupported_figures("Asignen un valor de 0 días.", "Se usa trandate si no hay duedate."), ["0"])

    def test_a_figure_from_the_last_answer_supports_a_follow_up(self):
        with patch.object(self.engine, "_http", side_effect=[artifact("KPI-006 es margen sobre ingreso. Fuente: KPI-006."),
                                                             artifact("Se calcula igual con USD 900.")]):
            self.engine.process("¿Qué relación hay entre margen y costo en KPI-006 y por qué importa?")
            blocked = self.engine.process("¿y con USD 900 de ingreso, cómo queda el margen?")
        self.assertNotEqual(blocked["spoken"], "No está en la base.")  # 900 lo dijo el equipo

    def test_business_questions_without_data_do_not_reach_the_model(self):
        with patch.object(self.engine, "_http") as request:
            for question in ("cuantas facturas hay en margen 100?", "dame el top 5 de margenes que tienes en tu base",
                             "¿Cómo están las ventas?", "como ves las cuentas por cobrar", "¿Cómo vamos?",
                             "¿Cuánto nos deben?", "¿Quién es el cliente que más nos debe?", "¿Cuáles son los 5 principales clientes?",
                             "¿A quién hay que cobrarle primero?", "¿Vendimos más que el mes pasado?", "¿Por qué bajó el margen?",
                             "¿Estamos perdiendo plata?", "¿Cuál es nuestro margen promedio?", "Helio, cuánto tenemos en inventario"):
                result = self.engine.process(question)
                self.assertTrue(result["spoken"].startswith("La base no tiene cifras actuales"), question)
                self.assertIn("pongan el Excel", result["spoken"], question)
            forecast = self.engine.process("¿Cuánto vamos a vender el próximo trimestre?")
        request.assert_not_called()
        self.assertIn("no hago pronósticos", forecast["spoken"])

    def test_figure_answer_gives_the_definition_and_notes_the_question(self):
        with patch.object(self.engine, "_http") as request:
            result = self.engine.process("¿Cuántas facturas tienen margen porcentual?")
        request.assert_not_called()
        self.assertIn("Diferencia entre ingreso y costo sobre bases comparables.", result["spoken"])
        self.assertIn("Fuente: KPI-006.", result["spoken"])
        self.assertEqual(result["sources"][0]["id"], "KPI-006")
        unanswered = (self.root / "fase5/resultados/preguntas_sin_respuesta.csv").read_text(encoding="utf-8-sig")
        self.assertIn("¿Cuántas facturas tienen margen porcentual?", unanswered)

    def test_questions_about_the_base_are_not_taken_for_live_figures(self):
        for question in ("¿Puedo comparar el margen de dos clientes con monedas distintas?", "¿Cómo se calcula el margen de un proyecto?",
                         "¿Por qué suben las ventas al unir las líneas?", "¿Cuántas facturas se revisaron en el piloto?",
                         "¿Cuántos clientes tenía la conciliación de 2026?", "¿Qué hago si un cliente tiene margen negativo?"):
            with patch.object(self.engine, "_http", return_value=artifact("[MODELO]")):
                result = self.engine.process(question)
            self.assertFalse(result["spoken"].startswith("La base no tiene cifras actuales"), question)

    def test_synonyms_dictation_numbers_and_abbreviations(self):
        docs = self.engine._read_knowledge()
        search = lambda question: [card["id"] for card in self.engine._search_cards(question, docs)]
        self.assertEqual(search("¿Qué es la ganancia bruta?")[0], "KPI-006")       # sinónimo
        self.assertEqual(search("qué dice la detección nueve"), ["REGLA-D09"])       # número dicho
        self.assertEqual(search("la regla d nueve"), ["REGLA-D09"])                  # dictado «d nueve»
        self.assertEqual(search("kpi seis"), ["KPI-006"])
        self.assertEqual(search("como se calcula el margen porsentual")[0], "KPI-006")  # errata
        self.assertEqual(search("¿Quién es el presidente del país?"), [])            # palabra principal ajena

    def test_team_synonyms_file_teaches_new_words(self):
        docs = self.engine._read_knowledge()
        self.assertEqual(self.engine._search_cards("qué es el chanchullo", docs), [])
        (self.root / "fase5/conocimiento/sinonimos.csv").write_text(
            "dicen,significa\nchanchullo,margen 100% sin costo\n", encoding="utf-8")
        self.assertEqual(self.engine._search_cards("qué es el chanchullo", self.engine._read_knowledge())[0]["id"], "REGLA-D09")

    def test_helio_knows_who_it_is_and_its_limits_without_model(self):
        with patch.object(self.engine, "_http") as request:
            who = self.engine.process("Helio, ¿quién eres?")
            limits = self.engine.process("¿Te conectas a NetSuite?")
        request.assert_not_called()
        self.assertIn("asistente personal del Equipo de BI", who["spoken"])
        self.assertTrue(limits["spoken"].startswith("No tengo Internet ni me conecto a NetSuite"))

    def test_word_roots_match_conjugations(self):
        found = self.engine._search_cards("¿Qué ítems detectamos facturados sin costo?", self.engine._read_knowledge())
        self.assertEqual(found[0]["id"], "REGLA-D09")

    def test_creation_still_works_but_is_told_to_use_base_facts(self):
        with patch.object(self.engine, "_http", return_value=artifact("Borrador.")) as request:
            result = self.engine.process("crea un correo sobre el margen porcentual")
        self.assertEqual(result["text"], "Borrador.")
        self.assertIn("[MARCADOR]", request.call_args.args[2]["messages"][0]["content"])


if __name__ == "__main__":
    unittest.main()
