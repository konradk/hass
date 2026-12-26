#!/usr/bin/env python3
"""Integration tests for bin/hass-bridge. Run: python3 tests/test_bridge.py

Drives the bridge as the shell does — NDJSON on stdin, NDJSON on stdout —
against tests/fake_ha.py. Standard library only, no pytest, matching the
bridge's own dependency rule.
"""

import json
import os
import socket
import subprocess
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fake_ha import FakeHA  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BRIDGE = os.path.join(ROOT, "bin", "hass-bridge")

FAILURES = []


class BridgeProc:
    def __init__(self, *args, env=None):
        process_env = os.environ.copy()
        if env:
            process_env.update(env)
        self.proc = subprocess.Popen(
            [sys.executable, BRIDGE] + list(args),
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, text=True, bufsize=1,
            env=process_env)
        self.events = []
        self._lock = threading.Lock()
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self.proc.stdout:
            line = line.strip()
            if not line:
                continue
            try:
                event = json.loads(line)
            except ValueError:
                continue
            with self._lock:
                self.events.append(event)

    def send(self, obj):
        payload = dict(obj)
        payload.setdefault("protocolVersion", 1)
        self.proc.stdin.write(json.dumps(payload) + "\n")
        self.proc.stdin.flush()

    def snapshot(self):
        with self._lock:
            return list(self.events)

    def wait_for(self, predicate, budget=10.0, after=0):
        end = time.time() + budget
        while time.time() < end:
            for event in self.snapshot()[after:]:
                if predicate(event):
                    return event
            time.sleep(0.05)
        return None

    def phases(self):
        return [e["phase"] for e in self.snapshot() if e["ev"] == "phase"]

    def stop(self):
        try:
            self.send({"op": "shutdown"})
            self.proc.wait(timeout=5)
        except Exception:
            self.proc.kill()


def check(name, condition, detail=""):
    if condition:
        print("  ok   %s" % name)
    else:
        print("  FAIL %s %s" % (name, detail))
        FAILURES.append(name)


def test_live_happy_path():
    print("live: connect, snapshot, service call, live event")
    server = FakeHA()
    bridge = BridgeProc()
    try:
        bridge.send({"op": "config", "url": server.url, "token": "tok"})

        connected = bridge.wait_for(
            lambda e: e["ev"] == "phase" and e["phase"] == "connected")
        check("reaches connected", connected is not None)
        check("connection events carry a generation",
              connected is not None and isinstance(connected.get("generation"), int),
              connected)
        check("connection events carry the NDJSON protocol version",
              connected is not None and connected.get("protocolVersion") == 1,
              connected)

        states = bridge.wait_for(lambda e: e["ev"] == "states")
        check("sends state snapshot", states is not None and len(states["entities"]) == 1)

        registries = bridge.wait_for(lambda e: e["ev"] == "registries")
        check("sends registries",
              registries is not None and registries["areas"][0]["area_id"] == "a1")

        bridge.send({"op": "call_service", "domain": "light", "service": "turn_on",
                     "entity_id": "light.test", "data": {"brightness_pct": 40},
                     "tag": "call-1"})

        result = bridge.wait_for(
            lambda e: e["ev"] == "result" and e.get("tag") == "call-1")
        check("acknowledges the service call", result is not None and result["ok"])

        changed = bridge.wait_for(lambda e: e["ev"] == "state_changed")
        check("forwards the state_changed event",
              changed is not None and changed["entity"]["state"] == "on")

        # entity_id belongs in target, and extra arguments in service_data --
        # sending entity_id inside service_data is deprecated in Home Assistant.
        call = server.calls[0] if server.calls else {}
        check("uses target.entity_id",
              call.get("target", {}).get("entity_id") == "light.test", call)
        check("passes service data",
              call.get("service_data", {}).get("brightness_pct") == 40, call)
    finally:
        bridge.stop()
        server.stop()


def test_read_only_dashboard_import():
    print("dashboards: list on demand and project nested Lovelace views")
    server = FakeHA()
    bridge = BridgeProc()
    try:
        token = "TEST_PRIVATE_TOKEN"
        server.dashboards = [
            {"url_path": "lovelace", "title": "Casa"},
            {"url_path": "wall-panel", "title": "Tablet", "filename": "private.yaml"},
            {"url_path": "wall-panel", "title": "Duplicate"},
            {"url_path": "../not-a-path"}, {"url_path": token}, None]
        server.dashboard_configs[None] = {"views": [{
            "title": "Cucina", "path": "cucina", "type": "sections",
            "badges": ["sensor.temp", {"entity": "binary_sensor.door"}],
            "sections": [{"header": "sensor.not_a_heading", "cards": [
                {"type": "heading", "heading": "Cottura"},
                {"type": "entities", "entities": ["switch.oven", {"entity": "sensor.temp"}]},
                {"type": "custom:bubble-card", "sub_button": {"main": [
                    {"entity": "light.pantry", "tap_action": "light.toggle"}]}},
                {"type": "conditional", "conditions": [{"entity": "sensor.predicate"}],
                 "card": {"type": "vertical-stack", "cards": [
                     {"entity": "light.desk", "name": "light.in_title"},
                     {"type": "custom:mushroom-chips-card", "chips": [
                         {"entity": "light.desk"},
                         {"tap_action": {"action": "perform-action",
                                         "perform_action": "scene.turn_on",
                                         "target": {"entity_id": ["scene.cook", "scene.dine"]}}}]}]}},
                {"type": "picture-elements", "camera_image": "camera.garden",
                 "elements": [{"entity": "light.garden"}], "image": "private_url"},
                {"type": "custom:auto-entities", "filter": {"include": [{"entity_id": "sensor.x"}]}},
                {"type": "markdown", "content": "sensor.private"},
                {"entity": "{{ states('sensor.temp') }}"}, {"entity": "light.*"},
                {"entity": "switch." + "a" * 256}, {"entity": "<img src=...>"},
                {"entity": None}, False]},
                {"title": "Parete", "cards": [{"entity": "switch.oven"}]},
                {"cards": []}]},
            {"title": "<b>Sala</b>", "subview": True,
             "cards": [{"type": "tile", "entity": "light.test"}]},
            {"title": token, "path": token, "cards": []},
            {"title": "Cucina", "path": "cucina", "cards": []},
            {"title": "Batterie", "cards": [{
                "type": "markdown", "content": """
                    sensor.plain and states('sensor.outside')
                    {# {{ states('sensor.comment') }} #}
                    {% set names = {'sensor.aa': 'sensor.label', "sensor.bb": "BB"} %}
                    {% set batteries = ["sensor.cc", 'sensor.dd', 'sensor.aa'] %}
                    {{ states('sensor.charge') }} {{ state_attr("sensor.test", 'unit') }}
                    {% if is_state('binary_sensor.test', 'on') %}OK{% endif %}
                    {{ states.sensor.temp.state }} {{ states.sensor.humidity }}
                    {{ 'sensor.just_text' }} {{ states('sensor.dynamic' ~ id) }}
                    {{ states('sensor.' ~ room) }} {{ 'states.sensor.quoted' }}
                    {{ is_state_attr('light.office', 'brightness', 255) }}
                """}, {"type": "custom:anything", "content": "{{ states('light.ignored') }}"}]}]}
        server.dashboard_configs["wall-panel"] = {"strategy": {"type": "map"}}
        bridge.send({"op": "config", "url": server.url, "token": token, "generation": 4})
        bridge.wait_for(lambda e: e.get("phase") == "connected")
        check("no dashboard fetch on connection", not server.lovelace_requests)
        bridge.send({"op": "dashboard", "requestId": 1, "generation": 3, "urlPath": ""})
        bridge.send({"op": "dashboards", "requestId": 2, "generation": 4})
        listing = bridge.wait_for(lambda e: e.get("requestId") == 2, budget=3)
        check("default occurs once, only safe dashboard metadata returned",
              listing == {"ev": "dashboards", "generation": 4, "protocolVersion": 1,
                          "requestId": 2, "dashboards": [
                              {"urlPath": "", "title": "Casa"},
                              {"urlPath": "wall-panel", "title": "Tablet"}]}, listing)
        for request_id, path in [(3, ""), (4, "wall-panel"), (5, "../invalid")]:
            bridge.send({"op": "dashboard", "generation": 4, "requestId": request_id,
                         "urlPath": path})
        default = bridge.wait_for(lambda e: e.get("requestId") == 3, budget=3) or {}
        views = default.get("views", [])
        check("returns a correlated result in the current generation",
              default.get("ev") == "dashboard" and default.get("urlPath") == ""
              and default.get("generation") == 4 and default.get("protocolVersion") == 1)
        section_ids = ["switch.oven", "sensor.temp", "light.pantry", "light.desk",
                       "scene.cook", "scene.dine", "camera.garden", "light.garden"]
        check("keeps unique display and target entities in view and section order",
              len(views) == 5 and views[0] == {
                  "title": "Cucina", "path": "cucina", "leadingCount": 2, "entityIds": [
                      "sensor.temp", "binary_sensor.door", "switch.oven", "light.pantry", "light.desk",
                      "scene.cook", "scene.dine", "camera.garden", "light.garden"],
                  "sections": [{"title": "Cottura", "entityIds": section_ids},
                               {"title": "Parete", "entityIds": ["switch.oven"]},
                               {"title": "Section 3", "entityIds": []}]}
              and views[1] == {"title": "View 2", "path": "~i~1", "subview": True,
                               "entityIds": ["light.test"]}
              and views[3]["path"] == "~d~2~cucina", views)
        check("only explicit IDs in Markdown templates, without rendering Jinja",
              len(views) == 5 and views[4]["entityIds"] == [
                  "sensor.aa", "sensor.bb", "sensor.cc", "sensor.dd",
                  "sensor.charge", "sensor.test", "binary_sensor.test",
                  "sensor.temp", "sensor.humidity", "light.office"], views)
        strategy = bridge.wait_for(lambda e: e.get("requestId") == 4, budget=3) or {}
        check("strategy dashboards have no static views",
              strategy.get("urlPath") == "wall-panel" and strategy.get("views") == [])
        invalid = bridge.wait_for(lambda e: e.get("requestId") == 5, budget=3) or {}
        check("rejects bad paths and stale generations before sending",
              invalid.get("error") and not server.calls and
              [(m["type"], m.get("url_path")) for m in server.lovelace_requests]
              == [("lovelace/dashboards/list", None), ("lovelace/config", None),
                  ("lovelace/config", "wall-panel")])
        output = json.dumps(bridge.snapshot())
        check("dashboard payloads and token never echoed",
              all(text not in output for text in [token, "private.yaml", "private_url"]))
    finally:
        bridge.stop()
        server.stop()


