# Fase 2 — almacén incremental y operación

[English](operations.md) · [Monitor de ejecuciones](../snapshot/phase2/monitoring.html) · [Evidencia JSON](../snapshot/phase2/monitoring.json)

Se ha construido un almacén persistente local para dos competiciones históricas de StatsBomb Open Data: Mundial 2022 (64 partidos) y Eurocopa 2024 (51 partidos). Resultado de la ejecución: **115 partidos, 44 selecciones únicas, 422.561 eventos, 230 filas equipo-partido, 3.587 filas jugador-partido con eventos, 234 archivos fuente y 29/29 controles**. Una advertencia de coordenadas no bloqueante. 27 pruebas superadas localmente.

## Funcionamiento

- Cada competición-temporada es una partición identificada por sus IDs de fuente. Cada encuentro tiene una huella que combina metadatos de partido, SHA-256 de eventos y alineaciones, y versión de transformación.
- Se insertan los partidos nuevos y se sustituyen los modificados de forma transaccional. Los que conservan la huella no se reescriben. Las eliminaciones requieren autorización explícita (`--allow-removals`) y se limitan a esa partición.
- La auditoría verifica cobertura, integridad, duplicados, reconciliación de eventos, tiros, pases y marcadores. Un fallo revierte la operación, preservando el almacén anterior.
- El registro de operaciones conserva estado, hora UTC, duración por etapa, cambios detectados, controles y error. Se reconcilia con el identificador de ejecución confirmada del almacén.
- El monitor ES/EN generado es una instantánea, no un servicio en tiempo real; los filtros permiten explorar el historial por competición y estado.

## Ejecución local

```bash
python -m fdp.platform run --raw data/raw/world-cup
python -m fdp.platform run --raw data/raw/world-cup --offline
python -m fdp.platform run --config configs/euro-2024.json --raw data/raw/euro
python -m fdp.platform run --config configs/euro-2024.json --raw data/raw/euro --offline
python -m fdp.platform export
python -m fdp.monitor
```

Salida: `output/platform/warehouse.sqlite`, `operations.sqlite`, `monitoring.json`, `monitoring.html` y `bi/`. Abrir el HTML en el navegador para revisar operaciones. Los datos se descargan localmente y no se publican. El proceso de fase 1 se mantiene separado.

## Prueba e incidencia real

Se verificó la carga inicial de 64 encuentros; la recarga sin cambios de esos 64; la incorporación de 51 nuevos; una segunda recarga sin cambios; un fallo controlado ante una fuente ausente y la recuperación posterior. Además, las pruebas sintéticas cubren la sustitución, el control de eliminaciones, las colisiones y la reversión de errores.

El esquema estricto detectó un tiro con x=120,1, fuera del límite nominal de 120, y rechazó la carga de Eurocopa sin alterar el Mundial. Se adoptó una tolerancia explícita de 0,5 unidades únicamente para conservar coordenadas marginales, registrándolas como advertencia. No se recortan valores; desviaciones mayores bloquean la carga. Excluir esos puntos al dibujar el campo. La tolerancia es una decisión del proyecto, no una especificación del proveedor.

## CI y siguientes pasos

GitHub Actions prueba cada commit/PR y ejecuta la carga completa ante cambios en main o manualmente. Exporta únicamente el monitor agregado como artefacto. El runner es efímero: la persistencia incremental está comprobada dentro de la ejecución y localmente, no entre runners. El proceso sigue usando archivos históricos, no datos de partidos en directo.

Pendiente: estado durable, almacenamiento/identidad/ejecución en Azure y modelo/informe Power BI real; no se han aprovisionado recursos de pago. Consultar [documentación técnica](operations.md) para detalles de operación, límites y recuperación.
