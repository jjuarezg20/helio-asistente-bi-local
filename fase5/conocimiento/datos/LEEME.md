# Carpeta de datos de Helio

Pongan aquí los Excel (`.xlsx`) y CSV con cifras que exportan las tareas programadas. Helio los lee en solo lectura
y calcula con aritmética decimal exacta; el modelo de lenguaje nunca produce estas cifras.

## Cómo preparar cada archivo

- **Una tabla por hoja**, con una fila de encabezados. Puede haber filas de título arriba; Helio toma como
  encabezado la primera fila con al menos dos textos.
- **Nombres de columna claros:** `Fecha`, `Cliente`, `Subsidiaria`, `Moneda`, `Documento`, `Monto`, `Costo`,
  `Cantidad`… Helio reconoce sinónimos en español e inglés (monto/importe/amount, cliente/customer, etc.).
- **Fechas como fecha de Excel** (no como texto), o en formato `2026-10-19` o `19/10/2026` (día/mes/año).
- **Una columna `Moneda`** si hay varias monedas: Helio nunca suma USD con GTQ; los muestra por separado.
- **Celdas vacías** se excluyen y se informan; nunca cuentan como cero.
- Las fórmulas se leen con el **último valor guardado** por Excel: guarden el archivo después de recalcular.
- **Power Query:** si la consulta no define el tipo de columna, Excel guarda montos y fechas como texto (la SUMA de
  Excel da 0). Helio los convierte igual, pero conviene agregar el paso «Tipo cambiado» (número decimal, fecha).
- Nombre del archivo descriptivo (`ventas_2026.xlsx`, `cxc_aging.csv`): Helio lo usa para saber de qué archivo
  hablan («ventas», «cxc»).
- Límites: 50 MB por archivo y 300,000 filas por hoja. Si se pasa, Helio avisa en lugar de dar un total parcial.

## Qué se le puede preguntar

- «¿Cuánto vendimos en septiembre?» · «Total de ventas de Acme este mes en dólares»
- «Promedio del monto por cliente» · «Top 5 clientes por monto» · «Ventas por mes»
- «¿Cuántas facturas hay en ventas?» · «Ventas mayores a 5,000» · «Monto máximo de ventas»
- «¿Cuánto es 15 % de 2,400?» · «Variación de 1,200 a 1,500» · «Margen con ingreso de 1000 y costo de 640»

Cada respuesta trae en el texto completo el archivo, la hoja, los filtros, las filas usadas y la fecha de
modificación del archivo (fecha de corte). Si la pregunta es ambigua, Helio pregunta qué columna o archivo usar.
