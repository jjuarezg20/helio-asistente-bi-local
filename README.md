# Helio · Asistente de BI local y por voz

> Asistente de escritorio para un equipo de Business Intelligence: responde por voz o texto **solo con la base de
> conocimiento del equipo**, calcula cifras exactas sobre sus Excel y CSV y funciona **sin Internet**, con un modelo
> de lenguaje pequeño en CPU.
>
> *Local, voice-enabled BI assistant (Spanish). Answers only from the team's knowledge base, computes exact figures
> from Excel/CSV files and runs fully offline on CPU with a small LLM.*

Lo construí para el equipo de BI de una empresa que trabaja con NetSuite. Esta versión pública es **anonimizada**:
la base de conocimiento y el CSV de `fase5/conocimiento/` son de una distribuidora ficticia («Comercial Ejemplo»)
y no contienen datos reales.

![Helio respondiendo una pregunta frecuente al instante, sin el modelo](docs/capturas/respuesta.png)

## Qué hace

- **Responde con la base, no con su memoria.** Lee fichas en Markdown (glosario, KPIs, reglas de detección, consultas,
  decisiones, preguntas frecuentes) y, si algo no está escrito, dice «No está en la base».
- **Cifras exactas sin el modelo.** Totales, promedios, conteos, top N, agrupaciones y porcentajes sobre `.xlsx` y `.csv`
  con aritmética `Decimal`; nunca mezcla monedas, informa celdas vacías y dice archivo, filtros, filas y fecha de corte.
- **Voz.** Reconocimiento con Vosk (español) y síntesis con las voces de Windows; subtítulos sincronizados con el audio.
- **Aprende del uso.** Lo que no pudo responder queda en «Por aprender»; el **modo cuestionario** le hace al equipo esas
  preguntas y guarda las respuestas para convertirlas en fichas. El equipo también puede marcar «Esto está mal».
- **Modos de conversación:** debate, abogado del diablo, socrático, decisión y creación de borradores con versiones.

## Capturas

Todas con la base de ejemplo; las respuestas son salidas reales del motor.

| Cálculo exacto sobre un CSV | Historial con fuentes enlazadas |
|---|---|
| ![Total por cliente con tabla y cómo se calculó](docs/capturas/calculo.png) | ![Historial con fichas citadas y «Esto está mal»](docs/capturas/historial.png) |
| **Ficha completa al abrir una fuente** | **Modo cuestionario** |
| ![Ficha REGLA-D01 en el panel lateral](docs/capturas/ficha.png) | ![Helio pregunta lo que necesita aprender](docs/capturas/cuestionario.png) |

## Arquitectura

```
Interfaz (HTML/CSS/JS en pywebview + WebView2)
        │  puente (web_app.py): sondeo de estado, acciones, archivos
        ▼
HelioApp (app.py) ── voz: Vosk (STT) · System.Speech (TTS) · nivel de salida (pycaw)
        │
        ▼
Motor (engine.py) ──► datos.py: cálculo exacto sobre Excel/CSV (Decimal)
        │          ──► significado.py: búsqueda por significado (bge-m3, llama.cpp --embedding)
        │          ──► llama-server local (Qwen2.5-1.5B Q4_K_M, 127.0.0.1, clave por arranque)
        ▼
Base de conocimiento (Markdown + CSV, solo lectura) · «Por aprender» · respuestas del cuestionario
```

### Orden de decisión del motor

Cada pregunta prueba primero los caminos **deterministas** y solo al final llega al modelo:

1. Comandos, cortesías, identidad y límites.
2. **Calculadora y datos** (`datos.py`): operaciones con números dichos y cálculos sobre los archivos.
3. **Catálogo** de la base («qué tienes en la base», «qué KPIs hay»).
4. **Cifras actuales sin archivo** («¿cuánto vendimos hoy?») → aviso fijo, nunca una cifra inventada.
5. **Lectura directa de una ficha**: pregunta frecuente (título o «preguntas equivalentes»), definición, ficha más cercana
   o explicación detallada. Responde en milisegundos y sin paráfrasis.