def test_dashboard_rows_and_paths():
    print("dashboards: conditional rows and stable explicit view paths")
    server = FakeHA()
    bridge = BridgeProc()
    try:
        conditions = [{"entity": "binary_sensor.predicate", "state": "on"}]
        server.dashboard_configs[None] = {"views": [
            {"cards": [{"type": "entities", "entities": [
                {"type": "conditional", "conditions": conditions,
                 "row": {"entity": "light.office"}},
                {"type": "conditional", "conditions": conditions, "row": "switch.desk"},
                {"type": "conditional", "conditions": conditions, "row": "light.*"},
                {"type": "custom:other", "row": "sensor.unrelated"}]}]},
            {"title": "A", "path": "room"}, {"title": "B", "path": "room"},
        ]}
        bridge.send({"op": "config", "url": server.url, "token": "test-auth", "generation": 7})
        bridge.wait_for(lambda e: e.get("phase") == "connected")
        bridge.send({"op": "dashboard", "generation": 7, "requestId": 1, "urlPath": ""})
        reply = bridge.wait_for(lambda e: e.get("requestId") == 1, budget=3) or {}
        views = reply.get("views", [])
        check("conditional rows import explicit entities and skip predicates",
              views and views[0]["entityIds"] == ["light.office", "switch.desk"], views)
        # A later edit must not give an existing import to a new view.
        original = [view["path"] for view in views]
        long_path = "x" * 255
        server.dashboard_configs[None]["views"].extend([
            {"title": "C", "path": "room-2"}, {"path": "0"}, {"path": "0-2"},
            {"path": long_path}, {"path": long_path},
            {"path": "~d~2~room"}, {"path": "~p~0"}, {"path": long_path + "x"},
            {"path": "~i~0"},
            {"path": "001"}, {"path": "128"}, {"path": "2026"}, {"path": "127"},
            {"path": "x" * 252 + "-2"}, {"path": "room-128"}, {"path": "room-129"},
        ])
        bridge.send({"op": "dashboard", "generation": 7, "requestId": 2, "urlPath": ""})
        updated = bridge.wait_for(lambda e: e.get("requestId") == 2, budget=3) or {}
        paths = [view["path"] for view in updated.get("views", [])]
        check("new explicit paths cannot take over a positional or duplicate import",
              original == paths[:3] == ["~i~0", "room", "~d~2~room"]
              and paths[3:6] == ["~p~room-2", "~p~0", "~p~0-2"], (original, paths))
        check("duplicate keys retain the complete source path",
              paths[6:8] == [long_path, "~d~2~" + long_path], paths)
        check("invalid source paths cannot impersonate reserved identities",
              paths[8:12] == ["~i~8", "~i~9", "~i~10", "~i~11"], paths)
        check("preserves explicit paths that older previews could never generate",
              paths[12:] == ["001", "128", "2026", "~p~127", "x" * 252 + "-2",
                             "~p~room-128", "room-129"], paths)
    finally:
        bridge.stop()
        server.stop()


