"""Exact calculations over the BI team's Excel/CSV files and over numbers stated in a question.

The language model never computes a figure: questions are parsed with rules, rows are filtered and
aggregated with Decimal arithmetic, and every answer states file, sheet, filters and rows used.
Excel files are read with the standard library (an .xlsx is a ZIP of XML), so no extra packages.
"""
from __future__ import annotations

import ast
import calendar
import csv
import io
import operator
import posixpath
import re
import unicodedata
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, getcontext
from pathlib import Path
from xml.etree import ElementTree

getcontext().prec = 34

MAX_FILE_BYTES = 50 * 1024 * 1024       # per file on disk
MAX_XML_BYTES = 400 * 1024 * 1024       # per sheet once unzipped (guards against zip bombs)
MAX_PART_BYTES = 20 * 1024 * 1024       # styles, workbook and relations once unzipped
MAX_ROWS = 300_000                      # per table
_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
MONTHS = {"enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6, "julio": 7, "agosto": 8,
          "septiembre": 9, "setiembre": 9, "octubre": 10, "noviembre": 11, "diciembre": 12}
MONTH_NAMES = {number: name for name, number in MONTHS.items() if name != "setiembre"}


def fold(value) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", str(value).lower()) if not unicodedata.combining(c))


# ---------------------------------------------------------------------------------------------
# Reading files
# ---------------------------------------------------------------------------------------------

def parse_number(value, decimal="."):
    """Decimal from a cell or text: «1,234.56», «1.234,56», «$ 1 200», «(350)», «12%». None if not a number.
    decimal is the file's decimal mark, used only when a single separator is ambiguous («1.200», «1,200»)."""
    if isinstance(value, Decimal):
        return value
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return Decimal(str(value))
    text = str(value).strip()
    if not text:
        return None
    negative = text.startswith("(") and text.endswith(")")
    text = re.sub(r"(?i)us\$|usd|\$|€|¢|gtq|hnl|\s| ", "", text.strip("()"))
    if text.endswith("%"):
        text = text[:-1]
    if text.startswith("-"):
        negative, text = not negative, text[1:]
    if re.fullmatch(r"\d+(?:\.\d+)?[eE][-+]?\d+", text):  # «1.5E-3», as Power Query writes some numbers
        number = Decimal(text)
        return -number if negative else number
    if not re.fullmatch(r"\d[\d.,]*", text):
        return None
    if "," in text and "." in text:
        decimal_mark = "," if text.rfind(",") > text.rfind(".") else "."
        text = text.replace("." if decimal_mark == "," else ",", "").replace(",", ".")
    elif "," in text:
        thousands = re.fullmatch(r"\d{1,3}(,\d{3})+", text) and (decimal == "." or text.count(",") > 1)
        text = text.replace(",", "") if thousands else text.replace(",", ".")
    elif text.count(".") > 1 or (decimal == "," and re.fullmatch(r"\d{1,3}(\.\d{3})+", text)):
        text = text.replace(".", "")
    try:
        number = Decimal(text)
    except InvalidOperation:
        return None
    return -number if negative else number


def parse_date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if value is None or isinstance(value, Decimal):
        return None
    text = str(value).strip()
    match = re.fullmatch(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})(?:[ T].*)?", text)
    if match:
        year, month, day = map(int, match.groups())
    else:
        match = re.fullmatch(r"(\d{1,2})[-/](\d{1,2})[-/](\d{2,4})(?: .*)?", text)
        if not match:
            return None
        day, month, year = map(int, match.groups())  # formato local: día/mes/año
        year += 2000 if year < 100 else 0
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _date_styles(archive, names):
    """Indices of cell styles whose number format is a date."""
    if "xl/styles.xml" not in names:
        return set()
    root = ElementTree.fromstring(_part(archive, "xl/styles.xml"))
    custom = {int(fmt.get("numFmtId")): fmt.get("formatCode", "") for fmt in root.iter(_NS + "numFmt")}
    styles = set()
    cell_xfs = root.find(_NS + "cellXfs")
    for index, xf in enumerate(cell_xfs.findall(_NS + "xf") if cell_xfs is not None else []):
        format_id = int(xf.get("numFmtId", 0))
        code = re.sub(r'"[^"]*"|\[[^\]]*\]|\\.', "", custom.get(format_id, "").lower())
        if 14 <= format_id <= 22 or 45 <= format_id <= 47 or (format_id in custom and re.search(r"[dy]|m{3,}", code)):
            styles.add(index)
    return styles


def _column_index(reference):
    letters = re.match(r"[A-Z]+", reference or "")
    index = 0
    for letter in letters.group(0) if letters else "":
        index = index * 26 + ord(letter) - 64
    return index - 1


def _check_size(archive, name, limit):
    """A damaged or crafted .xlsx must not fill the memory: every part is measured before it is read (zipfile
    never unzips more than the declared size). Too big is an error, never a sheet left out of a total."""
    if archive.getinfo(name).file_size > limit:
        raise ValueError(f"{name} supera {limit // (1024 * 1024)} MB al descomprimir")


def _part(archive, name):
    _check_size(archive, name, MAX_PART_BYTES)
    return archive.read(name)


def _shared_strings(archive):
    """Shared strings read piece by piece, so only the texts stay in memory."""
    _check_size(archive, "xl/sharedStrings.xml", MAX_XML_BYTES)
    shared = []
    with archive.open("xl/sharedStrings.xml") as stream:
        for _, element in ElementTree.iterparse(stream):
            if element.tag == _NS + "si":
                shared.append("".join(text.text or "" for text in element.iter(_NS + "t")))
                element.clear()
    return shared


def read_xlsx(path):
    """[(sheet name, rows)] with Decimal numbers, dates and text; formulas use their saved value."""
    with zipfile.ZipFile(path) as archive:
        names = set(archive.namelist())
        shared = _shared_strings(archive) if "xl/sharedStrings.xml" in names else []
        dates = _date_styles(archive, names)
        workbook = ElementTree.fromstring(_part(archive, "xl/workbook.xml"))
        relations = ElementTree.fromstring(_part(archive, "xl/_rels/workbook.xml.rels"))
        targets = {rel.get("Id"): rel.get("Target", "") for rel in relations}
        sheets = []
        for sheet in workbook.iter(_NS + "sheet"):
            target = targets.get(sheet.get(_REL + "id"), "")
            member = posixpath.normpath(target.lstrip("/") if target.startswith("/") else "xl/" + target)
            if member not in names:
                continue
            _check_size(archive, member, MAX_XML_BYTES)
            rows = []
            # Closed right away: an open handle would block the scheduled task that rewrites the file.
            with archive.open(member) as stream:
                for _, element in ElementTree.iterparse(stream):
                    if element.tag != _NS + "row":
                        continue
                    values, position = {}, -1
                    for cell in element.findall(_NS + "c"):
                        kind, raw = cell.get("t"), cell.find(_NS + "v")
                        text = raw.text if raw is not None else None
                        if kind == "s" and text is not None:
                            value = shared[int(text)]
                        elif kind == "inlineStr":
                            value = "".join(node.text or "" for node in cell.iter(_NS + "t"))
                        elif kind in ("str", "b"):
                            value = text
                        elif kind == "e" or text is None:
                            value = None
                        else:
                            try:
                                value = Decimal(text.strip())  # «1.5E-3» included; Excel writes plain numbers here
                            except InvalidOperation:
                                value = None
                            if value is not None and int(cell.get("s", 0)) in dates:
                                value = date(1899, 12, 30) + timedelta(days=int(value))
                        position = _column_index(cell.get("r")) if cell.get("r") else position + 1
                        values[position] = value
                    element.clear()
                    if values:
                        width = max(values) + 1
                        rows.append([values.get(i) for i in range(width)])
                    if len(rows) > MAX_ROWS:  # a partial total would be a wrong total
                        raise ValueError(f"la hoja {sheet.get('name')} supera {MAX_ROWS:,} filas")
            sheets.append((sheet.get("name") or "Hoja", rows))
        return sheets