6. **Modelo** con las fichas relevantes y reglas de anclaje estrictas.

### Contra respuestas inventadas

Un modelo de 1,5B en CPU completa con conocimiento general, invierte respuestas de sí/no y copia cifras de ejemplo.
Por eso cada respuesta del modelo pasa por verificadores:

- **Cifras** (`_unsupported_figures`): todo porcentaje, monto, fecha o moneda debe aparecer en lo que recibió.
- **Respaldo** (`_support`): proporción de palabras presentes en las fichas y nombres propios inexistentes.
- **Negaciones falsas** («La base no define…» cuando la ficha sí lo dice) y frases de duda tratadas como «No está en la base».
- **Rescate parcial**: si el modelo no responde, se dicen solo oraciones respaldadas una por una, sin títulos, etiquetas ni
  frases fijas de la base.
- **Forma**: trato formal en plural, sin LaTeX, sin muletillas de asistente, sin bucles ni oraciones cortadas.

### Búsqueda

- **Palabras**: índice invertido con peso por rareza (IDF), raíces de 6 letras, bono de título, cobertura mínima y
  normalización de dictado y sinónimos del equipo (`sinonimos.csv`).
- **Significado**: vectores bge-m3 (Q4_K_M) en un servidor llama.cpp aparte; solo completa el tercer lugar o rescata una
  pregunta con similitud alta. Un filtro descarta preguntas fuera de tema que coinciden por una palabra suelta.
- **Memoria del tema**: continuaciones («¿y eso por qué?», «¿y qué detecta D2?») usan el tema anterior durante 5 minutos,
  solo en memoria.

## Cómo lo evalué

El motor se cambió siempre midiendo antes y después:

- **Pruebas unitarias**: 166 (`python -m unittest helio.test_app helio.test_engine helio.test_web_app helio.test_datos`).
- **Baterías de comprensión** sin modelo (términos, sinónimos, dictado, errores de escritura, preguntas fuera de tema,
  preguntas reales del equipo), **cobertura de preguntas frecuentes** y **continuaciones** de 2–3 turnos.
- **Preguntas reservadas**: redactadas antes de escribir las fichas y nunca copiadas como equivalentes, para medir
  generalización y no memorización.
- **Corridas con el modelo real** calificadas a mano, y comparación de modelos (1,5B, 3B y 7B: precisión frente a segundos
  por respuesta en CPU).

Las baterías usan la base privada del equipo, así que no se incluyen en esta versión.

## Ejecutar

Requisitos: Windows x64 y Python 3.14 x64. La instalación descarga ~1,6 GB (llama.cpp, Qwen2.5-1.5B, bge-m3, Vosk),
con versiones y SHA-256 fijados.

```powershell
.\Instalar-Helio.cmd          # crea .venv y runtime dentro de la carpeta, sin administrador
.\Iniciar-Helio.cmd           # abre Helio
.\Vista-previa-Helio.cmd      # solo la interfaz, sin modelo ni micrófono (F2 simula estados)
```

Pruébenlo con la base de ejemplo: «¿Qué cuenta como ventas netas?», «¿Qué es el aging?», «total de monto por cliente»,
«¿cuánto es 15 % de 2,400?», «qué tienes en la base», «modo cuestionario».

Más detalle: [README-local.md](README-local.md) (instalación, componentes y diagnóstico) e
[README-interfaz.md](README-interfaz.md) (diseño y uso de la interfaz).

## Estructura

```
helio/       motor, cálculo, búsqueda por significado, voz, puente con la interfaz y pruebas
ui/          index.html, styles.css, app.js (sin build ni dependencias)
assets/      logotipo y fuente Space Grotesk (OFL)
fase5/conocimiento/   base de EJEMPLO: fichas (master_database/), notas del equipo, sinónimos y datos/
setup_local.ps1       instalador con versiones y hashes fijados
```

## Tecnologías

Python 3.14 · llama.cpp · Qwen2.5-1.5B-Instruct (GGUF) · bge-m3 · Vosk · pywebview / WebView2 · Bottle ·
System.Speech (SAPI) · HTML/CSS/JavaScript sin dependencias.