def test_dashboard_subview_links():
    print("dashboards: only unambiguous navigation to local subviews")
    server = FakeHA()
    bridge = BridgeProc()
    try:
        token = "TEST_PRIVATE_TOKEN"

        def navigate(path):
            return {"action": "navigate", "navigation_path": path}

        valves = navigate("/wall-panel/valves")
        heating = navigate("/wall-panel/2")
        room = navigate("/wall-panel/room-2")
        office = navigate("/wall-panel/12")
        server.dashboard_configs["wall-panel"] = {"views": [
            {"path": "home", "sections": [
                {"cards": [{"type": "conditional", "card": {"type": "vertical-stack", "cards": [
                    {"type": "button", "name": "Radiators", "tap_action": valves},
                    {"name": "Duplicate", "hold_action": valves}]}}]},
                {"cards": [{"type": "tile", "entity": "climate.hall", "name": "Hall",
                            "icon_tap_action": valves}]}
            ], "badges": [
                "sensor.outdoor", "climate.hall",
                {"name": "{{ private }}", "double_tap_action": heating},
                {"name": token, "tap_action": room},
                {"name": "[[[ private ]]]", "tap_action": office}]},
            {"title": "Valves", "path": "valves", "subview": True, "cards": [
                {"tap_action": valves}, {"tap_action": navigate("/wall-panel/home")}]},
            {"title": "Heating", "subview": True},
            {"title": "Room", "path": "room-2", "subview": True},
            {"title": "Office", "path": "12", "subview": True},
            {"cards": [
                {"type": "tile", "entity": "climate.hall"},
                {"type": "vertical-stack", "cards": [
                    {"type": "markdown", "content": "Room", "tap_action": {"action": "more-info"}},
                    *[{"type": "conditional", "card": {"type": "tile", "entity": "input_boolean." + name,
                                                       "tap_action": heating, "icon_tap_action": heating,
                                                       "badges": [{"entity": "sensor.room"}]}}
                      for name in ("a", "a", "b")],
                    {"type": "tile", "entity": "input_boolean.c", "hold_action": heating}]},
                {"type": "tile", "entity": "climate.office", "tap_action": office},
                {"type": "tile", "entity": "climate.kitchen"},
                {"type": "vertical-stack", "cards": [{"tap_action": room}, {"tap_action": valves}]},
                {"type": "tile", "entity": "climate.bath"},
                {"type": "vertical-stack", "cards": [{"entity": "climate.extra"}, {"tap_action": room}]},
            ]},
            {"cards": [
                {"type": "tile", "entity": "climate.one", "hold_action": valves},
                {"type": "tile", "entity": "climate.two", "icon_tap_action": valves},
                {"type": "tile", "entity": "input_boolean.x", "tap_action": room},
                {"type": "tile", "entity": "input_boolean.x", "tap_action": office},
                {"type": "button", "name": "Room settings", "tap_action": room},
            ]},
        ]}
        invalid = [
            "/wall-panel/one", "https://example.invalid/lovelace/one", "//lovelace/one",
            "/lovelace/one#private", "/lovelace/one?private", "/lovelace/one/extra",
            "/lovelace/../one", "/lovelace/%6fne", "/lovelace/unknown", "/lovelace/dup",
            "/lovelace/4", "/lovelace/~i~4", "/lovelace/6", None, ["one"], {},
        ]
        server.dashboard_configs[None] = {"views": [
            {"cards": [{"tap_action": navigate(path)} for path in invalid] + [
                {"tap_action": {"action": "url", "navigation_path": "/lovelace/one"}},
                {"unknown": {"tap_action": navigate("/lovelace/one")}}]},
            {"path": "one", "subview": True},
            {"path": "dup", "subview": True}, {"path": "dup"},
            {"subview": True}, {"path": "4", "subview": True},
            {"path": "bad/path", "subview": True},
            {"cards": [{"type": "entities", "entities": [{"type": "conditional", "row": {
                "hold_action": navigate("/lovelace/one")}}]}]},
        ]}
        server.dashboard_configs["buttons"] = {"views": [
            {"title": "Zona #2 / Notte", "sections": [
                {"title": "{{ private }}", "cards": [
                    {"type": "heading", "heading": "Temperatura < 18 °C?"},
                    {"type": "tile", "entity": "climate.landing"},
                    {"type": "vertical-stack", "cards": [
                        {"type": "button", "name": "Garage", "tap_action": navigate("/buttons/garage")}]}]},
                {"title": "/api/foo?authSig=DEMO", "cards": [
                    {"type": "heading", "heading": "files/camera#private"},
                    {"type": "tile", "entity": "climate.den"},
                    {"type": "vertical-stack", "cards": [
                        {"type": "tile", "entity": "sensor.outside",
                         "hold_action": navigate("/buttons/outside")}]}]},
            ], "cards": [{"name": "image?authSig=DEMO", "tap_action": navigate("/buttons/front")}]},
            {"path": "garage", "title": "{{ private }}", "subview": True},
            {"path": "outside", "title": "/api/foo?authSig=DEMO", "subview": True},
            {"path": "front", "title": "Front door", "subview": True},
        ]}
        first = navigate("/guard/first")
        second = navigate("/guard/second")
        invalid_target = navigate("/guard/first?authSig=DEMO")
        server.dashboard_configs["guard"] = {"views": [
            {"sections": [
                {"cards": [
                    {"entity": "lock.front", "tap_action": first},
                    {"entity": "lock.back", "tap_action": invalid_target},
                    {"entity": "lock.side", "tap_action": navigate("/guard/deleted")},
                    {"entity": "switch.mode", "tap_action": second},
                    {"entity": "switch.light", "hold_action": invalid_target}]},
                {"cards": [
                    {"entity": "lock.front", "tap_action": second},
                    {"entity": "switch.mode", "tap_action": invalid_target}]},
            ]},
            {"path": "first", "subview": True, "title": "First"},
            {"path": "second", "subview": True, "title": "Second"},
            {"cards": [
                {"type": "tile", "entity": "input_boolean.mode", "tap_action": first},
                {"type": "button", "name": "Options", "tap_action": first}]},
            {"cards": [
                {"type": "tile", "entity": "climate.bath", "tap_action": first, "hold_action": second}]},
            {"cards": [
                {"type": "tile", "entity": "climate.kitchen"},
                {"type": "vertical-stack", "cards": [
                    {"type": "tile", "entity": "input_boolean.mode", "tap_action": first},
                    {"type": "tile", "entity": "light.kitchen", "tap_action": {"action": "toggle"}}]}]},
            {"cards": [
                {"entity_id": "lock.gate", "tap_action": second},
                {"entity_id": ["lock.front", "lock.side"], "tap_action": first},
                {"entity": {"entity": "lock.back"}, "tap_action": invalid_target},
                {"entity": "lock.a", "entity_id": "lock.b", "tap_action": invalid_target},
                {"entity_ids": ["lock.one", "lock.two"], "tap_action": first},
                {"type": "markdown", "content": "{{ states('lock.front_gate') }}",
                 "tap_action": invalid_target}]},
            {"cards": [
                {"entity": "switch.a", "tap_action": first},
                {"entity": "switch.b", "tap_action": first},
                {"entity": "switch.b", "tap_action": second},
                {"entity": "switch.c", "tap_action": second}]},
            {"cards": [
                {"type": "picture-glance", "tap_action": first, "entities": [
                    {"entity": "switch.nested", "tap_action": second}]},
                {"entity": "switch.card", "tap_action": first, "hold_action": {
                    "action": "more-info", "entity_id": "light.other"}},
                {"entity": "light.other", "tap_action": second}]},
            {"cards": [
                {"type": "picture-entity", "entity": "camera.gate", "camera_image": "camera.gate",
                 "tap_action": first},
                {"type": "picture-glance", "tap_action": second, "entities": [
                    {"entity": "switch.child", "tap_action": {"action": "toggle"}},
                    "switch.other", "switch.button", "switch.row", "switch.icon"]},
                {"type": "entities", "entities": ["switch.row"]},
                {"type": "tile", "entity": "switch.icon", "icon_tap_action": {"action": "toggle"}},
                {"type": "tile", "entity": "switch.button", "tap_action": {"action": "toggle"}},
                {"type": "tile", "entity": "switch.other", "tap_action": first}]},
        ]}
        bridge.send({"op": "config", "url": server.url, "token": token, "generation": 5})
        bridge.wait_for(lambda e: e.get("phase") == "connected")
        for i, path in enumerate(["wall-panel", "", "buttons", "guard"]):
            bridge.send({"op": "dashboard", "generation": 5, "requestId": i, "urlPath": path})
        custom = bridge.wait_for(lambda e: e.get("requestId") == 0, budget=3) or {}
        views = custom.get("views", [])
        check("section links deduplicate locally and distinguish button and entity names",
              views and views[0].get("sections") == [
                  {"title": "Section 1", "entityIds": [],
                   "links": [{"path": "valves", "title": "Radiators"}]},
                  {"title": "Section 2", "entityIds": ["climate.hall"],
                   "links": [{"path": "valves", "title": "Valves", "entityId": "climate.hall"}]}])
        check("badges precede sections even when their JSON key comes last",
              views and views[0].get("leadingCount") == 2
              and views[0].get("entityIds") == ["sensor.outdoor", "climate.hall"])
        check("view links use internal identities and safe fallback titles",
              len(views) == 7 and views[0].get("links") == [
                  {"path": "~i~2", "title": "Heating"}, {"path": "~p~room-2", "title": "Room"},
                  {"path": "~p~12", "title": "Office"}] and "links" not in views[1])
        check("pair direct climate actions and only unambiguous adjacent stacks with their controls",
              len(views) == 7 and views[5].get("links") == [
                  {"path": "~i~2", "title": "Heating", "entityId": "climate.hall",
                   "sourceIds": ["input_boolean.a", "input_boolean.b"], "standalone": True},
                  {"path": "~p~12", "title": "Office", "entityId": "climate.office",
                   "sourceIds": ["climate.office"]},
                  {"path": "~p~room-2", "title": "Room"}, {"path": "valves", "title": "Valves"}])
        check("navigation tiles keep their original positions among the devices",
              len(views) == 7 and views[5].get("entityIds") == [
                  "climate.hall", "input_boolean.a", "sensor.room", "input_boolean.b", "input_boolean.c",
                  "climate.office", "climate.kitchen", "climate.bath", "climate.extra"])
        check("ambiguous entity associations fall back to plain links with stable button labels",
              len(views) == 7 and views[6].get("blockedIds") == ["input_boolean.x"]
              and views[6].get("links") == [
                  {"path": "valves", "title": "Valves"}, {"path": "~p~room-2", "title": "Room settings"},
                  {"path": "~p~12", "title": "Office"}])
        default = bridge.wait_for(lambda e: e.get("requestId") == 1, budget=3) or {}
        views = default.get("views", [])
        check("default dashboard resolves nested actions but rejects ambiguous or invalid paths",
              len(views) == 8 and "links" not in views[0]
              and views[-1].get("links") == [{"path": "one", "title": "View 2"}])
        buttons = bridge.wait_for(lambda e: e.get("requestId") == 2, budget=3) or {}
        views = buttons.get("views", [])
        sections = views[0].get("sections", []) if views else []
        check("unrelated buttons or hold actions after a thermostat remain independent links",
              len(sections) == 2 and sections[0].get("links") == [{"path": "garage", "title": "Garage"}]
              and sections[1].get("links") == [{"path": "outside", "title": "View 3"}])
        check("view, section and link labels skip templates and URLs but keep ordinary punctuation",
              [v["title"] for v in views] == ["Zona #2 / Notte", "View 2", "View 3", "Front door"]
              and [s["title"] for s in sections] == ["Temperatura < 18 °C?", "Section 2"]
              and views[0].get("links") == [{"path": "front", "title": "Front door"}])
        guard = bridge.wait_for(lambda e: e.get("requestId") == 3, budget=3) or {}
        views = guard.get("views", [])
        sections = views[0].get("sections", []) if views else []
        check("unresolved or conflicting taps stay blocked across sections, holds keep normal controls",
              len(sections) == 2 and sections[0].get("blockedIds") == [
                  "lock.front", "lock.back", "lock.side", "switch.mode"]
              and sections[1].get("blockedIds") == ["lock.front", "switch.mode"]
              and all("sourceIds" not in link for part in sections for link in part["links"]))
        check("an independent shortcut survives sharing its target with a tile",
              len(views) == 10 and views[3].get("links") == [
                  {"path": "first", "title": "Options", "standalone": True, "sourceIds": ["input_boolean.mode"]}])
        check("a different secondary destination cannot invalidate the primary climate tap",
              len(views) == 10 and views[4].get("links") == [
                  {"path": "first", "title": "First", "sourceIds": ["climate.bath"]},
                  {"path": "second", "title": "Second"}])
        check("mixed stacks cannot supply a thermostat gear for an unrelated page",
              len(views) == 10 and views[5].get("links") == [
                  {"path": "first", "title": "First", "sourceIds": ["input_boolean.mode"]}])
        check("compound direct IDs cannot turn a navigation card into actionable devices",
              len(views) == 10 and sorted(views[6].get("blockedIds", [])) == [
                  "lock.a", "lock.b", "lock.back", "lock.front", "lock.front_gate", "lock.one",
                  "lock.side", "lock.two"]
              and views[6].get("links") == [
                  {"path": "second", "title": "Second", "sourceIds": ["lock.gate"]},
                  {"path": "first", "title": "First"}])
        check("both choices for an ambiguous tap survive deselection of other helpers",
              len(views) == 10 and views[7].get("blockedIds") == ["switch.b"]
              and views[7].get("links") == [
                  {"path": "first", "title": "First", "sourceIds": ["switch.a"], "standalone": True},
                  {"path": "second", "title": "Second", "sourceIds": ["switch.c"], "standalone": True}])
        check("parent taps do not block independently linked child cards or secondary targets",
              len(views) == 10 and not views[8].get("blockedIds")
              and views[8].get("links") == [
                  {"path": "first", "title": "First", "sourceIds": ["switch.card"], "standalone": True},
                  {"path": "second", "title": "Second", "sourceIds": ["switch.nested", "light.other"]}])
        check("background images and secondary references cannot cancel independent child taps",
              len(views) == 10 and not views[9].get("blockedIds")
              and views[9].get("links") == [
                  {"path": "first", "title": "First", "sourceIds": ["camera.gate", "switch.other"]},
                  {"path": "second", "title": "Second"}])
        output = json.dumps([custom, default, buttons, guard])
        check("navigation actions never run or expose raw paths, templates or credentials",
              not server.calls and all(s not in output for s in (token, "private", "authSig", "navigation_path")))
    finally:
        bridge.stop()
        server.stop()


