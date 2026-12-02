"""Small helpers shared by the built-in checks."""
from __future__ import annotations

import re
from typing import Iterable, List, Optional, Sequence, Tuple

NAME_KINDS = ("zone_name", "room_name", "group_name", "component_name")
PLACEHOLDER_PAREN_RE = re.compile(r"\(?__BO\$__\)?")
_TRAILING_NUM = re.compile(r"^(.*?)[\s\-_#]*(\d+)\s*$")


def norm(text: str) -> str:
    """Case, spacing and punctuation insensitive key."""
    return re.sub(r"[^0-9a-z]", "", text.casefold())


def norm_variant(text: str) -> str:
    """Key for look-alike labels: ignores case, spaces, and hyphens or dots inside words.

    'Wi-Fi' and 'WiFi' match; 'Vol -' and 'Vol +' do not.
    """
    s = re.sub(r"\s+", "", text.casefold())
    return re.sub(r"(?<=[0-9a-z])[-_.'\u2019](?=[0-9a-z])", "", s)


def plain(text: str) -> str:
    """Label text with dynamic placeholders swapped for a neutral token."""
    return PLACEHOLDER_PAREN_RE.sub("0", text)


def collapse(text: str) -> str:
    return " ".join(text.split())


def split_numbered(text: str) -> Optional[Tuple[str, int]]:
    """'AppleTV 12' -> ('appletv', 12). None if the text does not end in a number."""
    m = _TRAILING_NUM.match(text.strip())
    if not m:
        return None
    prefix = norm(m.group(1))
    if not prefix:
        return None
    return prefix, int(m.group(2))


def longest_increasing(nums: Sequence[int]) -> List[int]:
    """Indexes of one longest non-decreasing subsequence (repeats are allowed)."""
    n = len(nums)
    if n == 0:
        return []
    best = [1] * n
    prev = [-1] * n
    for i in range(n):
        for j in range(i):
            if nums[j] <= nums[i] and best[j] + 1 > best[i]:
                best[i] = best[j] + 1
                prev[i] = j
    end = max(range(n), key=lambda i: best[i])
    out = []
    while end != -1:
        out.append(end)
        end = prev[end]
    return out[::-1]


def sequence_problems(items: Iterable[Tuple[str, object]]):
    """Find numbered series that are not in natural order.

    ``items`` is (display text, ref) in on-screen order. Yields, per series that is out of
    order: (prefix, ordered list of (num, text, ref), misplaced list of (num, text, ref)).
    """
    series = {}
    for text, ref in items:
        sn = split_numbered(text)
        if sn:
            series.setdefault(sn[0], []).append((sn[1], text, ref))
    for prefix, seq in series.items():
        if len(seq) < 2:
            continue
        nums = [s[0] for s in seq]
        if nums == sorted(nums):
            continue
        keep = set(longest_increasing(nums))
        misplaced = [s for i, s in enumerate(seq) if i not in keep]
        yield prefix, seq, misplaced


def describe_seq(seq: Sequence[Tuple[int, str, object]]) -> str:
    return ", ".join(s[1] for s in seq)


def sorted_seq(seq: Sequence[Tuple[int, str, object]]) -> str:
    return ", ".join(s[1] for s in sorted(seq, key=lambda s: s[0]))
