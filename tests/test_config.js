#!/usr/bin/env node

const fs = require("fs");
const path = require("path");
const source = fs
  .readFileSync(path.join(__dirname, "..", "ConfigStore.js"), "utf8")
  .replace(/^\.pragma library\s*$/m, "");
const names = [...source.matchAll(/^function\s+([A-Za-z0-9_]+)/gm)].map((m) => m[1]);
const constants = [...source.matchAll(/^var\s+([A-Z][A-Z0-9_]*)/gm)].map((m) => m[1]);
const Config = new Function(`${source}\nreturn {${[...names, ...constants].join(",")}};`)();

let failures = 0;
let checks = 0;
function eq(label, actual, expected) {
  checks++;
  if (JSON.stringify(actual) !== JSON.stringify(expected)) {
    failures++;
    console.log(`  FAIL ${label}\n       got      ${JSON.stringify(actual)}` +
                `\n       expected ${JSON.stringify(expected)}`);
  }
}

console.log("configuration normalization and serialization");
const invalid = Config.parse("{broken", ["light.demo"]);
eq("invalid JSON is reported", invalid.error, "config.json is not valid JSON");
eq("invalid config keeps safe demo defaults", invalid.config.demoFavorites,
   ["light.demo"]);

const parsed = Config.parse(JSON.stringify({
  baseUrl: 7,
  demoMode: true,
  favorites: ["light.a", 4, "", "light.a"],
  demoFavorites: [],
  showEntityIcons: false,
  showPanelPinOnHover: true,
  displayNameOverrides: { "light.a": "Desk", bad: 4 },
  iconOverrides: [],
  selectedTab: "area:kitchen"
}), ["light.demo"]);
eq("typed values are normalized", parsed.config, {
  baseUrl: "",
  localUrl: "",
  trustedNetwork: "",
  demoMode: true,
  favorites: ["light.a"],
  demoFavorites: [],
  roomReadings: [],
  demoRoomReadings: [],
  pinnedRoomReadings: [],
  demoPinnedRoomReadings: [],
  panelOrder: ["light.a"],
  demoPanelOrder: [],
  views: [],
  demoViews: [],
  groupByArea: false,
  showEntityIcons: false,
  showPanelPinOnHover: true,
  selectedTab: "area:kitchen",
  displayNameOverrides: { "light.a": "Desk" },
  iconOverrides: {}
});

const defaults = Config.parse("{}", []);
eq("the panel pin hover shortcut is opt in",
   defaults.config.showPanelPinOnHover, false);

const withLocal = Config.parse(JSON.stringify({
  baseUrl: "https://ha.example.com",
  localUrl: 7,
  trustedNetwork: 9
}), []);
eq("a non-string localUrl falls back to empty", withLocal.config.localUrl, "");
eq("a non-string trustedNetwork falls back to empty",
   withLocal.config.trustedNetwork, "");

const withRooms = Config.parse(JSON.stringify({
  favorites: ["light.desk"],
  roomReadings: ["abc123", "abc123", "device.room", "bad value", "__proto__"],
  demoRoomReadings: ["device.demo"],
  pinnedRoomReadings: ["abc123", "missing", "abc123"],
  demoPinnedRoomReadings: ["device.demo", "missing"],
  panelOrder: ["room_reading:abc123", "light.desk", "room_reading:missing"],
  demoPanelOrder: ["room_reading:device.demo", "bad value"]
}), []);
eq("room-reading device ids are normalized independently from entity ids",
   withRooms.config.roomReadings, ["abc123", "device.room"]);
eq("demo room readings use their own namespace",
   withRooms.config.demoRoomReadings, ["device.demo"]);
eq("only selected room readings remain pinned",
   withRooms.config.pinnedRoomReadings, ["abc123"]);
eq("demo pins use their own selected room namespace",
   withRooms.config.demoPinnedRoomReadings, ["device.demo"]);
eq("one panel order interleaves entities and room-reading cards",
   withRooms.config.panelOrder, ["room_reading:abc123", "light.desk",
                                 "room_reading:device.room"]);
eq("demo panel order is independent",
   withRooms.config.demoPanelOrder, ["room_reading:device.demo"]);

const merged = Config.merge(parsed.config, {
  groupByArea: true,
  localUrl: "https://192.168.1.50:8123",
  token: "must-not-be-serialized",
  unknown: "ignored"
});
eq("known keys merge", merged.groupByArea, true);
eq("localUrl merges like any other known key",
   merged.localUrl, "https://192.168.1.50:8123");
eq("unknown and secret keys are dropped", merged.token, undefined);
eq("serialized config has one trailing newline",
   Config.serialize(merged).endsWith("}\n"), true);