def test_dashboard_failures_are_local():
    print("dashboards: malformed configurations and timeouts leave controls available")
    server = FakeHA(fail_requests=["lovelace/dashboards/list"])
    bridge = BridgeProc()
    try:
        server.dashboard_configs["bad-panel"] = {"views": "private string"}
        server.dashboard_configs["big-panel"] = {"views": [{"cards": [
            {"entities": ["sensor.test_%s" % n for n in range(4097)]}]}]}
        server.dashboard_configs["many-sections"] = {"views": [{"sections": [{}] * 129}]}
        server.dashboard_configs["big-sections"] = {"views": [{"sections": [
            {"cards": [{"entities": ["sensor.test_%s" % n for n in range(2049)]}]}] * 2}]}
        server.dashboard_configs["big-links"] = {"views": [
            {"cards": [{"tap_action": {"action": "navigate", "navigation_path": "/big-links/detail"}}]
             * 4097}, {"path": "detail", "subview": True}]}
        bridge.send({"op": "config", "url": server.url, "token": "test-auth", "generation": 6})
        bridge.wait_for(lambda e: e.get("phase") == "connected")
        requests = [None, "bad-panel", "big-panel", "many-sections", "big-sections", "big-links", "slow-panel"]
        for index, path in enumerate(requests):
            if path == "slow-panel":
                server.delays["lovelace/config"] = 5.5
            bridge.send({"op": "dashboards" if path is None else "dashboard",
                         "urlPath": path, "requestId": index, "generation": 6})
            event = bridge.wait_for(lambda e: e.get("requestId") == index, budget=8) or {}
            check("correlated, generic error for %s" % (path or "rejected list"),
                  event.get("error") and event.get("generation") == 6
                  and "views" not in event and "Forced failure" not in event["error"]
                  and "private string" not in event["error"])
        marker = len(bridge.snapshot())
        bridge.send({"op": "refresh"})
        check("late reply ignored without reconnecting",
              bridge.wait_for(lambda e: e["ev"] == "states", after=marker)
              and server.connections == 1 and bridge.phases()[-1] == "connected"
              and sum(e.get("requestId") == len(requests) - 1 for e in bridge.snapshot()) == 1)
    finally:
        bridge.stop()
        server.stop()


def test_rejected_service_call_is_reported():
    print("live: a rejected service call comes back tagged and failed")
    # The shell rolls an optimistically flipped switch back when it sees this,
    # so the tag has to survive the round trip or the wrong row gets reverted.
    server = FakeHA(fail_calls=True)
    bridge = BridgeProc()
    try:
        bridge.send({"op": "config", "url": server.url, "token": "tok"})
        bridge.wait_for(lambda e: e["ev"] == "phase" and e["phase"] == "connected")

        bridge.send({"op": "call_service", "domain": "light", "service": "turn_on",
                     "entity_id": "light.test", "tag": "toggle:light.test"})
        result = bridge.wait_for(
            lambda e: e["ev"] == "result" and e.get("tag") == "toggle:light.test")
        check("reports the failure", result is not None and not result["ok"], result)
        check("keeps the server's reason",
              result is not None and "Not allowed" in result.get("error", ""), result)
    finally:
        bridge.stop()
        server.stop()


def test_auth_invalid_once_is_retried():
    print("auth: a single rejection is retried (Home Assistant restart)")
    server = FakeHA(auth_mode="invalid_once")
    bridge = BridgeProc()
    try:
        bridge.send({"op": "config", "url": server.url, "token": "tok"})
        connected = bridge.wait_for(
            lambda e: e["ev"] == "phase" and e["phase"] == "connected", budget=12)
        check("recovers after one auth_invalid", connected is not None)
        check("never surfaced an error phase", "error" not in bridge.phases(),
              bridge.phases())
        check("reconnected a second time", server.connections >= 2, server.connections)
    finally:
        bridge.stop()
        server.stop()


