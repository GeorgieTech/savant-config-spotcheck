# savant-config-spotcheck

A skill set for reading a Savant host configuration export (`.rpmConfig`) and spot-checking it before it ships to a client. It's read-only: it never changes a config. It reports what it finds and produces a checklist of fixes for the programmer to decide on.

## What it checks

- **Spelling and punctuation** in user-facing labels and names: typos, stray periods, curly vs straight apostrophes, double spaces, trailing whitespace, inconsistent brand casing (for example `DirecTV`).
- **Device naming consistency**: component names vs service aliases (for example `AppleTV 1` vs `Apple TV 1`), numbering gaps, and names that HomeKit or other integrations match on exactly.
- **Zone and room naming**: duplicate or near-duplicate names across zones and room groups, hidden equipment zones, and orphan or unused zones.
- **Room group ordering**: group membership and order, empty groups, and names that clash with existing zones.
- **Service index ordering**: house-wide custom service group order (`savantAppServiceGroupOrder.plist`) vs per-room service order (`serviceOrder.plist`), and where each one actually drives the app.
- **Static vs dynamic labels**: places where a static text label could be a dynamic label with live feedback, such as status, power state, or zone state.
- **Trigger state lists**: triggers with empty or incomplete state lists.
- **Leftovers**: references to renamed or removed rooms, devices, or services.

## Output

1. A findings file with every item, where it lives in the export, and whether it's user-facing or programmer-only.
2. A fix checklist split into safe text-only fixes, fixes that need a retest, and decisions for the programmer.
3. Open items marked `needs: X`. Nothing is guessed.

## Ground rules

- Read-only. No edits to the export or the live host.
- No credentials, IP addresses, MACs, serials, or client details in this repo.
- Technical calls stay with the programmer. The checklist recommends; it doesn't decide.

## Status

Initial scaffold, Dec 2, 2026. Check modules and the checklist template come next.
