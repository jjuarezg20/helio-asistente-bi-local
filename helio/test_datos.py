import tempfile
import unittest
import zipfile
from datetime import date
from decimal import Decimal
from pathlib import Path
from xml.sax.saxutils import escape

from helio import datos
from helio.engine import Engine


def _column(index):
    letters = ""
    index += 1
    while index:
        index, rest = divmod(index - 1, 26)
        letters = chr(65 + rest) + letters
    return letters


def make_xlsx(path, sheets):
    """Minimal .xlsx like Excel saves it: shared strings, dates as serials with a date style."""
    strings = []
    xml_sheets = []
    for _, rows in sheets:
        out = []
        for r, row in enumerate(rows, 1):
            cells = []
            for c, value in enumerate(row):
                ref = f"{_column(c)}{r}"
                if value is None:
                    continue
                if isinstance(value, date):
                    cells.append(f'<c r="{ref}" s="1"><v>{(value - date(1899, 12, 30)).days}</v></c>')
                elif isinstance(value, (int, float, Decimal)):
                    cells.append(f'<c r="{ref}"><v>{value}</v></c>')
                else:
                    if value not in strings:
                        strings.append(value)
                    cells.append(f'<c r="{ref}" t="s"><v>{strings.index(value)}</v></c>')
            out.append(f'<row r="{r}">{"".join(cells)}</row>')
        xml_sheets.append('<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
                          + "".join(out) + "</sheetData></worksheet>")
    main = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("xl/workbook.xml", f'<workbook xmlns="{main}" xmlns:r="{rel}"><sheets>' + "".join(
            f'<sheet name="{escape(name)}" sheetId="{i + 1}" r:id="rId{i + 1}"/>' for i, (name, _) in enumerate(sheets))
            + "</sheets></workbook>")
        archive.writestr("xl/_rels/workbook.xml.rels",
                         '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' + "".join(
                             f'<Relationship Id="rId{i + 1}" Type="worksheet" Target="worksheets/sheet{i + 1}.xml"/>'
                             for i in range(len(sheets))) + "</Relationships>")
        for i, xml in enumerate(xml_sheets):
            archive.writestr(f"xl/worksheets/sheet{i + 1}.xml", xml)
        archive.writestr("xl/sharedStrings.xml", f'<sst xmlns="{main}">' + "".join(
            f"<si><t>{escape(text)}</t></si>" for text in strings) + "</sst>")
        archive.writestr("xl/styles.xml", f'<styleSheet xmlns="{main}"><cellXfs count="2"><xf numFmtId="0"/>'
                                          '<xf numFmtId="14"/></cellXfs></styleSheet>')


SALES = [["Reporte de ventas — corte semanal"], [],
         ["Fecha", "Cliente", "Moneda", "Documento", "Monto", "Costo"],
         [date(2026, 9, 3), "Acme", "USD", "INV-1", 1000.10, 600],
         [date(2026, 9, 15), "Beta", "USD", "INV-2", 250.20, 100],
         [date(2026, 9, 15), "Beta", "USD", "INV-2", 49.70, 20],
         [date(2026, 10, 2), "Acme", "GTQ", "INV-3", 7000, 5000],
         [date(2026, 10, 9), "Gamma", "USD", "INV-4", 0.1, None],
         [date(2026, 10, 10), "Gamma", "USD", "INV-5", 0.2, 0.1]]
TODAY = date(2026, 10, 19)


