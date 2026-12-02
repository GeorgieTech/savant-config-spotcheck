# Checks

Every check is read-only. Each one lists where it reads, what it flags, its default
severity and checklist group, and the pitfalls to know before acting on a finding.

**Severity.** P1 is user-facing and wrong or confusing. P2 is user-facing cosmetic or
consistency. P3 is programmer-only or advisory. A finding that is not user-facing is
demoted to P3 unless `rank.demote_non_user_facing` is `false`. Override any check's
severity with `checks.<id>.severity`.

**Groups.** `safe_text` means a text-only edit where nothing else refers to the string.
`needs_retest` means the change touches an order, a key or a binding, so retest after.
`decision` means the programmer chooses.

**User-facing.** Room names (shown rooms), group names, service aliases that are shown and
enabled, house-wide group aliases, custom screen titles and text, and workflow names are
user-facing. Component names, hidden rooms, hidden services and data-table values are not.

## spelling.typo

- **Source:** every label the reader collects, from all files below.
- **Flags:** words in a small built-in table of known misspellings (P1), and words one edit
  away from exactly one known word (P2), such as a doubled or missing letter.
- **Group / default:** `safe_text`, P2 (P1 for the known-misspelling table).
- **Pitfalls:**
  - The built-in wordlist is small on purpose. Words that are not close to a known word are
    never flagged, so a clean result does not prove the spelling is right.
  - Names of people and brands can look like typos. Add them to `dictionary` or
    `dictionary_file`.
  - Words shorter than 4 letters, all-caps words and mixed-case words such as `AppleTV`
    are skipped.
  - Regional spellings (theater / theatre) are both accepted.

## punctuation.whitespace

- **Source:** all labels except zone, room, group and component names (those go to
  `naming.trailing_space`).
- **Flags:** leading or trailing spaces, double spaces, non-breaking or zero-width spaces,
  tabs.
- **Group / default:** `safe_text`, P2.
- **Pitfalls:** a trailing space on a button title can be hard to see in the editor.
  Trailing spaces on names are keys elsewhere; they are handled by the naming check.

## punctuation.apostrophe

- **Source:** all labels.
- **Flags:** the minority apostrophe style. By default the style most used in the export
  wins; set `options.apostrophe_style` to `straight` or `curly` to force one. Backticks and
  accent marks used as apostrophes are always flagged in straight mode.
- **Group / default:** `safe_text`, P2.
- **Pitfalls:** an export that is entirely one style produces no findings in auto mode.
  Set the option if you want your house style enforced.

## punctuation.stray

- **Source:** all labels.
- **Flags:** a trailing period on a short label, doubled punctuation (`..`, `,,`, `.,`),
  and a space before a comma, period, colon, semicolon or exclamation mark.
- **Group / default:** `safe_text`, P2.
- **Pitfalls:** abbreviations such as `No.` and `Ave.` are skipped. Runs of question marks
  (often a placeholder label) are not treated as spacing errors. Ellipses are left alone.

## casing.brand

- **Source:** all labels.
- **Flags:** a brand or acronym whose casing differs from the brand casing map. The built-in
  map covers common AV and smart-home terms (DirecTV, HDMI, HVAC, HomeKit, Wi-Fi, TV and so
  on). Add or change entries with `brand_casing`. Keys written with spaces or hyphens also
  match the joined form, so `apple tv` matches `AppleTV`, `Apple TV` and `apple-tv`.
- **Group / default:** `safe_text`, P2.
- **Pitfalls:** component names are keys in several files, so renaming one is not a
  text-only fix; those findings are P3 and the note says so. There is no default entry for
  Apple TV, because the right choice is a house style call. Add one if you want it enforced.

## casing.variant

- **Source:** all labels, including component names, zone names and aliases.
- **Flags:** labels that differ only by case, spacing, or hyphens and dots inside words
  (`AppleTV 1` vs `Apple TV 1`, `Living room` vs `Living Room`). The most common form is
  suggested, adjusted to the brand casing map. Ties are reported without a suggestion.
- **Group / default:** `needs_retest`, P2.
- **Pitfalls:** the alias a user sees and the component name it points to are different
  fields. Changing one does not change the other. `Vol -` and `Vol +` are not treated as
  variants. Format strings and labels over 60 characters are skipped.

## casing.word

- **Source:** user-facing labels.
- **Flags:** a word written with more than one casing (`Kitchen` and `kitchen`) when the
  whole label is not already covered by `casing.variant`.
- **Group / default:** `safe_text`, P2.
- **Pitfalls:** all-caps words are treated as acronyms and ignored. Short words and common
  small words (and, of, the) are ignored.

## triggers.empty_states

- **Source:** custom screens in `bos/*.json`: dynamic labels (`states`, `formatString`) and
  button `state` bindings; also any list under a key such as `states` or `stateList` in
  `statusNotificationServiceRequestMap.plist`.
- **Flags:** dynamic text with placeholders but an empty state list (P1), blank state
  entries (P1), a dynamic label with an empty list and no placeholder (P2), and a button with
  an empty state binding (advisory, P3).
