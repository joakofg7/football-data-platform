from pathlib import Path
import argparse, json
from .source import download, verify, CONFIG
from .build import build

def main():
    parser=argparse.ArgumentParser(description="Football Data Platform — StatsBomb reproducible warehouse")
    parser.add_argument("command",choices=["fetch","verify","build","run"])
    parser.add_argument("--raw",type=Path,default=Path("data/raw"))
    parser.add_argument("--out",type=Path,default=Path("output"))
    parser.add_argument("--workers",type=int,default=8,choices=range(1,17))
    parser.add_argument("--refresh",action="store_true",help="Re-download pinned source, not a live-data refresh")
    parser.add_argument("--skip-event-csv",action="store_true",help="Export aggregates and dimensions only")
    args=parser.parse_args()
    if args.command in ("fetch","run"): download(args.raw,args.workers,args.refresh)
    if args.command=="verify":
        print(f"Verified {len(verify(args.raw)['files'])} source files"); return
    if args.command in ("build","run"):
        result=build(args.raw,args.out,not args.skip_event_csv)
        print(json.dumps({"summary":result["summary"],"quality":f'{result["passed"]}/{result["total"]}',"status":result["status"]},indent=2))
if __name__=="__main__": main()
