import contextlib
import hashlib
import io
import json
import os
import shutil
import tempfile
import textwrap
import unittest
import zipfile

from savant_spotcheck import __version__
from savant_spotcheck import engine
from savant_spotcheck.cli import main as cli_main
from savant_spotcheck.diff import full_diff
from savant_spotcheck.engine import Preferences, load_builtin_checks, load_plugins, run_checks
from savant_spotcheck.reader import read_export
from savant_spotcheck.report import checklist_md, diff_md, findings_json
from tests.fixture import build_export

load_builtin_checks()


def tree_hash(root):
    h = hashlib.sha256()
    for dp, dn, fn in sorted(os.walk(root)):
        dn.sort()
        for f in sorted(fn):
            p = os.path.join(dp, f)
            h.update(os.path.relpath(p, root).encode())
            with open(p, "rb") as fh:
                h.update(fh.read())
    return h.hexdigest()


def zip_dir(src, dest, top="Sample.rpmConfig"):
    with zipfile.ZipFile(dest, "w") as z:
        for dp, _dn, fn in os.walk(src):
            for f in fn:
                p = os.path.join(dp, f)
                z.write(p, os.path.join(top, os.path.relpath(p, src)))
        z.writestr("__MACOSX/._Sample.rpmConfig", b"junk")


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.bad = build_export(os.path.join(self.tmp, "bad.rpmConfig"), fixed=False)
        self.good = build_export(os.path.join(self.tmp, "good.rpmConfig"), fixed=True)
        self._registry = dict(engine.REGISTRY)
        self._hooks = list(engine.FINDING_HOOKS)
        self._loaded = dict(engine._LOADED_PLUGIN_FILES)
        self.addCleanup(self._restore)
        quiet = contextlib.redirect_stdout(io.StringIO())
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)

    def _restore(self):
        engine.REGISTRY.clear()
        engine.REGISTRY.update(self._registry)
        engine.FINDING_HOOKS[:] = self._hooks
        engine._LOADED_PLUGIN_FILES.clear()
        engine._LOADED_PLUGIN_FILES.update(self._loaded)

    def by_check(self, findings):
        out = {}
        for f in findings:
            out.setdefault(f.check, []).append(f)
        return out


class ReaderTests(Base):
    def test_builds_model(self):
        m = read_export(self.bad)
        self.assertIn("Living Room", m.rooms)
        self.assertFalse(m.rooms["Gym"].shown)
        self.assertEqual([g.name for g in m.primary_groups()], ["Main Floor", "Upstairs", "Gym "])
        self.assertIn("AppleTV 1", m.components)
        self.assertEqual(m.components["AppleTV 1"].manufacturer, "Apple")
        self.assertTrue(m.app.use_custom)
        self.assertEqual([s.alias for s in m.app.groups[0].subs],
                         ["AppleTV 4", "AppleTV 1", "AppleTV 2", "AppleTV 3"])
        self.assertEqual(len(m.service_order["Theater"]), 4)
        self.assertEqual(len(m.dynamic_labels), 2)
        self.assertEqual([w.name for w in m.workflows], ["All Off"])

    def test_zip_matches_folder(self):
        z = os.path.join(self.tmp, "bad.zip")
        zip_dir(self.bad, z)
        a, b = read_export(self.bad).to_dict(), read_export(z).to_dict()
        for k in ("name", "source_kind"):
            a.pop(k), b.pop(k)
        self.assertEqual(a, b)

    def test_tolerates_missing_and_broken_files(self):
        d = os.path.join(self.tmp, "sparse")
        os.makedirs(d)
        with open(os.path.join(d, "zoneInfo.plist"), "wb") as fh:
            fh.write(b"not a plist")
        m = read_export(d)
        self.assertTrue(m.warnings)
        self.assertIn("serviceOrder.plist", m.missing)
        self.assertEqual(run_checks(m), [])

    def test_empty_folder(self):
        d = os.path.join(self.tmp, "empty")
        os.makedirs(d)
        self.assertEqual(run_checks(read_export(d)), [])


