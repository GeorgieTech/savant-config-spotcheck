"""Compare two exports' normalized models, and track which findings were fixed."""
from __future__ import annotations

import difflib
from typing import Any, Dict, Iterable, List, Optional, Tuple

from .engine import Finding
from .model import Model
from .checks._util import norm

RENAME_RATIO = 0.8


def _names_diff(old: Iterable[str], new: Iterable[str]) -> Dict[str, Any]:
    o, n = set(old), set(new)
    removed, added = sorted(o - n), sorted(n - o)
    renamed: List[Tuple[str, str]] = []
    for r in list(removed):
        best, best_ratio = None, 0.0
        for a in added:
            ratio = 1.0 if norm(r) == norm(a) else difflib.SequenceMatcher(None, r, a).ratio()
            if ratio > best_ratio:
                best, best_ratio = a, ratio
        if best is not None and best_ratio >= RENAME_RATIO:
            renamed.append((r, best))
            removed.remove(r)
            added.remove(best)
    return {"added": added, "removed": removed, "renamed": renamed}




def _services_diff(a: Model, b: Model) -> Dict[str, Any]:
    def sig(m: Model) -> Dict[Tuple[str, str, str, str], str]:
        d = {}
        for room, es in m.service_order.items():
            for e in es:
                d[(room, e.service_type, e.component, e.variant)] = e.alias
        return d
    sa, sb = sig(a), sig(b)
    added = ["%s: %s (%s)" % (k[0], sb[k], k[1]) for k in sorted(set(sb) - set(sa))]
    removed = ["%s: %s (%s)" % (k[0], sa[k], k[1]) for k in sorted(set(sa) - set(sb))]
    renamed = [("%s: %s" % (k[0], sa[k]), "%s: %s" % (k[0], sb[k]))
               for k in sorted(set(sa) & set(sb)) if sa[k] != sb[k]]
    return {"added": added, "removed": removed, "renamed": renamed}


def _labels_diff(a: Model, b: Model) -> Dict[str, Any]:
    la = {(l.file, l.path): l for l in a.labels}
    lb = {(l.file, l.path): l for l in b.labels}
    changed = [{"kind": lb[k].kind, "file": k[0], "path": k[1], "old": la[k].text, "new": lb[k].text}
               for k in sorted(set(la) & set(lb)) if la[k].text != lb[k].text]
    gone = [la[k] for k in sorted(set(la) - set(lb))]
    new = [lb[k] for k in sorted(set(lb) - set(la))]
    renamed: List[Tuple[str, str]] = []
    # a label that moved to a new key path with similar text is a rename, not add+remove
    new_by_kind: Dict[str, List[Any]] = {}
    for l in new:
        new_by_kind.setdefault(l.kind, []).append(l)
    still_gone = []
    for g in gone:
        cands = new_by_kind.get(g.kind, [])
        pick = None
        for c in cands:
            if c.text != g.text and difflib.SequenceMatcher(None, g.text, c.text).ratio() >= RENAME_RATIO:
                pick = c
                break
        if pick is not None:
            renamed.append((g.text, pick.text))
            cands.remove(pick)
            new.remove(pick)
        else:
            still_gone.append(g)
    brief = lambda l: {"text": l.text, "kind": l.kind, "file": l.file, "path": l.path}  # noqa: E731
    return {"changed": changed, "added": [brief(l) for l in new],
            "removed": [brief(l) for l in still_gone], "renamed": renamed}


