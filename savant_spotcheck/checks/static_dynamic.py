"""Static text that probably wants live feedback. Heuristic, always advisory."""
from __future__ import annotations

import re

from ..engine import Finding, register_check

STATUS_RE = re.compile(
    r"(\b(on|off|open|opened|closed|locked|unlocked|armed|disarmed|status|playing|running|"
    r"idle|heating|cooling)\b|\d\s*°|:\s*$)", re.I)


@register_check("labels.static_dynamic", default_severity="P3", group="decision",
                title="Static label that reads like a live status")
def static_dynamic(model, ctx):
    """A static label whose wording describes a state that could be fed live."""
    extra = ctx.option("static_dynamic_words", [])
    extra_re = re.compile(r"\b(%s)\b" % "|".join(map(re.escape, extra)), re.I) if extra else None
    for l in model.labels:
        if l.kind != "bos_title" or l.extra.get("role") != "label" or l.extra.get("dynamic"):
            continue
        t = l.text.strip()
        if not t or len(t) > 60:
            continue
        if STATUS_RE.search(t) or (extra_re and extra_re.search(t)):
            yield Finding(
                check="labels.static_dynamic", location_file=l.file, location_path=l.path,
                current=l.text, user_facing=True,
                note=("Static text that sounds like a status. If a state exists for it, a dynamic "
                      "label would stay correct on its own. Heuristic, verify before changing."))
