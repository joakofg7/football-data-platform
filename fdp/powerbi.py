"""Generate a private, local-data Power BI project (PBIP/PBIR/TMSL).

The authoring CLI scaffolds and validates the report syntax; Power BI Desktop
is required for the final import, DAX execution and rendered acceptance test.
No Azure, Fabric, or Power BI Service account is needed to build this bundle.
"""
from __future__ import annotations

import argparse
import collections
import contextlib
import csv
import hashlib
import json
import shutil
import sqlite3
import subprocess
import tempfile
from pathlib import Path

from . import platform
from .source import ROOT, digest

PROJECT = "FootballDataPlatform"
SCHEMA = "https://developer.microsoft.com/json-schemas/fabric/"
VIS_SCHEMA = SCHEMA + "item/report/definition/visualContainer/2.9.0/schema.json"
BG, PANEL, PANEL2, LINE = "#0B1518", "#132428", "#1A3035", "#294147"
TEXT, MUTED, GREEN, CYAN, AMBER = "#F2F7F1", "#B6C8C5", "#C0ED78", "#61C3C9", "#F2BB77"
FONT = "Segoe UI"

# Display name, CSV name, semantic data type, hidden.
def col(name, source, kind="string", hidden=False):
    return (name, source, kind, hidden)

def idcol(name, source):
    return col(name, source, "int64", True)

def metric(name, source, kind="int64"):
    return col(name, source, kind, True)

TABLES = {
    "Match": ("matches.csv", [
        idcol("Match ID","match_id"), col("Competition","competition"), col("Season","season"),
        col("Tournament","tournament"), col("Date","match_date","dateTime"),
        col("Stage","stage"), col("Fixture","fixture"), col("Stadium","stadium"),
        idcol("Home Team ID","home_team_id"), idcol("Away Team ID","away_team_id"),
        metric("Home Score","home_score"), metric("Away Score","away_score")]),
    "Team": ("teams.csv", [idcol("Team ID","team_id"), col("Selection","team_name")]),
    "Player": ("players.csv", [idcol("Player ID","player_id"), col("Player","player_label")]),
    "Team Match": ("team_match.csv", [
        idcol("Match ID","match_id"), idcol("Team ID","team_id"), idcol("Opponent Team ID","opponent_team_id"),
        col("Side","side",hidden=True), metric("Goals Scored","goals"), metric("Goals Allowed","goals_against"),
        metric("Events","events"), metric("Passes Attempted","passes_attempted"), metric("Passes Completed","passes_completed"),
        metric("Shots Attempted","shots"), metric("Expected Goals","xg","double"), metric("Shot Goals","shot_goals"),
        metric("Own Goals For","own_goals_for"), metric("Own Goals Against","own_goals_against"),
        metric("Pressures","pressures"), metric("Carries","carries")]),
    "Player Match": ("player_match.csv", [
        idcol("Match ID","match_id"), idcol("Team ID","team_id"), idcol("Player ID","player_id"),
        metric("Events","events"), metric("Passes Attempted","passes_attempted"),
        metric("Passes Completed","passes_completed"), metric("Shots Attempted","shots"),
        metric("Expected Goals","xg","double"), metric("Shot Goals","shot_goals"),
        metric("Pressures","pressures"), metric("Carries","carries")]),
    "Snapshot": ("snapshot.csv", [
        col("Status","status"), metric("Matches","matches"), metric("Source Events","events"),
        metric("Performance Events","performance_events"), metric("Shootout Events","shootout_events"),
        metric("Source Files","source_files"), metric("Passed","passed"), metric("Checks","total"),
        metric("Warnings","warnings"), col("Committed Run","run_id"), col("Verified UTC","verified_utc")]),
    "Quality": ("quality.csv", [
        col("Check","check"), col("Result","result"), col("Observed","observed"), col("Expected","expected")]),
    "Coverage": ("coverage.csv", [
        col("Competition","competition"), col("Season","season"), col("Revision","revision"),
        col("Matches","matches","int64"), col("Teams","teams","int64"),
        col("Events","events","int64"), col("Files","source_files","int64")]),
    "Pipeline Run": ("runs.csv", [
        col("Started UTC","started_utc"), col("Partition","partition"), col("Status","status"),
        col("Inserted","inserted","int64"), col("Updated","updated","int64"),
        col("Unchanged","unchanged","int64"), col("Removed","removed","int64"),
        col("Duration (s)","duration_seconds","double"), col("Run ID","run_id")]),
}

N = "#,0"
DEC = "#,0.00"
PCT = "0.0%"
def measure(name, expression, fmt=N, description=""):
    return {"name": name, "expression": expression, "formatString": fmt, "description": description}

