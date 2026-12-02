"""Trigger and dynamic-label state lists."""
from __future__ import annotations

from ..engine import Finding, register_check


@register_check("triggers.empty_states", default_severity="P1", group="needs_retest",
                title="Dynamic label or trigger with an empty state list")
def empty_states(model, ctx):
    """A dynamic label shows placeholders but its state list is empty or has blank entries."""
    covered = set()
    for d in model.dynamic_labels:
        covered.add(d.path + ".states")
        blank = [i for i, s in enumerate(d.states)
                 if (isinstance(s, dict) and not str(s.get("state", "")).strip())
                 or (isinstance(s, str) and not s.strip())]
        if d.placeholders > 0 and not d.states:
            yield Finding(
                check="triggers.empty_states", location_file=d.file, location_path=d.path,
                current=d.fmt, note=("The text expects %d live value(s) but the state list is empty, "
                                     "so users see the default or a raw placeholder." % d.placeholders))
        elif d.has_states_key and not d.states and d.placeholders == 0:
            yield Finding(
                check="triggers.empty_states", location_file=d.file, location_path=d.path,
                current=d.fmt, severity="P2",
                note="Dynamic label has an empty state list and no placeholder. Make it static or add the state.")
        for i in blank:
            yield Finding(
                check="triggers.empty_states", location_file=d.file,
                location_path="%s.states[%d]" % (d.path, i), current=d.fmt,
                note="State list entry %d is blank." % i)
    for s in model.state_lists:
        if s.path in covered or s.states:
            continue
        if s.path.endswith(".properties.state"):
            yield Finding(
                check="triggers.empty_states", location_file=s.file, location_path=s.path,
                current=s.context, user_facing=False,
                note="Button has an empty state binding, so it gives no feedback. Fine if intended.")
        else:
            yield Finding(
                check="triggers.empty_states", location_file=s.file, location_path=s.path,
                current=s.context, severity="P2", user_facing=False,
                note="A state list here is empty.")


@register_check("triggers.placeholder_mismatch", default_severity="P1", group="needs_retest",
                title="Number of placeholders does not match the number of states")
def placeholder_mismatch(model, ctx):
    """Dynamic label text has more or fewer placeholders than states."""
    for d in model.dynamic_labels:
        if d.states and d.placeholders != len(d.states):
            yield Finding(
                check="triggers.placeholder_mismatch", location_file=d.file, location_path=d.path,
                current=d.fmt,
                note="Text has %d placeholder(s) but the state list has %d entr%s."
                     % (d.placeholders, len(d.states), "y" if len(d.states) == 1 else "ies"))
