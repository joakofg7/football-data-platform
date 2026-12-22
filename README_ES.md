# Football Data Platform

**Plataforma reproducible de datos de eventos para inteligencia futbolística.** Proyecto independiente de portfolio de Joaquín Ferraro Gutiérrez.

[English](README.md) · [Modelo de datos](docs/model.md) · [Guía Power BI](powerbi/README.md) · [Auditoría](snapshot/quality_report.json)

![Atribución a StatsBomb](assets/statsbomb-logo-compact.png)

Datos: [StatsBomb Open Data](https://github.com/hudl/open-data). No existe afiliación ni respaldo comercial.

## Fase 5 — demo analítica web

Panel bilingüe interactivo en HTML autónomo: cuatro vistas, filtros por torneo y fase, rendimiento de selecciones y rankings seleccionados de jugadores. Generado a partir del almacén conciliado. Solo publica resultados agregados, la evidencia global de calidad y la atribución StatsBomb. Sin datos detallados, licencias, cuentas ni servicios de pago.

[HTML de la demo](docs/index.html) · [Reproducción y publicación](docs/web_demo.md) · [Validación](snapshot/phase5/validation.json)

## Fase 4 — informe Power BI local

**V2 abierto en Power BI Desktop: cuatro páginas renderizadas, cifras principales confirmadas por capturas del usuario. Pendiente comprobar las tablas corregidas en V3.** Cuatro páginas en inglés con filtros nativos, nueve tablas Import, cinco relaciones unidireccionales, 34 medidas DAX y la identidad visual Football Intelligence. Exportación analítica real conciliada y definición PBIR validada por el CLI oficial. No necesita Azure ni Power BI Service.

[Guía de Power BI local](docs/powerbi_local_ES.md) · [Comandos de reproducción](docs/powerbi_local.md) · [Evidencia](snapshot/phase4/validation.json). El generador es público; las tablas privadas y el modelo con datos no se suben a GitHub.

## Fase 3 — persistencia privada y preparación Azure

**Implementada y validada localmente; sin desplegar recursos de Azure.** Cliente Blob REST, infraestructura Bicep, identidad OIDC restringida a main, automatización manual opt-in y consultas de Power BI. Generaciones inmutables, backups SQLite comprimidos, verificación SHA-256 y publicación condicional con ETag protegen el estado vigente.

[Arquitectura y despliegue](docs/cloud_ES.md) · [Guía técnica](docs/cloud.md) · [Evidencia local](snapshot/phase3/local_validation.json).

## Fase 2 — almacén incremental y monitorización

**Ejecutada localmente:** Mundial 2022 + Eurocopa 2024, 115 partidos, 44 selecciones únicas, 422.561 eventos, 234 archivos de origen, 29/29 controles y 27/27 pruebas. Una coordenada marginal produce una advertencia no bloqueante documentada. Las recargas no reescriben partidos sin cambios; se comprobó también el fallo controlado y la recuperación.

[Guía de operación](docs/operations_ES.md) · [Monitor ES/EN](snapshot/phase2/monitoring.html) · [Evidencia JSON](snapshot/phase2/monitoring.json) · [Pruebas](snapshot/phase2/test_results.txt).

La fase 2 dispone de automatización en GitHub Actions y persistencia local. Los runners de CI son efímeros. La fase 3 añade el protocolo de persistencia y el código de infraestructura; el despliegue real y Power BI siguen pendientes.

## Fase 1 — ejecutada y validada

Caso de estudio: Mundial masculino de 2022, con 64 encuentros, 32 selecciones, 234.637 eventos y 829 jugadores registrados en las convocatorias de la fuente (680 con al menos un evento en los periodos 1–4). Se conservan 106 eventos de tanda, pero se excluyen al calcular las métricas de rendimiento. Se han generado 128 filas equipo-partido y 1.996 filas jugador-partido con eventos.

**21/21 comprobaciones de calidad y 14/14 pruebas automatizadas superadas localmente.** Los resultados de la segunda ejecución coincidieron byte por byte en los CSV analíticos comprobados y en el informe de calidad.

### Flujo técnico

1. **Bronze:** descarga de 130 archivos JSON de una revisión fija de StatsBomb Open Data, registro de procedencia, integridad SHA-256, reintentos y caché reanudable.
2. **Silver:** Python transforma los registros a un modelo relacional SQLite con claves primarias y foráneas. Incluye equipos, jugadores, partidos, tipos de evento y plantilla por encuentro.
3. **Gold:** vistas SQL y CSV de equipo-partido, jugador-partido y eventos. Preparados para su posterior importación en Power BI.
4. **Calidad:** validación de cobertura, duplicados, integridad referencial, xG, pases y conciliación de goles (incluidos los goles en propia puerta).

### Ejecución

Requiere Python 3.11 o posterior (probado con 3.12), conexión inicial a internet y aproximadamente 500 MB libres. Sin dependencias externas ni credenciales.

```bash
python -m fdp run
python -m unittest discover -s tests -v
```

En PowerShell, después de generar los datos:

```powershell
$env:FDP_REAL_DATA="1"
python -m unittest discover -s tests -v
```

Para exportar solo las tablas agregadas y dimensiones: `python -m fdp run --skip-event-csv`. La base SQLite siempre conserva el detalle. `fetch`, `verify` y `build` también se pueden ejecutar por separado.

### Alcance y siguientes fases

- Implementado: fuente histórica, adquisición reanudable, transformación relacional, auditoría y exportación para BI.
- Fase 2 implementada localmente: actualización incremental entre revisiones/competiciones, monitorización y CI configurada.
- Fase 3 preparada localmente; Azure permanece sin desplegar. Fase 4: informe PBIP fuente generado, exportación y CLI validados; pendiente importación y renderizado en Desktop.
- Pendiente: integración en Framer cuando el proyecto esté más avanzado.

No se utilizan datos internos de ningún club ni una API privada. Se descargan archivos JSON publicados por el proveedor; no es una conexión en directo. Los archivos originales, la base de datos y los CSV detallados se excluyen del repositorio y deben regenerarse localmente.