MEASURES = {
    "Team Match": [
        measure("Matches in selection", "DISTINCTCOUNT('Team Match'[Match ID])"),
        measure("Selections", "DISTINCTCOUNT('Team Match'[Team ID])"),
        measure("Goals", "SUM('Team Match'[Goals Scored])", description="Final-match goals, including own goals for the benefiting team; excludes penalty shoot-outs."),
        measure("Goals conceded", "SUM('Team Match'[Goals Allowed])"),
        measure("Shots", "SUM('Team Match'[Shots Attempted])"),
        measure("xG", "SUM('Team Match'[Expected Goals])", DEC, "Sum of provider shot xG in periods 1–4, not a forecast."),
        measure("Goals per match", "DIVIDE([Goals], [Matches in selection])", DEC, "When multiple teams are selected this is the selected teams' goals per distinct match, not per team appearance."),
        measure("Team appearances", "COUNTROWS('Team Match')"),
        measure("Team xG per appearance", "DIVIDE([xG], [Team appearances])", DEC, "One row per team per match; no double-counted denominator."),
        measure("Team goals per appearance", "DIVIDE([Goals], [Team appearances])", DEC),
        measure("Team shot goals", "SUM('Team Match'[Shot Goals])"),
        measure("Shot goals minus xG", "[Team shot goals] - [xG]", DEC, "Excludes own goals for consistency with shot xG."),
        measure("Team passes", "SUM('Team Match'[Passes Attempted])"),
        measure("Team completed passes", "SUM('Team Match'[Passes Completed])"),
        measure("Pass completion", "DIVIDE([Team completed passes], [Team passes])", PCT, "Weighted by attempted passes; no mean of individual percentages."),
        measure("Team pressures", "SUM('Team Match'[Pressures])"),
    ],
    "Player Match": [
        measure("Players with events", "DISTINCTCOUNT('Player Match'[Player ID])"),
        measure("Player matches with events", "DISTINCTCOUNT('Player Match'[Match ID])", description="Distinct matches in selection; not minutes or official appearances."),
        measure("Player-match rows", "COUNTROWS('Player Match')"),
        measure("Player shots", "SUM('Player Match'[Shots Attempted])"),
        measure("Player xG", "SUM('Player Match'[Expected Goals])", DEC),
        measure("Player shot goals", "SUM('Player Match'[Shot Goals])"),
        measure("Player passes", "SUM('Player Match'[Passes Attempted])"),
        measure("Player completed passes", "SUM('Player Match'[Passes Completed])"),
        measure("Player pass completion", "DIVIDE([Player completed passes], [Player passes])", PCT),
        measure("Player pressures", "SUM('Player Match'[Pressures])"),
        measure("Player xG per recorded match", "DIVIDE([Player xG], [Player-match rows])", DEC,
                "Aggregated xG per player-match with at least one event, not per 90."),
    ],
    "Snapshot": [
        measure("Validated matches","MAX('Snapshot'[Matches])"),
        measure("Recorded source events","MAX('Snapshot'[Source Events])"),
        measure("Source file count","MAX('Snapshot'[Source Files])"),
        measure("Checks passed","MAX('Snapshot'[Passed])"),
        measure("Quality checks","DIVIDE([Checks passed],MAX('Snapshot'[Checks]))",PCT),
        measure("Quality gate",'FORMAT([Checks passed],"0") & "/" & FORMAT(MAX(\'Snapshot\'[Checks]),"0")',"General"),
        measure("Nonblocking warnings","MAX('Snapshot'[Warnings])"),
    ],
}

RELATIONSHIPS = [
    ("Team Match","Match ID","Match","Match ID"), ("Team Match","Team ID","Team","Team ID"),
    ("Player Match","Match ID","Match","Match ID"), ("Player Match","Team ID","Team","Team ID"),
    ("Player Match","Player ID","Player","Player ID"),
]

def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")

