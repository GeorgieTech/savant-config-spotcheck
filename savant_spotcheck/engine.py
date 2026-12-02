"""Check registry, findings, ranking and the runner. Never writes to an export."""
from __future__ import annotations

import fnmatch
import hashlib
import importlib.util
import os
import re
import sys
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterable, List, Optional

from .model import Model

SEVERITIES = ("P1", "P2", "P3")
GROUPS = ("safe_text", "needs_retest", "decision")
GROUP_TITLES = {
    "safe_text": "Safe text-only fixes",
    "needs_retest": "Needs retest",
    "decision": "Programmer decisions",
}


@dataclass
class Finding:
    check: str
    location_file: str
    location_path: str
    current: str
    suggested: Optional[str] = None
    user_facing: bool = True
    note: str = ""
    severity: Optional[str] = None  # None -> the check's default is applied
    group: Optional[str] = None  # None -> the check's default group
    id: str = ""

    @property
    def location(self) -> Dict[str, str]:
        return {"file": self.location_file, "path": self.location_path}

    def key(self) -> str:
        return "%s|%s|%s|%s" % (self.check, self.location_file, self.location_path, self.current)

    def to_dict(self) -> Dict[str, Any]:
        d = {
            "id": self.id,
            "check": self.check,
            "severity": self.severity,
            "location": self.location,
            "current": self.current,
            "user_facing": self.user_facing,
            "group": self.group,
            "note": self.note,
        }
        if self.suggested is not None:
            d["suggested"] = self.suggested
        return d

    @staticmethod
    def from_dict(d: Dict[str, Any]) -> "Finding":
        loc = d.get("location", {})
        return Finding(check=d["check"], location_file=loc.get("file", ""),
                       location_path=loc.get("path", ""), current=d.get("current", ""),
                       suggested=d.get("suggested"), user_facing=d.get("user_facing", True),
                       note=d.get("note", ""), severity=d.get("severity"), group=d.get("group"),
                       id=d.get("id", ""))


@dataclass
class CheckDef:
    id: str
    func: Callable[["Model", "Context"], Iterable[Finding]]
    default_severity: str = "P2"
    group: str = "safe_text"
    title: str = ""
    enabled_by_default: bool = True
    origin: str = "builtin"


REGISTRY: Dict[str, CheckDef] = {}
FINDING_HOOKS: List[Callable[[Finding, "Context"], Optional[Finding]]] = []


def register_check(id: str, default_severity: str = "P2", group: str = "safe_text",
                   title: str = "", enabled_by_default: bool = True, replace: bool = False):
    """Decorator that registers a check.

    The decorated function takes ``(model, ctx)`` and yields :class:`Finding` objects.
    Registering an id that already exists raises unless ``replace=True``, which is how a
    plugin swaps out a built-in check without touching the core.
    """
    if default_severity not in SEVERITIES:
        raise ValueError("default_severity must be one of %s" % (SEVERITIES,))
    if group not in GROUPS:
        raise ValueError("group must be one of %s" % (GROUPS,))

    def deco(func):
        if id in REGISTRY and not replace:
            raise ValueError("check id already registered: %s (use replace=True to swap it)" % id)
        REGISTRY[id] = CheckDef(id=id, func=func, default_severity=default_severity, group=group,
                                title=title or (func.__doc__ or "").strip().split("\n")[0],
                                enabled_by_default=enabled_by_default,
                                origin=getattr(func, "__module__", "") or "")
        return func
    return deco


def register_finding_hook(func):
    """Decorator: ``func(finding, ctx)`` runs on every finding; return it (maybe changed) or None to drop it."""
    FINDING_HOOKS.append(func)
    return func


# ---------------------------------------------------------------------------
# Context and preferences
# ---------------------------------------------------------------------------

