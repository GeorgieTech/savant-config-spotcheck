"""Markdown checklist and JSON output."""
from __future__ import annotations

from collections import OrderedDict
from typing import Any, Dict, Iterable, List, Optional

from . import __version__
from .engine import GROUP_TITLES, GROUPS, SEVERITIES, Finding

MAX_LOCS = 4


def summarize(findings: Iterable[Finding]) -> Dict[str, Any]:
    fs = list(findings)
    by_sev = {s: 0 for s in SEVERITIES}
    by_check: Dict[str, int] = {}
    for f in fs:
        by_sev[f.severity or "P3"] = by_sev.get(f.severity or "P3", 0) + 1
        by_check[f.check] = by_check.get(f.check, 0) + 1
    return {"total": len(fs), "by_severity": by_sev, "by_check": dict(sorted(by_check.items()))}


def findings_json(findings: List[Finding], model, extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    d: Dict[str, Any] = {
        "tool": "savant-config-spotcheck", "version": __version__,
        "export": {"name": model.name, "source_kind": model.source_kind,
                   "files_read": model.files, "files_missing": model.missing,
                   "warnings": model.warnings,
                   "use_custom_order": model.app.use_custom},
        "summary": summarize(findings),
        "findings": [f.to_dict() for f in findings],
    }
    if extra:
        d.update(extra)
    return d


def _fmt(s: Optional[str], limit: int = 140) -> str:
    s = (s or "").replace("\n", "\\n")
    if len(s) > limit:
        s = s[: limit - 1] + "\u2026"
    return s.replace("`", "'")


def _group_lines(findings: List[Finding], status: Optional[Dict[str, str]] = None) -> List[str]:
    """One checklist line per distinct (check, current, suggested); locations are collapsed."""
    buckets: "OrderedDict[tuple, List[Finding]]" = OrderedDict()
    for f in findings:
        buckets.setdefault((f.severity, f.check, f.current, f.suggested, f.note), []).append(f)
    lines = []
    for (sev, check, cur, sug, note), fs in buckets.items():
        head = "- [ ] **%s** `%s` " % (sev, check)
        head += "`%s`" % _fmt(cur)
        if sug is not None:
            head += " \u2192 `%s`" % _fmt(sug)
        if not fs[0].user_facing:
            head += " _(programmer-only)_"
        lines.append(head)
        if note:
            lines.append("  - %s" % note)
        locs = ["`%s` `%s`" % (f.location_file, _fmt(f.location_path, 80)) for f in fs[:MAX_LOCS]]
        more = len(fs) - MAX_LOCS
        lines.append("  - where: " + "; ".join(locs) + (" (+%d more)" % more if more > 0 else ""))
        lines.append("  - id: " + ", ".join("`%s`" % f.id for f in fs[:MAX_LOCS])
                     + (" \u2026" if more > 0 else ""))
    return lines


def checklist_md(findings: List[Finding], model, min_severity: str = "P3",
                 title: str = "Savant configuration spot-check") -> str:
    limit = SEVERITIES.index(min_severity)
    fs = [f for f in findings if SEVERITIES.index(f.severity or "P3") <= limit]
    s = summarize(fs)
    out = ["# %s" % title, "",
           "Export: `%s` (%s)  " % (model.name, model.source_kind),
           "Tool: savant-config-spotcheck %s. Read-only: the export was not modified." % __version__, ""]
    if model.app.present:
        out.append("House-wide custom order (`useCustomOrder`): **%s**. When it is on, the house-wide "
                   "order drives the app and per-room order may not." %
                   ("on" if model.app.use_custom else "off"))
        out.append("")
    out.append("**%d finding(s):** P1 %d, P2 %d, P3 %d" % (
        s["total"], s["by_severity"]["P1"], s["by_severity"]["P2"], s["by_severity"]["P3"]))
    out.append("")
    if model.missing:
        out.append("Not present in this export (skipped): " + ", ".join("`%s`" % m for m in model.missing))
        out.append("")
    for w in model.warnings:
        out.append("> warning: %s" % w)
    if model.warnings:
        out.append("")
    for g in GROUPS:
        gf = [f for f in fs if f.group == g]
        out.append("## %s (%d)" % (GROUP_TITLES[g], len(gf)))
        out.append("")
        if not gf:
            out.append("_Nothing here._")
            out.append("")
            continue
        for sev in SEVERITIES:
            sf = [f for f in gf if f.severity == sev]
            if not sf:
                continue
            out.append("### %s (%d)" % (sev, len(sf)))
            out.append("")
            out.extend(_group_lines(sf))
            out.append("")
    return "\n".join(out).rstrip() + "\n"


# ---------------------------------------------------------------------------
# diff report
# ---------------------------------------------------------------------------


def _lst(title: str, items: List[str], cap: int = 60) -> List[str]:
    if not items:
        return []
    out = ["**%s (%d)**" % (title, len(items)), ""]
    out += ["- %s" % i for i in items[:cap]]
    if len(items) > cap:
        out.append("- \u2026 and %d more (see the JSON)" % (len(items) - cap))
    out.append("")
    return out


def diff_md(d: Dict[str, Any]) -> str:
    out = ["# Savant configuration diff", "",
           "Old: `%s`  " % d["old"]["name"], "New: `%s`" % d["new"]["name"], "",
           "Read-only comparison of the normalized models.", ""]
    st = d["findings"]["summary"]
    out += ["## Prior findings", "",
            "Fixed: **%d**, still open: **%d**, new: **%d**, changed in place: **%d**" % (
                st["fixed"], st["still_open"], st["new"], st["changed"]), ""]
    for key, label in (("still_open", "Still open"), ("new", "New"), ("changed", "Changed in place"),
                       ("fixed", "Fixed")):
        items = d["findings"][key]
        if not items:
            continue
        out.append("### %s (%d)" % (label, len(items)))
        out.append("")
        for it in items[:80]:
            cur = it.get("current", "")
            extra = ""
            if key == "changed":
                extra = " (was `%s`)" % _fmt(it.get("was"))
            out.append("- **%s** `%s` `%s`%s \u2014 `%s` `%s`" % (
                it["severity"], it["check"], _fmt(cur), extra, it["location"]["file"],
                _fmt(it["location"]["path"], 70)))
        if len(items) > 80:
            out.append("- \u2026 and %d more (see the JSON)" % (len(items) - 80))
        out.append("")
    ch = d["changes"]
    out += ["## What changed", ""]
    any_change = False
    for sect, title in (("zones", "Zones"), ("rooms", "Rooms"), ("groups", "Room groups"),
                        ("components", "Components"), ("services", "Services (per room)")):
        c = ch[sect]
        if c["added"] or c["removed"] or c["renamed"] or c.get("changed"):
            any_change = True
            out.append("### %s" % title)
            out.append("")
            out += _lst("Added", [str(x) for x in c["added"]])
            out += _lst("Removed", [str(x) for x in c["removed"]])
            out += _lst("Renamed", ["`%s` \u2192 `%s`" % tuple(x) for x in c["renamed"]])
            out += _lst("Changed", [str(x) for x in c.get("changed", [])])
    lab = ch["labels"]
    if lab["changed"] or lab["added"] or lab["removed"] or lab["renamed"]:
        any_change = True
        out.append("### Labels")
        out.append("")
        out += _lst("Text changed", ["`%s` \u2192 `%s` (%s, `%s`)" % (
            _fmt(c["old"], 60), _fmt(c["new"], 60), c["kind"], _fmt(c["path"], 50)) for c in lab["changed"]],
            cap=120)
        out += _lst("Added", ["`%s` (%s)" % (_fmt(a["text"], 60), a["kind"]) for a in lab["added"]], cap=40)
        out += _lst("Removed", ["`%s` (%s)" % (_fmt(a["text"], 60), a["kind"]) for a in lab["removed"]], cap=40)
        out += _lst("Moved or renamed", ["`%s` \u2192 `%s`" % (_fmt(o, 60), _fmt(n, 60))
                                         for o, n in lab["renamed"]], cap=40)
    od = ch["order"]
    if od:
        any_change = True
        out += ["### Order changes", ""]
        for o in od:
            out.append("- **%s** %s" % (o["scope"], o["what"]))
            if "old" in o:
                out.append("  - old: %s" % _fmt(o["old"], 200))
                out.append("  - new: %s" % _fmt(o["new"], 200))
        out.append("")
    if not any_change:
        out += ["_No differences in the normalized models._", ""]
    return "\n".join(out).rstrip() + "\n"
