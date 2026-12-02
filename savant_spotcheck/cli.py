"""Command line interface: ``spotcheck check|diff|list-checks|model``."""
from __future__ import annotations

import argparse
import json
import os
import sys
from typing import List, Optional

from . import __version__
from .diff import full_diff
from .engine import (REGISTRY, SEVERITIES, Finding, Preferences, discover_config,
                     load_builtin_checks, load_plugins, run_checks)
from .reader import read_export
from .report import checklist_md, diff_md, findings_json


def _inside(child: str, parent: str) -> bool:
    child, parent = os.path.realpath(child), os.path.realpath(parent)
    return child == parent or child.startswith(parent + os.sep)


def _setup(args) -> Preferences:
    cfg = args.config or discover_config(".")
    prefs = Preferences.load(cfg)
    prefs.merge_cli(plugins=args.plugins or [], dictionary=args.dictionary or [])
    if not args.plugins and not prefs.plugins and os.path.isdir("plugins"):
        prefs.plugins.append("plugins")
    load_builtin_checks()
    load_plugins(prefs.plugins)
    if getattr(args, "min_severity", None) is None:
        args.min_severity = prefs.rank.get("min_severity", "P3")
    return prefs


def _guard_out(out: Optional[str], *exports: str) -> None:
    if not out:
        return
    for e in exports:
        if os.path.isdir(e) and _inside(out, e):
            raise SystemExit("refusing to write output inside the export folder: %s" % e)


def _write(out_dir: str, name: str, text: str) -> str:
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, name)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    return path


def _emit(args, md: str, js: dict, stem: str) -> None:
    fmt = args.format
    if args.out:
        if fmt in ("md", "both"):
            print("wrote " + _write(args.out, stem + ".md", md))
        if fmt in ("json", "both"):
            print("wrote " + _write(args.out, stem + ".json", json.dumps(js, indent=2, ensure_ascii=False) + "\n"))
    else:
        if fmt == "json":
            print(json.dumps(js, indent=2, ensure_ascii=False))
        elif fmt == "both":
            print(md)
            print(json.dumps(js, indent=2, ensure_ascii=False))
        else:
            sys.stdout.write(md)


def _fail(args, findings: List[Finding]) -> int:
    if args.fail_on:
        lim = SEVERITIES.index(args.fail_on)
        if any(SEVERITIES.index(f.severity or "P3") <= lim for f in findings):
            return 1
    return 0


def cmd_check(args) -> int:
    prefs = _setup(args)
    _guard_out(args.out, args.export)
    model = read_export(args.export)
    findings = run_checks(model, prefs, only=args.only)
    md = checklist_md(findings, model, args.min_severity)
    _emit(args, md, findings_json(findings, model), "checklist" if args.format == "md" else "findings")
    return _fail(args, findings)


def cmd_diff(args) -> int:
    prefs = _setup(args)
    _guard_out(args.out, args.old, args.new)
    a, b = read_export(args.old), read_export(args.new)
    if args.old_findings:
        with open(args.old_findings, encoding="utf-8") as fh:
            old_f = [Finding.from_dict(d) for d in json.load(fh)["findings"]]
    else:
        old_f = run_checks(a, prefs, only=args.only)
    new_f = run_checks(b, prefs, only=args.only)
    d = full_diff(a, b, old_f, new_f)
    _emit(args, diff_md(d), d, "diff")
    return _fail(args, new_f)


def cmd_list(args) -> int:
    prefs = _setup(args)
    from .engine import check_enabled
    for cid in sorted(REGISTRY):
        cd = REGISTRY[cid]
        print("%-30s %s  %-13s %-8s %s" % (
            cid, cd.default_severity, cd.group, "on" if check_enabled(cd, prefs) else "off",
            ("[%s] " % cd.origin if cd.origin and not cd.origin.startswith("savant_spotcheck") else "")
            + cd.title))
    return 0


def cmd_model(args) -> int:
    model = read_export(args.export)
    print(json.dumps(model.to_dict(), indent=2, ensure_ascii=False))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="spotcheck",
        description="Read-only spot checks for Savant host configuration exports.")
    p.add_argument("--version", action="version", version="savant-config-spotcheck " + __version__)
    sub = p.add_subparsers(dest="cmd", required=True)

    def common(sp, out=True):
        sp.add_argument("--config", help="preferences file (spotcheck.json or .toml); default: ./spotcheck.json|toml")
        sp.add_argument("--plugins", action="append", help="plugin directory or file (repeatable); default: ./plugins")
        sp.add_argument("--dictionary", action="append", help="extra dictionary file, one word per line (repeatable)")
        sp.add_argument("--only", action="append", help="run only this check id (repeatable)")
        sp.add_argument("--min-severity", choices=SEVERITIES, help="hide findings below this level in the checklist")
        sp.add_argument("--fail-on", choices=SEVERITIES, help="exit 1 if any finding is at or above this level")
        sp.add_argument("--format", choices=("md", "json", "both"), default="md")
        sp.add_argument("--out", help="write output files into this directory instead of stdout")

    c = sub.add_parser("check", help="spot-check one export and print a fix checklist")
    c.add_argument("export", help="extracted .rpmConfig folder, or a .zip of one")
    common(c)
    c.set_defaults(func=cmd_check)

    d = sub.add_parser("diff", help="compare two exports and mark prior findings fixed or still open")
    d.add_argument("old")
    d.add_argument("new")
    d.add_argument("--old-findings", help="findings JSON from an earlier run, instead of re-running on OLD")
    common(d)
    d.set_defaults(func=cmd_diff)

    l = sub.add_parser("list-checks", help="list registered checks (built-in and plugins)")
    l.add_argument("--config")
    l.add_argument("--plugins", action="append")
    l.add_argument("--dictionary", action="append")
    l.set_defaults(func=cmd_list)

    m = sub.add_parser("model", help="dump the normalized model as JSON")
    m.add_argument("export")
    m.set_defaults(func=cmd_model)
    return p


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except FileNotFoundError as exc:
        sys.stderr.write("error: %s\n" % exc)
        return 2


if __name__ == "__main__":
    sys.exit(main())