def read_csv(path):
    raw = Path(path).read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")
    sample = text[:4096]
    delimiter = max((";", ",", "\t", "|"), key=sample.count)
    rows = [row for row in csv.reader(io.StringIO(text), delimiter=delimiter)]
    if len(rows) > MAX_ROWS + 1:  # a partial total would be a wrong total
        raise ValueError(f"supera {MAX_ROWS:,} filas")
    return [("CSV", rows)]


@dataclass
class Column:
    name: str
    kind: str                      # number | date | text
    words: set = field(default_factory=set)


@dataclass
class Table:
    file: str
    sheet: str
    columns: list
    rows: list
    modified: datetime
    _cache: dict = field(default_factory=dict, repr=False)

    def distinct(self, index):
        """Different non-empty values of a column (cached: questions look at them often)."""
        key = ("distinct", index)
        if key not in self._cache:
            self._cache[key] = {row[index] for row in self.rows if row[index] is not None and row[index] != ""}
        return self._cache[key]

    def phrases(self, index):
        """{first word: [(regex, phrase, value)]} for a text column. Each value is findable by its full text and
        by its core name («81 COMERCIAL NORTE, S.A.» -> «comercial norte»), each word with or without plural."""
        key = ("phrases", index)
        if key not in self._cache:
            found = {}
            for value in self.distinct(index):
                for phrase in _value_phrases(value):
                    tokens = phrase.split()
                    # Kept as text: compiled by re (and its cache) only when the question shares the first word.
                    pattern = (r"(?<![a-z0-9])" + r"(?:s|es)?[\s,.\-/&]+".join(map(re.escape, tokens))
                               + r"(?:s|es)?(?![a-z0-9])")
                    found.setdefault(tokens[0], []).append((pattern, phrase, value))
            self._cache[key] = found
        return self._cache[key]

    def prepare(self):
        """Build the value indexes now (at load, in the warm-up thread) instead of on the first question."""
        for index, column in enumerate(self.columns):
            if column.kind == "text":
                self.phrases(index)
        return self

    @property
    def label(self):
        return self.file if self.sheet in ("CSV", "Hoja1", "Sheet1") else f"{self.file} · hoja {self.sheet}"


# Words that never identify a column («total de cxc»: «de» is in «de 91 a 120 días» too).
STOP = {"de", "del", "la", "el", "lo", "los", "las", "en", "a", "y", "o", "al", "con", "es", "que", "cual", "un", "una",
        "se", "le", "nos", "hay", "por", "para", "su", "sus", "mi", "me", "te", "fue", "son", "esta", "este"}
# Words of file names that say nothing about the content («excel base actualizable.xlsx»).
GENERIC = {"excel", "base", "dato", "archivo", "reporte", "actualizable", "hoja", "sheet", "data", "tabla", "libro",
           "book", "export", "exportacion", "copia", "final", "nuevo", "version", "column1", "csv", "xlsx"}
LEGAL = {"sa", "s", "a", "cv", "c", "v","ltda", "cia", "sas", "srl", "inc", "llc", "corp", "ltd", "de", "y"}
CURRENCY_CODES = {"usd", "gtq", "hnl", "crc", "cor", "nio", "eur", "mxn", "pab", "svc", "dop"}
MONEY_WORDS = ("monto", "import", "valor", "total", "saldo", "amount", "costo", "precio", "venta", "ingreso",
               "moneda", "pago", "cobr", "deuda", "balance", "factur")


def _words(text):
    words = set()
    for word in re.findall(r"[a-z0-9]+", fold(text)):
        if len(word) > 3 and word.endswith("s"):
            word = word[:-1]
        if len(word) >= 2 and word not in STOP:
            words.add(word)
            if len(word) > 6:
                words.add("~" + word[:6])
    return words


def _value_phrases(value):
    """Phrases a value can be named by: its full text and its core name without code prefix or legal suffix."""
    tokens = re.findall(r"[a-z0-9]+", fold(value))
    phrases = set()
    if tokens and not (len(tokens) == 1 and tokens[0].isdigit() and len(tokens[0]) < 5):
        phrases.add(" ".join(tokens))
    core = tokens[1:] if len(tokens) > 1 and tokens[0].isdigit() else list(tokens)
    while len(core) > 1 and core[-1] in LEGAL:
        core.pop()
    if core and core != tokens and len(" ".join(core)) >= 4 and not core[0].isdigit():
        phrases.add(" ".join(core))
    return [phrase for phrase in phrases if len(phrase) >= 3]


def _column_name(name):
    """«Column1.total_usd» (Power Query) -> «total usd»."""
    cleaned = re.sub(r"(?i)^column\d+\.", "", str(name).strip()).replace("_", " ").strip()
    return cleaned or str(name).strip()


def build_table(file, sheet, rows, modified):
    """Header = first of the top rows with at least two text cells; types inferred per column."""
    header_at = next((i for i, row in enumerate(rows[:10])
                      if sum(isinstance(v, str) and v.strip() != "" for v in row) >= 2), None)
    if header_at is None:
        return None
    header = rows[header_at]
    names, seen = [], {}
    for i, value in enumerate(header):
        name = _column_name(value) if value not in (None, "") else f"columna {i + 1}"
        seen[name] = seen.get(name, 0) + 1
        names.append(name if seen[name] == 1 else f"{name} ({seen[name]})")
    body = [row + [None] * (len(names) - len(row)) for row in rows[header_at + 1:]
            if any(v not in (None, "") for v in row)]
    # Decimal mark of the file, from the cells where it is unambiguous: «180,50» vs «1250.50».
    texts = [v.strip() for row in body for v in row if isinstance(v, str)]
    comma = sum(bool(re.fullmatch(r"-?[\d.]*\d,\d{1,2}|-?\d{1,3}(\.\d{3})+,\d+", v)) for v in texts)
    dot = sum(bool(re.fullmatch(r"-?[\d,]*\d\.\d{1,2}|-?\d{1,3}(,\d{3})+\.\d+", v)) for v in texts)
    decimal = "," if comma > dot else "."
    number = lambda v: parse_number(v, decimal)
    columns = []
    for i, name in enumerate(names):
        values = [row[i] for row in body if row[i] not in (None, "")]
        numbers = sum(number(v) is not None for v in values)
        dates = sum(parse_date(v) is not None for v in values)
        kind = "text"
        if values and numbers >= .9 * len(values) and not dates >= .9 * len(values):
            kind = "number"
        elif values and dates >= .9 * len(values):
            kind = "date"
        columns.append(Column(name, kind, _words(name)))
        for row in body:
            cell = row[i]
            if cell in (None, ""):
                row[i] = None
            elif kind == "number":
                row[i] = number(cell)
            elif kind == "date":
                row[i] = parse_date(cell)
            else:
                row[i] = str(cell).strip()
    return Table(file, sheet, columns, [tuple(row[:len(names)]) for row in body], modified)


