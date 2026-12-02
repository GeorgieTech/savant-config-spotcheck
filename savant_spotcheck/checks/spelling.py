"""Spelling: small built-in wordlist, custom dictionary, likely-typo detection."""
from __future__ import annotations

import re
from typing import Dict, List, Optional, Set

from ..engine import Finding, register_check
from ._util import plain
from .wordlist import COMMON_TYPOS, WORDS

TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z']*")
SUFFIXES = ("s", "es", "ed", "ing", "er", "ers", "'s")


def _damerau_one(a: str, b: str) -> bool:
    """True if a and b are exactly one edit apart (insert, delete, substitute, swap)."""
    if a == b:
        return False
    la, lb = len(a), len(b)
    if abs(la - lb) > 1:
        return False
    if la == lb:
        diffs = [i for i in range(la) if a[i] != b[i]]
        if len(diffs) == 1:
            return True
        return (len(diffs) == 2 and diffs[1] == diffs[0] + 1
                and a[diffs[0]] == b[diffs[1]] and a[diffs[1]] == b[diffs[0]])
    if la > lb:
        a, b = b, a
    i = 0
    while i < len(a) and a[i] == b[i]:
        i += 1
    return a[i:] == b[i + 1:]


def _deletes(w: str) -> Set[str]:
    return {w[:i] + w[i + 1:] for i in range(len(w))}


def _build_index() -> Dict[str, List[str]]:
    idx: Dict[str, List[str]] = {}
    for w in WORDS:
        if len(w) < 4:
            continue
        for k in {w} | _deletes(w):
            idx.setdefault(k, []).append(w)
    return idx


_INDEX = _build_index()


def known(word: str, extra: Set[str]) -> bool:
    w = word.lower().strip("'")
    if w in WORDS or w in extra:
        return True
    for suf in SUFFIXES:
        if w.endswith(suf) and (w[: -len(suf)] in WORDS or w[: -len(suf)] in extra):
            return True
        if suf in ("ed", "ing") and w.endswith(suf):
            stem = w[: -len(suf)]
            if stem + "e" in WORDS or (len(stem) > 2 and stem[-1] == stem[-2] and stem[:-1] in WORDS):
                return True
    return False


def suggest(word: str) -> Optional[str]:
    """Return a single likely correction for ``word``, or None."""
    w = word.lower()
    if w in COMMON_TYPOS:
        return COMMON_TYPOS[w]
    if len(w) < 5:
        return None
    cands = set()
    for k in {w} | _deletes(w):
        cands.update(_INDEX.get(k, ()))
    cands = {c for c in cands if _damerau_one(w, c)}
    if len(cands) == 1:
        return cands.pop()
    return None


def _match_case(orig: str, fix: str) -> str:
    if orig.isupper():
        return fix.upper()
    if orig[:1].isupper():
        return fix[:1].upper() + fix[1:]
    return fix


@register_check("spelling.typo", default_severity="P2", group="safe_text",
                title="Likely typo in a label or name")
def typo(model, ctx):
    """Flag known misspellings (P1) and words one edit away from a known word (P2)."""
    extra = set(ctx.dictionary) | {k.replace("-", "") for k in ctx.prefs.brand_casing} \
        | set(ctx.prefs.brand_casing)
    for l in model.labels:
        if l.kind in ("workflow_name",) and len(l.text) > 80:
            continue
        text = plain(l.text)
        reported: Set[str] = set()
        for tok in TOKEN_RE.findall(text):
            base = tok[:-2] if tok.lower().endswith("'s") else tok
            if len(base) < 4 or base.isupper() or any(c.isupper() for c in base[1:]):
                continue
            lw = base.lower()
            if lw in reported or lw in extra:
                continue
            fix = None
            certain = False
            if lw in COMMON_TYPOS:
                fix, certain = COMMON_TYPOS[lw], True
            elif not known(base, extra):
                fix = suggest(base)
            if not fix:
                continue
            reported.add(lw)
            suggested = re.sub(r"\b%s\b" % re.escape(base), _match_case(base, fix), l.text, count=1)
            yield Finding(
                check="spelling.typo", location_file=l.file, location_path=l.path,
                current=l.text, suggested=suggested, user_facing=l.user_facing,
                severity="P1" if certain else "P2",
                note=("%r is a known misspelling of %r." % (base, fix) if certain else
                      "%r looks like a typo of %r. If it is intentional, add it to the dictionary "
                      "preference." % (base, fix)))
