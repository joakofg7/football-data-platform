"""Generate a standalone, read-only HTML quality audit from the last local run."""
from __future__ import annotations
import base64, html
from pathlib import Path
from .source import read_json, ROOT

LABELS={
"fixture_coverage":"Cobertura de partidos","team_coverage":"Cobertura de selecciones","raw_file_coverage":"Archivos de origen completos","event_row_count":"Eventos reconciliados","event_counts_per_match":"Diferencias de eventos por encuentro","two_team_rows_per_match":"Partidos sin exactamente dos equipos","foreign_key_violations":"Infracciones de claves foráneas","sqlite_integrity":"Integridad de SQLite","event_id_duplicates":"IDs de evento duplicados","event_index_duplicates":"Índices de evento duplicados","event_player_without_roster":"Eventos de jugadores fuera de plantilla","missing_shot_xg":"Tiros sin xG","invalid_xg":"Valores de xG fuera de rango","missing_pass_completion":"Pases sin indicador de resultado","team_mart_rows":"Filas equipo-partido","team_mart_event_reconciliation":"Conciliación de eventos por equipo","team_mart_pass_reconciliation":"Conciliación de pases","team_mart_shot_reconciliation":"Conciliación de tiros","score_reconciliation":"Marcadores sin conciliar","player_mart_event_reconciliation":"Conciliación de eventos atribuidos a jugadores","pass_completed_bound":"Filas con más pases completos que intentados"}

def esc(v): return html.escape(str(v))
def fmt(v): return f"{v:,}".replace(",",".") if isinstance(v,int) else esc(v)