def _order_changes(a: Model, b: Model) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    if a.app.use_custom != b.app.use_custom:
        out.append({"scope": "house-wide", "what": "useCustomOrder changed: %s \u2192 %s" % (
            a.app.use_custom, b.app.use_custom)})
    ga = {g.name: [s.alias for s in g.subs] for g in a.app.groups}
    gb = {g.name: [s.alias for s in g.subs] for g in b.app.groups}
    if [g.name for g in a.app.groups] != [g.name for g in b.app.groups] and \
            set(ga) == set(gb):
        out.append({"scope": "house-wide categories", "what": "category order changed",
                    "old": ", ".join(g.name for g in a.app.groups),
                    "new": ", ".join(g.name for g in b.app.groups)})
    for name in sorted(set(ga) & set(gb)):
        if ga[name] != gb[name]:
            same = sorted(ga[name]) == sorted(gb[name])
            out.append({"scope": "house-wide: %s" % name,
                        "what": "order changed" if same else "entries changed",
                        "old": ", ".join(ga[name]), "new": ", ".join(gb[name])})
    for room in sorted(set(a.service_order) & set(b.service_order)):
        va = [e.alias for e in a.service_order[room] if e.show and e.enabled]
        vb = [e.alias for e in b.service_order[room] if e.show and e.enabled]
        if va != vb and sorted(va) == sorted(vb):
            out.append({"scope": "room: %s" % room, "what": "service order changed",
                        "old": ", ".join(va), "new": ", ".join(vb)})
    pa = {g.name: g for g in a.primary_groups()}
    pb = {g.name: g for g in b.primary_groups()}
    if [g.name for g in a.primary_groups()] != [g.name for g in b.primary_groups()] and set(pa) == set(pb):
        out.append({"scope": "room groups", "what": "group order changed",
                    "old": ", ".join(pa), "new": ", ".join(pb)})
    for name in sorted(set(pa) & set(pb)):
        if pa[name].rooms != pb[name].rooms:
            same = sorted(pa[name].rooms) == sorted(pb[name].rooms)
            out.append({"scope": "group: %s" % name,
                        "what": "room order changed" if same else "membership changed",
                        "old": ", ".join(pa[name].rooms), "new": ", ".join(pb[name].rooms)})
    return out


def diff_models(a: Model, b: Model) -> Dict[str, Any]:
    comp = _names_diff(a.components, b.components)
    comp["changed"] = ["%s: %s %s \u2192 %s %s" % (
        n, a.components[n].manufacturer, a.components[n].model,
        b.components[n].manufacturer, b.components[n].model)
        for n in sorted(set(a.components) & set(b.components))
        if (a.components[n].manufacturer, a.components[n].model)
        != (b.components[n].manufacturer, b.components[n].model)]
    return {
        "zones": _names_diff(a.zones, b.zones),
        "rooms": _names_diff(a.rooms, b.rooms),
        "groups": _names_diff([g.name for g in a.primary_groups()], [g.name for g in b.primary_groups()]),
        "components": comp,
        "services": _services_diff(a, b),
        "labels": _labels_diff(a, b),
        "order": _order_changes(a, b),
    }


def diff_findings(old: List[Finding], new: List[Finding]) -> Dict[str, Any]:
    """Mark prior findings as fixed or still open, and list what is new.

    Same check + location + text -> still open. Same check + location but the text changed ->
    changed in place (usually a partial fix or a different typo). Otherwise it is fixed (old) or new.
    """
    new_keys = {f.key(): f for f in new}
    old_keys = {f.key(): f for f in old}
    new_loc = {(f.check, f.location_file, f.location_path): f for f in new}
    still, fixed, changed = [], [], []
    for f in old:
        if f.key() in new_keys:
            still.append(new_keys[f.key()])
            continue
        n = new_loc.get((f.check, f.location_file, f.location_path))
        if n is not None:
            d = n.to_dict()
            d["was"] = f.current
            changed.append(d)
        else:
            fixed.append(f)
    changed_new_keys = {(c["check"], c["location"]["file"], c["location"]["path"]) for c in changed}
    brand_new = [f for f in new if f.key() not in old_keys
                 and (f.check, f.location_file, f.location_path) not in changed_new_keys]
    # a location that no longer exists is only "fixed" if the old finding is really gone
    return {
        "summary": {"fixed": len(fixed), "still_open": len(still), "new": len(brand_new),
                    "changed": len(changed)},
        "fixed": [f.to_dict() for f in fixed],
        "still_open": [f.to_dict() for f in still],
        "new": [f.to_dict() for f in brand_new],
        "changed": changed,
    }


def full_diff(a: Model, b: Model, old_findings: List[Finding], new_findings: List[Finding]) -> Dict[str, Any]:
    return {
        "old": {"name": a.name}, "new": {"name": b.name},
        "changes": diff_models(a, b),
        "findings": diff_findings(old_findings, new_findings),
    }