class DataFolder:
    """Tables of every .xlsx/.csv in the folder, re-read only when a file changes."""

    def __init__(self, folder):
        self.folder = Path(folder)
        self._cache = {}

    def files(self):
        if not self.folder.is_dir() or self.folder.is_symlink():
            return []
        return sorted(path for path in self.folder.iterdir()
                      if path.suffix.lower() in (".xlsx", ".csv") and not path.name.startswith(("~$", "."))
                      and path.is_file() and not path.is_symlink())

    def tables(self):
        tables, problems = [], []
        current = set()
        for path in self.files():
            current.add(path)
            stat = path.stat()
            key = (stat.st_mtime_ns, stat.st_size)
            cached = self._cache.get(path)
            if not cached or cached[0] != key:
                try:
                    if stat.st_size > MAX_FILE_BYTES:
                        raise ValueError("supera 50 MB")
                    sheets = read_xlsx(path) if path.suffix.lower() == ".xlsx" else read_csv(path)
                    modified = datetime.fromtimestamp(stat.st_mtime)
                    built = [build_table(path.name, name, rows, modified) for name, rows in sheets]
                    cached = self._cache[path] = (key, [table.prepare() for table in built if table and table.rows], None)
                except (OSError, ValueError, KeyError, IndexError, TypeError, ArithmeticError,
                        zipfile.BadZipFile, ElementTree.ParseError) as exc:
                    cached = self._cache[path] = (key, [], f"{path.name}: {exc}")
            tables.extend(cached[1])
            if cached[2]:
                problems.append(cached[2])
        for path in set(self._cache) - current:
            del self._cache[path]
        return tables, problems


# ---------------------------------------------------------------------------------------------
# Formatting
# ---------------------------------------------------------------------------------------------

def money(value: Decimal, places=2) -> str:
    quantum = Decimal(1).scaleb(-places)
    rounded = value.quantize(quantum, rounding=ROUND_HALF_UP)
    return f"{rounded:,.{places}f}"


def integer(value) -> str:
    return f"{int(value):,}"


# ---------------------------------------------------------------------------------------------
# Spoken numbers: Vosk writes «mil doscientos cincuenta» and «tres coma cinco», not digits
# ---------------------------------------------------------------------------------------------

_UNITS = {"cero": 0, "un": 1, "uno": 1, "una": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7,
          "ocho": 8, "nueve": 9, "diez": 10, "once": 11, "doce": 12, "trece": 13, "catorce": 14, "quince": 15,
          "dieciseis": 16, "diecisiete": 17, "dieciocho": 18, "diecinueve": 19, "veinte": 20, "veintiun": 21,
          "veintiuno": 21, "veintiuna": 21, "veintidos": 22, "veintitres": 23, "veinticuatro": 24, "veinticinco": 25,
          "veintiseis": 26, "veintisiete": 27, "veintiocho": 28, "veintinueve": 29, "treinta": 30, "cuarenta": 40,
          "cincuenta": 50, "sesenta": 60, "setenta": 70, "ochenta": 80, "noventa": 90, "cien": 100, "ciento": 100,
          "doscientos": 200, "doscientas": 200, "trescientos": 300, "trescientas": 300, "cuatrocientos": 400,
          "cuatrocientas": 400, "quinientos": 500, "quinientas": 500, "seiscientos": 600, "seiscientas": 600,
          "setecientos": 700, "setecientas": 700, "ochocientos": 800, "ochocientas": 800, "novecientos": 900,
          "novecientas": 900}
_SCALES = {"mil": 1000, "millon": 10 ** 6, "millones": 10 ** 6}
_SPOKEN = re.compile(r"\b(?:" + "|".join(sorted(list(_UNITS) + list(_SCALES), key=len, reverse=True)) + r")\b")


def _spoken_value(tokens):
    total, current = 0, 0
    for token in tokens:
        if token in _UNITS:
            current += _UNITS[token]
        elif token == "mil":
            total += max(current, 1) * 1000
            current = 0
        else:  # millón / millones
            total = (total + max(current, 1)) * 10 ** 6
            current = 0
    return total + current


def spoken_numbers(text):
    """«mil doscientos cincuenta y tres coma cinco» -> «1253.5»; «5 mil» -> «5000»; «1.5 millones» -> «1500000».
    Works on folded text (lowercase, no accents)."""
    text = re.sub(r"\s*\bpor ?ciento\b", " %", text)
    text = re.sub(r"(\d[\d.,]*)\s+(mil|millon(?:es)?)\b",
                  lambda m: plain(parse_number(m.group(1)) * _SCALES[m.group(2)]) if parse_number(m.group(1)) is not None
                  else m.group(0), text)
    words = text.split()
    out, i = [], 0
    while i < len(words):
        word = words[i]
        if word in _UNITS or (word in _SCALES and word != "millones"):
            tokens = [word]
            j = i + 1
            while j < len(words):
                nxt = words[j]
                if nxt in _UNITS or nxt in _SCALES:
                    tokens.append(nxt)
                elif nxt == "y" and j + 1 < len(words) and words[j + 1] in _UNITS and _UNITS.get(tokens[-1], 0) >= 20 \
                        and _UNITS[tokens[-1]] % 10 == 0 and _UNITS[tokens[-1]] < 100 and _UNITS[words[j + 1]] < 10:
                    pass
                else:
                    break
                j += 1
            # «un»/«una» alone is an article («una factura»), not a number.
            if len(tokens) == 1 and word in ("un", "una"):
                out.append(word)
                i += 1
                continue
            value = str(_spoken_value(tokens))
            if j + 1 < len(words) and words[j] in ("coma", "punto") and words[j + 1] in _UNITS:
                k = j + 1
                decimals = []
                while k < len(words) and words[k] in _UNITS and _UNITS[words[k]] < 100:
                    decimals.append(str(_UNITS[words[k]]))
                    k += 1
                value += "." + "".join(decimals)
                j = k
            out.append(value)
            i = j
            continue
        out.append(word)
        i += 1
    return " ".join(out)


def plain(value: Decimal) -> str:
    """Decimal without exponent or trailing zeros: 1500000.0 -> «1500000», 3.50 -> «3.5»."""
    text = format(value.normalize(), "f")
    return text


# ---------------------------------------------------------------------------------------------
# Calculator: numbers stated in the question
# ---------------------------------------------------------------------------------------------

_NUMBER = r"-?\d[\d.,]*\d|-?\d"
_UNSIGNED = r"(?:\d[\d.,]*\d|\d)"
_OPERATORS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}


