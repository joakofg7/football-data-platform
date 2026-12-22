"""Transactional SQLite warehouse and BI-ready analytical views."""
from __future__ import annotations
from collections import Counter
import csv
import datetime as dt
import json
import sqlite3
from pathlib import Path
from .source import ROOT, CONFIG, read_json, verify, atomic_json

EXPORTS = ("dim_team", "dim_player", "dim_match", "dim_event_type", "bridge_match_player",
           "fact_team_match", "fact_player_match", "fact_event", "source_file")

def identifier(obj):
    return obj["id"] if obj else None

def name(obj):
    return obj["name"] if obj else None

def xy(value):
    return (value[0],value[1]) if value is not None else (None,None)

def insert_dim(db, table, key, label):
    db.execute(f"INSERT INTO {table} VALUES (?,?) ON CONFLICT DO NOTHING", (key,label))

def event_row(mid, e):
    typ = e["type"]["name"]
    # StatsBomb-specific payload key; preserve missing values, not invented zeros.
    payload_key = {"Ball Receipt*":"ball_receipt", "50/50":"50_50"}.get(typ,typ.lower().replace(" ","_"))
    payload = e.get(payload_key) or {}
    x,y = xy(e.get("location"))
    end_x,end_y = xy(payload.get("end_location")) if typ in ("Pass","Shot","Carry") else (None,None)
    outcome = name(payload.get("outcome"))
    passed = int("outcome" not in payload) if typ=="Pass" else None
    xg = payload.get("statsbomb_xg") if typ=="Shot" else None
    goal = int(outcome=="Goal") if typ=="Shot" else None
    return (e["id"],mid,e["index"],e["period"],e["timestamp"],e["minute"],e["second"],
            e["type"]["id"],e["team"]["id"],identifier(e.get("player")),e.get("possession"),
            identifier(e.get("possession_team")),name(e.get("play_pattern")),name(e.get("position")),
            x,y,end_x,end_y,e.get("duration"),int(e.get("under_pressure",False)),outcome,passed,xg,goal)

def query(db, sql, args=()):
    return db.execute(sql,args).fetchone()[0]

def audit(db, source_counts, source_manifest):
    checks=[]
    def check(code, observed, expected):
        checks.append({"id":code,"observed":observed,"expected":expected,"passed":observed==expected})
    check("fixture_coverage",query(db,"SELECT count(*) FROM dim_match"),CONFIG["expected_matches"])
    check("team_coverage",query(db,"SELECT count(*) FROM dim_team"),CONFIG["expected_teams"])
    check("raw_file_coverage",query(db,"SELECT count(*) FROM source_file"),2+2*CONFIG["expected_matches"])
    check("event_row_count",query(db,"SELECT count(*) FROM fact_event"),sum(source_counts.values()))
    check("event_counts_per_match",sum(1 for mid,n in source_counts.items() if query(db,"SELECT count(*) FROM fact_event WHERE match_id=?",(mid,))!=n),0)
    check("two_team_rows_per_match",query(db,"SELECT count(*) FROM (SELECT match_id FROM bridge_match_team GROUP BY match_id HAVING count(*)<>2)"),0)
    check("foreign_key_violations",len(db.execute("PRAGMA foreign_key_check").fetchall()),0)
    check("sqlite_integrity",query(db,"PRAGMA integrity_check"),"ok")
    check("event_id_duplicates",query(db,"SELECT count(*)-count(DISTINCT event_id) FROM fact_event"),0)
    check("event_index_duplicates",query(db,"SELECT count(*) FROM (SELECT match_id,event_index FROM fact_event GROUP BY match_id,event_index HAVING count(*)>1)"),0)
    check("event_player_without_roster",query(db,"SELECT count(*) FROM fact_event e LEFT JOIN bridge_match_player r ON e.match_id=r.match_id AND e.team_id=r.team_id AND e.player_id=r.player_id WHERE e.player_id IS NOT NULL AND r.player_id IS NULL"),0)
    check("missing_shot_xg",query(db,"SELECT count(*) FROM v_events WHERE event_type='Shot' AND shot_xg IS NULL"),0)
    check("invalid_xg",query(db,"SELECT count(*) FROM fact_event WHERE shot_xg<0 OR shot_xg>1"),0)
    check("missing_pass_completion",query(db,"SELECT count(*) FROM v_events WHERE event_type='Pass' AND pass_completed IS NULL"),0)
    check("team_mart_rows",query(db,"SELECT count(*) FROM fact_team_match"),2*CONFIG["expected_matches"])
    check("team_mart_event_reconciliation",query(db,"SELECT SUM(events) FROM fact_team_match"),query(db,"SELECT count(*) FROM fact_event WHERE period<5"))
    check("team_mart_pass_reconciliation",query(db,"SELECT SUM(passes_attempted) FROM fact_team_match"),query(db,"SELECT count(*) FROM v_events WHERE period<5 AND event_type='Pass'"))
    check("team_mart_shot_reconciliation",query(db,"SELECT SUM(shots) FROM fact_team_match"),query(db,"SELECT count(*) FROM v_events WHERE period<5 AND event_type='Shot'"))
    check("score_reconciliation",query(db,"SELECT count(*) FROM fact_team_match WHERE goals<>shot_goals+own_goals_for"),0)
    check("player_mart_event_reconciliation",query(db,"SELECT SUM(events) FROM fact_player_match"),query(db,"SELECT count(*) FROM fact_event WHERE period<5 AND player_id IS NOT NULL"))
    check("pass_completed_bound",query(db,"SELECT count(*) FROM fact_team_match WHERE passes_completed>passes_attempted"),0)
    summary={
      "matches":query(db,"SELECT count(*) FROM dim_match"),
      "teams":query(db,"SELECT count(*) FROM dim_team"),
      "players_in_rosters":query(db,"SELECT count(*) FROM dim_player"),
      "unique_event_players":query(db,"SELECT count(DISTINCT player_id) FROM fact_event WHERE period<5"),
      "event_types":query(db,"SELECT count(*) FROM dim_event_type"),
      "events":query(db,"SELECT count(*) FROM fact_event"),
      "analysis_events":query(db,"SELECT count(*) FROM fact_event WHERE period<5"),
      "shootout_events":query(db,"SELECT count(*) FROM fact_event WHERE period=5"),
      "team_match_rows":query(db,"SELECT count(*) FROM fact_team_match"),
      "player_match_rows":query(db,"SELECT count(*) FROM fact_player_match"),
      "roster_rows":query(db,"SELECT count(*) FROM bridge_match_player"),
      "passes":query(db,"SELECT sum(passes_attempted) FROM fact_team_match"),
      "completed_passes":query(db,"SELECT sum(passes_completed) FROM fact_team_match"),
      "shots":query(db,"SELECT sum(shots) FROM fact_team_match"),
      "total_xg":round(query(db,"SELECT sum(xg) FROM fact_team_match"),3),
      "goals":query(db,"SELECT sum(goals) FROM fact_team_match"),
      "source_files":len(source_manifest["files"]),
      "source_bytes":sum(r["bytes"] for r in source_manifest["files"])
    }
    return {"source":CONFIG, "summary":summary,"checks":checks,"passed":sum(c["passed"] for c in checks),"total":len(checks),"status":"PASS" if all(c["passed"] for c in checks) else "FAIL"}

