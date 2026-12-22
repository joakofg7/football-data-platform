# Fase 4 — Power BI local

**Proyecto fuente PBIP generado y validado con el CLI oficial de Power BI, exportación real conciliada. V2 abierto y renderizado en Windows según las capturas del usuario. Pendiente revisar la corrección V3 de las tablas.** No hace falta Azure, Fabric ni una cuenta de Power BI Service.

El informe contiene cuatro páginas: Competition overview, Team performance, Player explorer y Data operations. Nueve tablas Import, cinco relaciones 1:N unidireccionales, 34 medidas y filtros nativos de torneo, fase, selección y jugador. El diseño en inglés mantiene los colores de Football Intelligence y la atribución StatsBomb.

- Descomprime el paquete completo privado en una carpeta local.
- Ejecuta Preparar.cmd (PowerShell de Windows; alternativa `python prepare_local.py`).
- Abre `project/FootballDataPlatform.pbip` y pulsa Actualizar. Si lo solicita la versión de Desktop, activa PBIP/PBIR en Opciones → Características de vista previa y reinicia.
- Contrasta 115 partidos, 289 goles, 2.769 tiros, 276,712512 xG y 83,10 % de acierto de pase ponderado. En Data operations: 422.561 eventos fuente, 234 ficheros, 29/29 controles y una advertencia no bloqueante.

El modelo conserva el grano partido-equipo y partido-jugador; no inventa minutos ni métricas por 90. Los datos detallados y el PBIP privado no se publican en GitHub. La arquitectura Azure sigue preparada y deshabilitada. No se ha generado un PBIX ni publicado el informe en ningún servicio.

La versión corregida resuelve el conflicto de nombres entre columna y medida detectado en la primera apertura en Desktop, y conserva el filtro de fase con identificador independiente. El generador comprueba ambos tipos de conflictos antes de exportar. Falta repetir la apertura y actualización en Windows.

[Guía técnica de reproducción](powerbi_local.md) · [Evidencia agregada](../snapshot/phase4/validation.json).

Las capturas de V2 muestran las cifras principales conciliadas. Las tablas de las tres vistas deportivas solo enseñaban columnas dimensionales; en V3 se han retirado los indicadores de jerarquía activa de las proyecciones de tablas planas. Comprueba en Desktop que ahora aparecen las medidas. No se ha comprobado el guardado PBIX ni la respuesta de los filtros desde este entorno.
