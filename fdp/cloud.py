"""Phase 3: immutable private checkpoints and optimistic publication.

Azure backend: Storage REST, Entra ID via Azure CLI, no account keys or SDK.
Local backend: same protocol on disk for integration tests without an Azure account.
"""
from __future__ import annotations

import argparse
import base64
import contextlib
from email.utils import formatdate
import gzip
import hashlib
import json
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, Request, build_opener

from . import platform
from .source import ROOT, CONFIG, digest, read_json

STATE = "fdp-state"
BI = "fdp-bi"
POINTER = "current.json"
STATE_FILES = ("warehouse.sqlite.gz", "operations.sqlite.gz")
BI_FILES = (
    "dim_team.csv", "dim_player.csv", "dim_match.csv", "dim_event_type.csv",
    "bridge_match_player.csv", "fact_team_match.csv", "fact_player_match.csv",
    "source_file.csv", "partition_state.csv", "match_state.csv", "manifest.json",
)
MAX_BLOB = 5000 * 1024**2
GEN_RE = re.compile(r"[0-9a-f]{32}")
SHA_RE = re.compile(r"[0-9a-f]{64}")


class Conflict(RuntimeError):
    """Conditional publication lost to another writer."""


class Missing(FileNotFoundError):
    """A blob (not its container/account) was absent."""


class StorageError(RuntimeError):
    """Storage request failed without exposing credentials."""


def key(container, name):
    if container not in (STATE, BI) or not re.fullmatch(r"[a-zA-Z0-9_.\-/]+", name):
        raise ValueError("Invalid blob path")
    if any(p in ("", ".", "..") for p in name.split("/")):
        raise ValueError("Unsafe blob path")
    return f"{container}/{name}"


def copy_atomic(src, dst):
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(f".{dst.name}.{uuid.uuid4().hex}.tmp")
    try:
        shutil.copyfile(src, tmp)
        tmp.replace(dst)
    finally:
        tmp.unlink(missing_ok=True)


class DirectoryStore:
    """File-backed test store; atomic writes with a short exclusive lock.

    A lock left by a killed process fails closed; remove only after verifying no writer.
    """
    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def get(self, container, name, target):
        path = self.root / key(container, name)
        try:
            copy_atomic(path, target)
        except FileNotFoundError as e:
            raise Missing(name) from e
        return digest(target)

    def put(self, container, name, source, expected=None):
        path = self.root / key(container, name)
        path.parent.mkdir(parents=True, exist_ok=True)
        lock = path.with_name(f".{path.name}.lock")
        try:
            lock.mkdir()
        except FileExistsError as e:
            raise Conflict("Another local writer holds the lock") from e
        try:
            actual = digest(path) if path.exists() else None
            if actual != expected:
                raise Conflict("Blob changed since read")
            copy_atomic(source, path)
            return digest(path)
        finally:
            lock.rmdir()


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class AzureStore:
    """Azure public-cloud Storage REST adapter with Entra bearer authorization."""
    def __init__(self, account, token=None, opener=None):
        if not re.fullmatch(r"[a-z0-9]{3,24}", account):
            raise ValueError("Invalid Azure Storage account name")
        self.base = f"https://{account}.blob.core.windows.net"
        self.token = token if token is not None else self.cli_token()
        self.opener = opener or build_opener(NoRedirect())

    @staticmethod
    def cli_token():
        try:
            result = subprocess.run(
                ["az", "account", "get-access-token", "--resource", "https://storage.azure.com/",
                 "--query", "accessToken", "--output", "tsv"],
                check=True, capture_output=True, text=True, timeout=60,
            )
        except (OSError, subprocess.SubprocessError) as e:
            raise StorageError("Azure CLI authentication required; run az login or Azure Login OIDC") from None
        token = result.stdout.strip()
        if not token or any(x.isspace() for x in token):
            raise StorageError("Azure CLI returned no valid bearer token")
        return token

    def request(self, method, container, name, *, data=None, headers=None):
        url = f"{self.base}/{quote(key(container, name), safe='/')}"
        req = Request(url, method=method, data=data, headers={
            "Authorization": f"Bearer {self.token}", "x-ms-version": "2023-11-03",
            "x-ms-date": formatdate(usegmt=True),
            **(headers or {}),
        })
        try:
            return self.opener.open(req, timeout=120)
        except HTTPError as exc:
            code = exc.headers.get("x-ms-error-code", "")
            status = exc.code
            exc.close()
            if status == 404 and code == "BlobNotFound":
                raise Missing(name) from None
            if status in (409, 412) and code in ("BlobAlreadyExists", "ConditionNotMet"):
                raise Conflict("Azure rejected the conditional write") from None
            raise StorageError(f"Azure {method} failed (HTTP {status}, {code or 'unknown'})") from None
        except (URLError, OSError) as exc:
            raise StorageError(f"Azure {method} transport failed; verify current checkpoint before retrying") from None

    def get(self, container, name, target):
        temp = target.with_name(f".{target.name}.{uuid.uuid4().hex}.tmp")
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            with self.request("GET", container, name) as response, temp.open("wb") as stream:
                etag = response.headers.get("ETag")
                if not etag:
                    raise StorageError("Azure response omitted ETag")
                shutil.copyfileobj(response, stream)
                length = response.headers.get("Content-Length")
                if length is not None and stream.tell() != int(length):
                    raise StorageError("Incomplete Azure blob download")
            temp.replace(target)
            return etag
        finally:
            temp.unlink(missing_ok=True)

    def put(self, container, name, source, expected=None):
        size = source.stat().st_size
        if size > MAX_BLOB:
            raise ValueError("File exceeds the single Put Blob limit")
        md5 = hashlib.md5(usedforsecurity=False)
        with source.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024**2), b""):
                md5.update(chunk)
            stream.seek(0)
            content_type = "application/json" if name.endswith(".json") else (
                "text/csv; charset=utf-8" if name.endswith(".csv") else "application/octet-stream")
            headers = {
                "x-ms-blob-type": "BlockBlob", "Content-Length": str(size),
                "Content-Type": content_type, "Content-MD5": base64.b64encode(md5.digest()).decode(),
                "If-None-Match" if expected is None else "If-Match": "*" if expected is None else expected,
                "Cache-Control": "no-store" if name == POINTER else "private",
            }
            with self.request("PUT", container, name, data=stream, headers=headers) as response:
                etag = response.headers.get("ETag")
                if not etag:
                    raise StorageError("Azure write response omitted ETag")
                return etag