DEFAULT_BRAND_CASING = {
    "directv": "DirecTV", "hdmi": "HDMI", "hvac": "HVAC", "homekit": "HomeKit",
    "iphone": "iPhone", "ipad": "iPad", "wi-fi": "Wi-Fi", "blu-ray": "Blu-ray",
    "kaleidescape": "Kaleidescape", "sonos": "Sonos", "lutron": "Lutron", "savant": "Savant",
    "usb": "USB", "led": "LED", "tv": "TV", "dvd": "DVD", "dvr": "DVR", "uhd": "UHD",
    "airplay": "AirPlay", "siri": "Siri", "xbox": "Xbox", "roku": "Roku", "netflix": "Netflix",
}


class Preferences:
    """Everything a programmer can tune without editing code. See README."""

    def __init__(self, data: Optional[Dict[str, Any]] = None, base_dir: str = ".") -> None:
        data = data or {}
        self.data = data
        self.base_dir = base_dir
        self.plugins: List[str] = [self._abs(p) for p in data.get("plugins", [])]
        self.checks: Dict[str, Dict[str, Any]] = dict(data.get("checks", {}))
        self.dictionary: List[str] = list(data.get("dictionary", []))
        df = data.get("dictionary_file")
        self.dictionary_files: List[str] = [self._abs(df)] if df else []
        self.brand_casing: Dict[str, str] = dict(DEFAULT_BRAND_CASING)
        self.brand_casing.update({k.lower(): v for k, v in data.get("brand_casing", {}).items()})
        self.ignore: List[Any] = list(data.get("ignore", []))
        self.rank: Dict[str, Any] = dict(data.get("rank", {}))
        self.options: Dict[str, Any] = dict(data.get("options", {}))

    def _abs(self, p: str) -> str:
        return p if os.path.isabs(p) else os.path.join(self.base_dir, p)

    def load_dictionary_files(self) -> None:
        for path in self.dictionary_files:
            try:
                with open(path, encoding="utf-8") as fh:
                    for line in fh:
                        w = line.split("#", 1)[0].strip()
                        if w:
                            self.dictionary.append(w)
            except OSError as exc:
                sys.stderr.write("warning: cannot read dictionary file %s: %s\n" % (path, exc))

    @staticmethod
    def load(path: Optional[str]) -> "Preferences":
        if not path:
            return Preferences()
        import json
        with open(path, "rb") as fh:
            raw = fh.read()
        if path.endswith(".toml"):
            try:
                import tomllib  # Python 3.11+
            except ImportError:
                raise SystemExit("TOML preferences need Python 3.11+; use spotcheck.json instead")
            data = tomllib.loads(raw.decode("utf-8"))
        else:
            data = json.loads(raw.decode("utf-8"))
        return Preferences(data, base_dir=os.path.dirname(os.path.abspath(path)))

    def merge_cli(self, plugins: Iterable[str] = (), dictionary: Iterable[str] = ()) -> None:
        self.plugins.extend(plugins)
        self.dictionary_files.extend(dictionary)


def discover_config(cwd: str = ".") -> Optional[str]:
    for name in ("spotcheck.json", "spotcheck.toml"):
        p = os.path.join(cwd, name)
        if os.path.isfile(p):
            return p
    return None


class Context:
    """Passed to every check. Holds preferences plus a scratch cache shared across checks."""

    def __init__(self, prefs: Preferences) -> None:
        self.prefs = prefs
        self.cache: Dict[str, Any] = {}
        prefs.load_dictionary_files()
        self.dictionary = {w.lower() for w in prefs.dictionary}

    def option(self, name: str, default: Any = None) -> Any:
        return self.prefs.options.get(name, default)

    def finding(self, check: str, file: str, path: str, current: str, **kw: Any) -> Finding:
        return Finding(check=check, location_file=file, location_path=path, current=current, **kw)


# ---------------------------------------------------------------------------
# Plugins
# ---------------------------------------------------------------------------

_LOADED_PLUGIN_FILES: Dict[str, str] = {}


