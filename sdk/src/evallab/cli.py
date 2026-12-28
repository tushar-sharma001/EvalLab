from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import yaml

from .client import EvalLab, EvalLabError


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(prog="evallab")
    root.add_argument("--base-url", default=os.getenv("EVALLAB_BASE_URL", "http://localhost:8000"))
    root.add_argument("--api-key", default=os.getenv("EVALLAB_API_KEY"))
    root.add_argument("--project", help="Project ID")
    commands = root.add_subparsers(dest="resource", required=True)
    commands.add_parser("projects")
    datasets = commands.add_parser("datasets").add_subparsers(dest="action", required=True)
    datasets.add_parser("list")
    experiments = commands.add_parser("experiments").add_subparsers(dest="action", required=True)
    experiments.add_parser("list")
    run = experiments.add_parser("run")
    run.add_argument("--config", required=True, type=Path)
    run.add_argument("--idempotency-key")
    process = experiments.add_parser("process")
    process.add_argument("run_id")
    status = experiments.add_parser("status")
    status.add_argument("run_id")
    export = experiments.add_parser("export")
    export.add_argument("run_id")
    export.add_argument("--format", choices=["json", "jsonl", "csv", "html"], default="json")
    export.add_argument("--output", type=Path)
    check = commands.add_parser("regressions").add_subparsers(dest="action", required=True)
    compare = check.add_parser("check")
    compare.add_argument("--baseline", required=True)
    compare.add_argument("--candidate", required=True)
    compare.add_argument("--rules", type=Path, required=True)
    return root


def read_mapping(path: Path) -> dict:
    value = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"{path} must contain a YAML mapping")
    return value


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    if not args.api_key:
        print("Set EVALLAB_API_KEY or pass --api-key.", file=sys.stderr)
        return 2
    if args.resource != "projects" and not args.project:
        print("Pass --project with a project ID.", file=sys.stderr)
        return 2
    try:
        with EvalLab(args.base_url, args.api_key) as client:
            if args.resource == "projects":
                result = client.projects()
            elif args.resource == "datasets":
                result = client.datasets(args.project)
            elif args.resource == "experiments" and args.action == "list":
                result = client.experiments(args.project)
            elif args.resource == "experiments" and args.action == "run":
                config = read_mapping(args.config)
                experiment = client.create_experiment(args.project, config)
                result = client.start_run(args.project, experiment["id"], args.idempotency_key)
            elif args.resource == "experiments" and args.action == "process":
                result = client.run_status(args.project, args.run_id)
                while result["status"] in ("queued", "running"):
                    previous = (result["completed_units"], result["failed_units"])
                    result = client.advance_run(args.project, args.run_id)
                    if result["status"] in ("queued", "running") and previous == (result["completed_units"], result["failed_units"]):
                        raise ValueError("Run made no progress; retry when its active lease expires")
            elif args.resource == "experiments" and args.action == "status":
                result = client.run_status(args.project, args.run_id)
            elif args.resource == "experiments" and args.action == "export":
                result = client.export(args.project, args.run_id, args.format)
                if args.output:
                    args.output.write_text(
                        json.dumps(result, indent=2) if isinstance(result, (dict, list)) else result,
                        encoding="utf-8",
                    )
                    print(args.output)
                    return 0
            else:
                rules = read_mapping(args.rules).get("rules")
                if not isinstance(rules, list):
                    raise ValueError("Rules file must contain a rules list")
                result = client.regression_check(args.project, args.baseline, args.candidate, rules)
                print(json.dumps(result, indent=2))
                return 0 if result.get("outcome") == "pass" else 1
        print(json.dumps(result, indent=2) if isinstance(result, (dict, list)) else result)
        return 0
    except (EvalLabError, ValueError, OSError, yaml.YAMLError) as exc:
        print(str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