def _evaluate(node):
    if isinstance(node, ast.Expression):
        return _evaluate(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return Decimal(node.value)
    if isinstance(node, ast.BinOp) and type(node.op) in _OPERATORS:
        return _OPERATORS[type(node.op)](_evaluate(node.left), _evaluate(node.right))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        value = _evaluate(node.operand)
        return -value if isinstance(node.op, ast.USub) else value
    raise ValueError("expresión no permitida")


def _is_range(expression, before, after):
    """«Entran en 1-30», «el tramo 31 - 60», «la factura 2026-001» name a range or a code, not a subtraction, unless
    the operation is asked right before («cuánto es 100-30») or it is the whole question and goes down («100-30»).
    A written «/» is the same: «las cuentas 120101/120102» are two accounts (04-12-2026); «entre»,
    «dividido» y «÷» siempre dividen."""
    pairs = [(parse_number(first), space, parse_number(second)) for first, space, second in
             re.findall(rf"({_UNSIGNED})(\s*)-\s*(?=({_UNSIGNED}))", expression)]
    rising = any(first is not None and second is not None and first < second for first, _, second in pairs)
    slash = re.search(rf"{_UNSIGNED}\s*/\s*\(?\s*{_UNSIGNED}", expression)
    if not (rising or slash or any(not space for _, space, _ in pairs)):
        return False
    if re.search(r"\b(?:cuanto (?:me |nos )?(?:es|son|da|queda|sale|seria)(?: de)?|calcul\w+|resultado(?: de)?|resuelv\w+|"
                 r"resta(?:le|r)?(?: de)?)\s*[:=(]*\s*$", before):
        return False
    return rising or bool(before.strip(" ¿:(") or after.strip(" =?.)"))


def calculate(question):
    """(spoken, text) for arithmetic stated in the question, or None. Exact Decimal arithmetic."""
    q = fold(question)
    number = lambda text: parse_number(text)
    match = re.search(rf"({_NUMBER})\s*(?:%|por ?ciento)\s*de\s*({_NUMBER})", q)
    if match:
        part, whole = number(match.group(1)), number(match.group(2))
        result = part / 100 * whole
        return _calc_answer(f"El {said(part)} % de {said(whole)} es {said(result)}.",
                            f"{money(part)} / 100 × {money(whole)} = **{money(result)}**")
    match = re.search(rf"que porcentaje (?:es|representa|son)\s+({_NUMBER})\s+(?:de|del total de|sobre|respecto (?:a|de))\s+({_NUMBER})", q)
    if match:
        part, whole = number(match.group(1)), number(match.group(2))
        if whole == 0:
            return _calc_answer("No se puede calcular un porcentaje sobre cero.", "División entre cero.")
        result = part / whole * 100
        return _calc_answer(f"{said(part)} es el {said(result)} % de {said(whole)}.",
                            f"{money(part)} / {money(whole)} × 100 = **{money(result)} %**")
    match = re.search(rf"(?:variacion|crecimiento|cambio|incremento|aumento|disminucion|caida)\s+(?:porcentual\s+)?(?:de|desde)\s+({_NUMBER})\s+(?:a|hasta|hacia)\s+({_NUMBER})", q)
    if match:
        start, end = number(match.group(1)), number(match.group(2))
        if start == 0:
            return _calc_answer("No se puede calcular la variación desde cero.", "División entre cero.")
        result = (end - start) / start * 100
        return _calc_answer(f"La variación de {said(start)} a {said(end)} es {said(result)} %.",
                            f"({money(end)} − {money(start)}) / {money(start)} × 100 = **{money(result)} %**")
    income = re.search(rf"ingresos?\s+(?:de\s+)?({_NUMBER})", q)
    cost = re.search(rf"costos?\s+(?:de\s+)?({_NUMBER})", q)
    if income and cost and re.search(r"\bmargen", q):
        revenue, expense = number(income.group(1)), number(cost.group(1))
        margin = revenue - expense
        if revenue == 0:
            return _calc_answer(f"El margen es {said(margin)}; el margen porcentual no se calcula con ingreso cero.",
                                f"{money(revenue)} − {money(expense)} = **{money(margin)}**")
        percent = margin / revenue * 100
        return _calc_answer(f"El margen es {said(margin)}, es decir {said(percent)} % del ingreso.",
                            f"Margen = ingreso − costo = {money(revenue)} − {money(expense)} = **{money(margin)}**\n\n"
                            f"Margen % = margen / ingreso × 100 = {money(margin)} / {money(revenue)} × 100 = **{money(percent)} %**\n\n"
                            "Fórmula de KPI-006 (margen = ingreso − costo; margen % = margen / ingreso).")
    if not re.search(r"\b(?:cuanto (?:es|son|da)|calcula\w*|resultado|suma|resta|multiplica\w*|divide|dividido|mas|menos|por|entre)\b|[-+*/×÷=]", q):
        return None
    q = re.sub(r"\b\d{4}-\d{1,2}(?:-\d{1,2})?\b|\b\d{1,2}/\d{1,2}/\d{2,4}\b", " ", q)  # dates are not subtractions
    expression = re.sub(r"\bmultiplicado por\b|\bpor\b|×|\bx\b", "*", q)
    expression = re.sub(r"\bdividido (?:entre|por)\b|\bentre\b", "÷", expression)
    expression = re.sub(r"\bmas\b", "+", expression)
    expression = re.sub(r"\bmenos\b", "−", expression)  # «menos» siempre resta; el guion puede ser un rango (_is_range)
    found = re.search(rf"\(?\s*(?:{_NUMBER})\s*\)?(?:\s*[-−+*/÷]\s*\(?\s*(?:{_NUMBER})\s*\)?)+", expression)
    if not found or not re.search(r"[-−+*/÷]", found.group(0)[1:]):
        return None
    if _is_range(found.group(0), expression[:found.start()], expression[found.end():]):
        return None
    written = found.group(0).strip().replace("−", "-").replace("÷", "/")
    # Sin signo: en «100-30» el guion es la resta, no parte del 30 (03-12-2026).
    if len(re.findall(_UNSIGNED, written)) < 2:
        return None
    python = re.sub(_UNSIGNED, lambda m: repr(str(parse_number(m.group(0)))), written)
    shown = written.replace("*", "×").replace("/", "÷")
    try:
        result = _evaluate(ast.parse(python, mode="eval"))
    except ZeroDivisionError:
        return _calc_answer("No se puede dividir entre cero.", f"{shown}: división entre cero.")
    except (ValueError, SyntaxError, InvalidOperation, TypeError):
        return _calc_answer("No pude calcular esa operación; revisen los números.", shown)
    exact = plain(result.quantize(Decimal("1e-6"), rounding=ROUND_HALF_UP))
    detail = "" if Decimal(exact) == result.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) else \
        f"\n\nValor sin redondear a 2 decimales: {exact}" + ("…" if Decimal(exact) != result else "")
    return _calc_answer(f"El resultado es {said(result)}.", f"{shown} = **{money(result)}**{detail}")


def _calc_answer(spoken, text):
    return spoken, "## Cálculo\n\n" + text + "\n\nCálculo exacto con los números de la pregunta."


# ---------------------------------------------------------------------------------------------
# Questions over tables
# ---------------------------------------------------------------------------------------------