eq("serialized config contains no token", Config.serialize(merged).includes("token"), false);

const view = {
  urlPath: "wall-panel", path: "home", title: "Home",
  entityIds: ["light.b", "switch.a"]
};
const hostile = { ...view, id: "favorites", title: "<img src='x'>\nTest",
  entityIds: ["light.b", "wrong", "light.b", "switch.a", "room_reading:123", null],
  token: "secret", cards: [{ type: "custom:x" }] };
const normalized = Config.parse(JSON.stringify({
  views: [null, hostile, view, { ...view, entityIds: [] },
          { ...view, path: "", urlPath: "wrong/url" }],
  demoViews: [{ ...view, urlPath: "" }]
}), []).config;
eq("old settings start without imported tabs", defaults.config.views, []);
eq("only valid unique views survive", normalized.views.length, 1);
eq("view entities are ordered and unique", normalized.views[0].entityIds, view.entityIds);
eq("a view cannot impersonate Favorites", normalized.views[0].id.startsWith("view:"), true);
eq("dashboard identity disambiguates two paths",
   normalized.views[0].id !== normalized.demoViews[0].id, true);
eq("no rich text or newlines reach panel chips",
   /[<>\n]/.test(normalized.views[0].title), false);
eq("a later save retains only whitelisted view data",
   /secret|cards/.test(Config.serialize(Config.merge(normalized, {}))), false);
eq("saved tabs are stable after a round trip",
   Config.parse(Config.serialize(normalized), []).config.views, normalized.views);
const stored = Config.viewPatch([], view, false);
eq("import activates the new tab", stored.selectedTab, stored.views[0].id);
eq("import does not change favorites or demo", Object.keys(stored).sort(), ["selectedTab", "views"]);
const second = Config.viewPatch(stored.views, { ...view, urlPath: "" }, false);
const edited = Config.viewPatch(second.views, { ...view, title: "New", entityIds: ["switch.a"] }, false);
eq("update in place preserves other tabs",
   edited.views.map(v => [v.title, v.entityIds]), [["New", ["switch.a"]], ["Home", view.entityIds]]);
const legacy = Config.savedViews([
  { ...view, title: "Ambiguous zero", path: "0" },
  { ...view, title: "Legacy", path: "room-2" }
], true);
const imports = Config.dashboardViews(view.urlPath, [
  { ...view, title: "B", path: "~d~2~room" },
  { ...view, title: "C", path: "~p~room-2" },
  { ...view, title: "Explicit zero", path: "~p~0" },
  { ...view, title: "Position", path: "~i~0" },
  { ...view, title: "Updated B", path: "~d~2~room" }
]);
let snapshots = legacy;
for (const item of imports) snapshots = Config.viewPatch(snapshots, item, true).demoViews;
const reopened = Config.parse(Config.serialize({ demoViews: snapshots }), []).config.demoViews;
eq("updating a duplicate preserves explicit, positional and ambiguous legacy imports",
   reopened.map(v => [v.path, v.title]), [
     ["0", "Ambiguous zero"], ["room-2", "Legacy"], ["~d~2~room", "Updated B"],
     ["~p~room-2", "C"], ["~p~0", "Explicit zero"], ["~i~0", "Position"]
   ]);
const longPath = "x".repeat(255);
eq("only validated internal prefixes extend the view path length limit",
   Config.dashboardViews("", [
     "~d~128~" + longPath, longPath + "x", "~d~2~" + longPath + "x", "~d~129~x",
     "~d~1~x", "~d~02~x", "~p~", "~p~a:b", "~d~2~~p~0", "~unknown~x",
     "~i~127", "~i~128", "~i~-1", "~i~00"
   ].map(path => ({ ...view, path }))).map(v => v.path), ["~d~128~" + longPath, "~i~127"]);
const originA = "https://first.example:443";
const originB = "https://second.example:443";
const firstHouse = Config.viewPatch([], view, false, originA);
const secondHouse = Config.viewPatch(firstHouse.views, { ...view, title: "Work" }, false, originB);
const restored = Config.parse(Config.serialize(secondHouse), []).config;
eq("identical dashboard paths on different instances stay independent",
   restored.views.map(v => [v.origin, v.title]), [[originA, "Home"], [originB, "Work"]]);
eq("changing the URL cannot erase views before a successful login",
   Config.merge(restored, { baseUrl: "https://typo.example" }).views, restored.views);
eq("changing one server's layout keeps the other server's views",
   Config.viewPatch(restored.views, { ...view, layout: "tabs" }, false, originA)
     .views.map(v => v.layout), ["tabs", "sections"]);
eq("a server-supplied origin is never trusted",
   Config.viewPatch([], { ...view, origin: originB }, false, originA).views[0].origin, originA);