class CheckTests(Base):
    def setUp(self):
        super().setUp()
        self.f = self.by_check(run_checks(read_export(self.bad)))

    def test_clean_export_has_no_findings(self):
        self.assertEqual(run_checks(read_export(self.good)), [])

    def test_spelling(self):
        t = self.f["spelling.typo"][0]
        self.assertEqual((t.current, t.suggested, t.severity), ("Kitchn Music", "Kitchen Music", "P1"))

    def test_punctuation(self):
        cur = {f.current for f in self.f["punctuation.whitespace"]}
        self.assertEqual(cur, {"Cool Mode ", "Pool  Heater"})
        self.assertEqual(self.f["punctuation.stray"][0].suggested, "Don't Panic")
        self.assertEqual(self.f["punctuation.apostrophe"][0].suggested, "Can't Wait")

    def test_casing(self):
        brand = self.f["casing.brand"]
        self.assertTrue(all(f.current == "Directv Box" and f.suggested == "DirecTV Box" for f in brand))
        self.assertTrue(all(not f.user_facing and f.severity == "P3" for f in brand))
        var = {(f.current, f.suggested) for f in self.f["casing.variant"]}
        self.assertIn(("Apple TV 1", "AppleTV 1"), var)

    def test_trigger_states(self):
        self.assertEqual(self.f["triggers.empty_states"][0].severity, "P1")
        self.assertIn("Living Room", self.f["triggers.empty_states"][0].current)
        self.assertIn("2 placeholder", self.f["triggers.placeholder_mismatch"][0].note)

    def test_ordering(self):
        hw = self.f["ordering.house_wide"][0]
        self.assertEqual(hw.severity, "P1")
        self.assertTrue(hw.user_facing)
        self.assertEqual(hw.current, "AppleTV 4, AppleTV 1, AppleTV 2, AppleTV 3")
        self.assertEqual(hw.suggested, "AppleTV 1, AppleTV 2, AppleTV 3, AppleTV 4")
        self.assertIn("useCustomOrder is true", hw.note)
        pr = self.f["ordering.per_room"]
        self.assertEqual(len(pr), 1)  # hidden entries and ordered rooms are ignored
        self.assertEqual(pr[0].severity, "P3")  # custom order on: advisory only
        self.assertIn("may not change", pr[0].note)
        self.assertEqual(self.f["ordering.group_members"][0].current, "Upstairs: Bedroom 2, Bedroom 1")

    def test_per_room_is_user_facing_when_custom_order_is_off(self):
        m = read_export(self.bad)
        m.app.use_custom = False
        fs = self.by_check(run_checks(m))
        self.assertEqual(fs["ordering.per_room"][0].severity, "P1")
        self.assertFalse(fs["ordering.house_wide"][0].user_facing)
        self.assertEqual(fs["ordering.house_wide"][0].severity, "P3")

    def test_static_dynamic(self):
        self.assertEqual(self.f["labels.static_dynamic"][0].current, "Status: On")
        self.assertEqual(self.f["labels.static_dynamic"][0].severity, "P3")

    def test_naming(self):
        self.assertEqual(len(self.f["naming.trailing_space"]), 2)  # plist and sqlite
        self.assertEqual(self.f["naming.empty_group"][0].current, "Gym ")
        self.assertEqual(self.f["naming.hidden_collision"][0].current, "Gym ")
        # a hidden room is reported as a hidden collision, not as a plain duplicate
        self.assertNotIn("naming.duplicate", self.f)

    def test_duplicate_group_names(self):
        from savant_spotcheck.model import Group, Label
        m = read_export(self.good)
        src = "globalZoneOrganization.plist"
        m.groups.append(Group(name="main floor", rooms=["Garage"], source=src))
        m.labels.append(Label("main floor", "group_name", src, "RPMZoneOrderList[9].RPMGroupName"))
        fs = self.by_check(run_checks(m))
        self.assertEqual(fs["naming.duplicate"][0].severity, "P1")
        self.assertEqual(fs["naming.duplicate"][0].current, "main floor")

    def test_finding_shape(self):
        for fs in self.f.values():
            for f in fs:
                d = f.to_dict()
                for k in ("id", "check", "severity", "location", "current", "user_facing", "note"):
                    self.assertIn(k, d)
                self.assertIn(d["severity"], ("P1", "P2", "P3"))
                self.assertEqual(set(d["location"]), {"file", "path"})