def write_csv(path, headers, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer=csv.writer(stream)
        writer.writerow(headers)
        writer.writerows(rows)

def export_data(warehouse_dir, data_dir):
    """Curated data at isolated warehouse run; verify the committed run and grain."""
    report=platform.status_report(warehouse_dir)
    q=report["current_quality"]
    if not q or q["status"]!="PASS" or not report["ledger_matches_committed_run"]:
        raise ValueError("A validated, reconciled incremental warehouse is required")
    generation=report["warehouse_last_committed_run"]
    summary=q["summary"]
    if not summary["matches"]:
        raise ValueError("Warehouse contains no matches")
    data_dir.mkdir(parents=True, exist_ok=False)
    uri=warehouse_dir.joinpath("warehouse.sqlite").resolve().as_uri()+"?mode=ro"
    with contextlib.closing(sqlite3.connect(uri, uri=True)) as db:
        db.execute("BEGIN")
        if db.execute("SELECT value FROM build_metadata WHERE key='last_committed_run'").fetchone()[0]!=generation:
            raise ValueError("Warehouse changed during export; retry when idle")
        queries={
            "Match": """SELECT m.match_id, m.competition, m.season, m.competition||' '||m.season,
                m.match_date,m.stage,h.team_name||' '||m.home_score||'–'||m.away_score||' '||a.team_name
                ||' · '||m.competition||' '||m.season||' · '||m.match_date,m.stadium,m.home_team_id,m.away_team_id,m.home_score,m.away_score
                FROM dim_match m JOIN dim_team h ON m.home_team_id=h.team_id JOIN dim_team a ON m.away_team_id=a.team_id
                ORDER BY m.match_date,m.match_id""",
            "Team": "SELECT team_id,team_name FROM dim_team ORDER BY team_name,team_id",
            "Player": """SELECT player_id, CASE WHEN COUNT(*) OVER (PARTITION BY player_name)>1
                THEN player_name||' ['||player_id||']' ELSE player_name END
                FROM dim_player ORDER BY player_name,player_id""",
            "Team Match": "SELECT "+",".join(c[1] for c in TABLES["Team Match"][1])+" FROM fact_team_match ORDER BY match_id,team_id",
            "Player Match": "SELECT "+",".join(c[1] for c in TABLES["Player Match"][1])+" FROM fact_player_match ORDER BY match_id,team_id,player_id",
        }
        for table,sql in queries.items():
            filename,cols=TABLES[table]
            write_csv(data_dir/filename,[c[1] for c in cols],db.execute(sql))
    write_csv(data_dir/"snapshot.csv",[c[1] for c in TABLES["Snapshot"][1]], [[q["status"],summary["matches"],summary["events"],
        summary["performance_events"],summary["shootout_events"],summary["source_files"],q["passed"],q["total"],
        len(q["warnings"]),generation,platform.now()]])
    write_csv(data_dir/"quality.csv",[c[1] for c in TABLES["Quality"][1]], [
        [a["id"],"PASS" if a["passed"] else "FAIL",str(a["observed"]),str(a["expected"])] for a in q["checks"]])
    # Warnings are separate from passed checks (never turn 29 checks into 30).
    write_csv(data_dir/"coverage.csv",[c[1] for c in TABLES["Coverage"][1]], [[p["competition"],p["season"],p["revision"],
        p["matches"],p["teams"],p["events"],p["source_files"]] for p in q["partitions"]])
    labels={p["partition_key"]: f"{p['competition']} {p['season']}" for p in q["partitions"]}
    write_csv(data_dir/"runs.csv",[c[1] for c in TABLES["Pipeline Run"][1]], [[r["started_utc"],labels.get(r["partition_key"],r["partition_key"]),
        r["status"],r["inserted"],r["updated"],r["unchanged"],r["removed"],r["duration_seconds"],r["run_id"]] for r in report["runs"]])
    after=platform.status_report(warehouse_dir)
    if after["warehouse_last_committed_run"]!=generation or not after["ledger_matches_committed_run"]:
        raise ValueError("Warehouse changed while building BI snapshot")
    evidence=validate_data(data_dir, summary)
    evidence.update({"source":"StatsBomb Open Data","warehouse_run_id":generation,
        "checks_passed":q["passed"],"checks_total":q["total"],"nonblocking_warnings":len(q["warnings"]),
        "warnings":q["warnings"],"files":[{"file":p.name,"bytes":p.stat().st_size,"sha256":digest(p)} for p in sorted(data_dir.glob("*.csv"))]})
    write_json(data_dir/"manifest.json",evidence)
    return evidence

def validate_data(data_dir, expected=None):
    rows={}
    for table,(file, columns) in TABLES.items():
        with (data_dir/file).open(encoding="utf-8-sig",newline="") as stream:
            reader=csv.DictReader(stream)
            if reader.fieldnames != [c[1] for c in columns]:
                raise ValueError(f"CSV header mismatch: {table}")
            rows[table]=list(reader)
    # Verify column typing and grain explicitly, using original source IDs.
    for table, records in rows.items():
        for row in records:
            for _,src,kind,_ in TABLES[table][1]:
                v=row[src]
                if v and kind=="int64": int(v)
                if v and kind=="double": float(v)
                if v and kind=="dateTime":
                    import datetime
                    datetime.date.fromisoformat(v)
    def unique(table,keys):
        values=[tuple(r[k] for k in keys) for r in rows[table]]
        if any("" in key for key in values) or len(values)!=len(set(values)):
            raise ValueError(f"Duplicate/blank grain in {table}")
        return set(values)
    match=unique("Match",["match_id"])
    team=unique("Team",["team_id"])
    player=unique("Player",["player_id"])
    unique("Player",["player_label"])
    unique("Team",["team_name"])
    teammatch=unique("Team Match",["match_id","team_id"])
    unique("Player Match",["match_id","team_id","player_id"])
    if any((m,) not in match or (t,) not in team for m,t in teammatch):
        raise ValueError("Team-match foreign key mismatch")
    if any((r["match_id"],r["team_id"]) not in teammatch or (r["player_id"],) not in player for r in rows["Player Match"]):
        raise ValueError("Player-match foreign key mismatch")
    if any(n!=2 for n in collections.Counter(m for m,t in teammatch).values()) or len(teammatch)!=2*len(match):
        raise ValueError("Two teams per match expected")
    def sumint(table,key): return sum(int(r[key]) for r in rows[table])
    def sumfloat(table,key): return sum(float(r[key]) for r in rows[table])
    metrics={"matches":len(match),"teams":len(team),"rostered_players":len(player),
             "team_match_rows":len(teammatch),"player_match_rows":len(rows["Player Match"]),
             "players_with_events":len({r["player_id"] for r in rows["Player Match"]}),
             "goals":sumint("Team Match","goals"),"shots":sumint("Team Match","shots"),
             "shot_goals":sumint("Team Match","shot_goals"),
             "xg":round(sumfloat("Team Match","xg"),6),
             "passes_attempted":sumint("Team Match","passes_attempted"),
             "passes_completed":sumint("Team Match","passes_completed"),
             "player_xg":round(sumfloat("Player Match","xg"),6)}
    metrics["pass_completion"]=metrics["passes_completed"]/metrics["passes_attempted"] if metrics["passes_attempted"] else None
    if sumint("Match","home_score")+sumint("Match","away_score")!=metrics["goals"]:
        raise ValueError("Match score reconciliation failed")
    if len(rows["Snapshot"])!=1 or int(rows["Snapshot"][0]["matches"])!=metrics["matches"]:
        raise ValueError("Snapshot grain/coverage mismatch")
    snap=rows["Snapshot"][0]
    if snap["status"]!="PASS" or len(rows["Quality"])!=int(snap["total"]) or sum(r["result"]=="PASS" for r in rows["Quality"])!=int(snap["passed"]):
        raise ValueError("Quality export mismatch")
    if sumint("Coverage","matches")!=metrics["matches"] or sumint("Coverage","events")!=int(snap["events"]):
        raise ValueError("Coverage reconciliation failed")
    if expected and any(metrics[k]!=expected[k] for k in ["matches","team_match_rows","player_match_rows","goals"]):
        raise ValueError("Analytical BI coverage differs from warehouse")
    metrics["source_events"]=int(snap["events"])
    metrics["source_files"]=int(snap["source_files"])
    return {"metrics":metrics,"row_counts":{table:len(rs) for table,rs in rows.items()}}

M_TYPES={"string":"type text","int64":"Int64.Type","double":"type number","dateTime":"type date"}
def m_quote(value):
    return '"'+value.replace('"','""')+'"'

def make_model(path):
    tables=[]
    for table,(filename,cols) in TABLES.items():
        types=", ".join("{"+m_quote(source)+", "+M_TYPES[typ]+"}" for _,source,typ,_ in cols)
        nullable=", ".join(m_quote(source) for _,source,typ,_ in cols if typ!="string")
        m=[
            "let",
            '    Raw = Csv.Document(File.Contents(DataFolder & "/" & '+m_quote(filename)+'), [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]),',
            "    Headers = Table.PromoteHeaders(Raw, [PromoteAllScalars=true]),",
            ('    Clean = Table.ReplaceValue(Headers, "", null, Replacer.ReplaceValue, {'+nullable+"}),") if nullable else "    Clean = Headers,",
            "    Typed = Table.TransformColumnTypes(Clean, {"+types+'}, "en-US")',
            "in",
            "    Typed",
        ]
        columns=[]
        for label,source,typ,hidden in cols:
            c={"name":label,"dataType":typ,"sourceColumn":source,"summarizeBy":"none","isHidden":hidden,
               "annotations":[{"name":"SummarizationSetBy","value":"User"}]}
            if typ=="int64": c["formatString"]=N
            elif typ=="double": c["formatString"]=DEC
            elif typ=="dateTime": c["formatString"]="yyyy-MM-dd"
            columns.append(c)
        t={"name":table,"columns":columns,
           "partitions":[{"name":table,"mode":"import","source":{"type":"m","expression":m}}]}
        if table in MEASURES:t["measures"]=[m.copy() for m in MEASURES[table]]
        tables.append(t)
    relationships=[{"name":hashlib.sha256("|".join(x).encode()).hexdigest()[:32],
        "fromTable":x[0],"fromColumn":x[1],"toTable":x[2],"toColumn":x[3],
        "fromCardinality":"many","toCardinality":"one","crossFilteringBehavior":"oneDirection","isActive":True}
        for x in RELATIONSHIPS]
    return {"name":PROJECT,"compatibilityLevel":1600,"model":{"culture":"en-US","sourceQueryCulture":"en-US",
        "defaultPowerBIDataSourceVersion":"powerBI_V3","dataAccessOptions":{"legacyRedirects":True,"returnErrorValuesAsNull":False},
        "tables":tables,"relationships":relationships,
        "expressions":[{"name":"DataFolder","kind":"m","expression":m_quote(str(path))+' meta [IsParameterQuery=true, Type="Text", IsParameterQueryRequired=true]',
                        "annotations":[{"name":"PBI_ResultType","value":"Text"}]}],
        "annotations":[{"name":"PBI_QueryOrder","value":json.dumps(["DataFolder",*TABLES])},
                       {"name":"__PBI_TimeIntelligenceEnabled","value":"0"}]}}

# PBIR helpers. Keys and types checked via Microsoft CLI catalog/validator.
def lit(value):
    if isinstance(value,bool): v="true" if value else "false"
    elif isinstance(value,(int,float)): v=str(value)+"D"
    else: v="'"+str(value).replace("'","''")+"'"
    return {"expr":{"Literal":{"Value":v}}}

def color(hexcode):
    return {"solid":{"color":lit(hexcode)}}

def props(**kwargs):
    return {k: lit(v) if not isinstance(v,dict) else v for k,v in kwargs.items()}

def obj(values, selector=None):
    item={"properties":values}
    if selector: item["selector"]=selector
    return [item]

def column(table,name):
    return ("Column",table,name)
def meas(table,name):
    return ("Measure",table,name)
def field(ref):
    kind,table,name=ref
    return {kind:{"Expression":{"SourceRef":{"Entity":table}},"Property":name}}
def projection(ref, display=None):
    kind,table,name=ref
    p={"field":field(ref),"queryRef":f"{table}.{name}","nativeQueryRef":display or name}
    if kind=="Column":p["active"]=True
    return p

def query(roles,sort=None,direction="Descending"):
    result={"queryState":{role:{"projections":[projection(r) for r in refs]} for role,refs in roles.items()}}
    if sort:result["sortDefinition"]={"sort":[{"field":field(sort),"direction":direction}],"isDefaultSort":False}
    return result

def chrome(title=None,background=True):
    return {
        "title":obj(props(show=bool(title),**({"text":title,"fontColor":color(TEXT),"fontSize":13,"bold":True,"titleWrap":True,"fontFamily":FONT} if title else {}))),
        "background":obj(props(show=background,color=color(PANEL),transparency=0)),
        "border":obj(props(show=background,color=color(LINE),radius=8,width=1)),
    }

def id_for(*parts):
    return hashlib.sha256("|".join(parts).encode()).hexdigest()[:20]

class Page:
    WIDTH,HEIGHT=1440,900
    def __init__(self,name,description,note):
        self.name=name
        self.id=id_for(PROJECT,name)
        self.visuals=[]
        self.page={"$schema":SCHEMA+"item/report/definition/page/2.1.0/schema.json","name":self.id,
            "displayName":name,"displayOption":"FitToPage","height":self.HEIGHT,"width":self.WIDTH,
            "objects":{"background":obj(props(color=color(BG),transparency=0))}}
        self.text("header",24,14,1120,26,"FOOTBALL INTELLIGENCE  /  DATA PLATFORM",12,GREEN)
        self.text("title",24,42,1180,46,name,28,TEXT,True)
        self.text("subtitle",24,88,1392,28,description,14,MUTED)
        self.text("footer",24,860,1115,32,note,12,MUTED)
        self.image("source",1208,857,208,34)
    def add(self,key,kind,x,y,w,h,body):
        i=id_for(self.id,kind,key)
        pos={"x":x,"y":y,"width":w,"height":h,"z":len(self.visuals)*100,"tabOrder":len(self.visuals)*100}
        v={"$schema":VIS_SCHEMA,"name":i,"position":pos,"visual":{"visualType":kind,**body}}
        self.visuals.append(v)
        return v
    def text(self,key,x,y,w,h,content,size,ink,bold=False):
        self.add(key,"textbox",x,y,w,h,{"objects":{"general":obj({"paragraphs":[{"textRuns":[{"value":content,
            "textStyle":{"fontFamily":FONT,"fontSize":f"{size}px","fontWeight":"bold" if bold else "normal","color":ink}}],
            "horizontalTextAlignment":"left"}]})},"visualContainerObjects":{**chrome(background=False),
            "padding":obj(props(top=0,bottom=0,left=0,right=0))}})
    def image(self,key,x,y,w,h):
        self.add(key,"image",x,y,w,h,{"objects":{"general":obj({"imageUrl":{"expr":{"ResourcePackageItem":{
            "PackageName":"RegisteredResources","PackageType":1,"ItemName":"statsbomb-logo-compact.png"}}}})},
            "visualContainerObjects":chrome(background=False)})
    def slicer(self,key,x,w,ref):
        self.add(key,"slicer",x,126,w,76,{"query":query({"Values":[ref]}),"objects":{
            "data":obj(props(mode="Dropdown")),"header":obj(props(show=True,textSize=11,fontColor=color(MUTED),background=color(PANEL))),
            "items":obj(props(textSize=12,fontColor=color(TEXT),background=color(PANEL)))},
            "visualContainerObjects":chrome()})
    def card(self,key,x,y,w,ref,title=None):
        self.add(key,"cardVisual",x,y,w,110,{"query":query({"Data":[ref]}),"objects":{
            "value":obj(props(fontSize=28,bold=True,fontColor=color(GREEN),labelDisplayUnits="1"),{"id":"default"}),
            "label":obj(props(show=True,fontSize=11,fontColor=color(MUTED)),{"id":"default"}),
            "fillCustom":obj(props(show=True,fillColor=color(PANEL),transparency=0),{"id":"default"})},
            "visualContainerObjects":chrome(title)})
    def cards(self,refs,y=218):
        w=(1392-16*(len(refs)-1))//len(refs)
        for i,ref in enumerate(refs): self.card("kpi"+str(i),24+i*(w+16),y,w,ref)
    def chart(self,key,x,y,w,h,title,category,values,kind="clusteredBarChart",sort=None,direction="Descending"):
        axis=props(showAxisTitle=False,fontSize=10,labelColor=color(MUTED))
        self.add(key,kind,x,y,w,h,{"query":query({"Category":[category],"Y":values},sort or values[0],direction),
            "objects":{"categoryAxis":obj(axis),"valueAxis":obj(props(**{"showAxisTitle":False,"fontSize":10,"labelColor":color(MUTED),
                "gridlineShow":True,"gridlineColor":color(LINE),"labelDisplayUnits":0})),
                "legend":obj(props(show=len(values)>1,showTitle=False,labelColor=color(TEXT),fontSize=10))},
            "visualContainerObjects":chrome(title),"drillFilterOtherVisuals":True})
    def table(self,key,x,y,w,h,title,refs,sort=None,direction="Descending"):
        table_query=query({"Values":refs},sort,direction)
        # Flat tables do not have an active drill level.
        for projection in table_query["queryState"]["Values"]["projections"]:
            projection.pop("active",None)
        self.add(key,"tableEx",x,y,w,h,{"query":table_query,
            "objects":{
                "columnHeaders":obj(props(fontColor=color(GREEN),backColor=color(PANEL2),fontSize=11,bold=True,wordWrap=True)),
                "values":obj(props(fontColorPrimary=color(TEXT),fontColorSecondary=color(TEXT),backColorPrimary=color(PANEL),backColorSecondary=color(PANEL2),fontSize=10,wordWrap=False)),
                "grid":obj(props(gridHorizontal=True,gridHorizontalColor=color(LINE),gridVertical=False,rowPadding=5))},
            "visualContainerObjects":chrome(title),"drillFilterOtherVisuals":True})

def make_pages():
    C,M=column,meas
    tm=lambda s:M("Team Match",s)
    pm=lambda s:M("Player Match",s)
    sn=lambda s:M("Snapshot",s)
    p=Page("Competition overview","Compare scoring, chance creation and passing across historical international tournaments.",
        "StatsBomb Open Data  ·  Historical events only  ·  Performance excludes penalty shoot-outs.")
    p.slicer("tournament",24,450,C("Match","Tournament"))
    p.slicer("stage",490,450,C("Match","Stage"))
    p.slicer("selection",956,460,C("Team","Selection"))
    p.cards([tm("Matches in selection"),tm("Goals"),tm("xG"),tm("Shots"),tm("Pass completion")])
    p.chart("goalsxg",24,344,688,260,"Goals and expected goals by tournament",C("Match","Tournament"),[tm("Goals"),tm("xG")],"clusteredColumnChart")
    p.chart("stage",728,344,688,260,"Chance creation by stage",C("Match","Stage"),[tm("Shots")])
    p.table("teams",24,620,1392,224,"Selection performance",[
        C("Team","Selection"),tm("Matches in selection"),tm("Goals"),tm("xG"),tm("Shots"),tm("Team passes"),tm("Pass completion"),tm("Team pressures")],tm("Goals"))
    q=Page("Team performance","Explore team output with tournament, stage and selection filters.",
        "Per appearance = one team-match. Shot goals minus xG excludes own goals; no per-90 metrics.")
    q.slicer("selection",24,450,C("Team","Selection"))
    q.slicer("tournament",490,450,C("Match","Tournament"))
    q.slicer("stage",956,460,C("Match","Stage"))
    q.cards([tm("Team appearances"),tm("Team goals per appearance"),tm("Team xG per appearance"),tm("Shot goals minus xG"),tm("Pass completion")])
    q.chart("xg",24,344,688,260,"Shot quality & finishing by selection",C("Team","Selection"),[tm("Team shot goals"),tm("xG")])
    q.chart("pressure",728,344,688,260,"Pressures by selection",C("Team","Selection"),[tm("Team pressures")])
    q.table("matches",24,620,1392,224,"Match-by-match evidence",[
        C("Match","Fixture"),C("Team","Selection"),tm("Goals"),tm("Goals conceded"),tm("Shots"),tm("xG"),tm("Pass completion")],tm("xG"))
    r=Page("Player explorer","Compare players' recorded attacking, passing and pressure events. Filter before interpreting totals.",
        "Recorded matches with events ≠ minutes played or official appearances. Source: StatsBomb Open Data.")
    r.slicer("tournament",24,338,C("Match","Tournament"))
    r.slicer("selection",378,338,C("Team","Selection"))
    r.slicer("stage",732,338,C("Match","Stage"))
    r.slicer("player",1086,330,C("Player","Player"))
    r.cards([pm("Players with events"),pm("Player shots"),pm("Player xG"),pm("Player shot goals"),pm("Player pass completion")])
    r.chart("playerxg",24,344,688,260,"Player shot goals and xG",C("Player","Player"),[pm("Player shot goals"),pm("Player xG")],sort=pm("Player xG"))
    r.chart("pressures",728,344,688,260,"Player pressures",C("Player","Player"),[pm("Player pressures")])
    r.table("leaderboard",24,620,1392,224,"Player performance leaderboard (selected sample)",[
        C("Player","Player"),C("Team","Selection"),pm("Player matches with events"),pm("Player shots"),pm("Player xG"),
        pm("Player shot goals"),pm("Player pass completion"),pm("Player pressures")],pm("Player xG"))
    s=Page("Data operations","Audited local warehouse snapshot  ·  Source provenance, quality gates and execution ledger.",
        "Engineering figures are global, not football slicer-dependent. Warning details are in validation.json.")
    s.cards([sn("Validated matches"),sn("Recorded source events"),sn("Source file count"),sn("Quality gate"),sn("Nonblocking warnings")],126)
    s.table("coverage",24,252,1392,180,"Source coverage by pinned competition-season",[
        C("Coverage","Competition"),C("Coverage","Season"),C("Coverage","Matches"),C("Coverage","Teams"),
        C("Coverage","Events"),C("Coverage","Files"),C("Coverage","Revision")],C("Coverage","Season"),"Ascending")
    s.table("quality",24,448,684,396,"Quality gate · individual checks",[
        C("Quality","Check"),C("Quality","Result"),C("Quality","Observed"),C("Quality","Expected")],C("Quality","Check"),"Ascending")
    s.table("runs",724,448,692,396,"Pipeline executions · most recent first",[
        C("Pipeline Run","Started UTC"),C("Pipeline Run","Partition"),C("Pipeline Run","Status"),
        C("Pipeline Run","Inserted"),C("Pipeline Run","Updated"),C("Pipeline Run","Unchanged"),C("Pipeline Run","Removed"),
        C("Pipeline Run","Duration (s)")],C("Pipeline Run","Started UTC"))
    return [p,q,r,s]

def check_model_names(model):
    """Reject case-insensitive Tabular naming conflicts before exporting a PBIP."""
    def unique_names(items, scope):
        names = set()
        for item in items:
            key = item["name"].casefold()
            if key in names:
                raise ValueError(f"Duplicate name in {scope}: {item['name']}")
            names.add(key)
        return names
    tables = model["model"]["tables"]
    unique_names(tables, "model tables")
    all_measures = set()
    for table in tables:
        name = table["name"]
        columns = unique_names(table["columns"], f"{name} columns")
        measures = unique_names(table.get("measures", []), f"{name} measures")
        if columns & measures:
            raise ValueError(f"Measure/column name collision in {name}: {sorted(columns & measures)}")
        if all_measures & measures:
            raise ValueError(f"Duplicate measure name across model: {sorted(all_measures & measures)}")
        all_measures.update(measures)

def check_report(model,pages):
    check_model_names(model)
    tables={t["name"]:t for t in model["model"]["tables"]}
    cols={name:{c["name"] for c in t["columns"]} for name,t in tables.items()}
    measures={name:{m["name"] for m in t.get("measures",[])} for name,t in tables.items()}
    def check_field(f):
        kind,expr=next(iter(f.items()));t=expr["Expression"]["SourceRef"]["Entity"]
        if expr["Property"] not in (cols if kind=="Column" else measures)[t]:
            raise ValueError("Invalid visual binding")
    import re
    all_measures=set().union(*measures.values())
    for t in tables.values():
        for m in t.get("measures",[]):
            expr=m["expression"]
            for table,column_name in re.findall(r"'([^']+)'\[([^\]]+)\]",expr):
                if column_name not in cols.get(table,set()):
                    raise ValueError(f"Unknown DAX column: {table}[{column_name}]")
            bare=re.sub(r"'[^']+'\[[^\]]+\]","",expr)
            if any(name not in all_measures for name in re.findall(r"\[([^\]]+)\]",bare)):
                raise ValueError("Unknown DAX measure dependency")
    for rel in model["model"]["relationships"]:
        if rel["fromColumn"] not in cols[rel["fromTable"]] or rel["toColumn"] not in cols[rel["toTable"]]:
            raise ValueError("Invalid relationship")
    for p in pages:
        positions=[]
        visual_names=set()
        for v in p.visuals:
            if v["name"] in visual_names: raise ValueError(f"Duplicate visual ID: {p.name}")
            visual_names.add(v["name"])
            pos=v["position"];x,y,w,h=[pos[k] for k in ("x","y","width","height")]
            if x<0 or y<0 or x+w>p.WIDTH or y+h>p.HEIGHT: raise ValueError(f"Out-of-bounds visual: {p.name}")
            for a,b,c,d in positions:
                if x<a+c and x+w>a and y<b+d and y+h>b: raise ValueError(f"Overlapping visuals: {p.name}")
            positions.append((x,y,w,h))
            query=v["visual"].get("query",{})
            for state in query.get("queryState",{}).values():
                for pr in state["projections"]:check_field(pr["field"])
            for order in query.get("sortDefinition",{}).get("sort",[]):check_field(order["field"])
    return {"pages":len(pages),"visuals":sum(len(p.visuals) for p in pages),"tables":len(tables),"relationships":len(RELATIONSHIPS),
            "measures":sum(len(v) for v in measures.values()),"layout_and_bindings":"PASS","case_insensitive_model_names":"PASS","unique_visual_ids":"PASS"}

def theme():
    return {"name":"FootballIntelligence.json","dataColors":[GREEN,CYAN,AMBER,"#B39DDF","#799897","#E7797A"],
            "background":BG,"foreground":TEXT,"tableAccent":GREEN,"good":GREEN,"neutral":AMBER,"bad":"#E7797A",
            "textClasses":{"label":{"color":MUTED,"fontFace":FONT,"fontSize":11},"title":{"color":TEXT,"fontFace":FONT,"fontSize":13},
            "callout":{"color":GREEN,"fontFace":FONT,"fontSize":28},"header":{"color":TEXT,"fontFace":FONT,"fontSize":12}}}

def write_project(project, data_folder, cli):
    subprocess.run([cli,"scaffold",str(project),"--name",PROJECT,"--model-path",f"../{PROJECT}.SemanticModel",
                    "--page-name","Competition overview","--offline"],check=True,capture_output=True,text=True)
    report=project/(PROJECT+".Report")
    definition=report/"definition"
    pages_dir=definition/"pages"
    for p in pages_dir.iterdir():
        if p.is_dir():shutil.rmtree(p)
    pages=make_pages()
    write_json(pages_dir/"pages.json",{"$schema":SCHEMA+"item/report/definition/pagesMetadata/1.1.0/schema.json",
        "pageOrder":[p.id for p in pages],"activePageName":pages[0].id})
    for p in pages:
        write_json(pages_dir/p.id/"page.json",p.page)
        for v in p.visuals:
            write_json(pages_dir/p.id/"visuals"/v["name"]/"visual.json",v)
    r=json.loads((definition/"report.json").read_text())
    registered=report/"StaticResources/RegisteredResources"
    registered.mkdir(parents=True,exist_ok=True)
    write_json(registered/"FootballIntelligence.json",theme())
    shutil.copyfile(ROOT/"assets/statsbomb-logo-compact.png",registered/"statsbomb-logo-compact.png")
    r["themeCollection"]["customTheme"]={"name":"FootballIntelligence.json",
        "reportVersionAtImport":r["themeCollection"]["baseTheme"]["reportVersionAtImport"],"type":"RegisteredResources"}
    r["resourcePackages"].append({"name":"RegisteredResources","type":"RegisteredResources","items":[
        {"name":"FootballIntelligence.json","path":"FootballIntelligence.json","type":"CustomTheme"},
        {"name":"statsbomb-logo-compact.png","path":"statsbomb-logo-compact.png","type":"Image"}]})
    write_json(definition/"report.json",r)
    semantic=project/(PROJECT+".SemanticModel")
    write_json(semantic/"definition.pbism",{"version":"4.0","settings":{}})
    model=make_model(data_folder)
    write_json(semantic/"model.bim",model)
    evidence=check_report(model,pages)
    validation=subprocess.run([cli,"validate",str(project/(PROJECT+".pbip"))],capture_output=True,text=True)
    # CLI may return a structured result when validation fails; do not mark as passed.
    try: result=json.loads(validation.stdout)
    except ValueError: result={"stdout":validation.stdout,"stderr":validation.stderr}
    if isinstance(result.get("data"),dict):
        result["data"].pop("reportPath",None)
    write_json(project/"pbir_validation.json",result)
    if validation.returncode:
        raise RuntimeError("PBIR CLI validation failed: "+json.dumps(result,ensure_ascii=False)[:5000])
    evidence["author_cli_validation"]=result.get("data",result)
    return evidence

def build(source,out,cli):
    """Create a new bundle, never overwrite a user-edited Power BI project."""
    if out.exists():
        raise FileExistsError(f"Output already exists: {out}")
    out.parent.mkdir(parents=True,exist_ok=True)
    # Move only fully generated bundle into final destination.
    with tempfile.TemporaryDirectory(dir=out.parent,prefix=".powerbi-build-") as td:
        stage=Path(td)/"bundle"
        project=stage/"project"
        stage.mkdir()
        evidence=export_data(source,stage/"data")
        report_evidence=write_project(project,"__FDP_DATA_FOLDER__",cli)
        write_json(stage/"validation.json",{"data":evidence,"report":report_evidence,
            "limitations":["Power BI Desktop not available here; M/DAX import and native rendering not executed",
            "Local data only; no Azure or Power BI Service resources provisioned"]})
        shutil.copyfile(ROOT/"powerbi/prepare_local.py",stage/"prepare_local.py")
        shutil.copyfile(ROOT/"powerbi/Preparar.cmd",stage/"Preparar.cmd")
        shutil.copyfile(ROOT/"powerbi/LEEME.txt",stage/"LEEME.txt")
        stage.rename(out)
    return {"output":str(out),"report":report_evidence,"data":evidence["metrics"]}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--warehouse",type=Path,default=Path("output/platform"))
    parser.add_argument("--out",type=Path,default=Path("output/powerbi-local"))
    parser.add_argument("--author-cli",default="powerbi-report-author")
    args=parser.parse_args()
    print(json.dumps(build(args.warehouse,args.out,args.author_cli),ensure_ascii=False,indent=2))

if __name__=="__main__":
    main()