def record(path):
    return {"file": path.name, "bytes": path.stat().st_size, "sha256": digest(path)}


def manifest_valid(m):
    if m.get("format") != 1 or not GEN_RE.fullmatch(str(m.get("generation", ""))):
        raise ValueError("Invalid checkpoint format or generation")
    if m.get("previous_generation") is not None and not GEN_RE.fullmatch(str(m["previous_generation"])):
        raise ValueError("Invalid previous generation")
    if m.get("quality", {}).get("status") != "PASS" or not m["quality"].get("matches"):
        raise ValueError("Checkpoint does not represent validated match data")
    try:
        uuid.UUID(m["warehouse_run_id"])
    except (ValueError, KeyError, TypeError):
        raise ValueError("Invalid warehouse run identity") from None
    for group, names in (("state", STATE_FILES), ("bi", BI_FILES)):
        items = m.get(group)
        if not isinstance(items, list) or sorted(x["file"] for x in items) != sorted(names):
            raise ValueError(f"Unexpected {group} file allowlist")
        for r in items:
            if not isinstance(r["bytes"], int) or not 0 < r["bytes"] <= MAX_BLOB or not SHA_RE.fullmatch(r["sha256"]):
                raise ValueError("Invalid checkpoint checksum or size")
    return m


def prefix(generation):
    if not GEN_RE.fullmatch(generation):
        raise ValueError("Invalid generation")
    return f"generations/{generation}/"


def read_current(store, scratch):
    p = scratch / "current.json"
    try:
        etag = store.get(BI, POINTER, p)
    except Missing:
        return None, None
    return manifest_valid(read_json(p)), etag


def read_generation(store, scratch, generation):
    p = scratch / "generation.json"
    store.get(BI, prefix(generation) + "checkpoint.json", p)
    m = manifest_valid(read_json(p))
    if m["generation"] != generation:
        raise ValueError("Generation identity mismatch")
    return m


def verified_get(store, container, name, target, info):
    store.get(container, name, target)
    if target.stat().st_size != info["bytes"] or digest(target) != info["sha256"]:
        raise ValueError(f"Checkpoint integrity mismatch: {info['file']}")


def backup_gzip(src, dest, scratch):
    """SQLite online backup includes committed WAL data, not a raw live-file copy."""
    snap = scratch / src.name
    with contextlib.closing(sqlite3.connect(f"{src.resolve().as_uri()}?mode=ro", uri=True)) as original:
        with contextlib.closing(sqlite3.connect(snap)) as target:
            original.backup(target)
            if target.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise ValueError("SQLite backup integrity failed")
    with snap.open("rb") as source, dest.open("wb") as output:
        with gzip.GzipFile(filename="", mode="wb", fileobj=output, mtime=0) as zipped:
            shutil.copyfileobj(source, zipped)
    snap.unlink()


def restore(store, manifest, out, *, verify_bi=False):
    """Restore into a fresh isolated directory; any mismatch aborts the refresh."""
    out.mkdir(parents=True, exist_ok=False)
    gen = prefix(manifest["generation"])
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        for info in manifest["state"]:
            name = info["file"]
            compressed = tmp / name
            verified_get(store, STATE, gen + name, compressed, info)
            with gzip.open(compressed, "rb") as source, (out / name[:-3]).open("wb") as dest:
                shutil.copyfileobj(source, dest)
    report = platform.status_report(out)
    q = report["current_quality"]
    if (not q or q["status"] != "PASS" or not report["ledger_matches_committed_run"]
            or q["passed"] != manifest["quality"]["passed"] or q["total"] != manifest["quality"]["total"]
            or len(q["warnings"]) != manifest["quality"]["warnings"]
            or q["summary"]["matches"] != manifest["quality"]["matches"]
            or q["summary"]["events"] != manifest["quality"]["events"]
            or report["warehouse_last_committed_run"] != manifest["warehouse_run_id"]):
        raise ValueError("Restored SQLite state does not match checkpoint")
    if verify_bi:
        destination = out / "bi"
        destination.mkdir()
        for info in manifest["bi"]:
            name = info["file"]
            verified_get(store, BI, gen + name, destination / name, info)
        exported = read_json(destination / "manifest.json")
        if exported["warehouse_run_id"] != manifest["warehouse_run_id"]:
            raise ValueError("BI generation mismatch")
        if sorted(exported["files"], key=lambda x:x["file"]) != sorted(
            [x for x in manifest["bi"] if x["file"] != "manifest.json"], key=lambda x:x["file"]):
            raise ValueError("BI export manifest mismatch")
    return report


