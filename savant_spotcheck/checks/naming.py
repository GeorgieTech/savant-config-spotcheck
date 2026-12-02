"""Naming checks: whitespace in names, duplicates, hidden collisions, empty groups."""
from __future__ import annotations

from typing import Dict, List

from ..engine import Finding, register_check
from ._util import NAME_KINDS, collapse, norm


def _all_names(model) -> Dict[str, List[str]]:
    names: Dict[str, List[str]] = {}
    for l in model.labels:
        if l.kind in NAME_KINDS:
            names.setdefault(norm(l.text), [])
            if l.text not in names[norm(l.text)]:
                names[norm(l.text)].append(l.text)
    return names


@register_check("naming.trailing_space", default_severity="P2", group="needs_retest",
                title="Zone, room, group or component name has stray whitespace")
def trailing_space(model, ctx):
    """Names are keys across several files, so whitespace here is more than cosmetic."""
    names = _all_names(model)
    for l in model.labels:
        if l.kind not in NAME_KINDS:
            continue
        clean = collapse(l.text)
        if clean == l.text:
            continue
        collides = any(t != l.text for t in names.get(norm(l.text), []))
        yield Finding(
            check="naming.trailing_space", location_file=l.file, location_path=l.path,
            current=l.text, suggested=clean, user_facing=l.user_facing,
            severity="P1" if collides and l.user_facing else None,
            note=("Leading, trailing or doubled whitespace in a %s. Names are used as keys in "
                  "several files, so rename it everywhere and retest.%s"
                  % (l.kind.replace("_", " "),
                     " It also collides with a name that looks identical." if collides else "")))


def _group_labels(model):
    src = model.primary_groups()[0].source if model.primary_groups() else ""
    return [l for l in model.labels if l.kind == "group_name" and l.file == src]


@register_check("naming.duplicate", default_severity="P2", group="decision",
                title="Name duplicated across rooms, zones or room groups")
def duplicate(model, ctx):
    """Exact or near-identical names (case, spacing, punctuation) used for different things."""
    groups = model.primary_groups()
    glabels = _group_labels(model)
    # 1. duplicate group names
    seen: Dict[str, List] = {}
    for l in glabels:
        seen.setdefault(norm(l.text), []).append(l)
    for k, ls in seen.items():
        if len(ls) > 1:
            for l in ls[1:]:
                yield Finding(check="naming.duplicate", location_file=l.file, location_path=l.path,
                              current=l.text, severity="P1",
                              note="Another room group has the same (or look-alike) name: %s."
                                   % ", ".join(repr(x.text) for x in ls if x is not l))
    # 2. room/zone vs group
    rooms = model.rooms
    zones = {n: z for n, z in model.zones.items()
             if z.kind in ("user", "resource") and n not in rooms}
    for l in glabels:
        key = norm(l.text)
        for rname, r in rooms.items():
            if norm(rname) != key:
                continue
            exact = rname == l.text
            if not r.shown:
                continue  # reported by naming.hidden_collision
            yield Finding(
                check="naming.duplicate", location_file=l.file, location_path=l.path,
                current=l.text, severity=None if exact else "P1",
                note=("A room group and a room share the name %r%s." %
                      (rname, "" if exact else " (differs only by case, spacing or punctuation)")))
    # 3. near-duplicate rooms
    by_norm: Dict[str, List[str]] = {}
    for rname in rooms:
        by_norm.setdefault(norm(rname), []).append(rname)
    for k, names in by_norm.items():
        if len(names) > 1:
            lab = next((l for l in model.labels if l.kind == "room_name" and l.text == names[1]), None)
            yield Finding(check="naming.duplicate",
                          location_file=lab.file if lab else "", location_path=lab.path if lab else "",
                          current=names[1], severity="P1",
                          note="Room names look identical: %s." % ", ".join(repr(n) for n in names))


@register_check("naming.hidden_collision", default_severity="P2", group="decision",
                title="A hidden room or zone collides with a room group name")
def hidden_collision(model, ctx):
    """A hidden room, or a resource zone, has the same name as a group or visible room."""
    glabels = _group_labels(model)
    hidden = {}
    for n, r in model.rooms.items():
        if not r.shown:
            hidden[norm(n)] = n
    for n, z in model.zones.items():
        if z.kind == "resource" and n not in model.rooms:
            hidden.setdefault(norm(n), n)
    for l in glabels:
        h = hidden.get(norm(l.text))
        if h is not None:
            yield Finding(
                check="naming.hidden_collision", location_file=l.file, location_path=l.path,
                current=l.text, user_facing=True,
                note=("A hidden room or zone named %r collides with this room group name. "
                      "Hidden items can still be matched by name in integrations and voice." % h))


@register_check("naming.empty_group", default_severity="P2", group="decision",
                title="Room group with no rooms")
def empty_group(model, ctx):
    """A room group with no members shows as an empty entry or does nothing."""
    for g in model.primary_groups():
        if not g.rooms and not g.other:
            lab = next((l for l in model.labels if l.kind == "group_name"
                        and l.text == g.name and l.file == g.source), None)
            yield Finding(check="naming.empty_group", location_file=g.source,
                          location_path=lab.path if lab else "group[%s]" % g.name,
                          current=g.name, note="This room group has no rooms in it.")