# Words the team uses -> words that may appear in a column header (or a file name).
COLUMN_ALIASES = {
    "monto": {"monto", "importe", "valor", "amount", "total", "facturado", "venta", "ingreso", "revenue"},
    "venta": {"venta", "monto", "importe", "amount", "facturado", "ingreso", "revenue", "total"},
    "vend": {"venta", "monto", "importe", "amount", "facturado", "ingreso", "revenue", "total"},
    "factur": {"facturado", "factura", "monto", "importe", "amount", "venta", "ingreso", "total"},
    "ingres": {"ingreso", "revenue", "venta", "monto", "importe", "facturado"},
    "cost": {"costo", "cost", "cogs"},
    "gast": {"gasto", "expense", "costo", "monto", "importe", "amount"},
    "compr": {"compra", "purchase", "monto", "importe", "amount", "total"},
    "cobr": {"cobro", "cobrado", "saldo", "pendiente", "amountremaining", "monto", "cxc"},
    "deb": {"saldo", "pendiente", "amountremaining", "deuda", "cxc"},
    "deud": {"saldo", "pendiente", "amountremaining", "deuda", "cxc"},
    "pag": {"pago", "cxp"},
    "antiguedad": {"antiguedad", "aging", "dia"},
    "aging": {"antiguedad", "aging"},
    "venc": {"vencimiento", "due", "duedate"},
    "bodega": {"bodega", "ubicacion", "location", "almacen", "warehouse"},
    "ubicacion": {"ubicacion", "bodega", "location", "almacen"},
    "almacen": {"almacen", "bodega", "ubicacion", "location"},
    "cuenta": {"cuenta", "account"},
    "tipo": {"tipo", "type"},
    "margen": {"margen", "margin", "profit", "utilidad"},
    "utilidad": {"utilidad", "margen", "margin", "profit"},
    "cantidad": {"cantidad", "qty", "quantity", "unidade", "existencia", "stock"},
    "unidad": {"cantidad", "qty", "quantity", "unidade"},
    "existencia": {"existencia", "stock", "cantidad", "qty", "quantity", "disponible"},
    "inventario": {"inventario"},
    "cliente": {"cliente", "customer", "entity", "entidad"},
    "proveedor": {"proveedor", "vendor", "supplier", "entity", "entidad"},
    "articulo": {"articulo", "item", "producto", "sku"},
    "producto": {"producto", "item", "articulo", "sku"},
    "fecha": {"fecha", "date", "trandate", "periodo"},
    "moneda": {"moneda", "currency", "divisa"},
    "saldo": {"saldo", "balance", "pendiente", "amountremaining"},
    "subsidiaria": {"subsidiaria", "subsidiary", "empresa", "compania"},
    "factura": {"factura", "documento", "tranid", "invoice", "numero", "document"},
    "documento": {"documento", "tranid", "factura", "numero", "document"},
    "orden": {"orden", "documento", "tranid", "numero", "order"},
}
CURRENCY_WORDS = {"dolar": "usd", "dolare": "usd", "quetzal": "gtq", "quetzale": "gtq", "lempira": "hnl",
                  "colon": "crc", "colone": "crc", "euro": "eur", "peso": "mxn"}
OPERATIONS = (
    ("average", r"\b(?:promedio|media|en promedio|average)\b"),
    ("max", r"\b(?:maxim[oa]|mayor|mas alt[oa]|highest|max)\b"),
    ("min", r"\b(?:minim[oa]|menor|mas baj[oa]|lowest|min)\b"),
    ("count", r"\b(?:cuant[oa]s|numero de|conteo|contar|cuenta de|how many)\b"),
    ("sum", r"\b(?:total|suma|sumar|cuanto|cuanta|acumulad[oa]|saldo|how much)\b"),
)
_COMPARISON = re.compile(rf"(mayor(?:es)? (?:a|que|de)|mas de|superior(?:es)? a|arriba de|menor(?:es)? (?:a|que|de)|"
                         rf"menos de|inferior(?:es)? a|debajo de)\s+(?:us\$|\$)?\s*({_NUMBER})")
# Questions about meaning or procedure belong to the knowledge base, not to the data files.
NOT_DATA = re.compile(r"^(?:que (?:es|son|significa)|como (?:se|calculo|calculamos|hago|funciona)|por que|explica|define|"
                      r"cual es la (?:regla|formula|definicion)|para que)\b")


@dataclass
class DataQuery:
    table: Table
    operation: str
    measure: int | None
    filters: list            # (column index, kind, value, label)
    group_by: int | None
    group_by_month: bool
    top: int | None
    count_distinct: int | None
    lead: str = ""           # criterio dicho antes del resultado («Las más urgentes son…»)


def _expand(words):
    """Words plus the header words they may stand for («vendimos» -> venta, monto, importe…)."""
    expanded = set()
    for word in words:
        bare = word.lstrip("~")
        for key, aliases in COLUMN_ALIASES.items():
            if bare.startswith(key):
                expanded |= aliases | {"~" + alias[:6] for alias in aliases if len(alias) > 6}
    return expanded - words


def _match_column(words, column, expanded=None):
    """A header word said literally weighs three times one reached through an alias."""
    expanded = _expand(words) if expanded is None else expanded
    return 3 * len(column.words & words) + len(column.words & expanded)


def _periods(q, today):
    """Date ranges named in the question: months (with year), «este mes», «mes pasado», years, quarters, ISO months."""
    ranges = []
    for name, month in MONTHS.items():
        for found in re.finditer(rf"\b{name}(?:\s+(?:de|del)?\s*(\d{{4}}))?\b", q):
            year = int(found.group(1)) if found.group(1) else (today.year if month <= today.month else today.year - 1)
            ranges.append((date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1]),
                           f"{MONTH_NAMES[month]} {year}"))
    for found in re.finditer(r"\b(\d{4})-(\d{2})\b", q):
        year, month = int(found.group(1)), int(found.group(2))
        if 1 <= month <= 12:
            ranges.append((date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1]), f"{year}-{month:02d}"))
    if re.search(r"\beste mes\b|\bmes actual\b|\bel mes en curso\b", q):
        ranges.append((today.replace(day=1), today, f"{MONTH_NAMES[today.month]} {today.year} (hasta hoy)"))
    if re.search(r"\b(?:el )?mes pasado\b|\bmes anterior\b", q):
        last = today.replace(day=1) - timedelta(days=1)
        ranges.append((last.replace(day=1), last, f"{MONTH_NAMES[last.month]} {last.year}"))
    if re.search(r"\beste ano\b|\bano actual\b", q):
        ranges.append((date(today.year, 1, 1), today, f"{today.year} (hasta hoy)"))
    if re.search(r"\bhoy\b", q):
        ranges.append((today, today, f"hoy ({today:%Y-%m-%d})"))
    quarter = re.search(r"\b(?:q([1-4])|(primer|segundo|tercer|cuarto) trimestre)(?:\s+(?:de\s+|del\s+)?(\d{4}))?\b", q)
    if quarter:
        number = int(quarter.group(1)) if quarter.group(1) else ["primer", "segundo", "tercer", "cuarto"].index(quarter.group(2)) + 1
        year = int(quarter.group(3)) if quarter.group(3) else today.year
        end_month = 3 * number
        ranges.append((date(year, end_month - 2, 1), date(year, end_month, calendar.monthrange(year, end_month)[1]),
                       f"T{number} {year}"))
    if not ranges:
        for found in re.finditer(r"\b(?:en|del|de|ano|durante)\s+(20\d{2})\b", q):
            year = int(found.group(1))
            ranges.append((date(year, 1, 1), date(year, 12, 31), str(year)))
    return ranges


