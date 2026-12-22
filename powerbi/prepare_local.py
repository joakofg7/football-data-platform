"""Configure the local data folder in the delivered Power BI project.

Run with Power BI Desktop closed. No network, Azure or external packages.
"""
import json
import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PROJECT = ROOT / "project" / "FootballDataPlatform.pbip"
MODEL = ROOT / "project" / "FootballDataPlatform.SemanticModel" / "model.bim"
DATA = ROOT / "data"

def prepare():
    if not PROJECT.is_file() or not MODEL.is_file():
        raise FileNotFoundError("Extract the entire ZIP into one folder first.")
    manifest=json.loads((DATA/"manifest.json").read_text(encoding="utf-8"))
    for entry in manifest["files"]:
        path=DATA/entry["file"]
        if not path.is_file() or path.stat().st_size!=entry["bytes"] or hashlib.sha256(path.read_bytes()).hexdigest()!=entry["sha256"]:
            raise ValueError(f"Data file missing or changed: {entry['file']}")
    model=json.loads(MODEL.read_text(encoding="utf-8-sig"))
    param=[x for x in model["model"]["expressions"] if x["name"]=="DataFolder"]
    if len(param)!=1:
        raise ValueError("Expected exactly one DataFolder parameter.")
    # Power Query M uses double quotes escaped by doubling them.
    param[0]["expression"]='"'+str(DATA).replace('"','""')+'" meta [IsParameterQuery=true, Type="Text", IsParameterQueryRequired=true]'
    temp=MODEL.with_suffix(".bim.tmp")
    temp.write_text(json.dumps(model,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    temp.replace(MODEL)
    print("OK: 9 verified local CSVs. Open this file in Power BI Desktop:")
    print(PROJECT)

if __name__=="__main__":
    prepare()