class NumberTests(unittest.TestCase):
    def test_parse_number_formats(self):
        cases = {"1,234.56": "1234.56", "1.234,56": "1234.56", "$ 1 200": "1200", "(350.5)": "-350.5",
                 "-12": "-12", "12%": "12", "1,200": "1200", "0,15": "0.15", "US$2,500.00": "2500.00"}
        for text, expected in cases.items():
            self.assertEqual(datos.parse_number(text), Decimal(expected), text)
        self.assertIsNone(datos.parse_number("INV-12"))
        self.assertEqual(datos.parse_number("1.200", decimal=","), Decimal("1200"))
        self.assertEqual(datos.parse_number("1,200", decimal=","), Decimal("1.2"))

    def test_spoken_numbers(self):
        cases = {"mil doscientos cincuenta y tres": "1253", "tres coma cinco": "3.5", "5 mil": "5000",
                 "un millon doscientos mil": "1200000", "1.5 millones": "1500000", "veinte por ciento": "20 %",
                 "dos mil veintiseis": "2026", "una factura": "una factura"}
        for spoken, expected in cases.items():
            self.assertEqual(datos.spoken_numbers(spoken), expected, spoken)

    def test_calculator_is_exact(self):
        self.assertIn("**0.30**", datos.calculate("cuanto es 0.1 + 0.2")[1])
        self.assertEqual(datos.calculate("cuanto es 20 % de 1500")[0], "El 20 % de 1,500 es 300.")
        self.assertIn("**25.00 %**", datos.calculate("que porcentaje es 250 de 1000")[1])
        self.assertIn("**25.00 %**", datos.calculate("variacion de 1200 a 1500")[1])
        spoken, text = datos.calculate("margen con ingreso de 1000 y costo de 640")
        self.assertEqual(spoken, "El margen es 360, es decir 36 % del ingreso.")
        self.assertIn("**3,703.68**", datos.calculate("calcula 1,234.56 por 3")[1])
        self.assertEqual(datos.calculate("cuanto es 10 entre 0")[0], "No se puede dividir entre cero.")
        self.assertIn("0.333333", datos.calculate("cuanto es 1 entre 3")[1])

    def test_a_hyphen_is_a_range_unless_a_subtraction_is_asked(self):
        # 03-12-2026: «¿Las facturas por vencer entran en 1-30?» decía «No pude calcular esa operación», y «100-30» también.
        for question in ("las facturas por vencer entran en 1-30", "que significa 1 - 30 en el aging", "el tramo 31-60",
                         "cuanto es el tramo 1-30", "cuanto suma 31-60 mas 61-90", "que hago con la factura 2026-001", "1-30",
                         "las de 0-25 % las marca d6"):
            self.assertIsNone(datos.calculate(question), question)
        for question, expected in {"cuanto es 100-30": "70", "100-30": "70", "cuanto es 30-100": "-70", "1500 -300": "1,200",
                                   "tengo 100 - 30, cuanto queda": "70", "cuanto es (100-30)*2": "140", "30 menos 100": "-70",
                                   "resultado de 10-4-1": "5", "cuanto es 10-(4-1)": "7", "cuanto es 2*-3": "-6"}.items():
            self.assertEqual(datos.calculate(question)[0], f"El resultado es {expected}.", question)
        # 04-12-2026: «¿Qué cuentas son 120101/120102?» respondía «El resultado es 1».
        for question in ("que cuentas son 120101/120102", "saldo de 120101 / 120102 en junio", "el periodo 12/2026",
                         "las 120111/120112/120113 cuadran"):
            self.assertIsNone(datos.calculate(question), question)
        for question, expected in {"cuanto es 100/4": "25", "100/4": "25", "100 entre 4": "25", "cuanto es 100 / 4": "25",
                                   "tengo 100 dividido entre 4": "25", "calcula 10/4": "2.50", "cuanto es 3*(10/2)": "15"}.items():
            self.assertEqual(datos.calculate(question)[0], f"El resultado es {expected}.", question)

    def test_calculator_ignores_dates_and_plain_questions(self):
        self.assertIsNone(datos.calculate("ventas de 2025-03"))
        self.assertIsNone(datos.calculate("que es el kpi 6"))


class TableTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        make_xlsx(self.folder / "ventas.xlsx", [("Hoja1", SALES)])
        (self.folder / "inventario.csv").write_text(
            "Artículo;Bodega;Cantidad;Costo unitario\nTornillo;Central;1.200;0,15\nTuerca;Central;300;0,05\n"
            "Panel;Norte;12;180,50\n", encoding="utf-8")
        self.tables, problems = datos.DataFolder(self.folder).tables()
        self.assertEqual(problems, [])

    def ask(self, question):
        found = datos.understand(datos.spoken_numbers(datos.fold(question)), self.tables, TODAY)
        self.assertIsInstance(found, datos.DataQuery, question)
        return datos.run(found)

    def test_reads_xlsx_with_title_rows_dates_and_types(self):
        sales = next(t for t in self.tables if t.file == "ventas.xlsx")
        self.assertEqual([(c.name, c.kind) for c in sales.columns],
                         [("Fecha", "date"), ("Cliente", "text"), ("Moneda", "text"), ("Documento", "text"),
                          ("Monto", "number"), ("Costo", "number")])
        self.assertEqual(sales.rows[0][0], date(2026, 9, 3))
        self.assertEqual(sales.rows[0][4], Decimal("1000.1"))

    def test_oversized_xlsx_parts_are_reported_not_read(self):
        from unittest.mock import patch
        folder = Path(tempfile.mkdtemp())
        make_xlsx(folder / "grande.xlsx", [("Hoja1", SALES)])
        for limit, part in (("MAX_XML_BYTES", "sharedStrings.xml"), ("MAX_PART_BYTES", "styles.xml")):
            with self.subTest(part=part), patch.object(datos, limit, 40):
                tables, problems = datos.DataFolder(folder).tables()
                self.assertEqual(tables, [])
                self.assertEqual(len(problems), 1)
                self.assertIn(f"grande.xlsx: xl/{part} supera", problems[0])
        # Una hoja demasiado grande es un error, no una hoja que falta en el total.
        with zipfile.ZipFile(folder / "grande.xlsx") as archive:
            sheet = archive.getinfo("xl/worksheets/sheet1.xml").file_size
            shared = archive.getinfo("xl/sharedStrings.xml").file_size
        self.assertGreater(sheet, shared)
        with patch.object(datos, "MAX_XML_BYTES", shared):
            _, problems = datos.DataFolder(folder).tables()
        self.assertIn("xl/worksheets/sheet1.xml supera", problems[0])

    def test_csv_with_comma_decimals(self):
        spoken, _ = self.ask("suma de la cantidad en inventario")
        self.assertIn("1,512", spoken)
        spoken, _ = self.ask("cuantos tornillos hay en inventario")
        self.assertIn("1,200", spoken)

    def test_totals_never_mix_currencies(self):
        spoken, text = self.ask("cuanto vendimos en total")
        self.assertIn("GTQ, 7,000", spoken)
        self.assertIn("USD, 1,300.30", spoken)
        self.assertIn("sin sumarlas", text)

    def test_period_filter_and_currency_word(self):
        spoken, text = self.ask("cual es el monto total de ventas de septiembre")
        self.assertIn("1,300", spoken)
        self.assertIn("septiembre 2026", text)
        spoken, _ = self.ask("cuanto vendimos este mes en dolares")
        self.assertIn("0.30", spoken)

    def test_named_value_filter_and_null_note(self):
        spoken, _ = self.ask("total de ventas de beta")
        self.assertIn("299.90", spoken)
        _, text = self.ask("costo total de ventas")
        self.assertIn("1 filas sin valor", text)

    def test_counts_distinct_documents(self):
        spoken, _ = self.ask("cuantas facturas hay en ventas")
        self.assertIn(": 5", spoken)
        spoken, _ = self.ask("cuantas filas tiene ventas")
        self.assertIn(": 6", spoken)

    def test_comparison_grouping_and_top(self):
        spoken, _ = self.ask("ventas mayores a 200")
        self.assertIn("USD, 1,250.30", spoken)
        _, text = self.ask("ventas por mes")
        self.assertIn("| 2026-09 · USD | 1,300.00 | 3 |", text)
        _, text = self.ask("top 1 clientes por monto")
        self.assertIn("| Acme · USD | 1,000.10 |", text)
        self.assertNotIn("Beta", text)

    def test_not_a_data_question(self):
        for question in ("que es el margen", "como se calcula el margen", "hola"):
            self.assertIsNone(datos.understand(datos.fold(question), self.tables, TODAY), question)

    def test_ambiguous_measure_asks(self):
        sales = [t for t in self.tables if t.file == "ventas.xlsx"]
        answer = datos.understand("promedio de ventas con monto y costo", sales, TODAY)
        self.assertIsInstance(answer, str)


