# Helio local para Windows

Asistente de escritorio que procesa texto y voz en esta computadora. Usa Python 3.14 con una interfaz HTML/CSS/JS en pywebview, reconocimiento de voz Vosk en español, síntesis con las voces de Windows o con Piper, y Qwen2.5 servido por llama.cpp en CPU. No necesita suscripción, clave API ni llamadas a servicios de pago. Internet se utiliza durante la instalación; el uso diario del asistente es local. La vista tkinter sigue disponible con `--legacy`.

Si Piper está instalado en `runtime/tts`, **⋮ → Audio → Voz del asistente** ofrece **Dave · Piper (español)**. Es una voz masculina en español de España. Helio carga la voz local al arrancar y la mantiene lista entre respuestas. Esc interrumpe el audio, y pausar Helio o desactivar la voz libera el proceso. Si Piper no puede generar el audio, Helio usa la voz automática de Windows.

Consulte [README-interfaz.md](README-interfaz.md) para revisar el diseño y probar los cuatro estados con F2, sin hablar.

## Instalar y abrir

1. Ejecute `Instalar-Helio.cmd` y espere a que termine. La primera instalación descarga aproximadamente **1.18 GB** de modelos y motor, más unos 20 MB de paquetes Python. Se recomiendan **3 GB libres** para trabajar con margen.
2. Abra el acceso directo `Helio.lnk` de esta carpeta o `Iniciar-Helio.vbs`. Si Windows bloquea ese lanzador, use `Iniciar-Helio.cmd`, que también permite ver errores.
3. La primera carga del modelo puede tardar; el rendimiento depende de su CPU. Este modelo pequeño favorece el consumo moderado de memoria, con menor capacidad que un servicio grande en la nube.

El instalador requiere **Windows x64 y Python 3.14 x64 con tkinter**, ya instalado. Crea `.venv` y `runtime` dentro del proyecto, sin administrador, sin modificar PATH ni instalar componentes globales. No cambie de lugar `.venv` después de crearla; si mueve el proyecto, vuelva a crear ese entorno con Python desde la nueva ubicación.

Instalación manual desde PowerShell, situado en esta carpeta:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\setup_local.ps1
```

Para seleccionar un Python existente:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\setup_local.ps1 -PythonPath 'C:\ruta\a\Python314\python.exe'
```

`ExecutionPolicy Bypass` solo corresponde a ese proceso. El script fija versiones, comprueba espacio libre, muestra progreso, reintenta descargas tres veces y verifica los archivos antes de publicarlos en sus ubicaciones finales. Puede ejecutarlo otra vez: conserva los componentes completos y repara los incompletos. Cierre Helio antes de reparar o reinstalar el motor.

## Componentes y fuentes verificadas

Versiones fijadas el 15 de octubre de 2026. Los tamaños de esta tabla son bytes publicados por el proveedor, no estimaciones del tamaño descomprimido.

