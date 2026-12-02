"""Read-only reader for an extracted ``.rpmConfig`` folder or a ``.zip`` of one.

Every file is opened for reading only. SQLite files are opened read-only and
immutable (or from a private temp copy when they come out of a zip). Missing or
unparseable files are recorded on the model and skipped, never fatal.
"""
from __future__ import annotations

import json
import os
import plistlib
import re
import sqlite3
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from typing import Any, Dict, Iterable, List, Optional

from .model import (
    AppGroup, AppSub, Component, DynamicLabel, Group, Label, Model, Room,
    ServiceEntry, StateList, Workflow, Zone, kp,
)

MARKER_FILES = ("zoneInfo.plist", "serviceOrder.plist", "documentInfo.plist",
                "globalZoneOrganization.plist", "serviceImplementation.sqlite")

KNOWN_FILES = (
    "zoneInfo.plist", "globalZoneOrganization.plist", "serviceImplementation.sqlite",
    "zoneConfig.xml", "serviceOrder.plist", "savantAppServiceGroupOrder.plist",
    "dataTableInfo.plist", "componentDataInfo.plist", "bos", "workflows",
)

STATE_LIST_KEYS = {"states", "stateList", "stateLists", "triggerStates", "stateNames"}
PLACEHOLDER_RE = re.compile(r"__BO\$__")
NAME_KEY_RE = re.compile(r"(^|[ _])(name|label|alias|title|display\w*)($|[ _])", re.I)


class Source:
    """Uniform read-only access to a directory or a zip."""

    def __init__(self, path: str) -> None:
        self.path = path
        self._zip: Optional[zipfile.ZipFile] = None
        self._prefix = ""
        self._tmp: List[str] = []
        self._names: List[str] = []
        if os.path.isdir(path):
            self.kind = "dir"
            self.root = self._find_dir_root(path)
            self._names = self._walk_dir(self.root)
        elif zipfile.is_zipfile(path):
            self.kind = "zip"
            self._zip = zipfile.ZipFile(path, "r")
            names = [n for n in self._zip.namelist()
                     if not n.startswith("__MACOSX/") and not n.endswith(".DS_Store")]
            self._prefix = self._find_zip_prefix(names)
            self._names = [n[len(self._prefix):] for n in names
                           if n.startswith(self._prefix) and not n.endswith("/")]
            self.root = self._prefix.rstrip("/") or os.path.basename(path)
        else:
            raise FileNotFoundError("not a directory or zip file: %s" % path)

    # -- locating the export root ------------------------------------------
    @staticmethod
    def _has_marker(d: str) -> bool:
        return any(os.path.exists(os.path.join(d, m)) for m in MARKER_FILES)

    def _find_dir_root(self, path: str) -> str:
        if self._has_marker(path):
            return path
        for entry in sorted(os.listdir(path)):
            full = os.path.join(path, entry)
            if os.path.isdir(full) and entry != "__MACOSX" and self._has_marker(full):
                return full
        return path

    @staticmethod
    def _find_zip_prefix(names: List[str]) -> str:
        best = None
        for n in names:
            base = n.rsplit("/", 1)[-1]
            if base in MARKER_FILES:
                prefix = n[: len(n) - len(base)]
                if best is None or prefix.count("/") < best.count("/"):
                    best = prefix
        return best or ""

    @staticmethod
    def _walk_dir(root: str) -> List[str]:
        out = []
        for dp, _dn, fn in os.walk(root):
            for f in fn:
                if f == ".DS_Store":
                    continue
                out.append(os.path.relpath(os.path.join(dp, f), root).replace(os.sep, "/"))
        return sorted(out)

    # -- reading ------------------------------------------------------------
    def names(self) -> List[str]:
        return self._names

    def exists(self, rel: str) -> bool:
        return rel in set(self._names) or any(n.startswith(rel + "/") for n in self._names)

    def read(self, rel: str) -> Optional[bytes]:
        try:
            if self._zip is not None:
                return self._zip.read(self._prefix + rel)
            with open(os.path.join(self.root, rel), "rb") as fh:
                return fh.read()
        except (KeyError, OSError):
            return None

    def open_sqlite(self, rel: str) -> Optional[sqlite3.Connection]:
        if rel not in self._names:
            return None
        if self._zip is None:
            full = os.path.abspath(os.path.join(self.root, rel))
            uri = "file:%s?mode=ro&immutable=1" % full.replace("?", "%3f").replace("#", "%23")
            return sqlite3.connect(uri, uri=True)
        data = self.read(rel)
        if data is None:
            return None
        fd, tmp = tempfile.mkstemp(suffix=".sqlite")
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        self._tmp.append(tmp)
        return sqlite3.connect("file:%s?mode=ro" % tmp, uri=True)

    def close(self) -> None:
        if self._zip is not None:
            self._zip.close()
        for t in self._tmp:
            try:
                os.unlink(t)
            except OSError:
                pass
        self._tmp = []


