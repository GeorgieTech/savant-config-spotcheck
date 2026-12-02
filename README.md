# savant-config-spotcheck

A read-only tool for reading a Savant host configuration export (`.rpmConfig`) and producing a fix checklist before the configuration ships. It spot-checks naming, spelling, punctuation, casing, ordering, trigger state lists and similar config-level details, ranks what it finds (P1 to P3), and can compare two exports to show what was fixed.

It never changes an export or a live host. It reports what it finds and recommends; the programmer decides.

Version 1.0.0. Python 3 standard library only (no packages to install). Developed and tested on Python 3.13; written to run on 3.9 and later. TOML preference files need 3.11 or later; JSON works everywhere.

## Install

```
git clone <this repo> && cd savant-config-spotcheck
python3 -m savant_spotcheck --help        # run in place, nothing to install
pip install -e .                          # optional: adds the `spotcheck` command
```

## Usage

Point it at an extracted `.rpmConfig` folder or at a `.zip` that contains one.

```
spotcheck check EXPORT                        # Markdown checklist on stdout
spotcheck check EXPORT --out output/          # writes output/checklist.md
spotcheck check EXPORT --format both --out output/   # checklist plus findings.json
spotcheck check EXPORT --min-severity P2      # hide P3 advisories
spotcheck check EXPORT --fail-on P1           # exit 1 if any P1 (for scripts)
spotcheck diff OLD NEW --out output/          # compare two exports, mark findings fixed or open
spotcheck diff OLD NEW --old-findings output/findings.json
spotcheck list-checks                         # every registered check, built-in and plugin
spotcheck model EXPORT                        # dump the normalized model as JSON
```

(Without `pip install`, use `python3 -m savant_spotcheck` in place of `spotcheck`.)

Options shared by `check` and `diff`: `--config FILE`, `--plugins DIR` (repeatable), `--dictionary FILE` (repeatable), `--only CHECK_ID` (repeatable), `--min-severity`, `--fail-on`, `--format md|json|both`, `--out DIR`.

## What it reads

Zones and rooms, room groups, components, services and per-room service order, the house-wide app group order (including whether custom order is on), user-facing labels (custom screens, data tables), workflow names, and dynamic-label state lists. Files that are not in an export are skipped and listed as "not present". See `CHECKS.md` for the exact files.

## What it checks

- Spelling and punctuation in labels and names: likely typos, stray periods, curly vs straight apostrophes, double spaces, leading and trailing whitespace.
- Casing consistency: brand casing, and the same label written different ways (`AppleTV` vs `Apple TV`).
- Naming: duplicate or look-alike names across rooms and groups, whitespace in names, hidden rooms that collide with group names, empty groups.
- Ordering: house-wide group order vs natural numeric order (for example 4, 1, 2, 3), per-room service order, and room order inside groups. When custom order is on, the house-wide order drives the app and the per-room order may not.
- Trigger state lists: empty state lists, blank entries, placeholder and state count mismatches.
- Static vs dynamic labels: static text that reads like a live status (heuristic, advisory).

Each check is described in `CHECKS.md`, with its source file and pitfalls.

## Output

**Markdown checklist** (`check`): findings grouped as safe text-only fixes, needs retest, and programmer decisions. Within each group they are ranked P1 to P3. Repeated findings with the same text are collapsed into one line with their locations.

**JSON** (`--format json` or `both`): every finding with `id`, `check`, `severity`, `location` (`file` and key `path`), `current`, optional `suggested`, `user_facing`, `group` and `note`, plus a summary and the files read.

**Diff** (`diff OLD NEW`): added, removed and renamed zones, groups, components, services and labels, order changes, and each prior finding marked fixed, still open, changed in place, or new.

**Ranking:** P1 is user-facing and wrong or confusing. P2 is user-facing cosmetic or consistency. P3 is programmer-only or advisory.

## Preferences and plugins

Everything below works without editing the core.

**Preferences file.** `spotcheck.json` (or `spotcheck.toml`) in the working directory, or `--config FILE`. See `spotcheck.example.json`.

| Key | Effect |
|---|---|
| `plugins` | extra plugin directories or files |
| `checks.<id>.enabled` | turn a check on or off |
| `checks.<id>.severity` | re-rank a check |
| `checks.<id>.group` | move a check's findings to another checklist group |
| `dictionary`, `dictionary_file` | words the spelling check should accept |
| `brand_casing` | brand and acronym casing map (merged over the defaults) |
| `ignore` | patterns to drop findings: a regex on the text, or `{check, file, path, current}` |
| `rank.demote_non_user_facing` | keep programmer-only findings at their normal rank (default: demote to P3) |
| `rank.min_severity` | default checklist cutoff |
| `options` | check options such as `apostrophe_style` and `static_dynamic_words` |

**Plugins.** Put a `.py` file in `plugins/` (the default), or in any directory given with `--plugins` or the preferences file. Importing it registers its checks.

```python
from savant_spotcheck.engine import Finding, register_check

@register_check("mine.long_room_names", default_severity="P2", group="decision")
def long_room_names(model, ctx):
    for label in model.labels_of("room_name"):
        if len(label.text) > 20:
            yield Finding("mine.long_room_names", label.file, label.path, label.text,
                          note="Long room names get cut off on small screens.")
```

- `@register_check(id, default_severity, group=..., enabled_by_default=True, replace=False)`. Use `replace=True` to swap a built-in check for your own.
- `@register_finding_hook` runs on every finding; return it (changed or not) or `None` to drop it.
- A check receives the normalized model (`model.rooms`, `model.labels`, `model.service_order`, `model.app`, and so on) and a context with `ctx.option(name)`, `ctx.dictionary` and `ctx.prefs`.
- `plugins/example_plugin.py` is a working example. It is off by default; enable it with `{"checks": {"example.placeholder_text": {"enabled": true}}}`.

## Read-only promise

- Files are opened for reading only. SQLite files are opened read-only and immutable, or from a private temp copy when they come from a zip.
- Output is written only where you point `--out`. The tool refuses to write inside the export folder.
- Nothing connects to a host. It only reads files you give it.

## Privacy rule

**Never commit a real export, or anything generated from one.** Exports and reports contain room names, device names, addresses and credentials. `.gitignore` excludes `*.rpmConfig`, `*.zip` and `output/` as a safety net. Keep preferences files and dictionaries that contain real names out of the repo as well. Test data in this repo is synthetic and generic only.

## Tests

```
python3 -m unittest discover -s tests -t .
```

The tests build a small synthetic export (generic room and device names) and check the reader, every built-in check, preferences, plugins, the diff, the outputs, and that exports are never modified.

## Layout

```
savant_spotcheck/   reader, model, engine, diff, report, cli, checks/
plugins/            drop-in checks (one example included)
tests/              unittest suite and the synthetic export builder
CHECKS.md           every check: source file, flags, pitfalls
```

## License

All rights reserved. Private repository. See `LICENSE`.