def load_plugins(paths: Iterable[str]) -> List[str]:
    """Import every ``*.py`` (not starting with ``_``) from each dir, or each given file.

    Importing a module is what registers its checks, via ``@register_check``.
    """
    loaded: List[str] = []
    for p in paths:
        files: List[str] = []
        if os.path.isdir(p):
            files = sorted(os.path.join(p, f) for f in os.listdir(p)
                           if f.endswith(".py") and not f.startswith("_"))
        elif os.path.isfile(p):
            files = [p]
        for f in files:
            real = os.path.realpath(f)
            if real in _LOADED_PLUGIN_FILES:
                continue
            modname = "spotcheck_plugin_" + re.sub(r"\W", "_", os.path.splitext(os.path.basename(f))[0])
            spec = importlib.util.spec_from_file_location(modname, f)
            if spec is None or spec.loader is None:
                continue
            mod = importlib.util.module_from_spec(spec)
            sys.modules[modname] = mod
            spec.loader.exec_module(mod)
            _LOADED_PLUGIN_FILES[real] = modname
            loaded.append(f)
    return loaded


def load_builtin_checks() -> None:
    from . import checks  # noqa: F401  (import registers the built-ins)


# ---------------------------------------------------------------------------
# Running
# ---------------------------------------------------------------------------


def _ignored(f: Finding, rules: List[Any]) -> bool:
    for r in rules:
        if isinstance(r, str):
            if re.search(r, f.current or ""):
                return True
            continue
        if not isinstance(r, dict):
            continue
        if "check" in r and not fnmatch.fnmatchcase(f.check, r["check"]):
            continue
        if "file" in r and not fnmatch.fnmatchcase(f.location_file, r["file"]):
            continue
        if "path" in r and not re.search(r["path"], f.location_path):
            continue
        if "current" in r and not re.search(r["current"], f.current or ""):
            continue
        if not any(k in r for k in ("check", "file", "path", "current")):
            continue
        return True
    return False


def check_enabled(cd: CheckDef, prefs: Preferences) -> bool:
    cfg = prefs.checks.get(cd.id, {})
    if "enabled" in cfg:
        return bool(cfg["enabled"])
    return cd.enabled_by_default


def resolve_severity(cd: CheckDef, f: Finding, prefs: Preferences) -> str:
    """Ranking: user-facing findings keep the check's severity (or the finding's own);
    programmer-only findings drop to P3 unless ``rank.demote_non_user_facing`` is false.
    A ``checks.<id>.severity`` preference overrides the base severity."""
    cfg = prefs.checks.get(cd.id, {})
    base = cfg.get("severity") or f.severity or cd.default_severity
    if f.user_facing:
        return base
    if prefs.rank.get("demote_non_user_facing", True):
        return cfg.get("severity_non_user_facing", "P3")
    return base


def run_checks(model: Model, prefs: Optional[Preferences] = None,
               only: Optional[Iterable[str]] = None) -> List[Finding]:
    prefs = prefs or Preferences()
    ctx = Context(prefs)
    selected = set(only) if only else None
    out: List[Finding] = []
    for cid in sorted(REGISTRY):
        cd = REGISTRY[cid]
        if selected is not None and cid not in selected:
            continue
        if not check_enabled(cd, prefs):
            continue
        for f in cd.func(model, ctx) or ():
            f.check = f.check or cid
            f.severity = resolve_severity(cd, f, prefs)
            if f.severity not in SEVERITIES:
                f.severity = "P3"
            f.group = f.group or prefs.checks.get(cid, {}).get("group") or cd.group
            if _ignored(f, prefs.ignore):
                continue
            dropped = False
            for hook in FINDING_HOOKS:
                f2 = hook(f, ctx)
                if f2 is None:
                    dropped = True
                    break
                f = f2
            if dropped:
                continue
            out.append(f)
    return finalize(out)


def finalize(findings: List[Finding]) -> List[Finding]:
    seen: Dict[str, int] = {}
    for f in findings:
        h = hashlib.sha1(f.key().encode("utf-8")).hexdigest()[:8]
        seen[h] = seen.get(h, 0) + 1
        f.id = "%s-%s" % (f.check, h)
        if seen[h] > 1:  # identical key twice (rare): keep ids unique
            f.id += "-%d" % seen[h]
    findings.sort(key=lambda f: (f.severity or "P3", f.group or "", f.check, f.location_file, f.location_path))
    return findings