# Shaped like the team's Power Query export: «Column1.» headers and every cell stored as text.
AGING = [["Column1.cliente_proyecto", "Column1.subsidiaria", "Column1.subsidiaria_id", "Column1.entidad_id",
          "Column1.moneda_base", "Column1.total_moneda_base", "Column1.total_usd", "Column1.mas_de_180_dias_usd",
          "Column1.de_91_a_120_dias_usd", "Column1.dias_antiguedad", "Column1.tipo_documento", "Column1.numero_cuenta"],
         ["81 COMERCIAL NORTE, S.A.", "Grupo Ejemplo S.A.", "9", "1138", "USD", "100.50", "100.50", "0", "100.50", "95",
          "Factura de venta", "130101"],
         ["83 DISTRIBUIDORA SUR & CIA. LTDA.", "Ejemplo S.A. de C.V", "4", "1140", "GTQ", "7700", "1000.25", "1000.25", "0", "200",
          "Factura de venta", "130101"],
         ["83 DISTRIBUIDORA SUR & CIA. LTDA.", "Ejemplo S.A. de C.V", "4", "1140", "USD", "-20.25", "-20.25", "-20.25", "0", "210",
          "Nota de crédito", "130103"]]
STOCK = [["Column1.descripcion", "Column1.ubicacion", "Column1.cantidad_fisica_total", "Column1.valor_total",
          "Column1.tipo_unidades_principales"],
         ["PERFIL", "Bodega Centro", "10", "250.10", "METRO LINEAL"],
         ["TORNILLO", "Bodega Centro", "300", "15.30", "CADA UNO"],
         ["VIDRIO", "Bodega Santa Ana", "4", None, "METROS CUADRADOS"]]


