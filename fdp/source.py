"""Immutable upstream snapshot, resumable downloads and content hashes."""
from __future__ import annotations
import concurrent.futures as cf
import datetime as dt
import hashlib
import json
from pathlib import Path
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
CONFIG = json.loads((ROOT / "source.json").read_text(encoding="utf-8"))
BASE = "https://raw.githubusercontent.com/hudl/open-data/" + CONFIG["revision"] + "/data/"

def digest(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

def read_json(path: Path):
    with path.open(encoding="utf-8") as f:
        return json.load(f)

def atomic_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)

def files_for(matches, config=CONFIG):
    result = {"competitions.json": "competitions.json",
              "matches.json": f"matches/{config['competition_id']}/{config['season_id']}.json"}
    for m in matches:
        mid = int(m["match_id"])
        for typ in ("events", "lineups"):
            rel = f"{typ}/{mid}.json"
            result[rel] = rel
    return result

def download(raw: Path, workers: int = 8, refresh: bool = False, config=CONFIG):
    base_url = "https://raw.githubusercontent.com/hudl/open-data/" + config["revision"] + "/data/"
    raw.mkdir(parents=True, exist_ok=True)
    old = {}
    manifest = raw / "manifest.json"
    if manifest.exists():
        previous = read_json(manifest)
        if previous["source"] != config:
            raise ValueError("Cache belongs to another source configuration. Use a new raw directory.")
        old = {r["path"]: r for r in previous["files"]}
    def fetch(pair):
        local, upstream = pair
        dest = raw / local
        url = base_url + upstream
        dest.parent.mkdir(parents=True, exist_ok=True)
        cached = False
        if dest.exists() and not refresh:
            try:
                obj = read_json(dest)
                # With no prior manifest, fetch again rather than bless unknown bytes.
                record = old.get(local)
                cached = isinstance(obj, list) and record is not None and digest(dest) == record["sha256"]
            except (OSError, ValueError):
                cached = False
        if not cached:
            for attempt in range(4):
                try:
                    req = urllib.request.Request(url, headers={"User-Agent": "football-data-platform/1.0"})
                    with urllib.request.urlopen(req, timeout=60) as response:
                        data = response.read()
                    obj = json.loads(data)
                    if not isinstance(obj, list) or not obj:
                        raise ValueError(f"Unexpected or empty JSON: {local}")
                    temp = dest.with_suffix(".json.part")
                    temp.write_bytes(data)
                    temp.replace(dest)
                    break
                except (OSError, ValueError) as e:
                    if attempt == 3:
                        raise RuntimeError(f"Could not acquire {local}: {e}") from e
                    time.sleep(2 ** attempt)
        return {"path": local, "url": url, "sha256": digest(dest),
                "bytes": dest.stat().st_size, "rows": len(obj),
                "retrieved_at_utc": old[local]["retrieved_at_utc"] if cached else dt.datetime.now(dt.timezone.utc).isoformat()}
    # Fetch the fixture inventory first; the rest is derived from it.
    base = files_for([], config)
    records = [fetch(pair) for pair in base.items()]
    matches = read_json(raw / "matches.json")
    if len(matches) != config["expected_matches"] or len({m["match_id"] for m in matches}) != len(matches):
        raise ValueError("Fixture coverage or uniqueness failed")
    pending = {k:v for k,v in files_for(matches, config).items() if k not in base}
    # Checkpoint successes even if another download fails; retry resumes from hashes.
    errors = []
    with cf.ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(fetch, pair): pair[0] for pair in pending.items()}
        for i, future in enumerate(cf.as_completed(futures), 1):
            try:
                records.append(future.result())
            except Exception as e:
                errors.append(str(e))
            if i % 8 == 0 or i == len(futures):
                atomic_json(manifest, {"source": config, "files": sorted(records, key=lambda x:x["path"])})
                print(f"Acquired/verified {len(records)}/{len(pending)+2} files", flush=True)
    if errors:
        raise RuntimeError("\n".join(errors))
    return read_json(manifest)

def verify(raw: Path, config=CONFIG):
    base_url = "https://raw.githubusercontent.com/hudl/open-data/" + config["revision"] + "/data/"
    manifest = read_json(raw / "manifest.json")
    if manifest["source"] != config:
        raise ValueError("Manifest and configuration differ")
    paths = files_for(read_json(raw / "matches.json"), config)
    entries = manifest["files"]
    if {r["path"] for r in entries} != set(paths) or len(entries) != len(paths):
        raise ValueError("Missing or repeated source entries")
    for record in entries:
        local = raw / record["path"]
        if record["url"] != base_url + paths[record["path"]] or local.stat().st_size != record["bytes"] or digest(local) != record["sha256"]:
            raise ValueError(f"Integrity failure: {record['path']}")
    return manifest