const fullHouse = Array.from({length: Config.MAX_VIEWS}, (_, i) =>
  ({ ...firstHouse.views[0], path: "room-" + i, id: "view:wall-panel:room-" + i }));
eq("a full server refuses a new view", Config.viewPatch(fullHouse, view, false, originA), null);
eq("an existing view can still be updated at capacity",
   Config.viewPatch(fullHouse, { ...fullHouse[0], title: "Edited" }, false, originA)
     .views[0].title, "Edited");
const otherHouse = Config.viewPatch(fullHouse, view, false, originB);
eq("a full server leaves room for a different server",
   otherHouse?.views.length, Config.MAX_VIEWS + 1);
const excess = [...fullHouse, firstHouse.views[0], secondHouse.views[1]];
eq("a reload caps each server separately without dropping later servers",
   Config.parse(Config.serialize({ views: excess }), []).config.views.map(v => v.origin),
   [...fullHouse.map(() => originA), originB]);
eq("unscoped legacy views share the current server's quota",
   Config.parse(Config.serialize({ baseUrl: originA, views: [view, ...excess] }),
                [], url => url).config.views.filter(v => v.origin === originA).map(v => v.path),
   [view.path, ...fullHouse.slice(0, -1).map(v => v.path)]);
const invalidServer = Config.parse(Config.serialize({
  baseUrl: "invalid URL", views: [view, firstHouse.views[0]]
}), [], () => "").config;
const replacement = Config.merge(invalidServer, { baseUrl: originB });
eq("an unidentified legacy server cannot donate its views to the next connection",
   Config.parse(Config.serialize(replacement), [], url => url).config.views.map(v => v.origin),
   ["", originA]);
eq("demo storage always has a single quota",
   Config.parse(Config.serialize({ demoViews: excess }), []).config.demoViews.length,
   Config.MAX_VIEWS);
eq("empty updates cannot erase a tab", Config.viewPatch(stored.views, { ...view, entityIds: [] }, false), null);
eq("demo writes are isolated", Config.viewPatch([], view, true).views, undefined);
eq("oversized views cannot exceed the panel limit", Config.viewPatch([], {
  ...view, entityIds: Array.from({length: 257}, (_, i) => "sensor.v" + i)
}, false), null);
eq("preview keeps empty views for explanation",
   Config.dashboardViews("", [{ ...view, entityIds: [] }])[0].entityIds, []);
eq("dashboard identity comes from the requested path",
   Config.dashboardViews("", [hostile])[0].urlPath, "");
eq("reject malformed previews", Config.dashboardViews("", [{ title: "a" }, null]), []);
const sections = Config.dashboardViews("wall-panel", [
  { ...view, sections: [{ title: "Empty", entityIds: [] },
                         { title: "Desk", entityIds: ["light.b"] }] },
  { ...view, path: "detail", subview: true }]);
eq("views are kept whole and subviews marked", sections.map(v => v.subview), [false, true]);
eq("empty groups are removed and ungrouped cards stay accessible",
   sections[0].sections, [{ title: "Desk", entityIds: ["light.b"] },
                          { title: "Home", entityIds: ["switch.a"] }]);
const split = Config.viewPatch([], { ...sections[0], layout: "tabs" }, false);
eq("a split view remembers its layout and headings",
   Config.savedViews(split.views)[0], split.views[0]);
eq("layout is saved per view", split.views[0].layout, "tabs");
eq("new views default to inline headings", sections[0].layout, "sections");
const subset = Config.viewPatch(split.views, { ...sections[0], entityIds: ["switch.a"] }, false);
eq("cleared selections never return through a section",
   subset.views[0].sections, [{title: "Home", entityIds: ["switch.a"]}]);
eq("only known layouts survive configuration",
   Config.savedViews([{ ...view, layout: "bad" }])[0].layout, "sections");
eq("section titles are plain text and repeat references are deduplicated",
  Config.savedViews([{ ...view, sections: [
    { title: "<i>One", entityIds: ["light.b", "light.foreign"] },
    { title: "Two", entityIds: ["light.b", "switch.a"] }
  ] }])[0].sections, [
    { title: "‹i›One", entityIds: ["light.b"] }, { title: "Two", entityIds: ["switch.a"] }
  ]);
eq("reject malformed dashboard entries",
   Config.dashboardList([{ title: "Wall", urlPath: "wall-panel" }, {}, null,
     { title: "Fake", urlPath: "../../" }]), [{ title: "Wall", urlPath: "wall-panel" }]);

console.log();
if (failures) {
  console.log(`FAILED: ${failures} of ${checks} checks`);
  process.exit(1);
}
console.log(`all ${checks} checks passed`);