- **Group / default:** `needs_retest`, P1.
- **Pitfalls:** an empty button state is sometimes intended (a button that only sends a
  command). Trigger conditions inside workflow files are not parsed in 1.0.0; only their
  names are read.

## triggers.placeholder_mismatch

- **Source:** custom screens, dynamic labels.
- **Flags:** the number of `(__BO$__)` placeholders in the text differs from the number of
  states.
- **Group / default:** `needs_retest`, P1.
- **Pitfalls:** none known beyond the placeholder token itself; if a different token is used
  in your Blueprint version the count will be zero.

## ordering.house_wide

- **Source:** `savantAppServiceGroupOrder.plist` (`useCustomOrder`,
  `serviceOrderHierarchy`, `serviceGroupAliases`, `serviceChildAliases`).
- **Flags:** inside each app group, a numbered series (such as `AppleTV 1` to `AppleTV 4`)
  that is not in natural numeric order, for example 4, 1, 2, 3. The finding points at the
  entry that is out of place and suggests the sorted order.
- **Group / default:** `needs_retest`, P1.
- **Pitfalls:**
  - When `useCustomOrder` is true this order drives the app in every room. When it is false
    the finding is advisory (P3), because the order is not in use.
  - The entry the check blames is the one whose move fixes the sequence with the fewest
    changes. Other tiles that are not numbered are ignored, so they can sit anywhere.
  - Reordering here changes every room at once. Retest on a device.

## ordering.per_room

- **Source:** `serviceOrder.plist` (`ServiceOrderPerZone`).
- **Flags:** in a room's visible, enabled services, a numbered series out of natural order.
- **Group / default:** `needs_retest`, P1 when custom order is off, advisory P3 when it is on.
- **Pitfalls:** when `useCustomOrder` is true, the house-wide order drives the app and a
  correct per-room order may not change what users see. A per-room order can look right in
  Blueprint and still render differently in the app. Hidden entries are skipped.

## ordering.group_members

- **Source:** `globalZoneOrganization.plist`, or the `RoomGroups`, `RoomGroupMap` and
  `Rooms` tables in `serviceImplementation.sqlite` when the plist is not present.
- **Flags:** rooms inside a group, or the groups themselves, with a numbered series out of
  order (`Bedroom 2` before `Bedroom 1`).
- **Group / default:** `needs_retest`, P2.
- **Pitfalls:** only numbered series are judged. Alphabetical or floor-by-floor order is a
  preference and is not checked.

## labels.static_dynamic

- **Source:** custom screens.
- **Flags:** a static label whose wording reads like a status (on, off, open, locked, a
  temperature, a trailing colon). Add words with `options.static_dynamic_words`.
- **Group / default:** `decision`, P3.
- **Pitfalls:** this is a heuristic. Many static labels are correct. It only suggests
  looking for a state that could feed the text.

## naming.trailing_space

- **Source:** zone, room, group and component names, wherever they appear.
- **Flags:** leading, trailing or doubled whitespace in a name. P1 when the trimmed name
  collides with another name that looks identical.
- **Group / default:** `needs_retest`, P2.
- **Pitfalls:** names are keys. The same name appears in several files, so a finding is
  reported once per file. Rename everywhere, then retest.

## naming.duplicate

- **Source:** room names and group names (global zone organization, or the SQLite tables).
- **Flags:** two groups with the same or look-alike name (P1); a group and a visible room
  with the same name (P2), or look-alike names (P1); two rooms with look-alike names (P1).
- **Group / default:** `decision`, P2.
- **Pitfalls:** sharing a name between a room and its own group is sometimes deliberate.
  Hidden rooms are reported by `naming.hidden_collision` instead.

## naming.hidden_collision

- **Source:** hidden rooms (not shown) and resource zones, compared with group names.
- **Flags:** a hidden room or zone whose name matches a room group.
- **Group / default:** `decision`, P2.
- **Pitfalls:** hidden items can still be matched by name from integrations and voice, so a
  clash can matter even though nobody sees it on screen.

## naming.empty_group

- **Source:** room groups.
- **Flags:** a group with no rooms. The catch-all "other rooms" group is skipped.
- **Group / default:** `decision`, P2.
- **Pitfalls:** a group can be empty on purpose while a floor is being built.

## Where the reader looks

| What | File |
|---|---|
| Zones and components | `zoneInfo.plist`, `zoneConfig.xml`, `serviceImplementation.sqlite` (`Zones`, `Rooms`) |
| Room groups | `globalZoneOrganization.plist`, `serviceImplementation.sqlite` (`RoomGroups`, `RoomGroupMap`) |
| Services and per-room order | `serviceOrder.plist` (`ServiceOrderPerZone`, `ServiceAliasMapping`, `GlobalServicePreferences`) |
| House-wide app order | `savantAppServiceGroupOrder.plist` |
| Labels | `bos/*.json`, `bos/map.json`, `dataTableInfo.plist`, `componentDataInfo.plist` |
| Workflows | folder names under `workflows/` |

Files that are not in an export are listed as "not present" and skipped.

## Not covered in 1.0.0

Strings in `customStrings.sqlite` and `appLocalizations.plist`, trigger conditions inside
workflow files, and live-host state. Add them with a plugin.
