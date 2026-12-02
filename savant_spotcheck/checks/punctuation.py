"""Punctuation and whitespace in labels."""
from __future__ import annotations

import re

from ..engine import Finding, register_check
from ._util import NAME_KINDS, plain

CURLY = "\u2018\u2019\u201b\u02bc"
CURLY_DQ = "\u201c\u201d"
ODD_SPACE = "\u00a0\u2009\u200b\u202f\u3000"
ABBREV_RE = re.compile(r"\b(no|st|ave|rd|blvd|ft|fl|mr|mrs|dr|vs|etc|inc|ln)\.$", re.I)


@register_check("punctuation.whitespace", default_severity="P2", group="safe_text",
                title="Leading, trailing or doubled spaces in a label")
def whitespace(model, ctx):
    """Leading/trailing/double/odd spaces. Name kinds are covered by naming.trailing_space."""
    for l in model.labels:
        if l.kind in NAME_KINDS:
            continue
        t = plain(l.text)
        problems = []
        if t != t.strip(" \t"):
            problems.append("leading or trailing space")
        if re.search(r"[^\S\n]{2,}", t.strip(" \t")):
            problems.append("double space")
        if any(c in t for c in ODD_SPACE):
            problems.append("non-breaking or zero-width space")
        if re.search(r"[\t\r]", t):
            problems.append("tab or carriage return")
        if not problems:
            continue
        fixed = re.sub(r"[ \t]+\n", "\n", l.text.strip(" \t"))
        fixed = re.sub(r"[^\S\n]{2,}", " ", fixed)
        for c in ODD_SPACE:
            fixed = fixed.replace(c, " " if c != "\u200b" else "")
        yield Finding(
            check="punctuation.whitespace", location_file=l.file, location_path=l.path,
            current=l.text, suggested=fixed, user_facing=l.user_facing,
            note="; ".join(problems).capitalize() + ".")


@register_check("punctuation.apostrophe", default_severity="P2", group="safe_text",
                title="Curly vs straight apostrophes or quotes")
def apostrophe(model, ctx):
    """Flag the minority apostrophe style (or the configured style)."""
    style = ctx.option("apostrophe_style", "auto")
    curly = straight = 0
    for l in model.labels:
        curly += sum(l.text.count(c) for c in CURLY)
        straight += l.text.count("'")
    if style == "auto":
        style = "curly" if curly > straight else "straight"
    for l in model.labels:
        t = l.text
        has_curly = any(c in t for c in CURLY + CURLY_DQ)
        has_odd = "`" in t or "\u00b4" in t
        if style == "straight" and (has_curly or has_odd):
            fixed = t
            for c in CURLY:
                fixed = fixed.replace(c, "'")
            for c in CURLY_DQ:
                fixed = fixed.replace(c, '"')
            fixed = fixed.replace("`", "'").replace("\u00b4", "'")
            yield Finding(check="punctuation.apostrophe", location_file=l.file,
                          location_path=l.path, current=t, suggested=fixed,
                          user_facing=l.user_facing,
                          note="Curly or accent-mark quote; the export mostly uses straight apostrophes.")
        elif style == "curly" and "'" in t:
            yield Finding(check="punctuation.apostrophe", location_file=l.file,
                          location_path=l.path, current=t,
                          suggested=t.replace("'", "\u2019"), user_facing=l.user_facing,
                          note="Straight apostrophe; the export mostly uses curly ones.")


@register_check("punctuation.stray", default_severity="P2", group="safe_text",
                title="Stray periods, commas and spacing around punctuation")
def stray(model, ctx):
    """Trailing period on a short label, doubled punctuation, space before punctuation."""
    for l in model.labels:
        t = plain(l.text)
        if "\n" in t or l.kind == "bos_format":
            lines = t.split("\n")
        else:
            lines = [t]
        issues = []
        fixed = l.text
        for line in lines:
            s = line.strip()
            if not s:
                continue
            words = s.split()
            if (s.endswith(".") and not s.endswith("..") and s.count(".") == 1
                    and len(words) <= 6 and not ABBREV_RE.search(s)):
                issues.append("trailing period on a short label")
            if re.search(r"(?<!\.)\.\.(?!\.)", s) or re.search(r",,|\.,|,\.", s):
                issues.append("doubled punctuation")
            if re.search(r"\s([,.;:!]|\?(?!\?))(?!\d)", s) and not re.search(r"\s\.\.\.", s):
                issues.append("space before punctuation")
        if not issues:
            continue
        fixed = re.sub(r"(?<![.\s])\.\s*$", "", fixed) if "trailing period on a short label" in issues else fixed
        fixed = re.sub(r"(?<!\.)\.\.(?!\.)", ".", fixed)
        fixed = re.sub(r",,", ",", fixed)
        fixed = re.sub(r"\s+([,.;:!?])(?!\d)", r"\1", fixed)
        yield Finding(
            check="punctuation.stray", location_file=l.file, location_path=l.path,
            current=l.text, suggested=fixed if fixed != l.text else None,
            user_facing=l.user_facing, note="; ".join(sorted(set(issues))).capitalize() + ".")