def build(raw: Path, out: Path, export_detail: bool=True):
    manifest=verify(raw)
    matches=sorted(read_json(raw/"matches.json"),key=lambda m:(m["match_date"],m["kick_off"],m["match_id"]))
    out.mkdir(parents=True,exist_ok=True)
    temp=out/"football.tmp.sqlite"
    temp.unlink(missing_ok=True)
    db=sqlite3.connect(temp)
    try:
        db.executescript((ROOT/"sql/schema.sql").read_text())
        source_counts={}
        for m in matches:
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
            lineups=read_json(raw/f"lineups/{mid}.json")
            for lineup in lineups:
                for p in lineup["lineup"]:
                    insert_dim(db,"dim_player",p["player_id"],p["player_name"])
                    db.execute("INSERT INTO bridge_match_player VALUES (?,?,?,?)",(mid,lineup["team_id"],p["player_id"],p.get("jersey_number")))
            events=read_json(raw/f"events/{mid}.json")
            source_counts[mid]=len(events)
            for e in events:
                insert_dim(db,"dim_event_type",e["type"]["id"],e["type"]["name"])
            db.executemany("INSERT INTO fact_event VALUES ("+",".join("?"*24)+")",(event_row(mid,e) for e in events))
            if len(source_counts)%16==0: print(f"Transformed {len(source_counts)}/{len(matches)} matches",flush=True)
        db.executemany("INSERT INTO source_file VALUES (?,?,?,?,?,?)",[(r["path"],r["url"],r["sha256"],r["bytes"],r["rows"],r["retrieved_at_utc"]) for r in manifest["files"]])
        db.executemany("INSERT INTO build_metadata VALUES (?,?)",[("revision",CONFIG["revision"]),("competition_id",str(CONFIG["competition_id"])),("season_id",str(CONFIG["season_id"])),("schema_version","1")])
        db.commit()
        db.executescript((ROOT/"sql/marts.sql").read_text())
        report=audit(db,source_counts,manifest)
        atomic_json(out/"quality_report.json",report)
        if report["status"]!="PASS":
            raise RuntimeError("Data quality gate failed; inspect quality_report.json. Previous warehouse retained.")
        # Export to a temporary directory, move into final location only after successful validation.
        import tempfile
        import shutil
        with tempfile.TemporaryDirectory(dir=out) as td:
            for table in EXPORTS:
                if table=="fact_event" and not export_detail: continue
                cur=db.execute(f"SELECT * FROM {table}")
                with (Path(td)/f"{table}.csv").open("w",encoding="utf-8-sig",newline="") as f:
                    writer=csv.writer(f)
                    writer.writerow([c[0] for c in cur.description])
                    writer.writerows(cur)
            final_csv=out/"bi"
            final_csv.mkdir(exist_ok=True)
            for p in Path(td).glob("*.csv"): p.replace(final_csv/p.name)
            if not export_detail: (final_csv/"fact_event.csv").unlink(missing_ok=True)
        db.close()
        temp.replace(out/"football.sqlite")
        return report
    except Exception:
        db.close()
        temp.unlink(missing_ok=True)
        raise
