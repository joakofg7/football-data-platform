"""Phase 2: incremental match-level loading, quality gate and observable run history."""
from __future__ import annotations
import argparse
import csv
import datetime as dt
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import time
import uuid
from .source import ROOT, CONFIG, atomic_json, digest, download, read_json, verify
from .build import event_row, insert_dim, name

SCHEMA_VERSION = "2"
LEDGER_SQL = """
CREATE TABLE IF NOT EXISTS pipeline_run(
    run_id TEXT PRIMARY KEY, partition_key TEXT NOT NULL, revision TEXT NOT NULL,
    started_utc TEXT NOT NULL, ended_utc TEXT,
    status TEXT NOT NULL CHECK(status IN ('RUNNING','SUCCEEDED','FAILED')),
    inserted INTEGER, updated INTEGER, unchanged INTEGER, removed INTEGER,
    duration_seconds REAL, acquisition_seconds REAL, load_seconds REAL, quality_seconds REAL,
    checks_passed INTEGER, checks_total INTEGER, error TEXT, quality_json TEXT
);
"""

def now():
    return dt.datetime.now(dt.timezone.utc).isoformat()

def partition_key(config):
    if not re.fullmatch(r"[a-f0-9]{40}", config["revision"]):
        raise ValueError("A full pinned 40-character Git commit SHA is required")
    if min(int(config["competition_id"]),int(config["season_id"]),int(config["expected_matches"]),int(config["expected_teams"]))<=0:
        raise ValueError("Invalid source partition configuration")
    return f"{int(config['competition_id'])}-{int(config['season_id'])}"

def ledger(out):
    out.mkdir(parents=True,exist_ok=True)
    db=sqlite3.connect(out/"operations.sqlite",timeout=60)
    db.row_factory=sqlite3.Row
    db.executescript(LEDGER_SQL)
    return db

def connect_warehouse(out):
    db=sqlite3.connect(out/"warehouse.sqlite",timeout=60)
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("PRAGMA journal_mode=WAL")
    # DDL in a single transaction on initialization; never silently upgrade Phase 1.
    existing=db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='build_metadata'").fetchone()
    if not existing:
        schema=(ROOT/"sql/schema.sql").read_text().replace("PRAGMA foreign_keys=ON;","")
        db.executescript("BEGIN IMMEDIATE;\n"+schema+"\n"+(ROOT/"sql/marts.sql").read_text()+
                         "\n"+(ROOT/"sql/incremental.sql").read_text()+
                         f"\nINSERT INTO build_metadata VALUES ('schema_version','{SCHEMA_VERSION}');\nCOMMIT;")
    else:
        version=db.execute("SELECT value FROM build_metadata WHERE key='schema_version'").fetchone()
        if version!=(SCHEMA_VERSION,):
            db.close()
            raise ValueError("Unsupported warehouse schema; use a new output directory")
    return db