class PreferenceTests(Base):
    def run_with(self, data):
        return self.by_check(run_checks(read_export(self.bad), Preferences(data)))

    def test_disable_and_override_severity(self):
        f = self.run_with({"checks": {"spelling.typo": {"enabled": False},
                                      "triggers.empty_states": {"severity": "P3"}}})
        self.assertNotIn("spelling.typo", f)
        self.assertEqual(f["triggers.empty_states"][0].severity, "P3")

    def test_dictionary_and_brand_map(self):
        f = self.run_with({"dictionary": ["kitchn"]})
        self.assertNotIn("spelling.typo", f)
        f = self.run_with({"brand_casing": {"apple tv": "Apple TV"}})
        self.assertTrue(any(x.current.startswith("AppleTV") for x in f["casing.brand"]))

    def test_dictionary_file(self):
        p = os.path.join(self.tmp, "words.txt")
        with open(p, "w") as fh:
            fh.write("# custom\nkitchn\n")
        f = self.run_with({"dictionary_file": p})
        self.assertNotIn("spelling.typo", f)

    def test_ignore_patterns(self):
        f = self.run_with({"ignore": [{"check": "punctuation.*"}, "^Kitchn"]})
        self.assertFalse([k for k in f if k.startswith("punctuation")])
        self.assertNotIn("spelling.typo", f)
        f = self.run_with({"ignore": [{"file": "bos/*"}]})
        self.assertNotIn("triggers.empty_states", f)
        self.assertIn("ordering.house_wide", f)

    def test_demote_toggle_and_apostrophe_option(self):
        f = self.run_with({"rank": {"demote_non_user_facing": False}})
        self.assertEqual(f["casing.brand"][0].severity, "P2")
        f = self.run_with({"options": {"apostrophe_style": "curly"}})
        self.assertTrue(any(x.current == "Don't Panic." for x in f["punctuation.apostrophe"]))

    def test_json_preferences_file_and_cli(self):
        cfg = os.path.join(self.tmp, "spotcheck.json")
        with open(cfg, "w") as fh:
            json.dump({"checks": {"naming.empty_group": {"enabled": False}}}, fh)
        out = os.path.join(self.tmp, "out")
        rc = cli_main(["check", self.bad, "--config", cfg, "--format", "json", "--out", out])
        self.assertEqual(rc, 0)
        with open(os.path.join(out, "findings.json")) as fh:
            data = json.load(fh)
        self.assertNotIn("naming.empty_group", data["summary"]["by_check"])
        self.assertEqual(data["version"], __version__)


class PluginTests(Base):
    def write_plugin(self, name, body):
        d = os.path.join(self.tmp, "plug")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, name), "w") as fh:
            fh.write(textwrap.dedent(body))
        return d

    def test_plugin_adds_check_without_touching_core(self):
        d = self.write_plugin("mine.py", '''
            from savant_spotcheck.engine import Finding, register_check

            @register_check("mine.long_names", default_severity="P2")
            def long_names(model, ctx):
                for l in model.labels:
                    if l.kind == "room_name" and len(l.text) > 9:
                        yield Finding("mine.long_names", l.file, l.path, l.text, note="long")
        ''')
        load_plugins([d])
        f = self.by_check(run_checks(read_export(self.bad)))
        self.assertIn("mine.long_names", f)
        self.assertEqual(f["mine.long_names"][0].current, "Living Room")

    def test_plugin_can_be_disabled_by_default_and_enabled_by_preference(self):
        d = self.write_plugin("opt.py", '''
            from savant_spotcheck.engine import Finding, register_check

            @register_check("opt.always", default_severity="P3", enabled_by_default=False)
            def always(model, ctx):
                yield Finding("opt.always", "x", "y", "z")
        ''')
        load_plugins([d])
        m = read_export(self.bad)
        self.assertNotIn("opt.always", self.by_check(run_checks(m)))
        on = self.by_check(run_checks(m, Preferences({"checks": {"opt.always": {"enabled": True}}})))
        self.assertIn("opt.always", on)

    def test_plugin_can_swap_a_builtin_and_hook_findings(self):
        d = self.write_plugin("swap.py", '''
            from savant_spotcheck.engine import register_check, register_finding_hook

            @register_check("naming.empty_group", default_severity="P2", replace=True)
            def never(model, ctx):
                return []

            @register_finding_hook
            def bump(finding, ctx):
                if finding.check == "spelling.typo":
                    finding.note = "hooked"
                return finding
        ''')
        load_plugins([d])
        f = self.by_check(run_checks(read_export(self.bad)))
        self.assertNotIn("naming.empty_group", f)
        self.assertEqual(f["spelling.typo"][0].note, "hooked")

    def test_duplicate_id_without_replace_is_rejected(self):
        with self.assertRaises(ValueError):
            engine.register_check("spelling.typo")(lambda m, c: [])

    def test_shipped_example_plugin_loads_and_is_off_by_default(self):
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        load_plugins([os.path.join(here, "plugins")])
        self.assertIn("example.placeholder_text", engine.REGISTRY)
        m = read_export(self.bad)
        self.assertNotIn("example.placeholder_text", self.by_check(run_checks(m)))


