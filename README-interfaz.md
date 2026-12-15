# Interfaz de Helio · Asistente de BI

Abra `Helio.lnk` (o `Iniciar-Helio.cmd`) para usar el asistente, o `Vista-previa-Helio.cmd` para revisar la interfaz sin activar el modelo, el micrófono ni la voz. Cierre y vuelva a abrir una vista previa anterior para cargar los archivos actualizados.

## Layout

- Pantalla completa centrada en la silueta: un androide holográfico de partículas, de rostro amable, que mira, asiente y gesticula según lo que pasa (escucha, piensa, habla, error). No hay indicador de estado en texto: el estado se ve en la silueta, los subtítulos y el botón de voz.
- Debajo: saludo fijo «A su disposición, Equipo de BI.» (o subtítulos) y el botón de voz circular. Interrumpir aparece a su derecha solo mientras Helio piensa o habla (también con Esc).
- Abajo: barra de entrada de 680 px como máximo, con el interruptor «Voz activada» a su derecha.
- Encabezado: logo a la izquierda y el botón ⋮, que despliega Historial, Audio y Mis archivos.
- Pie: a la izquierda, solo un modo especial activo (debate, creación…), vacío en la conversación normal; a la derecha, el estado técnico (vista previa, preparación del motor o latencia) y el botón de energía.

## Conversación

- **Subtítulos.** La pregunta y la respuesta aparecen como texto centrado debajo de la silueta. Las respuestas breves se leen enteras. Las extensas muestran una vista previa de hasta tres líneas con «Ver completo» y permanecen disponibles hasta la siguiente petición. Las breves vuelven al saludo tras 8 s, salvo mientras se interactúa con los subtítulos.
- **Sincronía con la voz.** La interfaz muestra bloques de texto según una duración estimada por longitud y las pausas del nivel de salida. Al terminar de hablar, la vista previa vuelve al inicio de la respuesta.
- **Historial.** Drawer de 420 px desde la derecha con toda la sesión. Las respuestas con texto completo tienen un enlace para reabrirlo. Los IDs de fichas («REGLA-D09», «KPI-006»…) son enlaces que abren la ficha completa, y cada respuesta de Helio tiene «Esto está mal» para anotarla en Por aprender, con una nota opcional.
- **Texto completo.** «Ver completo» aparece si la respuesta supera tres líneas o trae un documento aparte. Abre el panel lateral de lectura con título, Copiar, Guardar en Mis archivos y cerrar. El contenido también se puede recuperar desde el Historial.
- **Paneles.** Se cierran con Esc, clic fuera o ×. Al abrirse, el escenario se desplaza a la izquierda en 250 ms lo justo para que la silueta y el indicador no queden tapados.
- **Esc.** Con un diálogo, el menú de energía o un panel abierto, lo cierra; si no, interrumpe (en pausa no hace nada).

## Energía (botón abajo a la derecha)

- **Pausar:** apaga el modelo local (libera unos 1,7 GB) y el micrófono y congela la silueta. el saludo dice «Helio en pausa.» y el botón de voz pasa a ▷ **Reanudar**. La conversación, el Historial, el modo y las versiones siguen en memoria; al reanudar, el modelo vuelve a cargar en unos segundos y, si estaba escuchando, vuelve a escuchar. No se puede pausar mientras Helio piensa o carga.
- **Reiniciar:** guarda el Historial (con sus textos completos), cierra Helio por completo y lo vuelve a abrir solo. Conocimiento, base maestra, resultados y ajustes nunca se pierden; sí se pierden el contexto interno del motor y las versiones de creación que no haya guardado.
- **Apagar:** cierra Helio.

## Mis archivos

- **Conocimiento** (`fase5/conocimiento/`): los cuatro archivos de fichas (proyectos, glosario, decisiones y referencias) donde se guarda lo que el equipo pide con «Helio, guarda esto…».
- **Base maestra** (`fase5/conocimiento/master_database/`): archivos de la base de NetSuite, con su número de bloques o filas. Helio la consulta en solo lectura y responde únicamente con ella y con Conocimiento.
- **Por aprender:** las preguntas que Helio no pudo responder y las respuestas marcadas con «Esto está mal» en el Historial, las más repetidas primero, con el motivo. «Abrir lista» abre `fase5/resultados/preguntas_sin_respuesta.csv` en Excel. Sirven para decidir qué fichas agregar (prompt en `fase5/chatgpt_netsuite/prompt_fichas_razonadas.txt`).
- **Datos** (`fase5/conocimiento/datos/`): Excel y CSV con cifras, con su fecha de actualización. Helio calcula sobre ellos totales, promedios, conteos y top N exactos, sin el modelo. Clic en un archivo lo abre; «Abrir carpeta» crea la carpeta si falta.
- **Resultados guardados** (`fase5/resultados/`): textos completos guardados con «Guardar en Mis archivos». Están fuera de `conocimiento/` y el motor no los lee. Cada sección tiene su botón «Abrir carpeta».

## Probar sin hablar (F2)

En la vista previa, pulse **F2**:

| Botón | Resultado esperado |
|---|---|
| Reposo / Escuchando / Pensando / Hablando / Error | Cambian la silueta y el botón de voz. **Nivel simulado** cambia su reacción. |
| Intercambio corto | Subtítulos del equipo y de Helio; se ve una oración a la vez, en blanco; a los 8 s vuelve el saludo. |
| Intercambio largo | Subtítulos por bloques. «Ver completo» abre el borrador en el panel lateral. El pie muestra «Modo creación · v1». Con Nivel simulado en 0 se prueba la sincronía por estimación. |
| Historial | Abre o cierra el drawer con todos los mensajes simulados. |
| Interrupción / Volver al estado real | Igual que antes. |

En vista previa, Guardar y Abrir carpeta muestran un aviso y no escriben ni abren nada.