def test_auth_invalid_twice_stops():
    print("auth: repeated rejection surfaces an error and stops retrying")
    server = FakeHA(auth_mode="invalid")
    bridge = BridgeProc()
    try:
        bridge.send({"op": "config", "url": server.url, "token": "bad"})
        error = bridge.wait_for(
            lambda e: e["ev"] == "phase" and e["phase"] == "error", budget=12)
        check("reports the error phase", error is not None)
        check("passes the server's message through",
              error is not None and "Invalid access token" in error.get("error", ""),
              error)

        settled = server.connections
        time.sleep(3)
        check("stops hammering the server after a bad token",
              server.connections == settled,
              "%s -> %s" % (settled, server.connections))

        # A queued command must not hang the shell while disconnected.
        bridge.send({"op": "call_service", "domain": "light", "service": "turn_on",
                     "entity_id": "light.test", "tag": "while-down"})
        refused = bridge.wait_for(
            lambda e: e["ev"] == "result" and e.get("tag") == "while-down")
        check("fails calls fast while disconnected",
              refused is not None and not refused["ok"], refused)
    finally:
        bridge.stop()
        server.stop()


def test_server_cannot_echo_token_into_events():
    print("security: a malicious auth error cannot echo the token into output")
    token = "TOP_SECRET_TEST_TOKEN"
    server = FakeHA(auth_mode="invalid", echo_auth_token=True)
    bridge = BridgeProc()
    try:
        bridge.send({"op": "config", "url": server.url, "token": token})
        error = bridge.wait_for(
            lambda e: e["ev"] == "phase" and e["phase"] == "error", budget=12)
        check("authentication still fails", error is not None, bridge.snapshot())
        serialized = json.dumps(bridge.snapshot())
        check("token is redacted from every NDJSON event", token not in serialized,
              serialized)
        check("redaction marker remains actionable", "[redacted]" in serialized,
              serialized)
    finally:
        bridge.stop()
        server.stop()


def test_protocol_version_mismatch_is_explicit():
    print("protocol: incompatible NDJSON versions fail explicitly")
    bridge = BridgeProc()
    try:
        bridge.send({"op": "config", "url": "http://127.0.0.1:1",
                     "token": "tok", "generation": 9,
                     "protocolVersion": 999})
        error = bridge.wait_for(
            lambda e: e["ev"] == "phase" and e["phase"] == "error")
        check("reports a protocol error",
              error is not None and error.get("errorKind") == "protocol", error)
        check("labels the rejected generation",
              error is not None and error.get("generation") == 9, error)
    finally:
        bridge.stop()


def test_reconnects_after_server_drop():
    print("resilience: reconnects when the server hangs up")
    # Drop the connection right after the auth exchange, on the first session.
    server = FakeHA(drop_after=1)
    bridge = BridgeProc()
    try:
        bridge.send({"op": "config", "url": server.url, "token": "tok"})
        time.sleep(6)
        check("retried the connection", server.connections >= 2, server.connections)
    finally:
        bridge.stop()
        server.stop()


def test_unreachable_host_backs_off():
    print("resilience: an unreachable host backs off instead of spinning")
    bridge = BridgeProc()
    try:
        # Port 1 on loopback refuses instantly, so any spin would be visible.
        bridge.send({"op": "config", "url": "http://127.0.0.1:1", "token": "tok"})
        time.sleep(4)
        attempts = len([e for e in bridge.snapshot()
                        if e["ev"] == "phase" and e["phase"] == "connecting"])
        check("stays connecting without a stampede", 1 <= attempts <= 6, attempts)
        check("never claims connected",
              "connected" not in bridge.phases(), bridge.phases())
    finally:
        bridge.stop()


def test_empty_config_stops_a_doomed_attempt():
    print("control: an empty config cancels an in-flight connection")
    # This is what the settings overlay's Cancel button sends. Without it a
    # mistyped hostname retries forever with no way out but editing the file.
    bridge = BridgeProc()
    try:
        bridge.send({"op": "config", "url": "http://127.0.0.1:1", "token": "tok"})
        connecting = bridge.wait_for(
            lambda e: e["ev"] == "phase" and e["phase"] == "connecting")
        check("starts trying", connecting is not None)

        bridge.send({"op": "config", "url": "", "token": ""})
        idle = bridge.wait_for(lambda e: e["ev"] == "phase" and e["phase"] == "idle")
        check("goes idle on an empty config", idle is not None)

        before = len(bridge.snapshot())
        time.sleep(3)
        after = [e for e in bridge.snapshot()[before:] if e["ev"] == "phase"]
        check("stops emitting connection attempts", after == [], after)
    finally:
        bridge.stop()


def test_explicit_disconnect_stops_demo():
    print("control: explicit disconnect stops demo events and returns idle")
    bridge = BridgeProc("--demo")
    try:
        bridge.send({"op": "config", "generation": 7})
        connected = bridge.wait_for(
            lambda e: e["ev"] == "phase" and e["phase"] == "connected")
        check("demo connected", connected is not None)

        bridge.send({"op": "disconnect", "generation": 8})
        idle = bridge.wait_for(
            lambda e: e["ev"] == "phase" and e["phase"] == "idle"
            and e.get("generation") == 8)
        check("explicit disconnect reaches idle", idle is not None, bridge.phases())
        marker = len(bridge.snapshot())
        time.sleep(6)
        late = [e for e in bridge.snapshot()[marker:]
                if e.get("ev") in ("state_changed", "states")]
        check("disconnected demo emits no more state", late == [], late)
    finally:
        bridge.stop()


def test_ready_waits_for_subscription_and_snapshot():
    print("sync: connected waits for the subscription and initial snapshot")
    server = FakeHA(delays={"get_states": 1.2})
    bridge = BridgeProc()
    try:
        bridge.send({"op": "config", "url": server.url, "token": "tok"})
        time.sleep(0.5)
        check("does not claim connected during snapshot",
              "connected" not in bridge.phases(), bridge.phases())
        connected = bridge.wait_for(
            lambda e: e["ev"] == "phase" and e["phase"] == "connected")
        check("becomes connected after initial sync", connected is not None)
    finally:
        bridge.stop()
        server.stop()


def test_rejected_subscription_never_becomes_ready():
    print("sync: a rejected state subscription reconnects instead of going ready")
    server = FakeHA(fail_requests={"subscribe_events"})
    bridge = BridgeProc()
    try:
        bridge.send({"op": "config", "url": server.url, "token": "tok"})
        time.sleep(7)
        check("never claims connected", "connected" not in bridge.phases(), bridge.phases())
        check("retries the failed initial sync", server.connections >= 2,
              server.connections)
    finally:
        bridge.stop()
        server.stop()


def test_slow_initial_snapshot_reconnects():
    print("sync: a snapshot beyond the request deadline cannot wedge connecting")
    server = FakeHA(delays={"get_states": 6.0})
    bridge = BridgeProc()
    try:
        bridge.send({"op": "config", "url": server.url, "token": "tok"})
        time.sleep(11)
        check("never claims connected", "connected" not in bridge.phases(), bridge.phases())
        check("retries after the sync timeout", server.connections >= 2,
              server.connections)
    finally:
        bridge.stop()
        server.stop()


def test_partial_registries_are_emitted():
    print("sync: one rejected registry still yields a partial registry event")
    server = FakeHA(fail_requests={"config/device_registry/list"})
    bridge = BridgeProc()
    try:
        bridge.send({"op": "config", "url": server.url, "token": "tok"})
        registries = bridge.wait_for(lambda e: e["ev"] == "registries")
        check("emits partial registries", registries is not None, registries)
        check("marks the missing registry",
              registries is not None
              and registries.get("partial") is True
              and "device_registry" in registries.get("missing", []),
              registries)
        check("keeps successful registry data",
              registries is not None and len(registries.get("areas", [])) == 1,
              registries)
    finally:
        bridge.stop()
        server.stop()