def publish(store, out, old, etag, scratch, *, before_commit=None):
    """Upload immutable files before one CAS on the only authoritative pointer."""
    report = platform.status_report(out)
    q = report["current_quality"]
    if not q or q["status"] != "PASS" or not report["ledger_matches_committed_run"]:
        raise ValueError("Refusing to publish an unvalidated or unreconciled warehouse")
    result = platform.export(out)
    if result["warehouse_run_id"] != report["warehouse_last_committed_run"]:
        raise ValueError("Warehouse changed during export")
    gen = uuid.uuid4().hex
    staged = scratch / "staging"
    staged.mkdir()
    for name in STATE_FILES:
        backup_gzip(out / name[:-3], staged / name, staged)
    # Isolated staging directory is exclusively owned by refresh().
    m = manifest_valid({
        "format": 1, "generation": gen, "previous_generation": old["generation"] if old else None,
        "created_utc": platform.now(), "warehouse_run_id": result["warehouse_run_id"],
        "quality": {"status": q["status"], "passed": q["passed"], "total": q["total"],
                    "matches": q["summary"]["matches"], "events": q["summary"]["events"],
                    "warnings": len(q["warnings"])},
        "state": [record(staged / name) for name in STATE_FILES],
        "bi": [record(out / "bi" / name) for name in BI_FILES],
    })
    for name in STATE_FILES:
        store.put(STATE, prefix(gen) + name, staged / name)
    for name in BI_FILES:
        store.put(BI, prefix(gen) + name, out / "bi" / name)
    pointer = staged / "checkpoint.json"
    pointer.write_text(json.dumps(m, indent=2) + "\n", encoding="utf-8")
    store.put(BI, prefix(gen) + "checkpoint.json", pointer)
    if before_commit is not None:
        before_commit()
    try:
        store.put(BI, POINTER, pointer, expected=etag)
    except StorageError:
        # A network failure may occur after the server committed. Never blindly retry.
        current, _ = read_current(store, scratch)
        if not current or current["generation"] != gen:
            raise
    return m


def refresh(store, sources, *, offline=False):
    with tempfile.TemporaryDirectory(prefix="fdp-cloud-") as td:
        scratch = Path(td)
        current, etag = read_current(store, scratch)
        out = scratch / "warehouse"
        if current:
            restore(store, current, out)
        results = []
        for config, raw in sources:
            results.append(platform.run(out, raw, config, offline=offline))
        manifest = publish(store, out, current, etag, scratch)
        return {"backend": type(store).__name__, "status": "PUBLISHED", "checkpoint": manifest,
                "partitions": [{"run_id": r["run_id"], "counts": r["counts"]} for r in results],
                "stored_bytes": sum(x["bytes"] for x in manifest["state"] + manifest["bi"])}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["refresh", "verify", "status"])
    backend = parser.add_mutually_exclusive_group(required=True)
    backend.add_argument("--local-store", type=Path)
    backend.add_argument("--account")
    parser.add_argument("--world-cup-raw", type=Path, default=Path("data/raw/world-cup"))
    parser.add_argument("--euro-raw", type=Path, default=Path("data/raw/euro"))
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--generation", help="Verify an explicit historical immutable generation")
    args = parser.parse_args()
    if args.generation and args.command != "verify":
        parser.error("--generation is only supported for verify")
    store = DirectoryStore(args.local_store) if args.local_store is not None else AzureStore(args.account)
    if args.command == "refresh":
        # Keep stdout valid JSON even when the upstream downloader reports progress.
        with contextlib.redirect_stdout(sys.stderr):
            result = refresh(store, [(CONFIG, args.world_cup_raw),
                        (read_json(ROOT / "configs/euro-2024.json"), args.euro_raw)], offline=args.offline)
    else:
        with tempfile.TemporaryDirectory(prefix="fdp-cloud-verify-") as td:
            scratch = Path(td)
            m = (read_generation(store, scratch, args.generation) if args.generation
                 else read_current(store, scratch)[0])
            if not m:
                raise SystemExit("No committed checkpoint")
            result = {"backend":type(store).__name__, "checkpoint":m}
            if args.command == "verify":
                report = restore(store, m, scratch/"restored", verify_bi=True)
                result.update(status="VERIFIED", summary=report["current_quality"]["summary"])
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