def render(report_file: Path, dest: Path):
    r=read_json(report_file); s=r["summary"]
    logo=base64.b64encode((ROOT/"assets/statsbomb-logo-compact.png").read_bytes()).decode()
    def metric(value,label,note=""):
        return f'<article class="metric"><strong>{fmt(value)}</strong><span>{esc(label)}</span><small>{esc(note)}</small></article>'
    stats="".join([metric(s["matches"],"Partidos","Mundial 2022"),metric(s["teams"],"Selecciones"),metric(s["events"],"Eventos","Incluidas las tandas"),metric(r["passed"],f"de {r['total']} controles","Auditoría SQL")])
    data_rows="".join(f'<tr><td>{esc(LABELS.get(c["id"],c["id"]))}</td><td>{fmt(c["observed"])}</td><td>{fmt(c["expected"])}</td><td><span class="pill {"ok" if c["passed"] else "bad"}">{"OK" if c["passed"] else "ERROR"}</span></td></tr>' for c in r["checks"])
    detail="".join([metric(s["source_files"],"Archivos JSON",f'{s["source_bytes"]/1e6:.1f} MB'.replace(".",",")),metric(s["analysis_events"],"Eventos: periodos 1–4"),metric(s["shootout_events"],"Eventos: tanda"),metric(s["team_match_rows"],"Filas equipo-partido"),metric(s["player_match_rows"],"Filas jugador-partido","Con eventos"),metric(s["players_in_rosters"],"Jugadores en plantilla",f'{s["unique_event_players"]} con eventos (1–4)')])
    status="VALIDADO" if r["status"]=="PASS" else "REVISAR"
    doc=f"""<!doctype html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Football Data Platform — auditoría</title>
<style>
:root{{color-scheme:dark;--bg:#0B1518;--surface:#14252a;--border:#2e494b;--green:#C0ED78;--text:#eef2ee;--muted:#aac0c0}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--text);font:15px/1.55 system-ui,-apple-system,sans-serif}}main{{max-width:1180px;margin:auto;padding:36px 22px 50px}}header{{padding:30px 0 24px;border-bottom:1px solid var(--border)}}.eyebrow{{font-size:12px;letter-spacing:1.6px;color:var(--green);font-weight:750}}h1{{font-size:clamp(34px,5vw,56px);line-height:1.05;letter-spacing:-.04em;margin:12px 0}}h2{{font-size:23px;margin:0 0 14px}}p{{color:var(--muted);max-width:850px;margin:10px 0}}.pill{{display:inline-flex;font-size:12px;font-weight:750;border:1px solid var(--border);border-radius:8px;padding:4px 10px}}.ok{{color:var(--green);background:#233b30}}.bad{{background:#492b2b;color:#ffadad}}.grid{{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin:20px 0}}.metric{{background:var(--surface);border:1px solid var(--border);border-radius:12px;padding:18px;min-width:0}}.metric strong{{display:block;font-size:clamp(25px,3vw,38px);letter-spacing:-.04em;line-height:1.15;color:var(--green);font-variant-numeric:tabular-nums}}.metric span{{display:block;margin:7px 0 2px;font-weight:650}}small{{color:var(--muted);font-size:12px}}section{{margin-top:22px;border:1px solid var(--border);border-radius:14px;background:#102024;padding:22px}}.flow{{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin:12px 0}}.flow article{{background:var(--surface);border:1px solid var(--border);border-radius:10px;padding:15px}}.flow b{{display:block;color:var(--green);margin-bottom:5px}}.details{{grid-template-columns:repeat(3,minmax(0,1fr));margin:0}}.tablewrap{{overflow-x:auto}}table{{border-collapse:collapse;width:100%;min-width:570px;text-align:left}}th,td{{padding:9px 10px;border-bottom:1px solid #253b3e;font-variant-numeric:tabular-nums}}th{{font-size:12px;color:var(--muted);text-transform:uppercase;letter-spacing:.04em}}td:nth-child(n+2){{text-align:right}}th:nth-child(n+2){{text-align:right}}.source{{display:flex;align-items:center;gap:14px;flex-wrap:wrap}}.source img{{width:125px;background:#fff;padding:6px;border-radius:6px}}code{{overflow-wrap:anywhere;color:var(--muted)}}a{{color:var(--green)}}footer{{margin-top:23px}}@media(max-width:720px){{main{{padding:18px 14px 35px}}.grid,.flow,.details{{grid-template-columns:repeat(2,minmax(0,1fr))}}section{{padding:15px}}}}@media(max-width:370px){{.grid,.flow,.details{{grid-template-columns:1fr}}}}
</style></head><body><main>
<header><div class="eyebrow">FOOTBALL INTELLIGENCE / DATA ENGINEERING</div><h1>Football Data Platform</h1><p>Auditoría de la primera ejecución histórica. Modelo relacional, trazabilidad y conciliación de datos de eventos.</p><span class="pill {'ok' if status=='VALIDADO' else 'bad'}">{status} · FASE 1</span></header>
<div class="grid">{stats}</div>
<section><h2>Arquitectura implementada</h2><div class="flow"><article><b>Origen</b>StatsBomb JSON<small><br>Revisión fijada</small></article><article><b>Bronze</b>Caché local<small><br>SHA-256 · reintentos</small></article><article><b>Silver</b>SQLite<small><br>Modelo relacional y validación</small></article><article><b>Gold</b>Vistas SQL / CSV<small><br>Tablas para importar en BI</small></article></div><p>Azure, actualización incremental persistente e informe Power BI: siguientes fases, sin despliegue realizado todavía.</p></section>
<section><h2>Cobertura del almacén</h2><div class="grid details">{detail}</div><p>Las tandas se conservan en el detalle, pero no se incluyen en las métricas de rendimiento. Las plantillas incluyen jugadores sin eventos.</p></section>
<section><h2>Controles de calidad</h2><p>Comparación de cada resultado observado con el esperado. Una comprobación fallida impide promover la nueva base SQLite.</p><div class="tablewrap"><table><thead><tr><th>Comprobación</th><th>Observado</th><th>Esperado</th><th>Estado</th></tr></thead><tbody>{data_rows}</tbody></table></div></section>
<footer><div class="source"><img src="data:image/png;base64,{logo}" alt="StatsBomb"><p>Fuente: <a href="https://github.com/hudl/open-data">StatsBomb Open Data</a>. Proyecto independiente, sin datos de clubes ni afiliación comercial.<br>Revisión: <code>{esc(r["source"]["revision"])}</code></p></div></footer>
</main></body></html>"""
    dest.parent.mkdir(parents=True,exist_ok=True)
    dest.write_text(doc,encoding="utf-8")

if __name__=="__main__":
    render(Path("output/quality_report.json"),Path("snapshot/audit_report.html"))