def test_generation_changes_isolate_instances():
    print("lifecycle: events are labeled with the active connection generation")
    first = FakeHA()
    second = FakeHA()
    first.states[0]["entity_id"] = "light.first"
    second.states[0]["entity_id"] = "light.second"
    bridge = BridgeProc()
    try:
        bridge.send({"op": "config", "url": first.url, "token": "one",
                     "generation": 41})
        old = bridge.wait_for(
            lambda e: e["ev"] == "states" and e.get("generation") == 41)
        check("first snapshot has generation 41", old is not None, old)

        marker = len(bridge.snapshot())
        bridge.send({"op": "config", "url": second.url, "token": "two",
                     "generation": 42})
        new = bridge.wait_for(
            lambda e: e["ev"] == "states" and e.get("generation") == 42)
        check("second snapshot has generation 42", new is not None, new)
        check("second snapshot belongs to server B",
              new is not None and new["entities"][0]["entity_id"] == "light.second",
              new)
        events = bridge.snapshot()
        new_index = events.index(new) if new in events else marker
        stale = [e for e in events[new_index:]
                 if e.get("generation") == 41
                 and e.get("ev") in ("states", "state_changed", "registries", "config")]
        check("no old data follows the switch", stale == [], stale)
    finally:
        bridge.stop()
        first.stop()
        second.stop()


def test_environment_proxy_is_ignored():
    print("security: proxy environment cannot intercept the Home Assistant token")
    server = FakeHA()
    bridge = BridgeProc(env={
        "HTTP_PROXY": "http://127.0.0.1:1",
        "HTTPS_PROXY": "http://127.0.0.1:1",
        "ALL_PROXY": "http://127.0.0.1:1",
        "NO_PROXY": "",
        "no_proxy": "",
    })
    try:
        bridge.send({"op": "config", "url": server.url, "token": "tok"})
        connected = bridge.wait_for(
            lambda e: e["ev"] == "phase" and e["phase"] == "connected")
        check("connects directly despite proxy variables", connected is not None)
    finally:
        bridge.stop()
        server.stop()


def test_ipv6_websocket_connection():
    print("transport: IPv6 WebSocket connection")
    if not socket.has_ipv6:
        check("IPv6 unavailable on this host (skipped)", True)
        return
    try:
        server = FakeHA(host="::1")
    except OSError:
        check("IPv6 loopback unavailable on this host (skipped)", True)
        return
    bridge = BridgeProc()
    try:
        bridge.send({"op": "config", "url": server.url, "token": "tok"})
        connected = bridge.wait_for(
            lambda e: e["ev"] == "phase" and e["phase"] == "connected")
        check("connects over IPv6", connected is not None, bridge.snapshot())
    finally:
        bridge.stop()
        server.stop()


def test_wss_certificate_policy():
    print("transport: wss verifies certificates unless diagnostics opts out")
    server = FakeHA(tls=True)
    verified = BridgeProc()
    insecure = None
    try:
        verified.send({"op": "config", "url": server.url, "token": "tok"})
        tls_error = verified.wait_for(
            lambda e: e["ev"] == "phase" and e.get("error"), budget=6)
        check("self-signed TLS is rejected by default",
              tls_error is not None
              and "certificate" in tls_error.get("error", "").lower(),
              tls_error)
        check("verified client never claims connected",
              "connected" not in verified.phases(), verified.phases())
        verified.stop()
        verified = None

        insecure = BridgeProc("--insecure")
        insecure.send({"op": "config", "url": server.url, "token": "tok"})
        connected = insecure.wait_for(
            lambda e: e["ev"] == "phase" and e["phase"] == "connected")
        check("explicit diagnostic override can connect", connected is not None,
              insecure.snapshot())
    finally:
        if verified is not None:
            verified.stop()
        if insecure is not None:
            insecure.stop()
        server.stop()


def test_invalid_websocket_message_is_controlled():
    print("security: invalid JSON drops the connection without killing the bridge")
    server = FakeHA(invalid_message=True)
    bridge = BridgeProc()
    try:
        bridge.send({"op": "config", "url": server.url, "token": "tok"})
        time.sleep(7)
        check("bridge survives invalid JSON", bridge.proc.poll() is None)
        check("invalid JSON triggers reconnect", server.connections >= 2,
              server.connections)
        check("never claims connected", "connected" not in bridge.phases(), bridge.phases())
    finally:
        bridge.stop()
        server.stop()


def test_fragment_flood_hits_size_limit():
    print("security: empty fragments plus an oversized tail are bounded")
    server = FakeHA(empty_fragments=2000, giant_frame=True)
    bridge = BridgeProc()
    try:
        bridge.send({"op": "config", "url": server.url, "token": "tok"})
        time.sleep(3)
        check("bridge survives fragmented hostile input", bridge.proc.poll() is None)
        check("fragmented hostile input triggers reconnect", server.connections >= 2,
              server.connections)
    finally:
        bridge.stop()
        server.stop()


def test_reports_the_unit_system():
    print("live: the instance temperature unit reaches the shell")
    # climate entities carry no unit of their own, so this event is the only
    # thing standing between "Target 22°C" and a bare "Target 22".
    server = FakeHA()
    bridge = BridgeProc()
    try:
        bridge.send({"op": "config", "url": server.url, "token": "tok"})
        config = bridge.wait_for(lambda e: e["ev"] == "config")
        check("sends the unit system",
              config is not None and config["unit_temperature"] == "°C", config)
    finally:
        bridge.stop()
        server.stop()


def test_unusable_urls_are_refused_not_downgraded():
    print("security: a bad scheme is an error, never a plaintext fallback")
    # A typo must not put a long-lived access token on the wire unencrypted,
    # so anything that is not http/https/ws/wss stops the attempt outright.
    for url in ("htps://ha.example.com", "ftp://ha.example.com"):
        bridge = BridgeProc()
        try:
            bridge.send({"op": "config", "url": url, "token": "tok"})
            error = bridge.wait_for(
                lambda e: e["ev"] == "phase" and e["phase"] == "error", budget=6)
            check("refuses %s" % url,
                  error is not None and "unsupported scheme" in error.get("error", ""),
                  error)
            check("never reached connected (%s)" % url,
                  "connected" not in bridge.phases(), bridge.phases())
        finally:
            bridge.stop()


def test_unparseable_url_does_not_kill_the_bridge():
    print("resilience: an unparseable URL is an error, not a dead helper")
    # urlsplit raises ValueError("Invalid IPv6 URL") on an unbalanced bracket,
    # and .port raises on a non-numeric one. Uncaught, that took the whole
    # process down: the shell does not restart the helper on its own, so one
    # half-pasted URL left the bar widget dead for the rest of the session.
    for url in ("https://ha.local:8123]", "[https://ha.local:8123]",
                "https://a]b", "https://ha.local:port"):
        bridge = BridgeProc()
        try:
            bridge.send({"op": "config", "url": url, "token": "tok"})
            error = bridge.wait_for(
                lambda e: e["ev"] == "phase" and e["phase"] == "error", budget=6)
            check("reports %s as an error" % url, error is not None, error)
            check("never reached connected (%s)" % url,
                  "connected" not in bridge.phases(), bridge.phases())

            # The point of the test: still alive, still answering commands.
            time.sleep(0.5)
            check("helper is still running (%s)" % url,
                  bridge.proc.poll() is None, bridge.proc.poll())
            bridge.send({"op": "config", "url": "", "token": "",
                         "generation": 9})
            idle = bridge.wait_for(
                lambda e: e["ev"] == "phase" and e["phase"] == "idle"
                and e.get("generation") == 9, budget=6)
            check("still accepts a corrected config (%s)" % url,
                  idle is not None, bridge.phases())
        finally:
            bridge.stop()


def test_scheme_less_host_is_assumed_secure():
    print("usability: 'host:8123' is understood, and assumed to be https")
    bridge = BridgeProc()
    try:
        # Nothing listens on port 1, so this can only get as far as the socket.
        # What matters is that it tries a host at all instead of failing to
        # parse, and that the guess is TLS rather than cleartext.
        bridge.send({"op": "config", "url": "127.0.0.1:1", "token": "tok"})
        attempt = bridge.wait_for(
            lambda e: e["ev"] == "phase" and e.get("error"), budget=6)
        check("parses a bare host:port",
              attempt is not None and "scheme" not in attempt.get("error", ""),
              attempt)
    finally:
        bridge.stop()