class PowerQueryExportTests(unittest.TestCase):
    def setUp(self):
        folder = Path(tempfile.mkdtemp())
        make_xlsx(folder / "excel base actualizable.xlsx", [("CxC", AGING), ("Inventario&CostoProm", STOCK)])
        self.tables, problems = datos.DataFolder(folder).tables()
        self.assertEqual(problems, [])

    def ask(self, question):
        found = datos.understand(datos.spoken_numbers(datos.fold(question)), self.tables, TODAY)
        self.assertIsInstance(found, datos.DataQuery, question)
        return datos.run(found)

    def test_headers_cleaned_and_text_numbers_read(self):
        aging = next(t for t in self.tables if t.sheet == "CxC")
        self.assertEqual(aging.columns[6].name, "total usd")
        self.assertEqual(aging.columns[6].kind, "number")
        self.assertEqual(aging.rows[0][6], Decimal("100.50"))

    def test_usd_column_is_not_split_and_ids_are_not_amounts(self):
        spoken, text = self.ask("cual es el total de cxc")
        self.assertIn("«total usd»: 1,080.50", spoken)
        self.assertNotIn("monedas", text)
        _, text = self.ask("cuentas por cobrar por subsidiaria")
        self.assertIn("| Ejemplo S.A. de C.V | 980.00 | 2 |", text)

    def test_local_currency_column_is_split(self):
        _, text = self.ask("total en moneda base de cxc")
        self.assertIn("| GTQ | 7,700.00 | 1 |", text)
        self.assertIn("| USD | 80.25 | 2 |", text)

    def test_aging_bucket_is_a_column_not_a_comparison(self):
        spoken, _ = self.ask("saldo de cxc de más de 180 días")
        self.assertIn("«mas de 180 dias usd»: 980", spoken)
        spoken, _ = self.ask("total de cxc de 91 a 120 días")
        self.assertIn("100.50", spoken)

    def test_client_by_core_name_document_type_by_plural_and_account_number(self):
        spoken, _ = self.ask("cuánto nos debe distribuidora sur")
        self.assertIn("980", spoken)
        _, text = self.ask("cuántas facturas de venta hay en cxc")
        self.assertIn("Factura de venta", text)
        self.assertIn("Filas usadas: 2 de 3", text)
        spoken, _ = self.ask("total de cxc de la cuenta 130103")
        self.assertIn("-20.25", spoken)

    def test_days_are_not_money(self):
        spoken, text = self.ask("promedio de días de antigüedad en cxc")
        self.assertIn("168.33", spoken)
        self.assertNotIn("monedas", text)

    def test_value_by_warehouse_and_quantities_split_by_unit(self):
        _, text = self.ask("inventario por bodega")
        self.assertIn("«valor total»", text)
        self.assertIn("| Bodega Centro | 265.40 | 2 |", text)
        _, text = self.ask("cantidad física total por bodega")
        self.assertIn("unidades de medida", text)
        self.assertIn("| Bodega Centro · CADA UNO | 300.00 | 1 |", text)

    def test_operation_word_inside_a_column_name(self):
        spoken, _ = self.ask("valor total máximo del inventario")
        self.assertTrue(spoken.startswith("Máximo de «valor total»: 250.10"), spoken)

    def test_most_urgent_receivables_use_the_oldest_aging_bucket_by_client(self):
        spoken, text = self.ask("¿Qué cuentas por cobrar son las más urgentes?")
        self.assertTrue(spoken.startswith("Las más urgentes son las de saldo más antiguo, «mas de 180 dias usd»."), spoken)
        self.assertIn("| 83 DISTRIBUIDORA SUR & CIA. LTDA. | 1,000.25 | 1 |", text)  # solo saldos > 0 en ese tramo
        self.assertNotIn("COMERCIAL NORTE", text)
        self.assertIn("- Criterio:", text)
        self.assertIn("Se muestran los 10 mayores", text)
        _, text = self.ask("las 3 cxc más urgentes")
        self.assertIn("Se muestran los 3 mayores", text)
        stock = [t for t in self.tables if t.sheet != "CxC"]
        self.assertIsInstance(datos.understand("inventario mas urgente", stock, TODAY), str)  # sin tramos: pregunta

    def test_generic_file_name_does_not_take_knowledge_questions(self):
        for question in ("cuantos kpis hay en la base", "que es el aging de cxc", "cuantas detecciones hay"):
            self.assertIsNone(datos.understand(datos.fold(question), self.tables, TODAY), question)


class EngineDataTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp())
        folder = self.base / "fase5" / "conocimiento" / "datos"
        folder.mkdir(parents=True)
        make_xlsx(folder / "ventas.xlsx", [("Hoja1", SALES)])
        self.engine = Engine(base_dir=self.base)
        self.engine._ask = lambda *args, **kwargs: self.fail("el modelo no debe calcular cifras")

    def test_engine_answers_from_files_without_model(self):
        result = self.engine.process("Helio, ¿cuánto es el total de ventas de Acme?")
        self.assertIn("GTQ, 7,000", result["spoken"])
        self.assertIn("ventas.xlsx", result["text"])
        self.assertEqual(result["sources"][0]["file"], "datos/ventas.xlsx")

    def test_engine_calculates_spoken_numbers(self):
        result = self.engine.process("cuánto es mil doscientos cincuenta más trescientos cuarenta y nueve coma cinco")
        self.assertEqual(result["spoken"], "El resultado es 1,599.50.")


if __name__ == "__main__":
    unittest.main()
