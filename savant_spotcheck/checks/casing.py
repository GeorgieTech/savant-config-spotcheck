"""Casing consistency: brand casing, look-alike variants, same word cased differently."""
from __future__ import annotations

import re
from collections import Counter
from typing import Dict, List

from ..engine import Finding, register_check
from ._util import norm_variant as norm, plain

STOPWORDS = {"a", "an", "and", "at", "for", "in", "of", "on", "or", "the", "to", "with", "by"}
WORD_RE = re.compile(r"[A-Za-z][A-Za-z']*")
SHORT_KINDS_EXCLUDED = ("bos_format",)


def _brand_regexes(ctx):
    cached = ctx.cache.get("brand_re")
    if cached is None:
        cached = []
        for key, canon in ctx.prefs.brand_casing.items():
            parts = [re.escape(p) for p in re.split(r"[ \-]+", key) if p]
            pat = r"(?<![A-Za-z0-9])" + r"[ \-]?".join(parts) + r"(?![A-Za-z0-9])"
            cached.append((re.compile(pat, re.I), canon))
        ctx.cache["brand_re"] = cached
    return cached


@register_check("casing.brand", default_severity="P2", group="safe_text",
                title="Brand or acronym not in its standard casing")
def brand(model, ctx):
    """Compare against the brand casing map (built-in defaults plus the preference file)."""
    rx = _brand_regexes(ctx)
    for l in model.labels:
        text = l.text
        fixed = text
        bad = []
        for pat, canon in rx:
            def repl(m, canon=canon):
                if m.group(0) != canon:
                    bad.append((m.group(0), canon))
                return canon
            fixed = pat.sub(repl, fixed)
        if bad:
            yield Finding(
                check="casing.brand", location_file=l.file, location_path=l.path,
                current=text, suggested=fixed, user_facing=l.user_facing,
                note="Use " + ", ".join("%s (found %s)" % (c, f) for f, c in bad[:3]) + ".")


def apply_brand(text, ctx):
    for pat, canon in _brand_regexes(ctx):
        text = pat.sub(canon, text)
    return text


def _variant_groups(model, ctx) -> Dict[str, Counter]:
    cached = ctx.cache.get("variants")
    if cached is not None:
        return cached
    groups: Dict[str, Counter] = {}
    for l in model.labels:
        t = l.text.strip()
        if l.kind in SHORT_KINDS_EXCLUDED or not t or "\n" in t or len(t) > 60:
            continue
        k = norm(t)
        if len(k) < 3 or k.isdigit():
            continue
        groups.setdefault(k, Counter())[t] += 1
    cached = {k: c for k, c in groups.items() if len(c) > 1}
    ctx.cache["variants"] = cached
    return cached


@register_check("casing.variant", default_severity="P2", group="needs_retest",
                title="Same label written different ways (AppleTV vs Apple TV, case, spacing)")
def variant(model, ctx):
    """Labels that differ only by case, spacing or punctuation, across names, aliases and titles."""
    groups = _variant_groups(model, ctx)
    for l in model.labels:
        t = l.text.strip()
        c = groups.get(norm(t)) if t and l.kind not in SHORT_KINDS_EXCLUDED else None
        if not c or t not in c or "\n" in t or len(t) > 60:
            continue
        ranked = c.most_common()
        top_n = ranked[0][1]
        winners = [x for x, n in ranked if n == top_n]
        if len(winners) == 1:
            if t == winners[0]:
                continue
            sug = apply_brand(winners[0], ctx)
            if t == sug:
                continue
            note = "Most common spelling in the export is %r." % sug
        else:
            sug = None
            note = "Spellings are tied (%s); pick one." % ", ".join(repr(w) for w in winners)
        yield Finding(
            check="casing.variant", location_file=l.file, location_path=l.path,
            current=l.text, suggested=sug, user_facing=l.user_facing,
            note=note + " Variants: " + ", ".join(repr(x) for x, _ in ranked)
            + ". Component and zone names are keys elsewhere; rename them everywhere and retest.")


@register_check("casing.word", default_severity="P2", group="safe_text",
                title="Same word cased differently across labels")
def word_case(model, ctx):
    """A word used with more than one casing (Kitchen / kitchen) in user-facing labels."""
    variants = _variant_groups(model, ctx)
    brand_keys = {k.replace(" ", "").replace("-", "") for k in ctx.prefs.brand_casing}
    counts: Dict[str, Counter] = {}
    for l in model.labels:
        if not l.user_facing or l.kind in SHORT_KINDS_EXCLUDED:
            continue
        for w in WORD_RE.findall(plain(l.text)):
            lw = w.lower()
            if len(lw) < 3 or w.isupper() or lw in STOPWORDS or lw.replace("-", "") in brand_keys:
                continue
            counts.setdefault(lw, Counter())[w] += 1
    multi = {lw: c for lw, c in counts.items() if len(c) > 1}
    for l in model.labels:
        if not l.user_facing or l.kind in SHORT_KINDS_EXCLUDED:
            continue
        if norm(l.text) in variants:
            continue  # casing.variant already covers the whole label
        for w in set(WORD_RE.findall(plain(l.text))):
            if w.isupper():
                continue
            c = multi.get(w.lower())
            if not c or w not in c:
                continue
            ranked = c.most_common()
            if ranked[0][1] == ranked[1][1] or w == ranked[0][0]:
                if ranked[0][1] != ranked[1][1]:
                    continue
                sug_word = None
            else:
                sug_word = ranked[0][0]
            fixed = re.sub(r"\b%s\b" % re.escape(w), sug_word, l.text) if sug_word else None
            yield Finding(
                check="casing.word", location_file=l.file, location_path=l.path,
                current=l.text, suggested=fixed, user_facing=True,
                note="%r is also written %s elsewhere." % (
                    w, ", ".join(repr(x) for x, _ in ranked if x != w)))
