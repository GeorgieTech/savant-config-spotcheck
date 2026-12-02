"""Ordering checks: house-wide app order, per-room service order, group members."""
from __future__ import annotations

from ..engine import Finding, register_check
from ..model import kp
from ._util import describe_seq, sequence_problems, sorted_seq

APP_FILE = "savantAppServiceGroupOrder.plist"
ROOM_FILE = "serviceOrder.plist"


def _custom(model) -> bool:
    return bool(model.app.use_custom)


@register_check("ordering.house_wide", default_severity="P1", group="needs_retest",
                title="House-wide app group order is not natural numeric order")
def house_wide(model, ctx):
    """House-wide custom group order does not match natural numeric order (e.g. 4, 1, 2, 3)."""
    app = model.app
    if not app.present:
        return
    custom = _custom(model)
    for g in app.groups:
        items = [(s.alias, (ci, s)) for ci, s in enumerate(g.subs)]
        for prefix, seq, misplaced in sequence_problems(items):
            first = misplaced[0]
            ci = first[2][0]
            moved = ", ".join(m[1] for m in misplaced)
            if custom:
                note = ("useCustomOrder is true, so this house-wide order drives the app in every "
                        "room; the per-room order may not. Move %s to its natural place." % moved)
            else:
                note = ("useCustomOrder is false, so this order is not driving the app right now; "
                        "it will matter if custom order is turned on. Out of place: %s." % moved)
            yield Finding(
                check="ordering.house_wide", location_file=APP_FILE,
                location_path=kp("serviceOrderHierarchy", g.index, "children", ci),
                current=describe_seq(seq), suggested=sorted_seq(seq),
                user_facing=custom, note=note)


@register_check("ordering.per_room", default_severity="P1", group="needs_retest",
                title="Per-room service order is not natural numeric order")
def per_room(model, ctx):
    """A room's visible service list has a numbered series out of natural order."""
    custom = bool(model.app.use_custom)
    for room, entries in model.service_order.items():
        visible = [e for e in entries if e.show and e.enabled]
        items = [(e.alias, e) for e in visible]
        for prefix, seq, misplaced in sequence_problems(items):
            e = misplaced[0][2]
            if custom:
                note = ("House-wide custom order is on and drives the app, so this per-room order "
                        "may not change what users see. Fix the house-wide order first.")
            else:
                note = "Per-room order drives the app (custom order is off)."
            yield Finding(
                check="ordering.per_room", location_file=ROOM_FILE, location_path=e.path,
                current="%s: %s" % (room, describe_seq(seq)),
                suggested=sorted_seq(seq), user_facing=not custom, note=note)


@register_check("ordering.group_members", default_severity="P2", group="needs_retest",
                title="Room group order or room order inside a group is not numeric")
def group_members(model, ctx):
    """Rooms inside a group, or the groups themselves, have a numbered series out of order."""
    groups = model.primary_groups()
    for gi, g in enumerate(groups):
        items = [(r, i) for i, r in enumerate(g.rooms)]
        for prefix, seq, misplaced in sequence_problems(items):
            yield Finding(
                check="ordering.group_members", location_file=g.source,
                location_path="group[%s].rooms" % g.name, current="%s: %s" % (g.name, describe_seq(seq)),
                suggested=sorted_seq(seq), note="Rooms in this group are not in numeric order.")
    for prefix, seq, misplaced in sequence_problems([(g.name, i) for i, g in enumerate(groups)]):
        yield Finding(
            check="ordering.group_members",
            location_file=groups[0].source if groups else "", location_path="groups",
            current=describe_seq(seq), suggested=sorted_seq(seq),
            note="Room groups are not in numeric order.")