def _value_filters(table, q):
    """Text values the question names (a client, a warehouse, a currency…). A value is found by its full text or its
    core name, with plurals; the longest phrase wins, and a stretch of the question serves one column only, the one
    with fewer different values («grupo ejemplo» is a subsidiary before it is a client)."""
    filters, used, spans = [], set(), []
    tokens = set()
    for token in re.findall(r"[a-z0-9]+", q):  # «facturas» also looks up «factura»
        tokens |= {token, token[:-1] if token.endswith("s") else token, token[:-2] if token.endswith("es") else token}
    words = _words(q)
    currencies = {code for word, code in CURRENCY_WORDS.items() if word in words}
    texts = [i for i, column in enumerate(table.columns) if column.kind == "text" and len(table.distinct(i)) <= 50000]
    for index in sorted(texts, key=lambda i: len(table.distinct(i))):
        column = table.columns[index]
        best = None
        for token in tokens & table.phrases(index).keys():
            for pattern, phrase, value in table.phrases(index)[token]:
                found = re.search(pattern, q)
                if found and not any(found.start() < end and start < found.end() for start, end in spans):
                    if best is None or len(phrase) > len(best[1]):
                        best = (found.span(), phrase, {value})
                    elif phrase == best[1]:
                        best[2].add(value)
        if best:
            span, phrase, values = best
            spans.append(span)
            used.add(phrase)
            shown = " o ".join(sorted(values))
            filters.append((index, "in", {fold(value) for value in values}, f"`{column.name}` = {shown}"))
        elif currencies and column.words & {"moneda", "currency", "divisa"}:
            match = {value for value in table.distinct(index) if fold(value) in currencies}
            if match:
                filters.append((index, "in", {fold(value) for value in match}, f"`{column.name}` = {' o '.join(sorted(match))}"))
    # «la cuenta 120113», «el documento 300016»: a number right after the name of a numeric column.
    for word, number in re.findall(r"\b([a-z]{3,})\s+(?:no\.?\s+|numero\s+|#\s*)?(\d{3,})\b", q):
        word_set = _words(word)
        for index, column in enumerate(table.columns):
            if column.kind == "number" and column.words & (word_set | _expand(word_set)) and Decimal(number) in table.distinct(index):
                filters.append((index, "number", Decimal(number), f"`{column.name}` = {number}"))
                used.add(number)
                break
    return filters, used


def _default_measure(table, candidates):
    """Among tied numeric columns, the main amount: «total/monto/saldo/valor» first, then the one in USD."""
    def weight(i):
        words = table.columns[i].words
        return 2 * len(words & {"total", "monto", "saldo", "valor", "importe", "amount"}) + bool(words & {"usd"})
    ranked = sorted(candidates, key=lambda i: -weight(i))
    if ranked and weight(ranked[0]) > 0 and (len(ranked) == 1 or weight(ranked[1]) < weight(ranked[0])):
        return ranked[0]
    return None