def fingerprint(match,files):
    b=json.dumps({"schema":SCHEMA_VERSION,"match":match,"events":files["events"],"lineups":files["lineups"]},ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()
    return hashlib.sha256(b).hexdigest()

def delete_match(db,mid):
    for table in ("match_state","fact_event","bridge_match_player","bridge_match_team","dim_match"):
        db.execute(f"DELETE FROM {table} WHERE match_id=?",(mid,))

def load_match(db,m,lineups,events):
    mid=m["match_id"]
    home,away=m["home_team"],m["away_team"]
    for side,t in (("home",home),("away",away)):
        insert_dim(db,"dim_team",t[f"{side}_team_id"],t[f"{side}_team_name"])
    db.execute("INSERT INTO dim_match VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",(
        mid,m["competition"]["competition_name"],m["season"]["season_name"],m["match_date"],m.get("kick_off"),
        m["competition_stage"]["name"],home["home_team_id"],away["away_team_id"],m["home_score"],m["away_score"],
        name(m.get("stadium")),m.get("last_updated")))
    for side,t in (("home",home),("away",away)):
        db.execute("INSERT INTO bridge_match_team VALUES (?,?,?,?)",(mid,t[f"{side}_team_id"],side,m[f"{side}_score"]))
    if {t["team_id"] for t in lineups}!={home["home_team_id"],away["away_team_id"]} or len(lineups)!=2:
        raise ValueError(f"Incorrect lineup teams: match {mid}")
    roster_rows=0
    for lineup in lineups:
        for p in lineup["lineup"]:
            insert_dim(db,"dim_player",p["player_id"],p["player_name"])
            db.execute("INSERT INTO bridge_match_player VALUES (?,?,?,?)",(mid,lineup["team_id"],p["player_id"],p.get("jersey_number")))
            roster_rows+=1
    for e in events:
        insert_dim(db,"dim_event_type",e["type"]["id"],e["type"]["name"])
    db.executemany("INSERT INTO fact_event VALUES ("+",".join("?"*24)+")",(event_row(mid,e) for e in events))
    return roster_rows

def scalar(db,sql,args=()):
    return db.execute(sql,args).fetchone()[0]

def check_quality(db):
    checks=[]
    def add(key,observed,expected):
        checks.append({"id":key,"observed":observed,"expected":expected,"passed":observed==expected})
    def count(sql): return scalar(db,sql)
    partitions=[]
    # Coverage by competition-season, not global team count (national teams can repeat).
    for part,competition,season,expected_m,expected_t,revision in db.execute(
        "SELECT partition_key,competition_name,season_name,expected_matches,expected_teams,source_revision FROM partition_state ORDER BY partition_key"):
        q=lambda sql:scalar(db,sql,(part,))
        matches=q("SELECT COUNT(*) FROM match_state WHERE partition_key=?")
        teams=q("SELECT COUNT(DISTINCT b.team_id) FROM bridge_match_team b JOIN match_state s USING(match_id) WHERE s.partition_key=?")
        events=q("SELECT COALESCE(SUM(expected_events),0) FROM match_state WHERE partition_key=?")
        actual=q("SELECT COUNT(*) FROM fact_event e JOIN match_state s USING(match_id) WHERE s.partition_key=?")
        source_files=q("SELECT COUNT(*) FROM source_file WHERE substr(path,1,instr(path,'/')-1)=?")
        source_events=q("SELECT COALESCE(SUM(rows),0) FROM source_file WHERE substr(path,1,instr(path,'/')-1)=? AND path LIKE '%/events/%'")
        add(f"{part}/matches",matches,expected_m)
        add(f"{part}/teams",teams,expected_t)
        add(f"{part}/source_files",source_files,2+2*expected_m)
        add(f"{part}/source_event_rows",events,source_events)
        add(f"{part}/events",actual,events)
        partitions.append({"partition_key":part,"competition":competition,"season":season,"revision":revision,"matches":matches,"teams":teams,"events":actual,"source_files":source_files})
    add("foreign_keys",len(db.execute("PRAGMA foreign_key_check").fetchall()),0)
    add("sqlite_integrity",scalar(db,"PRAGMA integrity_check"),"ok")
    add("match_state_coverage",count("SELECT COUNT(*) FROM match_state"),count("SELECT COUNT(*) FROM dim_match"))
    add("events_by_match",count("""SELECT COUNT(*) FROM match_state s LEFT JOIN
        (SELECT match_id,COUNT(*) n FROM fact_event GROUP BY match_id) e USING(match_id)
        WHERE COALESCE(e.n,0)<>s.expected_events"""),0)
    add("roster_rows_by_match",count("""SELECT COUNT(*) FROM match_state s LEFT JOIN
        (SELECT match_id,COUNT(*) n FROM bridge_match_player GROUP BY match_id) r USING(match_id)
        WHERE COALESCE(r.n,0)<>s.expected_roster_rows"""),0)
    add("two_teams_per_match",count("""SELECT COUNT(*) FROM dim_match m LEFT JOIN
        (SELECT match_id,COUNT(*) n FROM bridge_match_team GROUP BY match_id) b USING(match_id) WHERE COALESCE(b.n,0)<>2"""),0)
    add("unique_event_ids",count("SELECT COUNT(*)-COUNT(DISTINCT event_id) FROM fact_event"),0)
    add("unique_event_indexes",count("SELECT COUNT(*) FROM (SELECT match_id,event_index FROM fact_event GROUP BY match_id,event_index HAVING COUNT(*)>1)"),0)
    add("missing_shot_xg",count("SELECT COUNT(*) FROM v_events WHERE event_type='Shot' AND shot_xg IS NULL"),0)
    add("invalid_xg",count("SELECT COUNT(*) FROM fact_event WHERE shot_xg<0 OR shot_xg>1"),0)
    add("missing_pass_completion",count("SELECT COUNT(*) FROM v_events WHERE event_type='Pass' AND pass_completed IS NULL"),0)
    add("team_mart_rows",count("SELECT COUNT(*) FROM fact_team_match"),2*count("SELECT COUNT(*) FROM dim_match"))
    add("team_event_reconciliation",count("SELECT COALESCE(SUM(events),0) FROM fact_team_match"),count("SELECT COUNT(*) FROM fact_event WHERE period<5"))
    add("team_pass_reconciliation",count("SELECT COALESCE(SUM(passes_attempted),0) FROM fact_team_match"),count("SELECT COUNT(*) FROM v_events WHERE period<5 AND event_type='Pass'"))
    add("team_shot_reconciliation",count("SELECT COALESCE(SUM(shots),0) FROM fact_team_match"),count("SELECT COUNT(*) FROM v_events WHERE period<5 AND event_type='Shot'"))
    add("score_reconciliation",count("SELECT COUNT(*) FROM fact_team_match WHERE goals<>shot_goals+own_goals_for"),0)
    add("player_event_reconciliation",count("SELECT COALESCE(SUM(events),0) FROM fact_player_match"),count("SELECT COUNT(*) FROM fact_event WHERE period<5 AND player_id IS NOT NULL"))
    add("pass_completion_bounds",count("SELECT COUNT(*) FROM fact_team_match WHERE passes_completed>passes_attempted"),0)
    # Tolerance is an explicit pipeline policy, not the provider's pitch definition.
    add("coordinate_tolerance",count("""SELECT COUNT(*) FROM fact_event WHERE
        (x IS NULL)<>(y IS NULL) OR (end_x IS NULL)<>(end_y IS NULL) OR
        x < -0.5 OR x > 120.5 OR y < -0.5 OR y > 80.5 OR
        end_x < -0.5 OR end_x > 120.5 OR end_y < -0.5 OR end_y > 80.5"""),0)
    marginal=count("""SELECT COUNT(*) FROM fact_event WHERE x<0 OR x>120 OR y<0 OR y>80
                    OR end_x<0 OR end_x>120 OR end_y<0 OR end_y>80""")
    warnings=[{"id":"coordinates_outside_nominal_pitch","affected_events":marginal,
        "action":"Original coordinates preserved; exclude out-of-field points in pitch maps."}] if marginal else []
    summary={
        "partitions":len(partitions),"matches":count("SELECT COUNT(*) FROM dim_match"),
        "unique_teams":count("SELECT COUNT(DISTINCT team_id) FROM bridge_match_team"),
        "unique_rostered_players":count("SELECT COUNT(DISTINCT player_id) FROM bridge_match_player"),
        "events":count("SELECT COUNT(*) FROM fact_event"),
        "performance_events":count("SELECT COUNT(*) FROM fact_event WHERE period<5"),
        "shootout_events":count("SELECT COUNT(*) FROM fact_event WHERE period=5"),
        "team_match_rows":count("SELECT COUNT(*) FROM fact_team_match"),
        "player_match_rows":count("SELECT COUNT(*) FROM fact_player_match"),
        "goals":count("SELECT COALESCE(SUM(goals),0) FROM fact_team_match"),
        "source_files":count("SELECT COUNT(*) FROM source_file"),"marginal_coordinate_events":marginal}
    return {"summary":summary,"partitions":partitions,"checks":checks,"passed":sum(x["passed"] for x in checks),
            "total":len(checks),"warnings":warnings,"status":"PASS" if all(x["passed"] for x in checks) else "FAIL"}

class QualityFailure(RuntimeError):
    def __init__(self,report):
        self.report=report
        super().__init__("Quality gate failed: "+", ".join(x["id"] for x in report["checks"] if not x["passed"]))

def sync(db, raw, config, manifest, run_id, allow_removals):
    part=partition_key(config)
    records={r["path"]:r for r in manifest["files"]}
    matches=read_json(raw/"matches.json")
    mids={m["match_id"] for m in matches}
    if len(matches)!=config["expected_matches"] or len(mids)!=len(matches):
        raise ValueError("Fixture coverage or uniqueness failed")
    if any((m["competition"]["competition_id"],m["season"]["season_id"])!=(config["competition_id"],config["season_id"]) for m in matches):
        raise ValueError("Match outside declared competition-season")
    db.execute("BEGIN IMMEDIATE")
    old={mid:fp for mid,fp in db.execute("SELECT match_id,fingerprint FROM match_state WHERE partition_key=?",(part,))}
    removed=set(old)-mids
    if removed and not allow_removals:
        raise ValueError("Source removed matches; review source and rerun with --allow-removals to permit scoped deletion.")
    db.execute("""INSERT INTO partition_state VALUES (?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(partition_key) DO UPDATE SET competition_name=excluded.competition_name,season_name=excluded.season_name,
        source_revision=excluded.source_revision,expected_matches=excluded.expected_matches,expected_teams=excluded.expected_teams,
        manifest_sha256=excluded.manifest_sha256,last_run_id=excluded.last_run_id""",
        (part,config["competition_id"],config["season_id"],config["competition_name"],config["season"],config["revision"],
         config["expected_matches"],config["expected_teams"],digest(raw/"manifest.json"),run_id))
    counts={"inserted":0,"updated":0,"unchanged":0,"removed":len(removed)}
    for mid in sorted(removed): delete_match(db,mid)
    for m in sorted(matches,key=lambda m:(m["match_date"],m["match_id"])):
        mid=m["match_id"]
        ev,lu=f"events/{mid}.json",f"lineups/{mid}.json"
        fp=fingerprint(m,{"events":records[ev]["sha256"],"lineups":records[lu]["sha256"]})
        if old.get(mid)==fp:
            counts["unchanged"]+=1
            continue  # no event parsing and no rewriting unchanged match facts
        if mid in old:
            delete_match(db,mid)
            counts["updated"]+=1
        else:
            if db.execute("SELECT 1 FROM match_state WHERE match_id=?",(mid,)).fetchone():
                raise ValueError(f"Match {mid} already belongs to another partition.")
            counts["inserted"]+=1
        events,lineups=read_json(raw/ev),read_json(raw/lu)
        if len(events)!=records[ev]["rows"] or len(lineups)!=records[lu]["rows"]:
            raise ValueError(f"Manifest row counts differ: {mid}")
        n=load_match(db,m,lineups,events)
        db.execute("INSERT INTO match_state VALUES (?,?,?,?,?,?)",(mid,part,fp,len(events),n,run_id))
    db.execute("DELETE FROM source_file WHERE substr(path,1,instr(path,'/')-1)=?",(part,))
    db.executemany("INSERT INTO source_file VALUES (?,?,?,?,?,?)",
        [(f"{part}/{r['path']}",r["url"],r["sha256"],r["bytes"],r["rows"],r["retrieved_at_utc"]) for r in manifest["files"]])
    # Stale dimensions are removed only if no remaining match/roster/event references them.
    db.execute("DELETE FROM dim_player WHERE player_id NOT IN (SELECT player_id FROM bridge_match_player)")
    db.execute("DELETE FROM dim_event_type WHERE event_type_id NOT IN (SELECT DISTINCT event_type_id FROM fact_event)")
    db.execute("""DELETE FROM dim_team WHERE team_id NOT IN (SELECT team_id FROM bridge_match_team)
        AND team_id NOT IN (SELECT DISTINCT possession_team_id FROM fact_event WHERE possession_team_id IS NOT NULL)""")
    db.execute("INSERT INTO build_metadata VALUES ('last_committed_run',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(run_id,))
    return counts

def status_report(out):
    with ledger(out) as log:
        cols="run_id,partition_key,revision,started_utc,ended_utc,status,inserted,updated,unchanged,removed,duration_seconds,acquisition_seconds,load_seconds,quality_seconds,checks_passed,checks_total,error"
        runs=[dict(row) for row in log.execute("SELECT "+cols+" FROM pipeline_run ORDER BY started_utc DESC")]
    warehouse=out/"warehouse.sqlite"
    current=None
    last=None
    if warehouse.exists():
        with sqlite3.connect(warehouse) as db:
            db.execute("BEGIN")
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='partition_state'").fetchone():
                row=db.execute("SELECT value FROM build_metadata WHERE key='last_committed_run'").fetchone()
                last=row[0] if row else None
                if last: current=check_quality(db)
    successful=next((x for x in runs if x["run_id"]==last and x["status"]=="SUCCEEDED"),None)
    return {"source":"StatsBomb Open Data","warehouse_last_committed_run":last,
            "ledger_matches_committed_run":bool(successful) if last else None,
            "current_quality":current,"runs":runs}

def run(out:Path, raw:Path, config=CONFIG, *, offline=False, workers=8, allow_removals=False):
    part=partition_key(config)
    run_id=str(uuid.uuid4())
    started=time.perf_counter()
    log=ledger(out)
    log.execute("INSERT INTO pipeline_run(run_id,partition_key,revision,started_utc,status) VALUES (?,?,?,?,'RUNNING')",(run_id,part,config["revision"],now()))
    log.commit()
    db=None;counts={k:None for k in ("inserted","updated","unchanged","removed")}
    acquisition=load=quality=None;report=None
    try:
        stage=time.perf_counter()
        if not offline: download(raw,workers=workers,config=config)
        manifest=verify(raw,config)
        acquisition=time.perf_counter()-stage
        stage=time.perf_counter()
        db=connect_warehouse(out)
        counts=sync(db,raw,config,manifest,run_id,allow_removals)
        load=time.perf_counter()-stage
        stage=time.perf_counter()
        report=check_quality(db)
        quality=time.perf_counter()-stage
        if report["status"]!="PASS": raise QualityFailure(report)
        db.commit()
        db.close();db=None
        log.execute("""UPDATE pipeline_run SET status='SUCCEEDED',ended_utc=?,inserted=?,updated=?,unchanged=?,removed=?,
               duration_seconds=?,acquisition_seconds=?,load_seconds=?,quality_seconds=?,checks_passed=?,checks_total=?,quality_json=? WHERE run_id=?""",
          (now(),counts["inserted"],counts["updated"],counts["unchanged"],counts["removed"],round(time.perf_counter()-started,3),round(acquisition,3),round(load,3),round(quality,3),report["passed"],report["total"],json.dumps(report),run_id))
        log.commit()
    except Exception as exc:
        if db: db.rollback();db.close()
        if isinstance(exc,QualityFailure): report=exc.report
        log.execute("""UPDATE pipeline_run SET status='FAILED',ended_utc=?,inserted=?,updated=?,unchanged=?,removed=?,
               duration_seconds=?,acquisition_seconds=?,load_seconds=?,quality_seconds=?,checks_passed=?,checks_total=?,error=?,quality_json=? WHERE run_id=?""",
          (now(),0,0,0,0,round(time.perf_counter()-started,3),acquisition,load,quality,
           report["passed"] if report else None,report["total"] if report else None,str(exc)[:500],
           json.dumps(report) if report else None,run_id))
        log.commit()
        # A report error must not hide the original pipeline failure.
        try: atomic_json(out/"monitoring.json",status_report(out))
        except Exception: pass
        raise
    finally:
        log.close()
    monitoring=status_report(out)
    atomic_json(out/"monitoring.json",monitoring)
    return {"run_id":run_id,"counts":counts,"summary":report["summary"],"quality":f"{report['passed']}/{report['total']}","status":"SUCCEEDED"}

def export(out:Path,include_events:bool=False):
    warehouse=out/"warehouse.sqlite"
    if not warehouse.exists(): raise ValueError("No warehouse to export")
    import tempfile
    db=sqlite3.connect(f"file:{warehouse.resolve()}?mode=ro",uri=True)
    try:
        db.execute("BEGIN") # one consistent read snapshot
        checks=check_quality(db)
        if checks["status"]!="PASS" or not checks["summary"]["matches"]: raise ValueError("No validated match data")
        destination=out/"bi"
        destination.mkdir(exist_ok=True)
        tables=["dim_team","dim_player","dim_match","dim_event_type","bridge_match_player","fact_team_match","fact_player_match","source_file","partition_state","match_state"]
        if include_events: tables.append("fact_event")
        files=[]
        with tempfile.TemporaryDirectory(dir=out) as td:
            for t in tables:
                cursor=db.execute(f"SELECT * FROM {t}")
                p=Path(td)/f"{t}.csv"
                with p.open("w",encoding="utf-8-sig",newline="") as f:
                    writer=csv.writer(f);writer.writerow([c[0] for c in cursor.description]);writer.writerows(cursor)
                files.append({"file":p.name,"sha256":digest(p),"bytes":p.stat().st_size})
            generation=scalar(db,"SELECT value FROM build_metadata WHERE key='last_committed_run'")
            for file in files: (Path(td)/file["file"]).replace(destination/file["file"])
            if not include_events: (destination/"fact_event.csv").unlink(missing_ok=True)
            atomic_json(destination/"manifest.json",{"warehouse_run_id":generation,"files":files})
        return {"files":len(files),"warehouse_run_id":generation}
    finally: db.close()

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command",choices=["run","status","export"])
    parser.add_argument("--config",type=Path,default=ROOT/"source.json")
    parser.add_argument("--raw",type=Path)
    parser.add_argument("--out",type=Path,default=Path("output/platform"))
    parser.add_argument("--offline",action="store_true",help="Require a complete locally verified snapshot")
    parser.add_argument("--allow-removals",action="store_true",help="Allow match deletions within the selected source partition only")
    parser.add_argument("--workers",type=int,choices=range(1,17),default=8)
    parser.add_argument("--include-events",action="store_true")
    args=parser.parse_args()
    if args.command=="run":
        config=read_json(args.config)
        raw=args.raw or Path("data/raw")/partition_key(config)/config["revision"]
        result=run(args.out,raw,config,offline=args.offline,workers=args.workers,allow_removals=args.allow_removals)
    elif args.command=="export": result=export(args.out,args.include_events)
    else: result=status_report(args.out)
    print(json.dumps(result,indent=2,ensure_ascii=False))

if __name__=="__main__": main()