def test_oversized_frame_is_refused():
    print("security: an absurd frame length drops the connection, not the shell")
    server = FakeHA(giant_frame=True)
    bridge = BridgeProc()
    try:
        bridge.send({"op": "config", "url": server.url, "token": "tok"})
        # The bridge must survive and go back to retrying rather than sit there
        # allocating until the OOM killer notices.
        time.sleep(3)
        check("bridge is still alive", bridge.proc.poll() is None)
        # Dropping and reconnecting is the proof it refused the frame; hanging
        # on the read would leave a single "connected" and nothing after it.
        phases = bridge.phases()
        check("drops the connection and retries",
              phases.count("connecting") >= 2, phases)
    finally:
        bridge.stop()
        server.stop()


def test_local_url_is_preferred_when_reachable():
    print("local: a reachable local URL is used ahead of the primary URL")
    # HASS_BRIDGE_TEST_SSID is a test-only seam (see current_wifi_ssid in
    # bin/hass-bridge) standing in for actually being joined to trustedNetwork
    # — the bridge has no controllable Wi-Fi to check in CI.
    local = FakeHA()
    bridge = BridgeProc(env={"HASS_BRIDGE_TEST_SSID": "Home"})
    try:
        # Port 1 refuses instantly, so a successful connection can only have
        # gone through localUrl.
        bridge.send({"op": "config", "url": "http://127.0.0.1:1",
                     "localUrl": local.url, "trustedNetwork": "Home", "token": "tok"})
        connected = bridge.wait_for(
            lambda e: e["ev"] == "phase" and e["phase"] == "connected")
        check("reaches connected", connected is not None)
        check("flags the connection as local",
              connected is not None and connected.get("usingLocal") is True,
              connected)
        check("the local server saw the connection", local.connections >= 1,
              local.connections)
    finally:
        bridge.stop()
        local.stop()


def test_falls_back_to_primary_when_local_is_unreachable():
    print("local: an unreachable local URL falls back to the primary URL")
    server = FakeHA()
    bridge = BridgeProc(env={"HASS_BRIDGE_TEST_SSID": "Home"})
    try:
        bridge.send({"op": "config", "url": server.url,
                     "localUrl": "http://127.0.0.1:1", "trustedNetwork": "Home",
                     "token": "tok"})
        connected = bridge.wait_for(
            lambda e: e["ev"] == "phase" and e["phase"] == "connected")
        check("reaches connected", connected is not None)
        check("does not flag the connection as local",
              connected is not None and connected.get("usingLocal") is False,
              connected)
        check("the primary server saw the connection", server.connections >= 1,
              server.connections)
    finally:
        bridge.stop()
        server.stop()


def test_unparseable_local_url_does_not_block_the_primary():
    print("local: a bad local URL is skipped, not fatal")
    # The local URL is optional; a typo there must not stop the primary URL
    # — the one the user actually confirmed — from being tried at all.
    server = FakeHA()
    bridge = BridgeProc(env={"HASS_BRIDGE_TEST_SSID": "Home"})
    try:
        bridge.send({"op": "config", "url": server.url,
                     "localUrl": "https://192.168.1.50:8123]",
                     "trustedNetwork": "Home", "token": "tok"})
        connected = bridge.wait_for(
            lambda e: e["ev"] == "phase" and e["phase"] == "connected")
        check("still reaches connected via the primary URL", connected is not None)
        check("does not flag the connection as local",
              connected is not None and connected.get("usingLocal") is False,
              connected)
    finally:
        bridge.stop()
        server.stop()


def test_local_url_matches_any_of_several_trusted_networks():
    print("local: trustedNetwork accepts a comma-separated list")
    # A router commonly broadcasts more than one SSID (separate 2.4GHz/5GHz
    # names); the current network only has to match one of the list.
    local = FakeHA()
    bridge = BridgeProc(env={"HASS_BRIDGE_TEST_SSID": "Home 5G"})
    try:
        bridge.send({"op": "config", "url": "http://127.0.0.1:1",
                     "localUrl": local.url, "trustedNetwork": "Home, Home 5G",
                     "token": "tok"})
        connected = bridge.wait_for(
            lambda e: e["ev"] == "phase" and e["phase"] == "connected")
        check("reaches connected", connected is not None)
        check("flags the connection as local",
              connected is not None and connected.get("usingLocal") is True,
              connected)
    finally:
        bridge.stop()
        local.stop()


def test_local_url_is_skipped_off_the_trusted_network():
    print("local: a reachable local URL is not used off the trusted network")
    # This is the actual security property: a local URL must never be tried
    # just because it's configured. Home is what's saved; the bridge reports
    # being on CoffeeShop instead, so the local server must never be dialed
    # even though it would happily answer.
    local = FakeHA()
    server = FakeHA()
    bridge = BridgeProc(env={"HASS_BRIDGE_TEST_SSID": "CoffeeShop"})
    try:
        bridge.send({"op": "config", "url": server.url, "localUrl": local.url,
                     "trustedNetwork": "Home", "token": "tok"})
        connected = bridge.wait_for(
            lambda e: e["ev"] == "phase" and e["phase"] == "connected")
        check("reaches connected via the primary URL", connected is not None)
        check("does not flag the connection as local",
              connected is not None and connected.get("usingLocal") is False,
              connected)
        check("the local server was never contacted", local.connections == 0,
              local.connections)
    finally:
        bridge.stop()
        local.stop()
        server.stop()


def test_local_url_without_a_trusted_network_is_never_used():
    print("local: a local URL with no trusted network is never tried")
    # Defense in depth: the settings UI and Service.applyConnection both
    # refuse to save this combination, but the bridge must not rely on that.
    local = FakeHA()
    server = FakeHA()
    bridge = BridgeProc(env={"HASS_BRIDGE_TEST_SSID": "Home"})
    try:
        bridge.send({"op": "config", "url": server.url, "localUrl": local.url,
                     "token": "tok"})
        connected = bridge.wait_for(
            lambda e: e["ev"] == "phase" and e["phase"] == "connected")
        check("reaches connected via the primary URL", connected is not None)
        check("the local server was never contacted", local.connections == 0,
              local.connections)
    finally:
        bridge.stop()
        local.stop()
        server.stop()


def test_unknown_wifi_state_fails_closed():
    print("local: an undeterminable Wi-Fi state never falls back to trusted")
    # HASS_BRIDGE_TEST_SSID="" stands in for current_wifi_ssid() returning
    # None — no NetworkManager, no active Wi-Fi, an nmcli error or timeout.
    local = FakeHA()
    server = FakeHA()
    bridge = BridgeProc(env={"HASS_BRIDGE_TEST_SSID": ""})
    try:
        bridge.send({"op": "config", "url": server.url, "localUrl": local.url,
                     "trustedNetwork": "Home", "token": "tok"})
        connected = bridge.wait_for(
            lambda e: e["ev"] == "phase" and e["phase"] == "connected")
        check("reaches connected via the primary URL", connected is not None)
        check("the local server was never contacted", local.connections == 0,
              local.connections)
    finally:
        bridge.stop()
        local.stop()
        server.stop()