def understand(question, tables, today=None):
    """DataQuery for a data question, a string asking the team to clarify, or None (not a data question).
    question should already have spoken numbers as digits (see spoken_numbers)."""
    today = today or date.today()
    q = fold(question).strip(" ¿?¡!.")
    if NOT_DATA.match(q):
        return None
    q = re.sub(r"\bcuentas? por cobrar\b", "cxc", q)
    q = re.sub(r"\bcuentas? por pagar\b", "cxp", q)
    # Column names with an operation word in them («costo promedio», «valor total») are not operations.
    rest = q
    for table in tables:
        for column in table.columns:
            phrase = " ".join(re.findall(r"[a-z0-9]+", fold(column.name)))
            if " " in phrase and phrase in rest:
                rest = rest.replace(phrase, " ")
    # «más de 180 días» is a column («mas de 180 dias usd»), not a comparison, when a header has that number.
    comparison = _COMPARISON.search(rest)
    if comparison and any(comparison.group(2) in column.words for table in tables for column in table.columns):
        comparison = None
    if comparison:
        rest = rest.replace(comparison.group(0), " ")
    operation = next((name for name, pattern in OPERATIONS if re.search(pattern, rest)), None)
    top_n = None
    top = re.search(r"\b(?:top|(?:los|las)\s+(?:\d{1,2}|tres|cinco|diez)\s+(?:mayores|principales|primer[oa]s|mejores))\s*(\d{1,2}|tres|cinco|diez)?", rest)
    if top:
        amount = top.group(1) or re.search(r"\d{1,2}|tres|cinco|diez", top.group(0)).group(0)
        top_n = {"tres": 3, "cinco": 5, "diez": 10}.get(amount) or int(amount)
        operation = operation if operation in ("count", "average") else "sum"
    grouping = re.search(r"\bpor\s+([a-z]+(?:\s+[a-z]+)?)", q)
    # «¿Qué cuentas por cobrar son las más urgentes?»: las de saldo más antiguo, por cliente (criterio del equipo, 22-10-2026).
    urgent = re.search(r"\b(?:mas urgentes?|urgentes?|prioritari\w*|mas atrasad\w*|mas vencid\w*|mayor riesgo)\b", q)
    if urgent:
        many = re.search(r"\b(\d{1,2}|tres|cinco|diez)\s+(?:\w+\s+){0,4}?(?:mas\s+)?(?:urgentes?|prioritari\w*|atrasad\w*|vencid\w*)", q)
        top_n = top_n or ({"tres": 3, "cinco": 5, "diez": 10}.get(many.group(1)) or int(many.group(1)) if many else 10)
        operation = "sum"
    implicit = operation is None and not urgent
    if implicit:
        operation = "sum"  # «ventas por mes», «cxc de Acme»: a total, if a file is named
    words = _words(q) - GENERIC
    group_words = _words(grouping.group(1)) if grouping else set()
    expanded = _expand(words)
    candidates = []
    for table in tables:
        filters, used = _value_filters(table, q)
        file_words = _words(Path(table.file).stem + " " + table.sheet) - GENERIC
        name_score = len(file_words & words) * 3 + len(file_words & expanded)
        free = words - _words(" ".join(used)) - group_words  # «por subsidiaria» is not the amount to add
        column_scores = [_match_column(free, column, expanded) for column in table.columns]
        score = name_score * 2 + sum(column_scores) + 6 * len(filters)
        # A value the question names («bodega centro») and the column it groups by decide the table first.
        strong = sum(" " in phrase or len(phrase) >= 6 for phrase in used)
        groups = not group_words or bool(group_words & {"me", "mes", "mensual"}) or any(
            column.kind == "text" and _match_column(group_words, column) > 0 for column in table.columns)
        candidates.append(((strong, groups, score), name_score, table, filters, column_scores))
    candidates.sort(key=lambda item: item[0], reverse=True)
    if not candidates or candidates[0][0][2] == 0:
        return None
    best = candidates[0]
    _, name_score, table, filters, scores = best
    literal = max((scores[i] for i, c in enumerate(table.columns) if c.kind == "number"), default=0) >= 6
    if implicit and not ((name_score or literal) and (grouping or filters or comparison or literal or _periods(q, today))):
        return None
    if len(candidates) > 1 and candidates[1][0] == best[0]:
        options = ", ".join(sorted({candidate[2].label for candidate in candidates if candidate[0] == best[0]}))
        return f"Esa pregunta coincide con varios archivos ({options}). ¿De cuál quieren el cálculo?"
    # Identifiers and codes are numbers, but adding them up means nothing.
    numeric = [i for i, column in enumerate(table.columns) if column.kind == "number"
               and not column.words & {"id", "codigo", "code", "numero", "number", "nit", "nrc", "telefono"}]
    texts = [i for i, column in enumerate(table.columns) if column.kind == "text"]
    if urgent:
        return _urgent_query(table, numeric, texts, filters, top_n)
    measure = None
    # «¿Cuántos tornillos hay?» when «tornillo» is a value and the file has a quantity column: sum the quantity.
    noun = re.search(r"\bcuant[oa]s\s+([a-z]+)", q)
    quantity = [i for i in numeric if table.columns[i].words & {"cantidad", "qty", "quantity", "existencia", "stock", "unidade", "disponible"}]
    if operation == "count" and noun and quantity and any(
            re.fullmatch(rf"{re.escape(phrase.split()[0])}(?:s|es)?", noun.group(1))
            for phrase in _value_filters(table, q)[1] if not phrase.isdigit()):
        operation, measure = "sum", quantity[0]
    elif operation != "count" or re.search(r"\b(?:monto|valor|importe|saldo)\b", q):
        ranked = sorted(numeric, key=lambda i: -scores[i])
        top_score = scores[ranked[0]] if ranked else 0
        tied = [i for i in ranked if scores[i] == top_score]
        if ranked and top_score > 0 and len(tied) == 1:
            measure = ranked[0]
        elif len(numeric) == 1:
            measure = numeric[0]
        else:
            # Two columns named with different words («monto y costo») is a real question; one word that fits
            # several headers («total» -> «total usd», «total moneda base») takes the main amount.
            named = [table.columns[i].words & words for i in tied] if top_score > 0 else []
            distinct_names = len({frozenset(found) for found in named}) > 1
            measure = None if distinct_names else _default_measure(table, tied if top_score > 0 else numeric)
            if measure is None and (operation != "count" or top_score > 0):
                names = ", ".join(f"«{table.columns[i].name}»" for i in (tied if top_score > 0 else numeric)) or "ninguna"
                return f"En {table.label} hay varias columnas posibles: {names}. ¿Cuál uso?"
    # Period on the date column.
    date_columns = [i for i, column in enumerate(table.columns) if column.kind == "date"]
    periods = _periods(q, today)
    if periods:
        if not date_columns:
            return f"{table.label} no tiene una columna de fecha para filtrar por periodo."
        date_column = max(date_columns, key=lambda i: scores[i])
        start, end, label = periods[0]
        filters.append((date_column, "between", (start, end), f"`{table.columns[date_column].name}` en {label}"))
    # Numeric comparisons and negatives on the measure (or the best numeric column named).
    target = measure if measure is not None else (max(numeric, key=lambda i: scores[i]) if numeric else None)
    if comparison and target is not None:
        greater = comparison.group(1).startswith(("mayor", "mas", "superior", "arriba"))
        limit = parse_number(comparison.group(2))
        filters.append((target, "gt" if greater else "lt", limit,
                        f"`{table.columns[target].name}` {'>' if greater else '<'} {money(limit)}"))
    if re.search(r"\bnegativ[oa]s?\b", q) and target is not None:
        filters.append((target, "lt", Decimal(0), f"`{table.columns[target].name}` < 0"))
    # Grouping: «por cliente», «por mes», top N.
    group_by, by_month = None, False
    if grouping:
        group_words = _words(grouping.group(1))
        if group_words & {"me", "mes", "mensual"} and date_columns:
            group_by, by_month = date_columns[0], True
        else:
            group_expanded = _expand(group_words)
            ranked = sorted(texts, key=lambda i: -_match_column(group_words, table.columns[i], group_expanded))
            if ranked and _match_column(group_words, table.columns[ranked[0]], group_expanded) > 0:
                group_by = ranked[0]
    if top_n and group_by is None:
        ranked = sorted(texts, key=lambda i: -scores[i])
        if ranked and scores[ranked[0]] > 0:
            group_by = ranked[0]
        else:
            return f"¿Por qué columna armo el top {top_n}? Columnas de texto en {table.label}: " + \
                   ", ".join(f"«{table.columns[i].name}»" for i in texts) + "."
    # «¿Cuántas facturas / cuántos clientes…?» counts distinct values of that column, not lines.
    count_distinct = None
    if operation == "count" and measure is None and noun and noun.group(1) not in ("filas", "registros", "lineas", "renglones"):
        noun_words = _words(noun.group(1))
        noun_expanded = _expand(noun_words)
        ranked = sorted(texts, key=lambda i: -_match_column(noun_words, table.columns[i], noun_expanded))
        if ranked and _match_column(noun_words, table.columns[ranked[0]], noun_expanded) > 0:
            count_distinct = ranked[0]
    return DataQuery(table, operation, measure, filters, group_by, by_month, top_n, count_distinct)


def _aging_rank(column):
    """«mas de 180 dias usd» -> (180, 1); «de 91 a 120 dias usd» -> (120, 0); not an aging bucket -> None."""
    name = fold(column.name)
    if not re.search(r"\bdias?\b", name):
        return None
    beyond = re.search(r"\bmas de (\d+)", name)
    if beyond:
        return int(beyond.group(1)), 1
    upto = re.search(r"\b\d+ a (\d+)\b", name)
    return (int(upto.group(1)), 0) if upto else None


def _urgent_query(table, numeric, texts, filters, top_n):
    """Top clients by the oldest aging bucket with a balance (> 0). Asks instead of guessing if the file has no
    aging buckets or no client column."""
    buckets = [(rank, i) for i in numeric if (rank := _aging_rank(table.columns[i]))]
    if not buckets:
        return (f"Para decir cuáles son las más urgentes uso la antigüedad del saldo, y {table.label} no tiene columnas "
                "por tramos de días. ¿Qué columna uso?")
    oldest = max(buckets)[1]
    clients = sorted(texts, key=lambda i: -_match_column({"cliente"}, table.columns[i]))
    if not clients or _match_column({"cliente"}, table.columns[clients[0]]) == 0:
        return f"{table.label} no tiene una columna de cliente para ordenar las más urgentes."
    name = table.columns[oldest].name
    filters = filters + [(oldest, "gt", Decimal(0), f"`{name}` > 0")]
    lead = f"Las más urgentes son las de saldo más antiguo, «{name}». "
    return DataQuery(table, "sum", oldest, filters, clients[0], False, top_n, None, lead)


def _matches(row, filters):
    for index, kind, value, _ in filters:
        cell = row[index]
        if cell is None:
            return False
        if kind == "in" and fold(cell) not in value:
            return False
        if kind == "number" and cell != value:
            return False
        if kind == "between" and not (value[0] <= cell <= value[1]):
            return False
        if kind == "gt" and not cell > value:
            return False
        if kind == "lt" and not cell < value:
            return False
    return True


OPERATION_LABELS = {"sum": "Total", "average": "Promedio", "max": "Máximo", "min": "Mínimo", "count": "Conteo"}


