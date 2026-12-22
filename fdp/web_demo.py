"""Publish summary analysis, not event, player-match or team-match records."""
from pathlib import Path
from collections import defaultdict
import argparse
import base64
import csv
import json
from .powerbi import validate_data
from .source import ROOT

COUNTS = ("goals","shots","shot_goals","passes_attempted","passes_completed","pressures")
STATS = (*COUNTS,"xg")
ALL="all"
def read_rows(directory, name):
    with (directory/name).open(encoding="utf-8-sig",newline="") as f:
        return list(csv.DictReader(f))

def summarize(rows, keys=STATS):
    result={k:(round(sum(float(r[k]) for r in rows),6) if k=="xg" else sum(int(r[k]) for r in rows)) for k in keys}
    result["matches"]=len({r["match_id"] for r in rows})
    result["appearances"]=len(rows)
    return result

def build_payload(data):
    evidence=validate_data(data)
    matches={r["match_id"]:r for r in read_rows(data,"matches.csv")}
    teams={r["team_id"]:r["team_name"] for r in read_rows(data,"teams.csv")}
    players={r["player_id"]:r["player_label"] for r in read_rows(data,"players.csv")}
    team_rows=read_rows(data,"team_match.csv")
    player_rows=read_rows(data,"player_match.csv")
    tournaments=sorted({m["tournament"] for m in matches.values()})
    scopes={}
    stage_order=["Group Stage","Round of 16","Quarter-finals","Semi-finals","3rd Place Final","Final"]
    def stage_key(s): return (stage_order.index(s) if s in stage_order else len(stage_order),s)
    for name in [ALL,*tournaments]:
        team_scope=[r for r in team_rows if name==ALL or matches[r["match_id"]]["tournament"]==name]
        player_scope=[r for r in player_rows if name==ALL or matches[r["match_id"]]["tournament"]==name]
        stages=defaultdict(list)
        by_team=defaultdict(list)
        by_player=defaultdict(list)
        for row in team_scope:
            stages[matches[row["match_id"]]["stage"]].append(row)
            by_team[row["team_id"]].append(row)
        for row in player_scope: by_player[(row["player_id"],row["team_id"])].append(row)
        team_stats=[{"name":teams[k],**summarize(v)} for k,v in by_team.items()]
        player_stats=[{"name":players[k[0]],"team":teams[k[1]],**summarize(v,tuple(k for k in STATS if k!="goals"))} for k,v in by_player.items()]
        # Publish curated top lists only, not a bulk player dataset.
        top={m:sorted(player_stats,key=lambda r:(-r[m],r["name"],r["team"]))[:12] for m in ("xg","pressures")}
        scopes[name]={
            "overall":summarize(team_scope),
            "stage":[{"name":k,**summarize(stages[k])} for k in sorted(stages,key=stage_key)],
            "teams":sorted(team_stats,key=lambda r:(-r["xg"],r["name"])),
            "players":top,
            "players_with_events":len({r["player_id"] for r in player_scope}),
        }
    source=read_rows(data,"snapshot.csv")[0]
    cov=[{k:(int(r[k]) if k in ("matches","teams","events","source_files") else r[k]) for k in ("competition","season","matches","teams","events","source_files","revision")} for r in read_rows(data,"coverage.csv")]
    q=read_rows(data,"quality.csv")
    failures=[r for r in q if r["result"]!="PASS"]
    runs=read_rows(data,"runs.csv")
    # Publish only counts of successful/failed historical runs, no execution identifiers.
    payload={"version":1,"tournaments":tournaments,"scopes":scopes,
        "operations":{"matches":int(source["matches"]),"source_events":int(source["events"]),
            "source_files":int(source["source_files"]),"checks_passed":int(source["passed"]),
            "checks_total":int(source["total"]),"warnings":int(source["warnings"]),
            "coverage":cov,"checks":[{"name":r["check"],"status":r["result"]} for r in q],
            "nonpassing_checks":len(failures),"runs":{k:sum(r["status"]==k for r in runs) for k in sorted({r["status"] for r in runs})}},
        "source":"StatsBomb Open Data"}
    overall=payload["scopes"][ALL]["overall"]
    for k in ("matches","goals","shots","xg","passes_attempted","passes_completed"):
        if abs(overall[k]-evidence["metrics"][k])>1e-6:
            raise ValueError(f"Web aggregate mismatch: {k}")
    return payload

def make_demo(data,out):
    payload=build_payload(data)
    template=(ROOT/"web/index.template.html").read_text()
    logo=base64.b64encode((ROOT/"assets/statsbomb-logo-compact.png").read_bytes()).decode()
    content=template.replace("__PAYLOAD__",json.dumps(payload,ensure_ascii=False,separators=(",",":")).replace("<","\\u003c")).replace("__LOGO__",logo)
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(content,encoding="utf-8")
    return payload
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data",type=Path,default=Path("output/powerbi-v3/data"))
    p.add_argument("--out",type=Path,default=Path("docs/index.html"))
    a=p.parse_args()
    result=make_demo(a.data,a.out)
    print(json.dumps({"summary":result["scopes"][ALL]["overall"],"scopes":len(result["scopes"]),"source":result["source"]},indent=2))