| Componente | Archivo / versión | Descarga | Ubicación local |
|---|---|---:|---|
| [llama.cpp oficial](https://github.com/ggml-org/llama.cpp/releases/tag/b11669) | b11669, Windows CPU x64 | 19,537,886 bytes | `runtime/llama/llama-server.exe` y sus DLL |
| [Qwen oficial](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF) | Qwen2.5-1.5B-Instruct Q4_K_M | 1,117,320,736 bytes | `runtime/models/model.gguf` |
| [Vosk oficial](https://alphacephei.com/vosk/models) | vosk-model-small-es-0.42 | 39,817,833 bytes comprimidos | `runtime/vosk-model-small-es-0.42/` |
| [Vosk Python](https://pypi.org/project/vosk/0.3.45/) | 0.3.45 | 13,997,596 bytes, wheel Windows | `.venv/` |
| [sounddevice](https://pypi.org/project/sounddevice/0.5.6/) | 0.5.6 | 1,009,630 bytes, wheel Windows | `.venv/` |
| [CFFI](https://pypi.org/project/cffi/2.1.1/) | 2.1.1 | 187,949 bytes, wheel CPython 3.14 Windows | `.venv/` |

Descargas principales exactas:

- [llama-b11669-bin-win-cpu-x64.zip](https://github.com/ggml-org/llama.cpp/releases/download/b11669/llama-b11669-bin-win-cpu-x64.zip).
- [Qwen GGUF, revisión fija 91cad51170dc346986eccefdc2dd33a9da36ead9](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/91cad51170dc346986eccefdc2dd33a9da36ead9/qwen2.5-1.5b-instruct-q4_k_m.gguf).
- [Vosk español pequeño 0.42 ZIP](https://alphacephei.com/vosk/models/vosk-model-small-es-0.42.zip).

SHA256 publicados y comprobados antes de usar los archivos:

```text
llama.cpp ZIP: 37b3efcf962847ca869745fd4ccf7f5e7e8dacfeff9fa3523b4ca8cdc66d632b
Qwen GGUF:     6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e
```

El hash de llama.cpp proviene de sus [metadatos oficiales de release](https://api.github.com/repos/ggml-org/llama.cpp/releases/tags/b11669); el de Qwen es el SHA256 LFS de su repositorio oficial. Vosk no publica un SHA256 identificado para este ZIP: se comprueban HTTPS, tamaño y estructura del modelo, y se guardan hashes locales de lo extraído para detectar cambios posteriores. Esos hashes locales no equivalen a una firma del proveedor.

`requirements-local.txt` fija también las dependencias transitivas y hashes publicados en PyPI. `srt` se distribuye como código Python y se prepara localmente con setuptools; no necesita compilar C/C++.

## Datos y conexión local

Al abrir, espere a que se habilite **Escuchar** y púlselo. Hable y haga una pausa al terminar cada petición. No necesita decir el nombre antes de cada frase. El micrófono se pausa mientras el modelo piensa y habla, y después se reanuda. Use **Esc** para cortar la voz o diga «Helio, pausa» mientras está escuchando. En **Audio** puede elegir micrófono y voz y activar «Escuchar automáticamente al abrir Helio».

| Diga | Resultado |
|---|---|
| «Qué sabes de mí» | Consulta exclusivamente las fichas locales y cita el archivo. |
| «Aprende esto: prefiero reuniones por la mañana» | Guarda una ficha en el archivo correspondiente con respaldo del original. |
| «Modo debate», «abogado del diablo», «modo socrático», «modo decisión» | Cambia la forma de discutir una idea. Puede incluir el tema en la misma frase. |
| «Cierra la discusión» | Prepara una ficha de conclusión. «Guarda esto» confirma su escritura en decisiones.md. |
| «Modo creación: redacta un correo…» | Crea la primera versión y muestra el texto completo. |
| «Más corto», «más formal», «otra versión», «combina uno y tres» | Crea una nueva versión del borrador. |
| «Dámelo en texto» | Recupera el último contenido completo; el botón Copiar lo lleva al portapapeles. |
| «Guarda esta versión» | Guarda el contenido completo en proyectos.md con respaldo. |
| «Modo normal» / «Reinicia la conversación» | Sale del modo / borra el contexto de esta sesión sin borrar archivos. |

La conversación y las versiones no guardadas duran mientras la aplicación esté abierta. Solo los comandos explícitos de guardado escriben fichas. **Mis archivos** muestra los cuatro archivos de fichas de conocimiento y los resultados guardados desde Texto completo (`fase5/resultados/`, fuera de la memoria), cada grupo con su carpeta. Esta versión no busca en Internet, envía correos ni ejecuta el código generado.

- Configuración: `data/settings.json`.
- Conocimiento: archivos de `fase5/conocimiento/` y la base maestra `fase5/conocimiento/master_database/` (solo lectura). Helio responde únicamente con esa información: si no está, dice «No está en la base» sin consultar al modelo, y cita el ID de los bloques que usa. Conserve copias de respaldo.
- Registro de errores: si algo falla con Helio abierto, queda en `runtime/logs/helio.log` (se recorta solo). Los fallos al arrancar quedan en `runtime/logs/aplicacion.log`.
- Los servidores locales del modelo solo aceptan a Helio: cada arranque crea una clave nueva en `data/.clave_local`.
- Búsqueda por significado: Helio arranca un segundo servidor local (puerto 8770) con `runtime/models/embeddings/bge-m3-Q4_K_M.gguf` (417 MB) para entender preguntas redactadas con otras palabras. La primera vez vectoriza la base en segundo plano (~3 min) y lo guarda en `data/`. Si el archivo no está, Helio funciona igual, solo por palabras.
- Datos con cifras: Excel (`.xlsx`) y CSV en `fase5/conocimiento/datos/` (vea `LEEME.md` en esa carpeta). Los totales, promedios, conteos, top N y operaciones con números dichos («¿cuánto es 15 % de 2,400?») se calculan con aritmética decimal exacta en `helio/datos.py`, sin el modelo. Nunca suma monedas distintas; los vacíos no cuentan como cero; cada respuesta indica archivo, hoja, filtros, filas usadas y fecha del archivo.
- Registros: `runtime/logs/`.
- Respaldos previos a cada guardado: `data/knowledge_backups/`.
- Motor: `127.0.0.1:8766`, contexto de 4096 tokens y cuatro hilos de CPU por defecto. El servidor se usa en esta misma computadora.
- El modelo de reconocimiento instalado entiende español. Una voz de Windows disponible determina el timbre y acento de la lectura; este montaje no clona una voz cinematográfica.

Los archivos de conocimiento y la configuración son datos personales: consérvelos si elimina y reinstala los componentes de ejecución.

Validación en esta computadora: instalación y hashes correctos; reconocimiento de una frase sintetizada en español; consultas con fuente; escritura y respaldo en carpetas de prueba; estados de la ventana y respuestas reales del motor. La carga del motor tomó aproximadamente nueve segundos y las respuestas breves probadas entre diez y veintiocho segundos. No se grabó voz del usuario durante las pruebas. La redacción del modelo pequeño puede incumplir matices o formatos: revise los borradores antes de usarlos. El reconocimiento instalado es español; no ofrece detección bilingüe automática.

## Diagnóstico sin micrófono

Para comprobar instalación, hashes y dependencias sin Internet:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\setup_local.ps1 -DiagnosticsOnly
```

Para revisar el estado de la aplicación sin activar micrófono o voz:

```powershell
.\.venv\Scripts\python.exe -m helio --diagnostico
```

Para comprobar que la interfaz puede crearse sin abrir una conversación ni activar el motor o audio:

```powershell
.\.venv\Scripts\python.exe -m helio --smoke-test
```

Si una descarga falla, revise Internet/DNS/proxy y repita `Instalar-Helio.cmd`. Los `.part` incompletos no se utilizan como modelos y se reemplazan al reintentar. Si falta una DLL del motor, repita la instalación; si Windows identifica concretamente un runtime de Microsoft ausente, revise ese mensaje antes de instalar cualquier componente externo. Si no hay voz española o micrófono, revise las voces y permisos de micrófono de Windows; puede seguir usando la entrada escrita.

