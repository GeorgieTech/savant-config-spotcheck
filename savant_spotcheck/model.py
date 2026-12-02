"""Normalized, format-independent model of a Savant configuration export.

The reader fills this in; checks and the diff engine only ever look at the model.
Nothing in here touches the filesystem.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class Label:
    """A piece of text that lives somewhere in the export."""

    text: str
    kind: str  # e.g. room_name, group_name, component_name, service_alias, bos_title ...
    file: str
    path: str  # key path inside the file
    user_facing: bool = True
    extra: Dict[str, Any] = field(default_factory=dict)


@dataclass
class Zone:
    name: str
    kind: str = ""  # user / resource / zone / component ... as reported by the source
    hidden: bool = False
    sources: List[str] = field(default_factory=list)


@dataclass
class Room:
    name: str
    shown: bool = True
    enabled: bool = True
    control: bool = True
    sources: List[str] = field(default_factory=list)


@dataclass
class Group:
    name: str
    rooms: List[str] = field(default_factory=list)
    source: str = ""
    other: bool = False  # the catch-all "other rooms" group


@dataclass
class Component:
    name: str
    manufacturer: str = ""
    model: str = ""
    device_class: str = ""
    zone: str = ""
    file: str = ""


@dataclass
class ServiceEntry:
    room: str
    index: int
    alias: str
    service_type: str = ""
    variant: str = ""
    component: str = ""
    logical: str = ""
    show: bool = True
    enabled: bool = True
    path: str = ""


@dataclass
class AppSub:
    """One entry inside a house-wide app group (for example one Apple TV)."""

    name: str  # raw key, e.g. "AppleTV 1.Media_server.SVC_AV_..."
    alias: str  # what the app shows
    children: List[str] = field(default_factory=list)


@dataclass
class AppGroup:
    name: str
    icon: str = ""
    subs: List[AppSub] = field(default_factory=list)
    index: int = 0


@dataclass
class AppOrder:
    present: bool = False
    use_custom: Optional[bool] = None
    groups: List[AppGroup] = field(default_factory=list)
    dock_order: List[str] = field(default_factory=list)
    home_alias: str = ""


@dataclass
class DynamicLabel:
    file: str
    path: str
    fmt: str
    states: List[Any]
    placeholders: int
    has_states_key: bool = True


@dataclass
class StateList:
    file: str
    path: str
    states: List[Any]
    context: str = ""


@dataclass
class Workflow:
    room: str
    service: str
    name: str
    path: str


class Model:
    def __init__(self, name: str = "", source_kind: str = "dir") -> None:
        self.name = name
        self.source_kind = source_kind
        self.files: List[str] = []  # known files that were read
        self.missing: List[str] = []  # known files that were not present
        self.warnings: List[str] = []
        self.zones: Dict[str, Zone] = {}
        self.rooms: Dict[str, Room] = {}
        self.groups: List[Group] = []
        self.components: Dict[str, Component] = {}
        self.service_order: Dict[str, List[ServiceEntry]] = {}
        self.alias_mapping: Dict[str, str] = {}
        self.global_services: List[Dict[str, Any]] = []
        self.app = AppOrder()
        self.labels: List[Label] = []
        self.dynamic_labels: List[DynamicLabel] = []
        self.state_lists: List[StateList] = []
        self.workflows: List[Workflow] = []

    # ---- helpers -------------------------------------------------------
    def primary_groups(self) -> List[Group]:
        """Groups from one source only, so checks do not double count.

        Prefers the global zone organization plist, falls back to the SQLite tables.
        """
        sources = []
        for g in self.groups:
            if g.source not in sources:
                sources.append(g.source)
        for pref in ("globalZoneOrganization.plist", "serviceImplementation.sqlite"):
            if pref in sources:
                return [g for g in self.groups if g.source == pref]
        return list(self.groups)

    def labels_of(self, *kinds: str) -> List[Label]:
        return [l for l in self.labels if l.kind in kinds]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "source_kind": self.source_kind,
            "files": self.files,
            "missing": self.missing,
            "warnings": self.warnings,
            "zones": {k: asdict(v) for k, v in self.zones.items()},
            "rooms": {k: asdict(v) for k, v in self.rooms.items()},
            "groups": [asdict(g) for g in self.groups],
            "components": {k: asdict(v) for k, v in self.components.items()},
            "service_order": {r: [asdict(e) for e in es] for r, es in self.service_order.items()},
            "alias_mapping": self.alias_mapping,
            "global_services": self.global_services,
            "app": asdict(self.app),
            "labels": [asdict(l) for l in self.labels],
            "dynamic_labels": [asdict(d) for d in self.dynamic_labels],
            "state_lists": [asdict(s) for s in self.state_lists],
            "workflows": [asdict(w) for w in self.workflows],
        }


def kp(*parts: Any) -> str:
    """Format a key path: kp('A', 'B C', 3, 'x') -> A["B C"][3].x"""
    out = ""
    for p in parts:
        if isinstance(p, int):
            out += "[%d]" % p
        else:
            s = str(p)
            if s.replace("_", "").isalnum() and not s[:1].isdigit():
                out += ("." if out else "") + s
            else:
                out += '["%s"]' % s
    return out
