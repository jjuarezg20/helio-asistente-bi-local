"""Búsqueda por significado: vectores (embeddings) de las fichas con bge-m3 en un llama-server local aparte.

Complementa la búsqueda por palabras de engine.py, que sigue mandando: el significado solo propone una ficha más o
rescata preguntas redactadas con otras palabras («¿qué indicadores se dañan si mezclo monedas?» -> FAQ-032).
Cada ficha se vectoriza una vez y se guarda en data/vectores_<modelo>.json; si cambia su texto se recalcula solo
esa. Si el servidor no está o aún no termina, `buscar` devuelve [] y Helio busca solo por palabras, como antes.
"""
from __future__ import annotations

import hashlib
import http.client
import json
import math
import os
import re
import tempfile
import threading
from pathlib import Path

from .runtime import api_key

PUERTO = 8770
LOTE = 16


def texto_ficha(card):
    """Lo que se vectoriza de una ficha: ID, título y el comienzo del cuerpo sin etiquetas ni marcas."""
    cuerpo = re.sub(r"\[(?:HECHO|CÁLCULO|CALCULO|SUPUESTO|PENDIENTE|INFERENCIA)\]\s*|\*\*|`", "", card["body"])
    return f"{card['id']} — {card['topic']}\n{re.sub(r'\s+', ' ', cuerpo)[:1200]}"


def _normalizar(vector):
    norma = math.sqrt(sum(x * x for x in vector)) or 1.0
    return [x / norma for x in vector]


class Significado:
    def __init__(self, cache_path, host="127.0.0.1", port=PUERTO, timeout=30):
        self.cache_path = Path(cache_path)
        self.host, self.port, self.timeout = host, port, timeout
        self._lock = threading.Lock()
        self._vectores = {}          # huella del texto -> vector
        self._fichas = []            # [(id, huella)] de la última base indexada
        self._consultas = {}         # pregunta -> vector (las mismas se buscan varias veces por respuesta)
        self.listo = False
        self._cargar()

    # ---- almacenamiento -------------------------------------------------------------------------
    def _cargar(self):
        try:
            datos = json.loads(self.cache_path.read_text(encoding="utf-8"))
            self._vectores = {clave: vector for clave, vector in datos.get("vectores", {}).items()
                              if isinstance(vector, list)}
        except (OSError, ValueError):
            self._vectores = {}

    def _guardar(self):
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        contenido = json.dumps({"vectores": self._vectores}, separators=(",", ":"))
        handle, temporal = tempfile.mkstemp(dir=self.cache_path.parent, prefix=".vectores-", suffix=".json")
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as salida:
                salida.write(contenido)
            os.replace(temporal, self.cache_path)
        except OSError:
            try:
                os.unlink(temporal)
            except OSError:
                pass

    # ---- servidor de embeddings -----------------------------------------------------------------
    def _embeddings(self, textos):
        conexion = http.client.HTTPConnection(self.host, self.port, timeout=self.timeout)
        try:
            cuerpo = json.dumps({"input": textos}, ensure_ascii=False).encode("utf-8")
            encabezados = {"Content-Type": "application/json"}
            if api_key():
                encabezados["Authorization"] = "Bearer " + api_key()
            conexion.request("POST", "/v1/embeddings", cuerpo, encabezados)
            respuesta = conexion.getresponse()
            datos = respuesta.read(64 * 1024 * 1024)
            if respuesta.status != 200:
                raise OSError(f"embeddings HTTP {respuesta.status}")
            filas = sorted(json.loads(datos.decode("utf-8"))["data"], key=lambda d: d["index"])
            return [[round(x, 5) for x in _normalizar(fila["embedding"])] for fila in filas]
        finally:
            conexion.close()

    def disponible(self):
        conexion = http.client.HTTPConnection(self.host, self.port, timeout=2)
        try:
            conexion.request("GET", "/health")
            respuesta = conexion.getresponse()
            return respuesta.status == 200 and json.loads(respuesta.read(4096) or b"{}").get("status") == "ok"
        except (OSError, ValueError, http.client.HTTPException):
            return False
        finally:
            conexion.close()

    # ---- índice -----------------------------------------------------------------------------------
    def indexar(self, cards, cancelar=None):
        """Vectoriza las fichas que falten (FAQ primero) y guarda cada lote. Devuelve True si quedó completo."""
        fichas = []
        for card in cards:
            texto = texto_ficha(card)
            fichas.append((card["id"] or card["topic"], hashlib.sha1(texto.encode("utf-8")).hexdigest(), texto))
        with self._lock:
            self._fichas = [(card_id, huella) for card_id, huella, _ in fichas]
            faltan = [(huella, texto) for _, huella, texto in fichas if huella not in self._vectores]
        faltan.sort(key=lambda item: 0 if item[1].startswith("FAQ-") else 1)
        for i in range(0, len(faltan), LOTE):
            if cancelar and cancelar():
                return False
            lote = faltan[i:i + LOTE]
            try:
                vectores = self._embeddings([texto for _, texto in lote])
            except (OSError, ValueError, KeyError, http.client.HTTPException):
                return False
            with self._lock:
                for (huella, _), vector in zip(lote, vectores):
                    self._vectores[huella] = vector
                self._guardar()
        with self._lock:
            vigentes = {huella for _, huella in self._fichas}
            if set(self._vectores) - vigentes:
                self._vectores = {huella: v for huella, v in self._vectores.items() if huella in vigentes}
                self._guardar()
            self.listo = True
        return True

    def buscar(self, pregunta, k=10):
        """[(id de ficha, similitud)] de mayor a menor, o [] si no hay índice o servidor."""
        if not self.listo or not pregunta.strip():
            return []
        vector = self._consultas.get(pregunta)
        if vector is None:
            try:
                vector = self._embeddings([pregunta])[0]
            except (OSError, ValueError, KeyError, http.client.HTTPException):
                return []
            if len(self._consultas) > 64:
                self._consultas.clear()
            self._consultas[pregunta] = vector
        with self._lock:
            fichas = [(card_id, self._vectores.get(huella)) for card_id, huella in self._fichas]
        puntos = [(sum(a * b for a, b in zip(vector, v)), card_id) for card_id, v in fichas if v]
        puntos.sort(reverse=True)
        return [(card_id, round(similitud, 4)) for similitud, card_id in puntos[:k]]
