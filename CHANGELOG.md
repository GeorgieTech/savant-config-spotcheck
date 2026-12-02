# Changelog

## 1.0.0

First release. A read-only command line tool, Python 3 standard library only.

- **Reader** for an extracted `.rpmConfig` folder or a `.zip` of one. Builds a normalized
  model of zones and rooms, room groups, components, services and per-room service order,
  the house-wide app order, user-facing labels, custom screens, workflow names, and
  dynamic-label state lists. Missing or unreadable files are skipped and reported.
- **Engine** with a check registry. Each finding has an id, check, severity (P1, P2, P3),
  location (file and key path), current text, optional suggested text, a user-facing flag,
  and a note.
- **Built-in checks (17):** spelling, three punctuation checks, three casing checks, two
  state-list checks, three ordering checks, static-vs-dynamic labels, four naming checks.
  See `CHECKS.md`.
- **Ranking:** P1 user-facing and wrong or confusing, P2 user-facing cosmetic or
  consistency, P3 programmer-only or advisory. Configurable per check.
- **`check`** command: Markdown fix checklist (safe text-only fixes, needs retest,
  programmer decisions) and JSON.
- **`diff OLD NEW`** command: added, removed and renamed zones, groups, components,
  services and labels; order changes; and which prior findings are fixed, still open, new,
  or changed in place.
- **Plugins and preferences:** drop Python modules in `plugins/` that register checks with
  `@register_check`, swap built-in checks, or filter findings with `@register_finding_hook`.
  A `spotcheck.json` (or `.toml` on Python 3.11+) file enables, disables or re-ranks any
  check, and adds dictionary words, brand casing, ignore patterns and options. One example
  plugin included.
- Guard that refuses to write output inside an export folder.
- Unit tests built on a small synthetic export with generic names.
