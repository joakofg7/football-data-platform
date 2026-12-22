# Football Data Platform

**Plataforma reproducible de datos de eventos para inteligencia futbolística.** Proyecto independiente de portfolio de Joaquín Ferraro Gutiérrez.

[English](README.md) · [Modelo de datos](docs/model.md) · [Guía Power BI](powerbi/README.md) · [Auditoría](snapshot/quality_report.json)

![Atribución a StatsBomb](assets/statsbomb-logo-compact.png)

Datos: [StatsBomb Open Data](https://github.com/hudl/open-data). No existe afiliación ni respaldo comercial.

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
- Configurado, pendiente de ejecutar en GitHub: CI y regeneración completa manual.
- Pendiente: actualización incremental entre revisiones/competiciones, monitorización persistente, despliegue Azure y el informe Power BI real; la documentación y las medidas iniciales están preparadas.
- Pendiente: integración en Framer cuando el proyecto esté más avanzado.

No se utilizan datos internos de ningún club ni una API privada. Se descargan archivos JSON publicados por el proveedor; no es una conexión en directo. Los archivos originales, la base de datos y los CSV detallados se excluyen del repositorio y deben regenerarse localmente.
