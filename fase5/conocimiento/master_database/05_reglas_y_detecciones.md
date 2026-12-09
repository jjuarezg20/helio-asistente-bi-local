# Reglas y detecciones

## REGLA-D01 — Factura con margen 100 %
**Fuente:** `ejemplo.md`, sección: datos de demostración  
**Fecha:** 2026-12-01

[HECHO] **Umbral o condición:** Una factura cuyo costo es cero o está vacío y su margen sale en 100 %.

[HECHO] **Interpretación:** Suele indicar un costo no registrado, no una venta excepcional. Se revisa antes de usar la factura en un análisis de rentabilidad.

## REGLA-D02 — Factura sin fecha de vencimiento
**Fuente:** `ejemplo.md`, sección: datos de demostración  
**Fecha:** 2026-12-01

[HECHO] **Umbral o condición:** Una factura por cobrar sin fecha de vencimiento.

[HECHO] **Interpretación:** No puede ubicarse en un tramo del aging; se reporta aparte.