# ---------------------------------------------------------------------------


def _truthy(v: Any, default: bool = True) -> bool:
    if v is None:
        return default
    if isinstance(v, str):
        return v.strip().lower() not in ("0", "false", "no", "")
    return bool(v)


class Reader:
    def __init__(self, path: str) -> None:
        self.src = Source(path)
        self.model = Model(name=os.path.basename(os.path.normpath(self.src.root)),
                           source_kind=self.src.kind)

    # -- plist / json helpers -----------------------------------------------
    def _plist(self, rel: str) -> Any:
        data = self.src.read(rel)
        if data is None:
            if rel not in self.model.missing:
                self.model.missing.append(rel)
            return None
        try:
            obj = plistlib.loads(data)
        except Exception as exc:  # noqa: BLE001 - any parse failure is just a warning
            self.model.warnings.append("could not parse %s: %s" % (rel, exc))
            return None
        if rel not in self.model.files:
            self.model.files.append(rel)
        return obj

    def _label(self, text: Any, kind: str, file: str, path: str,
               user_facing: bool = True, **extra: Any) -> None:
        if isinstance(text, str) and text != "":
            self.model.labels.append(Label(text, kind, file, path, user_facing, extra))

    # -- main -----------------------------------------------------------------
    def read(self) -> Model:
        try:
            self._read_zone_info()
            self._read_zone_config()
            self._read_global_zone_org()
            self._read_sqlite()
            self._finish_zones()
            self._read_service_order()
            self._read_app_order()
            self._read_data_tables()
            self._read_bos()
            self._read_workflows()
            self._read_state_plists()
            for k in KNOWN_FILES:
                if not self.src.exists(k) and k not in self.model.missing:
                    self.model.missing.append(k)
        finally:
            self.src.close()
        return self.model

    # -- zones ------------------------------------------------------------------
    def _zone(self, name: str, kind: str, source: str) -> Zone:
        z = self.model.zones.get(name)
        if z is None:
            z = self.model.zones[name] = Zone(name=name, kind=kind)
        if kind and not z.kind:
            z.kind = kind
        if source not in z.sources:
            z.sources.append(source)
        return z

    def _read_zone_info(self) -> None:
        f = "zoneInfo.plist"
        d = self._plist(f)
        if not isinstance(d, dict):
            return
        for name, v in d.items():
            cls = str(v.get("RPMZoneItemClass", "")) if isinstance(v, dict) else ""
            if cls == "RPMZoneComponentItem":
                if name not in self.model.components:
                    self.model.components[name] = Component(name=name, file=f)
                self._label(name, "component_name", f, kp(name), user_facing=False)
            else:
                self._zone(name, "item" if cls else "", f)
                self._label(name, "zone_name", f, kp(name), user_facing=False, derived=True)

    def _read_zone_config(self) -> None:
        f = "zoneConfig.xml"
        data = self.src.read(f)
        if data is None:
            self.model.missing.append(f)
            return
        try:
            root = ET.fromstring(data)
        except ET.ParseError as exc:
            self.model.warnings.append("could not parse %s: %s" % (f, exc))
            return
        self.model.files.append(f)
        for z in root.iter("zone"):
            zname = z.get("name") or ""
            if not zname:
                continue
            self._zone(zname, z.get("type", ""), f)
            self._label(zname, "zone_name", f, "zone[name=%s].name" % zname,
                        user_facing=False, derived=True)
            for c in z.iter("component"):
                cname = c.get("user_defined_name") or ""
                if not cname:
                    continue
                comp = self.model.components.get(cname)
                if comp is None:
                    comp = self.model.components[cname] = Component(name=cname)
                comp.manufacturer = c.get("manufacturer", comp.manufacturer)
                comp.model = c.get("model", comp.model)
                comp.device_class = c.get("device_class", comp.device_class)
                comp.zone = zname
                comp.file = f
                self._label(cname, "component_name", f,
                            "zone[name=%s]/component[%s].user_defined_name" % (zname, cname),
                            user_facing=False)

    def _read_global_zone_org(self) -> None:
        f = "globalZoneOrganization.plist"
        d = self._plist(f)
        if not isinstance(d, dict):
            return
        lst = d.get("RPMZoneOrderList") or []

        def walk_group(g: Dict[str, Any], path: str) -> None:
            gname = g.get("RPMGroupName")
            members: List[str] = []
            for i, ch in enumerate(g.get("Children") or []):
                if not isinstance(ch, dict):
                    continue
                if "RPMGroupName" in ch:
                    walk_group(ch, "%s.Children[%d]" % (path, i))
                    continue
                ident = ch.get("Identifier")
                if not isinstance(ident, str):
                    continue
                members.append(ident)
                r = self.model.rooms.get(ident)
                if r is None:
                    r = self.model.rooms[ident] = Room(name=ident)
                r.shown = _truthy(ch.get("Shown"), True)
                r.enabled = _truthy(ch.get("Enabled"), True)
                r.control = _truthy(ch.get("Control"), True)
                if f not in r.sources:
                    r.sources.append(f)
                self._label(ident, "room_name", f, "%s.Children[%d].Identifier" % (path, i))
            if isinstance(gname, str) and gname:
                self.model.groups.append(Group(name=gname, rooms=members, source=f,
                                               other=bool(g.get("RPMOtherGroup"))))
                self._label(gname, "group_name", f, path + ".RPMGroupName")

        for i, g in enumerate(lst):
            if isinstance(g, dict):
                walk_group(g, "RPMZoneOrderList[%d]" % i)

    def _read_sqlite(self) -> None:
        f = "serviceImplementation.sqlite"
        try:
            con = self.src.open_sqlite(f)
        except sqlite3.Error as exc:
            self.model.warnings.append("could not open %s: %s" % (f, exc))
            return
        if con is None:
            self.model.missing.append(f)
            return
        try:
            tables = {r[0] for r in con.execute("select name from sqlite_master where type='table'")}
            self.model.files.append(f)
            id_to_room: Dict[int, str] = {}
            if "Rooms" in tables:
                for rid, name, shown, enabled, control in con.execute(
                        "select id, name, shown, enabled, control from Rooms order by id"):
                    if not isinstance(name, str):
                        continue
                    id_to_room[rid] = name
                    r = self.model.rooms.get(name)
                    if r is None:
                        r = self.model.rooms[name] = Room(name=name)
                        r.shown = _truthy(shown, True)
                        r.enabled = _truthy(enabled, True)
                        r.control = _truthy(control, True)
                    elif shown is not None and not _truthy(shown, True):
                        r.shown = False
                    if f not in r.sources:
                        r.sources.append(f)
                    self._label(name, "room_name", f, "Rooms[id=%s].name" % rid)
            groups: Dict[int, Group] = {}
            if "RoomGroups" in tables:
                for gid, name in con.execute("select id, name from RoomGroups order by id"):
                    if isinstance(name, str):
                        groups[gid] = Group(name=name, source=f)
                        self._label(name, "group_name", f, "RoomGroups[id=%s].name" % gid)
            if "RoomGroupMap" in tables and groups:
                for rid, gid in con.execute("select roomID, groupID from RoomGroupMap order by id"):
                    if gid in groups and rid in id_to_room:
                        groups[gid].rooms.append(id_to_room[rid])
            self.model.groups.extend(groups.values())
            if "Zones" in tables:
                for zid, name, ztype in con.execute("select id, name, type from Zones order by id"):
                    if isinstance(name, str):
                        self._zone(name, str(ztype or "").lower(), f)
                        self._label(name, "zone_name", f, "Zones[id=%s].name" % zid,
                                    user_facing=False, derived=True)
        except sqlite3.Error as exc:
            self.model.warnings.append("sqlite read problem in %s: %s" % (f, exc))
        finally:
            con.close()

    def _finish_zones(self) -> None:
        m = self.model
        for name, r in m.rooms.items():
            z = self._zone(name, "room", "rooms")
            if not r.shown:
                z.hidden = True
        for z in m.zones.values():
            if z.name not in m.rooms and z.kind in ("resource",):
                z.hidden = True
        # zone-name labels are user facing only when the zone is a shown room
        for l in m.labels:
            if l.kind == "zone_name" and l.extra.get("derived"):
                r = m.rooms.get(l.text)
                l.user_facing = bool(r and r.shown)

    # -- services -----------------------------------------------------------------
    def _read_service_order(self) -> None:
        f = "serviceOrder.plist"
        d = self._plist(f)
        if not isinstance(d, dict):
            return
        per = d.get("ServiceOrderPerZone") or {}
        for room, entries in per.items():
            out: List[ServiceEntry] = []
            for i, e in enumerate(entries or []):
                if not isinstance(e, dict):
                    continue
                show = _truthy(e.get("Show"), True)
                en = _truthy(e.get("Enabled"), True)
                alias = str(e.get("Alias", "") or "")
                out.append(ServiceEntry(
                    room=room, index=i, alias=alias,
                    service_type=str(e.get("Service Type", "") or ""),
                    variant=str(e.get("Service Variant ID", "") or ""),
                    component=str(e.get("Source Component", "") or ""),
                    logical=str(e.get("Source Logical Component", "") or ""),
                    show=show, enabled=en, path=kp("ServiceOrderPerZone", room, i)))
                self._label(alias, "service_alias", f, kp("ServiceOrderPerZone", room, i, "Alias"),
                            user_facing=show and en)
            self.model.service_order[room] = out
        for k, v in (d.get("ServiceAliasMapping") or {}).items():
            self.model.alias_mapping[k] = v if isinstance(v, str) else ""
            self._label(v, "alias_mapping", f, kp("ServiceAliasMapping", k))
        for i, g in enumerate(d.get("GlobalServicePreferences") or []):
            if not isinstance(g, dict):
                continue
            items = []
            for j, it in enumerate(g.get("Service Items") or []):
                if isinstance(it, dict):
                    items.append({"name": it.get("Name"), "zone": it.get("Zone")})
                    self._label(it.get("Name"), "global_service_name", f,
                                kp("GlobalServicePreferences", i, "Service Items", j, "Name"))
            self.model.global_services.append({
                "group": g.get("Group Name"), "service_type": g.get("Service Type"), "items": items})
            self._label(g.get("Group Name"), "global_service_group", f,
                        kp("GlobalServicePreferences", i, "Group Name"), user_facing=False)

    def _read_app_order(self) -> None:
        f = "savantAppServiceGroupOrder.plist"
        d = self._plist(f)
        app = self.model.app
        if not isinstance(d, dict):
            return
        app.present = True
        if "useCustomOrder" in d:
            app.use_custom = _truthy(d.get("useCustomOrder"), False)
        app.home_alias = str(d.get("homeScreenAlias", "") or "")
        self._label(app.home_alias, "home_alias", f, "homeScreenAlias")
        group_aliases = d.get("serviceGroupAliases") or {}
        child_aliases = d.get("serviceChildAliases") or {}
        for gi, g in enumerate(d.get("serviceOrderHierarchy") or []):
            if not isinstance(g, dict):
                continue
            grp = AppGroup(name=str(g.get("name", "")), icon=str(g.get("iconName", "") or ""), index=gi)
            for ci, c in enumerate(g.get("children") or []):
                if isinstance(c, dict):
                    raw = str(c.get("name", ""))
                    alias = group_aliases.get(raw) or raw.split(".")[0]
                    kids = [str(x) for x in (c.get("children") or [])]
                else:
                    raw = str(c)
                    alias = group_aliases.get(raw) or child_aliases.get(raw) or raw.split(".")[0]
                    kids = []
                grp.subs.append(AppSub(name=raw, alias=alias, children=kids))
            app.groups.append(grp)
        app.dock_order = [str(x) for x in (d.get("serviceDockOrder") or [])]
        for k, v in group_aliases.items():
            self._label(v, "group_alias", f, kp("serviceGroupAliases", k))
        for k, v in child_aliases.items():
            self._label(v, "child_alias", f, kp("serviceChildAliases", k))
        for k, v in (d.get("serviceDockAliases") or {}).items():
            self._label(v, "dock_alias", f, kp("serviceDockAliases", k))

    # -- data tables ----------------------------------------------------------------
    def _walk_named_strings(self, obj: Any, file: str, parts: List[Any]) -> None:
        if isinstance(obj, dict):
            for k, v in obj.items():
                if isinstance(v, str) and isinstance(k, str) and NAME_KEY_RE.search(k):
                    self._label(v, "data_table_value", file, kp(*parts, k), user_facing=False)
                else:
                    self._walk_named_strings(v, file, parts + [k])
        elif isinstance(obj, list):
            for i, v in enumerate(obj):
                self._walk_named_strings(v, file, parts + [i])

    def _read_data_tables(self) -> None:
        for f in ("dataTableInfo.plist", "componentDataInfo.plist"):
            d = self._plist(f)
            if d is not None:
                self._walk_named_strings(d, f, [])

    # -- custom screens ---------------------------------------------------------------
    def _read_bos(self) -> None:
        names = [n for n in self.src.names() if n.startswith("bos/") and n.endswith(".json")]
        if not names:
            if "bos" not in self.model.missing:
                self.model.missing.append("bos")
            return
        for rel in sorted(names):
            data = self.src.read(rel)
            if data is None:
                continue
            try:
                obj = json.loads(data.decode("utf-8-sig"))
            except Exception as exc:  # noqa: BLE001
                self.model.warnings.append("could not parse %s: %s" % (rel, exc))
                continue
            self.model.files.append(rel)
            if rel.endswith("/map.json") or rel == "bos/map.json":
                self._bos_map(rel, obj)
                continue
            self._bos_elements(rel, obj, [], None, None)
            self._bos_state_lists(rel, obj, [])

    def _bos_map(self, rel: str, obj: Any) -> None:
        if isinstance(obj, dict):
            for room, screens in obj.items():
                for i, s in enumerate(screens if isinstance(screens, list) else []):
                    if isinstance(s, dict):
                        self._label(s.get("name"), "bos_screen_name", rel, kp(room, i, "name"))

    def _bos_elements(self, rel: str, o: Any, parts: List[Any], parent_key: Optional[str],
                      group_path: Optional[str]) -> None:
        if isinstance(o, dict):
            if (parent_key and isinstance(o.get("properties"), dict) and "type" in o
                    and re.match(r"(label|button)", parent_key)):
                self._bos_element(rel, o, parts, parent_key, group_path)
            for k, v in o.items():
                gp = group_path
                if k == "elementGroups":
                    gp = None
                self._bos_elements(rel, v, parts + [k], k if isinstance(k, str) else None, gp)
        elif isinstance(o, list):
            for i, v in enumerate(o):
                gp = group_path
                if parent_key == "elementGroups":
                    gp = kp(*parts, i)
                self._bos_elements(rel, v, parts + [i], parent_key, gp)

    def _bos_element(self, rel: str, el: Dict[str, Any], parts: List[Any], role: str,
                     group_path: Optional[str]) -> None:
        props = el["properties"]
        is_label = role.startswith("label")
        dynamic = is_label and (el.get("type") == 2 or "formatString" in props or "states" in props)
        base = {"role": "label" if is_label else "button", "element_type": el.get("type"),
                "dynamic": bool(dynamic), "group": group_path or "",
                "has_state": bool(props.get("state")) if not is_label else False}
        title = props.get("title")
        if isinstance(title, str):
            self._label(title, "bos_title", rel, kp(*parts, "properties", "title"), **base)
        tt = props.get("toggleTitle")
        if isinstance(tt, str):
            self._label(tt, "bos_toggle_title", rel, kp(*parts, "properties", "toggleTitle"), **base)
        fmt = props.get("formatString")
        if isinstance(fmt, str):
            self._label(fmt, "bos_format", rel, kp(*parts, "properties", "formatString"), **base)
        if is_label and ("formatString" in props or "states" in props or el.get("type") == 2):
            states = props.get("states")
            self.model.dynamic_labels.append(DynamicLabel(
                file=rel, path=kp(*parts, "properties"), fmt=fmt if isinstance(fmt, str) else "",
                states=states if isinstance(states, list) else [],
                placeholders=len(PLACEHOLDER_RE.findall(fmt)) if isinstance(fmt, str) else 0,
                has_states_key="states" in props))
        if not is_label and "state" in props and props.get("state") in ("", None):
            self.model.state_lists.append(StateList(
                file=rel, path=kp(*parts, "properties", "state"), states=[],
                context=str(props.get("title", ""))))

    def _bos_state_lists(self, rel: str, o: Any, parts: List[Any]) -> None:
        if isinstance(o, dict):
            for k, v in o.items():
                if k in STATE_LIST_KEYS and isinstance(v, list):
                    ctx = str(o.get("title", o.get("formatString", "")) or "")
                    self.model.state_lists.append(StateList(
                        file=rel, path=kp(*parts, k), states=v, context=ctx))
                self._bos_state_lists(rel, v, parts + [k])
        elif isinstance(o, list):
            for i, v in enumerate(o):
                self._bos_state_lists(rel, v, parts + [i])

    def _read_state_plists(self) -> None:
        f = "statusNotificationServiceRequestMap.plist"
        d = self._plist(f)
        if d is None:
            return

        def walk(o: Any, parts: List[Any]) -> None:
            if isinstance(o, dict):
                for k, v in o.items():
                    if k in STATE_LIST_KEYS and isinstance(v, list):
                        self.model.state_lists.append(StateList(f, kp(*parts, k), v, ""))
                    walk(v, parts + [k])
            elif isinstance(o, list):
                for i, v in enumerate(o):
                    walk(v, parts + [i])
        walk(d, [])

    # -- workflows ------------------------------------------------------------------------
    def _read_workflows(self) -> None:
        seen = set()
        for n in self.src.names():
            if not n.startswith("workflows/"):
                continue
            m = re.match(r"workflows/([^/]+)/([^/]+)/([^/]+)\.workflow/", n)
            if not m:
                continue
            room, svc, name = m.groups()
            key = (room, svc, name)
            if key in seen:
                continue
            seen.add(key)
            path = "workflows/%s/%s/%s.workflow" % key
            self.model.workflows.append(Workflow(room=room, service=svc, name=name, path=path))
            self._label(name, "workflow_name", "workflows", kp(room, svc, name))
        if seen:
            self.model.files.append("workflows")


def read_export(path: str) -> Model:
    """Open an extracted .rpmConfig folder or a zip of one and build the model."""
    return Reader(path).read()