class DiffTests(Base):
    def test_diff_marks_fixed_open_and_new(self):
        a, b = read_export(self.bad), read_export(self.good)
        fa, fb = run_checks(a), run_checks(b)
        d = full_diff(a, b, fa, fb)
        s = d["findings"]["summary"]
        self.assertEqual(s["still_open"], 0)
        self.assertEqual(s["new"], 0)
        self.assertEqual(s["fixed"] + s["changed"], len(fa))
        self.assertTrue(s["fixed"] > 10)
        # same export against itself: everything still open
        d2 = full_diff(a, a, fa, fa)
        self.assertEqual(d2["findings"]["summary"]["still_open"], len(fa))
        self.assertEqual(d2["findings"]["summary"]["fixed"], 0)

    def test_diff_reports_renames_and_order(self):
        a, b = read_export(self.bad), read_export(self.good)
        d = full_diff(a, b, [], [])["changes"]
        self.assertIn(("Gym ", "Gym"), [tuple(x) for x in d["groups"]["renamed"]])
        self.assertIn("Gym", d["rooms"]["removed"])
        self.assertTrue(any(o["scope"] == "house-wide: appletv" for o in d["order"]))
        self.assertTrue(any(o["scope"] == "group: Upstairs" for o in d["order"]))
        self.assertTrue(any(c["old"] == "Cool Mode " for c in d["labels"]["changed"]))
        self.assertTrue(any(o == "Kitchn Music" for o, n in
                            [(c["old"], c["new"]) for c in d["labels"]["changed"]]))

    def test_new_findings_detected(self):
        a, b = read_export(self.good), read_export(self.bad)
        d = full_diff(a, b, run_checks(a), run_checks(b))
        self.assertTrue(d["findings"]["summary"]["new"] > 10)

    def test_diff_cli_with_saved_findings(self):
        out = os.path.join(self.tmp, "o")
        cli_main(["check", self.bad, "--format", "json", "--out", out])
        rc = cli_main(["diff", self.bad, self.good, "--old-findings", os.path.join(out, "findings.json"),
                       "--format", "json", "--out", out])
        self.assertEqual(rc, 0)
        with open(os.path.join(out, "diff.json")) as fh:
            self.assertGreater(json.load(fh)["findings"]["summary"]["fixed"], 10)


class OutputAndSafetyTests(Base):
    def test_markdown_groups_and_severity(self):
        m = read_export(self.bad)
        md = checklist_md(run_checks(m), m)
        for heading in ("## Safe text-only fixes", "## Needs retest", "## Programmer decisions", "### P1"):
            self.assertIn(heading, md)
        self.assertIn("- [ ] **P1** `ordering.house_wide`", md)
        self.assertIn("Read-only", md)
        self.assertNotIn("**P3**", checklist_md(run_checks(m), m, min_severity="P2"))

    def test_diff_markdown_renders(self):
        a, b = read_export(self.bad), read_export(self.good)
        md = diff_md(full_diff(a, b, run_checks(a), run_checks(b)))
        self.assertIn("## Prior findings", md)
        self.assertIn("Fixed", md)

    def test_json_report(self):
        m = read_export(self.bad)
        js = findings_json(run_checks(m), m)
        json.dumps(js)
        self.assertEqual(js["summary"]["total"], len(js["findings"]))

    def test_never_modifies_export_folder_or_zip(self):
        z = os.path.join(self.tmp, "bad.zip")
        zip_dir(self.bad, z)
        before_dir = tree_hash(self.bad)
        with open(z, "rb") as fh:
            before_zip = hashlib.sha256(fh.read()).hexdigest()
        out = os.path.join(self.tmp, "o")
        cli_main(["check", self.bad, "--out", out, "--format", "both"])
        cli_main(["check", z, "--out", out])
        cli_main(["diff", self.bad, z, "--out", out])
        self.assertEqual(before_dir, tree_hash(self.bad))
        with open(z, "rb") as fh:
            self.assertEqual(before_zip, hashlib.sha256(fh.read()).hexdigest())

    def test_refuses_output_inside_export(self):
        with self.assertRaises(SystemExit):
            cli_main(["check", self.bad, "--out", os.path.join(self.bad, "report")])
        self.assertFalse(os.path.exists(os.path.join(self.bad, "report")))

    def test_fail_on_and_list_checks(self):
        self.assertEqual(cli_main(["check", self.bad, "--fail-on", "P1", "--out", self.tmp]), 1)
        self.assertEqual(cli_main(["check", self.good, "--fail-on", "P3", "--out", self.tmp]), 0)
        self.assertEqual(cli_main(["list-checks"]), 0)

    def test_missing_path_is_an_error_not_a_crash(self):
        self.assertEqual(cli_main(["check", os.path.join(self.tmp, "nope")]), 2)


if __name__ == "__main__":
    unittest.main()