def test_demo_needs_no_server():
    print("demo: runs standalone and drifts on its own")
    bridge = BridgeProc("--demo")
    try:
        bridge.send({"op": "config"})
        states = bridge.wait_for(lambda e: e["ev"] == "states")
        check("serves the demo house", states is not None and len(states["entities"]) == 15)
        bridge.wait_for(lambda e: e.get("phase") == "connected")
        bridge.send({"op": "dashboards", "generation": states["generation"], "requestId": 7})
        listing = bridge.wait_for(lambda e: e.get("requestId") == 7) or {}
        check("includes a default demo dashboard",
              any(d["urlPath"] == "" for d in listing.get("dashboards", [])))
        bridge.send({"op": "dashboard", "generation": states["generation"],
                     "requestId": 8, "urlPath": ""})
        config = bridge.wait_for(lambda e: e.get("requestId") == 8) or {}
        demo_ids = {e["entity_id"] for e in states["entities"]}
        check("demo views contain real demo entities",
              len(config.get("views", [])) >= 2 and
              all(v["entityIds"] and set(v["entityIds"]) <= demo_ids for v in config["views"]))
        check("both layout modes can be tried in demo",
              any(len(v.get("sections", [])) > 1 for v in config["views"]))

        climate_id = "climate.living_room_thermostat"
        bridge.send({"op": "call_service", "domain": "climate", "service": "turn_off",
                     "entity_id": climate_id, "tag": "demo-climate-off"})
        climate_off = bridge.wait_for(
            lambda e: e["ev"] == "state_changed"
            and e["entity"]["entity_id"] == climate_id
            and e["entity"]["state"] == "off")
        check("turns off demo climate", climate_off is not None, climate_off)

        bridge.send({"op": "call_service", "domain": "climate", "service": "turn_on",
                     "entity_id": climate_id, "tag": "demo-climate-on"})
        climate_on = bridge.wait_for(
            lambda e: e["ev"] == "state_changed"
            and e["entity"]["entity_id"] == climate_id
            and e["entity"]["state"] == "heat")
        check("turns on demo climate", climate_on is not None, climate_on)

        bridge.send({"op": "call_service", "domain": "climate", "service": "set_hvac_mode",
                     "entity_id": climate_id, "data": {"hvac_mode": "cool"},
                     "tag": "demo-climate-hvac"})
        hvac_mode = bridge.wait_for(
            lambda e: e["ev"] == "state_changed"
            and e["entity"]["entity_id"] == climate_id
            and e["entity"]["state"] == "cool")
        check("sets the advertised demo HVAC mode", hvac_mode is not None, hvac_mode)


        bridge.send({"op": "call_service", "domain": "climate", "service": "set_fan_mode",
                     "entity_id": climate_id, "data": {"fan_mode": "high"},
                     "tag": "demo-climate-fan"})
        fan_mode = bridge.wait_for(
            lambda e: e["ev"] == "state_changed"
            and e["entity"]["entity_id"] == climate_id
            and e["entity"]["attributes"].get("fan_mode") == "high")
        check("sets the advertised demo climate fan mode", fan_mode is not None, fan_mode)

        bridge.send({"op": "call_service", "domain": "climate", "service": "set_preset_mode",
                     "entity_id": climate_id, "data": {"preset_mode": "away"},
                     "tag": "demo-climate-preset"})
        preset_mode = bridge.wait_for(
            lambda e: e["ev"] == "state_changed"
            and e["entity"]["entity_id"] == climate_id
            and e["entity"]["attributes"].get("preset_mode") == "away")
        check("sets the advertised demo climate preset", preset_mode is not None, preset_mode)

        bridge.send({"op": "call_service", "domain": "climate", "service": "set_swing_mode",
                     "entity_id": climate_id, "data": {"swing_mode": "both"},
                     "tag": "demo-climate-swing"})
        swing_mode = bridge.wait_for(
            lambda e: e["ev"] == "state_changed"
            and e["entity"]["entity_id"] == climate_id
            and e["entity"]["attributes"].get("swing_mode") == "both")
        check("sets the advertised demo climate swing mode", swing_mode is not None, swing_mode)


        bridge.send({"op": "call_service", "domain": "cover", "service": "open_cover",
                     "entity_id": "cover.garage_door", "tag": "demo-1"})
        changed = bridge.wait_for(
            lambda e: e["ev"] == "state_changed"
            and e["entity"]["entity_id"] == "cover.garage_door")
        check("mutates demo state", changed is not None and changed["entity"]["state"] == "open")

        blinds_id = "cover.living_room_blinds"
        bridge.send({"op": "call_service", "domain": "cover", "service": "set_cover_position",
                     "entity_id": blinds_id, "data": {"position": 42},
                     "tag": "demo-cover-position"})
        positioned = bridge.wait_for(
            lambda e: e["ev"] == "state_changed"
            and e["entity"]["entity_id"] == blinds_id
            and e["entity"]["attributes"].get("current_position") == 42)
        check("sets the demo cover position", positioned is not None, positioned)
        check("a partial position reads as open",
              positioned is not None and positioned["entity"]["state"] == "open")

        bridge.send({"op": "call_service", "domain": "cover", "service": "set_cover_position",
                     "entity_id": blinds_id, "data": {"position": 0},
                     "tag": "demo-cover-position-closed"})
        closed = bridge.wait_for(
            lambda e: e["ev"] == "state_changed"
            and e["entity"]["entity_id"] == blinds_id
            and e["entity"]["attributes"].get("current_position") == 0)
        check("zero position reads as closed",
              closed is not None and closed["entity"]["state"] == "closed")

        # Home Assistant's own schema rejects an out-of-range position rather
        # than clamping it, so the demo backend must fail the call the same
        # way instead of silently accepting 150 as 100.
        bridge.send({"op": "call_service", "domain": "cover", "service": "set_cover_position",
                     "entity_id": blinds_id, "data": {"position": 150},
                     "tag": "demo-cover-position-range"})
        rejected_range = bridge.wait_for(
            lambda e: e["ev"] == "result" and e.get("tag") == "demo-cover-position-range")
        check("rejects an out-of-range demo cover position",
              rejected_range is not None and rejected_range.get("ok") is False,
              rejected_range)

        bridge.send({"op": "call_service", "domain": "cover", "service": "set_cover_position",
                     "entity_id": blinds_id, "data": {"position": "half"},
                     "tag": "demo-cover-position-bad"})
        rejected_position = bridge.wait_for(
            lambda e: e["ev"] == "result" and e.get("tag") == "demo-cover-position-bad")
        check("rejects a non-numeric demo cover position",
              rejected_position is not None and rejected_position.get("ok") is False,
              rejected_position)

        bridge.send({"op": "call_service", "domain": "cover", "service": "teleport",
                     "entity_id": "cover.garage_door", "tag": "demo-bad"})
        rejected = bridge.wait_for(
            lambda e: e["ev"] == "result" and e.get("tag") == "demo-bad")
        check("rejects an unknown demo service",
              rejected is not None and rejected.get("ok") is False, rejected)

        drift_after = len(bridge.snapshot())
        drift = bridge.wait_for(
            lambda e: e["ev"] == "state_changed"
            and e["entity"]["entity_id"].startswith("climate."),
            budget=12, after=drift_after)
        check("emits unprompted events", drift is not None)
    finally:
        bridge.stop()


def main():
    for test in (test_live_happy_path,
                 test_read_only_dashboard_import,
                 test_dashboard_rows_and_paths,
                 test_dashboard_subview_links,
                 test_dashboard_failures_are_local,
                 test_rejected_service_call_is_reported,
                 test_reports_the_unit_system,
                 test_auth_invalid_once_is_retried,
                 test_auth_invalid_twice_stops,
                 test_server_cannot_echo_token_into_events,
                 test_protocol_version_mismatch_is_explicit,
                 test_reconnects_after_server_drop,
                 test_unreachable_host_backs_off,
                 test_unusable_urls_are_refused_not_downgraded,
                 test_unparseable_url_does_not_kill_the_bridge,
                 test_scheme_less_host_is_assumed_secure,
                 test_oversized_frame_is_refused,
                 test_empty_config_stops_a_doomed_attempt,
                 test_explicit_disconnect_stops_demo,
                 test_ready_waits_for_subscription_and_snapshot,
                 test_rejected_subscription_never_becomes_ready,
                 test_slow_initial_snapshot_reconnects,
                 test_partial_registries_are_emitted,
                 test_generation_changes_isolate_instances,
                 test_environment_proxy_is_ignored,
                 test_ipv6_websocket_connection,
                 test_wss_certificate_policy,
                 test_invalid_websocket_message_is_controlled,
                 test_fragment_flood_hits_size_limit,
                 test_local_url_is_preferred_when_reachable,
                 test_falls_back_to_primary_when_local_is_unreachable,
                 test_unparseable_local_url_does_not_block_the_primary,
                 test_local_url_matches_any_of_several_trusted_networks,
                 test_local_url_is_skipped_off_the_trusted_network,
                 test_local_url_without_a_trusted_network_is_never_used,
                 test_unknown_wifi_state_fails_closed,
                 test_demo_needs_no_server):
        test()
        print()

    if FAILURES:
        print("FAILED: %s" % ", ".join(FAILURES))
        return 1
    print("all tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
