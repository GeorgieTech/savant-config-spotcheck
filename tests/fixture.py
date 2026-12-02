"""Builds a tiny synthetic export (generic names only) for the tests.

build_export(root, fixed=False) writes an .rpmConfig-shaped folder with planted problems.
build_export(root, fixed=True) writes the same system with every planted problem corrected.
"""
import json
import os
import plistlib
import sqlite3


def _w(root, rel, data, mode="wb"):
    path = os.path.join(root, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, mode) as fh:
        fh.write(data)


def _plist(root, rel, obj):
    _w(root, rel, plistlib.dumps(obj))


def _entry(alias, stype="SVC_AV_APPLEREMOTEMEDIASERVER", comp="", show=1):
    return {"Alias": alias, "Enabled": 1, "Show": show, "Service Type": stype,
            "Service Variant ID": "1", "Source Component": comp or alias,
            "Source Logical Component": "Media_server"}


def build_export(root, fixed=False):
    os.makedirs(root, exist_ok=True)
    gym_group = "Gym" if fixed else "Gym "
    atv = "AppleTV" if fixed else "Apple TV"  # variant spelling planted in v1
    rooms = ["Living Room", "Kitchen", "Theater", "Bedroom 1", "Bedroom 2", "Garage"]
    if not fixed:
        rooms.append("Gym")
    groups = [("Main Floor", ["Living Room", "Kitchen", "Theater"]),
              ("Upstairs", ["Bedroom 1", "Bedroom 2"] if fixed else ["Bedroom 2", "Bedroom 1"]),
              (gym_group, [] if not fixed else ["Garage"])]
    # zoneInfo.plist (zones and components share this file)
    zi = {n: {"RPMZoneItemClass": "RPMZoneItem"} for n in rooms}
    for c in ("AppleTV 1", "AppleTV 2", "AppleTV 3", "AppleTV 4",
              "DirecTV Box" if fixed else "Directv Box"):
        zi[c] = {"RPMZoneItemClass": "RPMZoneComponentItem"}
    _plist(root, "zoneInfo.plist", zi)
    # globalZoneOrganization.plist
    _plist(root, "globalZoneOrganization.plist", {
        "RPMZoneOrderList": [
            {"RPMGroupName": g, "RPMOtherGroup": False, "Root": False,
             "Children": [{"Identifier": r, "Shown": r != "Gym", "Enabled": True, "Control": True}
                          for r in members]}
            for g, members in groups],
        "RPMSharedZoneOrderList": [], "Version": "2"})
    # sqlite
    db = os.path.join(root, "serviceImplementation.sqlite")
    if os.path.exists(db):
        os.unlink(db)
    con = sqlite3.connect(db)
    con.executescript("""
      CREATE TABLE Rooms (id INTEGER PRIMARY KEY NOT NULL, control INTEGER, enabled INTEGER,
        shown INTEGER, name TEXT NOT NULL, allowsIndependentServices INTEGER, roomID TEXT, roomType INTEGER);
      CREATE TABLE RoomGroups (id INTEGER PRIMARY KEY NOT NULL, name TEXT NOT NULL);
      CREATE TABLE RoomGroupMap (id INTEGER PRIMARY KEY NOT NULL, roomID INTEGER NOT NULL, groupID INTEGER NOT NULL);
      CREATE TABLE Zones (id INTEGER PRIMARY KEY NOT NULL, name TEXT NOT NULL, type TEXT NOT NULL,
        serviceID TEXT, logicalComponent TEXT, componentID INTEGER, guid TEXT);
    """)
    for i, r in enumerate(rooms, 1):
        con.execute("insert into Rooms (id, control, enabled, shown, name) values (?,1,1,?,?)",
                    (i, 0 if r == "Gym" else 1, r))
        con.execute("insert into Zones (id, name, type) values (?,?, 'User')", (i, r))
    con.execute("insert into Zones (id, name, type) values (99, 'Equipment Rack', 'Resource')")
    ids = {r: i for i, r in enumerate(rooms, 1)}
    mid = 1
    for gi, (g, members) in enumerate(groups, 1):
        con.execute("insert into RoomGroups values (?,?)", (gi, g))
        for r in members:
            con.execute("insert into RoomGroupMap values (?,?,?)", (mid, ids[r], gi))
            mid += 1
    con.commit()
    con.close()
    # zoneConfig.xml
    comps = "".join(
        '<component manufacturer="Apple" model="Apple TV" user_defined_name="AppleTV %d" '
        'device_class="Media_server"/>' % n for n in (1, 2, 3, 4))
    comps += '<component manufacturer="DIRECTV" model="Box" user_defined_name="%s" device_class="Satellite_tv_tuner"/>' % (
        "DirecTV Box" if fixed else "Directv Box")
    _w(root, "zoneConfig.xml",
       '<?xml version="1.0"?><zone_config><zone name="Theater" type="user">%s</zone>'
       '<zone name="Living Room" type="user"/></zone_config>' % comps, "w")
    # serviceOrder.plist
    def order(names):
        return [_entry(n) for n in names]
    per = {
        "Living Room": order(["%s 1" % atv, "%s 2" % atv, "%s 3" % atv, "%s 4" % atv]),
        "Theater": order(["AppleTV 1", "AppleTV 2", "AppleTV 3", "AppleTV 4"] if fixed
                         else ["AppleTV 2", "AppleTV 1", "AppleTV 3", "AppleTV 4"]),
        "Kitchen": [_entry("Kitchen Music" if fixed else "Kitchn Music", "SVC_AV_MUSIC"),
                    _entry("Hidden Thing 2", show=0), _entry("Hidden Thing 1", show=0)],
    }
    _plist(root, "serviceOrder.plist", {
        "ServiceOrderPerZone": per, "ServiceAliasMapping": {},
        "GlobalServicePreferences": []})
    # savantAppServiceGroupOrder.plist
    nums = [1, 2, 3, 4] if fixed else [4, 1, 2, 3]
    subs = [{"name": "AppleTV %d.Media_server.SVC_AV_APPLEREMOTEMEDIASERVER" % n,
             "children": ["Theater-AppleTV %d-Media_server-1-SVC_AV_APPLEREMOTEMEDIASERVER" % n]}
            for n in nums]
    _plist(root, "savantAppServiceGroupOrder.plist", {
        "useCustomOrder": True, "homeScreenAlias": "Home",
        "serviceOrderHierarchy": [{"name": "appletv", "iconName": "appletv", "children": subs}],
        "serviceGroupAliases": {"AppleTV %d.Media_server.SVC_AV_APPLEREMOTEMEDIASERVER" % n:
                                "AppleTV %d" % n for n in (1, 2, 3, 4)},
        "serviceChildAliases": {}, "serviceDockAliases": {}, "serviceDockOrder": []})
    # data tables
    _plist(root, "dataTableInfo.plist", {"Door Lock": {"Door Lock": [{"Name": "Front Door", "Entity": "x"}]}})
    _plist(root, "componentDataInfo.plist", {"AppleTV 1": {}})
    # custom screen
    def lab(title, dynamic=False, fmt=None, states=None):
        props = {"title": title}
        if dynamic:
            props["formatString"] = fmt
            props["states"] = states
        return {"type": 2 if dynamic else 1, "properties": props}

    def state(n):
        return {"state": "Thermostat.HVAC.Temp_%d" % n, "defaultValue": "--"}
    groups_bos = [
        {"layout": 1, "elements": {"label": lab("Climate")}},
        {"layout": 4, "elements": {
            "label": lab("Living Room", True, "Living Room\nTemp: (__BO$__)",
                         [state(1)] if fixed else []),
            "button": {"type": 1, "properties": {
                "title": "Cool Mode" if fixed else "Cool Mode ", "state": "Thermostat.HVAC.Cool"}}}},
        {"layout": 4, "elements": {
            "label": lab("Kitchen", True, "Kitchen\nMode: (__BO$__) Set: (__BO$__)",
                         [state(2), state(3)] if fixed else [state(2)])}},
        {"layout": 4, "elements": {
            "label": lab("Pool Heater" if fixed else "Pool  Heater"),
            "label1": lab("Heat: (__BO$__)", True, "Heat: (__BO$__)", [state(4)]) if fixed
            else lab("Status: On")}},
        {"layout": 4, "elements": {"label": lab("Don't Panic" if fixed else "Don't Panic."),
                                   "label1": lab("Can't Wait" if fixed else "Can\u2019t Wait")}},
    ]
    _w(root, "bos/11111111-1111-1111-1111-111111111111.json",
       json.dumps({"id": "11111111-1111-1111-1111-111111111111", "elementGroups": groups_bos}), "w")
    _w(root, "bos/map.json", json.dumps({"Living Room": [
        {"id": "11111111-1111-1111-1111-111111111111", "order": 0, "name": "Climate"}]}), "w")
    # workflows
    _plist(root, "workflows/Living Room/Host-1-SVC_GEN_GENERIC/All Off.workflow/Contents/Info.plist",
           {"CFBundleName": "All Off"})
    return root