def _aggregate(operation, values):
    if operation == "count":
        return Decimal(len(values))
    if not values:
        return None
    if operation == "sum":
        return sum(values, Decimal(0))
    if operation == "average":
        return sum(values, Decimal(0)) / len(values)
    return max(values) if operation == "max" else min(values)


def said(value: Decimal, places=2) -> str:
    """Figure for the voice: no «.00» on whole amounts (SAPI would read «punto cero cero»)."""
    text = money(value, places)
    return text[:-(places + 1)] if text.endswith("." + "0" * places) else text


def _voice_key(key):
    """«2026-09 · USD» -> «septiembre 2026 en USD» for the voice."""
    key = re.sub(r"\b(\d{4})-(\d{2})\b", lambda m: f"{MONTH_NAMES.get(int(m.group(2)), m.group(2))} {m.group(1)}", key)
    return key.replace(" · ", " en ")


def run(query: DataQuery):
    """(spoken, markdown) with the exact result and how it was obtained."""
    table = query.table
    rows = [row for row in table.rows if _matches(row, query.filters)]
    measure_name = table.columns[query.measure].name if query.measure is not None else None
    nulls = sum(row[query.measure] is None for row in rows) if query.measure is not None else 0
    # Amounts in different currencies are never added, averaged or compared together. A column already in one
    # currency («total usd») or not money at all («días antigüedad») needs no split.
    currency = split_currency = None
    if query.measure is not None:
        measure_words = table.columns[query.measure].words
        monetary = any(word.startswith(MONEY_WORDS) for word in measure_words)
        currencies = [i for i, c in enumerate(table.columns) if c.kind == "text" and c.words & {"moneda", "currency", "divisa"}
                      and i != query.group_by and len({row[i] for row in rows if row[i]}) > 1]
        if monetary and not measure_words & CURRENCY_CODES and currencies:
            currency = max(currencies, key=lambda i: len(table.columns[i].words & measure_words))
            split_currency = "monedas"
        # Same with quantities: pieces, metres and kilos are never added together.
        units = [i for i, c in enumerate(table.columns) if c.kind == "text" and c.words & {"unidad", "unidade", "uom", "unit", "medida"}
                 and i != query.group_by and len({row[i] for row in rows if row[i]}) > 1]
        quantity = measure_words & {"cantidad", "qty", "quantity", "existencia", "stock", "disponible"}
        if not split_currency and quantity and units:
            currency, split_currency = units[0], "unidades de medida"
    source = Path(table.file).stem + ("" if table.sheet in ("CSV", "Hoja1", "Sheet1") else f", hoja {table.sheet}")

    def values_of(subset):
        if query.measure is None:
            if query.count_distinct is not None:
                return list({fold(row[query.count_distinct]) for row in subset if row[query.count_distinct]})
            return subset
        return [row[query.measure] for row in subset if row[query.measure] is not None]

    def shown(value, voice=False):
        if value is None:
            return "sin datos"
        if query.operation == "count":
            return integer(value)
        return said(value) if voice else money(value)

    counted = (f"«{table.columns[query.count_distinct].name}» distintos" if query.count_distinct is not None else "filas")
    what = OPERATION_LABELS[query.operation] + (f" de «{measure_name}»" if measure_name else f" de {counted}")
    scope = "; ".join(label for *_, label in query.filters) or "todas las filas"
    key_column = query.group_by
    if key_column is not None or split_currency:
        groups = {}
        for row in rows:
            parts = []
            if key_column is not None:
                key = row[key_column]
                if query.group_by_month and isinstance(key, date):
                    key = f"{key.year}-{key.month:02d}"
                parts.append(str(key) if key is not None else "(vacío)")
            if split_currency:
                parts.append(row[currency] or "(vacío)")
            groups.setdefault(" · ".join(parts), []).append(row)
        results = [(key, _aggregate(query.operation, values_of(subset)), len(subset)) for key, subset in groups.items()]
        results = [item for item in results if item[1] is not None]
        if query.group_by_month:
            results.sort(key=lambda item: item[0])
        else:
            results.sort(key=lambda item: (-item[1], item[0]))
        if query.top:
            # With several currencies the ranking is made inside each currency.
            kept, per_currency = [], {}
            for item in results:
                bucket = item[0].rsplit(" · ", 1)[-1] if split_currency else ""
                per_currency[bucket] = per_currency.get(bucket, 0) + 1
                if per_currency[bucket] <= query.top:
                    kept.append(item)
            results = sorted(kept, key=lambda item: (item[0].rsplit(" · ", 1)[-1], -item[1])) if split_currency else kept
        names = ["mes" if query.group_by_month else table.columns[key_column].name] if key_column is not None else []
        if split_currency:
            names.append(table.columns[currency].name)
        group_name = " · ".join(names)
        result_md = f"| {group_name} | {what} | Filas |\n|---|---|---|\n" + "\n".join(
            f"| {key} | {shown(value)} | {integer(count)} |" for key, value, count in results)
        if not results:
            spoken = f"No hay filas que cumplan esos criterios en {source}."
        elif len(results) <= 3:
            spoken = f"{what}, por {group_name.lower().replace(' · ', ' y ')}: " + "; ".join(
                f"{_voice_key(key)}, {shown(value, True)}" for key, value, _ in results) + "."
        else:
            first = results[0]
            spoken = (f"{what}, por {group_name.lower().replace(' · ', ' y ')}: {len(results)} resultados. "
                      f"{'El primero' if query.group_by_month else 'El mayor'} es {_voice_key(first[0])}, "
                      f"con {shown(first[1], True)}. La tabla completa está en el texto.")
    else:
        value = _aggregate(query.operation, values_of(rows))
        if value is None:
            spoken = f"No hay valores de «{measure_name}» en las filas que cumplen esos criterios."
        elif query.operation == "count":
            spoken = f"{what}: {shown(value, True)}, en {source}."
        else:
            spoken = (f"{what}: {shown(value, True)}. Con {integer(len(rows))} "
                      f"{'fila' if len(rows) == 1 else 'filas'} de {source}.")
        result_md = f"**{shown(value)}** — {what}"
    grouped = (", agrupado por mes" if query.group_by_month else
               f", agrupado por «{table.columns[key_column].name}»" if key_column is not None else "")
    notes = [f"- Archivo: `{table.file}`" + (f" · hoja `{table.sheet}`" if table.sheet != "CSV" else "")
             + f" · modificado {table.modified:%Y-%m-%d %H:%M}",
             f"- Operación: {what[0].lower() + what[1:]}{grouped}",
             f"- Filtros: {scope}",
             f"- Filas usadas: {integer(len(rows))} de {integer(len(table.rows))}"]
    if query.top:
        notes.append(f"- Se muestran los {query.top} mayores.")
    if nulls:
        notes.append(f"- {integer(nulls)} filas sin valor en «{measure_name}»: no se cuentan como cero.")
    if split_currency:
        notes.append(f"- Hay varias {split_currency}: cada una va por separado, sin sumarlas ni convertirlas.")
    if query.lead:
        spoken = query.lead + spoken
        notes.insert(0, f"- Criterio: {query.lead.strip()}")
    text = f"## Resultado\n\n{result_md}\n\n## Cómo se calculó\n\n" + "\n".join(notes) + \
           "\n\nCálculo exacto sobre el archivo; el modelo de lenguaje no interviene en las cifras."
    return spoken, text
