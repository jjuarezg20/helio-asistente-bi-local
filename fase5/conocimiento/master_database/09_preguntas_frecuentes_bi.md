# Preguntas frecuentes

## FAQ-001 — ¿Qué cuenta como ventas netas?
**Fuente:** `ejemplo.md`, sección: datos de demostración  
**Fecha:** 2026-12-01
**Preguntas equivalentes:** ¿Cuánto vendimos según la base? | ¿Cómo se calculan las ventas?

[HECHO] **Respuesta:** Las facturas del periodo menos sus notas de crédito, por fecha de factura y sin mezclar monedas (KPI-001).

## FAQ-002 — ¿Una factura con margen 100 % es buena noticia?
**Fuente:** `ejemplo.md`, sección: datos de demostración  
**Fecha:** 2026-12-01

[HECHO] **Respuesta:** No necesariamente: casi siempre significa que falta el costo. Revísenla con la detección REGLA-D01 antes de tomarla como rentable.

## FAQ-003 — ¿En qué tramo del aging va una factura vencida hace 45 días?
**Fuente:** `ejemplo.md`, sección: datos de demostración  
**Fecha:** 2026-12-01

[HECHO] **Respuesta:** En el tramo de 31 a 60 días, medido desde su fecha de vencimiento hasta la fecha de corte (TERM-AGING).

## FAQ-004 — ¿Se pueden sumar ventas en monedas distintas?
**Fuente:** `ejemplo.md`, sección: datos de demostración  
**Fecha:** 2026-12-01

[HECHO] **Respuesta:** No sin convertirlas con un tipo de cambio documentado. Helio muestra los totales por moneda por separado (TERM-MARGEN, KPI-001).
