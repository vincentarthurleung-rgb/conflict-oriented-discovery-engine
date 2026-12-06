"""python -m code_engine.cli.molecular_editing --config /absolute/config.json ..."""
import argparse
import json

from code_engine.molecular_editing.pipeline import integrate_snapshot, load_config, run


def main():
    parser = argparse.ArgumentParser(description="C.O.D.E. source-bounded ChemIR extraction and repair")
    parser.add_argument("--config", required=True)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("dry-run")
    sub.add_parser("run")
    for name in ("source-dry-run", "source-index", "source-extract", "source-export", "source-integrate", "source-run"):
        sub.add_parser(name)
    for name in ("workflow-dry-run", "workflow-index", "workflow-extract", "workflow-export", "workflow-integrate", "workflow-run", "workflow-catalog-gaps", "workflow-production-run", "workflow-production-dry-run", "workflow-track-gaps"):
        sub.add_parser(name)
    integrate = sub.add_parser("integrate-snapshot")
    integrate.add_argument("--output", required=True)
    args = parser.parse_args()
    if args.command.startswith("workflow-"):
        from pathlib import Path
        from code_engine.molecular_editing.incremental import run as incremental_run
        result=incremental_run(json.loads(Path(args.config).read_text()),args.command)
        print(json.dumps(result,ensure_ascii=False,indent=2))
        return 2 if result.get('stopped') or result.get('failed_tasks') else 0
    if args.command.startswith("source-"):
        from pathlib import Path
        from code_engine.molecular_editing.source_trial import run as source_run
        result = source_run(json.loads(Path(args.config).read_text()), args.command)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    cfg = load_config(args.config)
    result = integrate_snapshot(cfg, target=args.output) if args.command == "integrate-snapshot" else run(cfg, dry_run=args.command == "dry-run")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 2 if result.get("failed_tasks") else 0


if __name__ == "__main__":
    raise SystemExit(main())
