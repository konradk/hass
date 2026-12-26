#!/usr/bin/env node

const fs = require("fs");
const path = require("path");
const source = fs
  .readFileSync(path.join(__dirname, "..", "EntityStore.js"), "utf8")
  .replace(/^\.pragma library\s*$/m, "");
const names = [...source.matchAll(/^function\s+([A-Za-z0-9_]+)/gm)].map((m) => m[1]);
const Store = new Function(`${source}\nreturn {${names.join(",")}};`)();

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

console.log("entity store projections");
const indexed = Store.indexStates([
  { entity_id: "light.a", state: "on" },
  null,
  { entity_id: "", state: "off" },
  { entity_id: "__proto__", state: "hostile" },
  { entity_id: "sensor.b", state: "4" }
]);
eq("valid states are indexed", Object.keys(indexed), ["light.a", "sensor.b"]);

// Replacing a known entity is the hot path — hundreds of sensor updates a
// second on a real instance — so it updates in place rather than rebuilding
// the map. Identity only changes when the set of entities does.
const updated = Store.upsertState(indexed, { entity_id: "light.a", state: "off" });
eq("replacing a known entity keeps the same map", updated === indexed, true);
eq("upsert replaces one entity", updated["light.a"].state, "off");
eq("a new entity gets a fresh map, so `states` identity tracks the entity set",
   Store.upsertState(updated, { entity_id: "light.new", state: "on" }) === updated,
   false);
eq("the new entity is present",
   Object.keys(Store.upsertState(updated, { entity_id: "light.new", state: "on" })),
   ["light.a", "sensor.b", "light.new"]);
eq("a rejected entity id leaves the map alone",
   Store.upsertState(updated, { entity_id: "__proto__", state: "hostile" }) === updated,
   true);
const removed = Store.removeState(updated, "sensor.b");
eq("remove returns a new map without the entity", Object.keys(removed), ["light.a"]);
eq("remove leaves the input map intact", Object.keys(updated), ["light.a", "sensor.b"]);

const registries = Store.projectRegistries(
  [{ area_id: "k", name: "Kitchen" }, { area_id: "h", name: "Hall" }],
  [{ entity_id: "light.a", device_id: "d1" },
   { entity_id: "sensor.b", device_id: "d2", area_id: "h" }],
  [{ id: "d1", area_id: "k", name: "Lamp" },
   { id: "d2", area_id: "k", name_by_user: "Bedroom air" }]
);
eq("area names are projected", registries.areaNames, { k: "Kitchen", h: "Hall" });
eq("entity area wins over its device",
   registries.entityArea, { "light.a": "k", "sensor.b": "h" });
eq("device names and entity membership are projected",
   [registries.deviceNames, registries.deviceInfo,
    registries.deviceEntities, registries.entityRegistry],
   [{ d1: "Lamp", d2: "Bedroom air" },
    { d1: { manufacturer: "", model: "" },
      d2: { manufacturer: "", model: "" } },
    { d1: ["light.a"], d2: ["sensor.b"] },
    { "light.a": { entityCategory: "", name: "", originalName: "" },
      "sensor.b": { entityCategory: "", name: "", originalName: "" } }]);
eq("device membership is stored in a prototype-free map",
   Object.getPrototypeOf(registries.deviceEntities), null);

const prototypeNamedDevice = Store.projectRegistries([], [
  { entity_id: "sensor.safe", device_id: "toString" }
], [
  { id: "toString", manufacturer: "IKEA of Sweden", model: "VINDSTYRKA E2112" }
]);
eq("a device ID named like an object prototype remains indexable",
   prototypeNamedDevice.deviceEntities.toString, ["sensor.safe"]);
eq("device metadata follows the same safe key",
   prototypeNamedDevice.deviceInfo.toString,
   { manufacturer: "IKEA of Sweden", model: "VINDSTYRKA E2112" });

// Favourite colours ride along in the registry entry's options, which is the
// only place Home Assistant publishes them — they are not on the entity state.
const withFavorites = Store.projectRegistries([], [
  { entity_id: "light.a", options: { light: { favorite_colors: [
    { color_temp_kelvin: 2700 }, { rgb_color: [255, 0, 0] }] } } },
  { entity_id: "light.b", options: { light: { favorite_colors: [] } } },
  { entity_id: "light.c", options: { conversation: { should_expose: true } } },
  { entity_id: "light.d" }
], []);
eq("saved favourites are carried through",
   withFavorites.favoriteColors["light.a"],
   [{ color_temp_kelvin: 2700 }, { rgb_color: [255, 0, 0] }]);
eq("a deliberately emptied list is carried as empty",
   withFavorites.favoriteColors["light.b"], []);
eq("and is distinguishable from a light that was never customised",
   "light.b" in withFavorites.favoriteColors
     && !("light.d" in withFavorites.favoriteColors), true);
eq("an unrelated options namespace is ignored",
   withFavorites.favoriteColors["light.c"], undefined);
eq("an entry with no options is ignored",
   withFavorites.favoriteColors["light.d"], undefined);

eq("display names drive the stable index",
   Store.sortedIds(indexed, (id) => id === "sensor.b" ? "Alpha" : "Zulu"),
   ["sensor.b", "light.a"]);

const tabs = Store.computeTabs(
  ["light.a", "sensor.b", "switch.missing"], true,
  registries.areaNames, registries.entityArea
);
eq("favorites remain the first complete tab", tabs[0].entityIds,
   ["light.a", "sensor.b", "switch.missing"]);
eq("areas are alphabetical", tabs.slice(1, 3).map((tab) => tab.title),
   ["Hall", "Kitchen"]);
eq("unassigned favorites remain visible",
   tabs[tabs.length - 1],
   { id: "other", title: "Other", entityIds: ["switch.missing"] });

eq("flat mode doesn't depend on registry readiness",
   Store.computeTabs(["light.a"], false, {}, {}),
   [{ id: "favorites", title: "Favorites", entityIds: ["light.a"] }]);

const homeView = { id: "view:mobile:home", title: "Home",
  entityIds: ["light.a", "sensor.b", "switch.c"],
  sections: [{ title: "Lights", entityIds: ["light.a", "switch.c"] },
             { title: "Weather", entityIds: ["sensor.b"] }] };
const inline = Store.viewTabs(homeView);
eq("inline view keeps sections together", inline.map(t => [t.id, t.title, t.entityIds]),
   [[homeView.id, "Home", ["light.a", "switch.c", "sensor.b"]]]);
eq("inline labels do not add fake entities", inline[0].headings,
   { "light.a": "Lights", "sensor.b": "Weather" });
const split = Store.viewTabs({ ...homeView, layout: "tabs" });
eq("sections become navigable tabs without losing the source identity",
   split.map(t => [t.id, t.title, t.entityIds, t.viewId]),
   [[homeView.id, "Lights", ["light.a", "switch.c"], homeView.id],
    [homeView.id + ":1", "Weather", ["sensor.b"], homeView.id]]);
eq("views with no sections still render", Store.viewTabs({
    ...homeView, layout: "tabs", sections: [] })[0].entityIds, homeView.entityIds);
const single = Store.viewTabs({ ...homeView, layout: "tabs",
  sections: [homeView.sections[0]], entityIds: homeView.sections[0].entityIds });
eq("a single remaining section uses the view title and an inline heading",
   single.map(t => [t.id, t.title, t.headings]), [[homeView.id, "Home", {"light.a": "Lights"}]]);

const jump = {title: "Details", path: "room", sourceIds: ["switch.c"]};
const withLink = { ...homeView, sections: [
  {...homeView.sections[0], links: [jump]}, homeView.sections[1]
] };
const fallback = Store.viewNavigation(Store.viewTabs(withLink)[0], withLink, []);
eq("an omitted target never becomes a toggle", fallback.blocked["switch.c"], true);
const nested = { ...withLink, subviews: [
  {path: "room", title: "Room", sections: [], entityIds: ["sensor.b"] }
] };
const page = Store.viewNavigation(Store.viewTabs(nested)[0], nested, ["room"]);
eq("navigate to the child with its button title",
   [page.titles, page.page.entityIds], [["Details"], ["sensor.b"]]);
eq("a stale trail cannot open a missing child",
   Store.viewNavigation(Store.viewTabs(withLink)[0], withLink, ["room"]).titles, []);

const shared = {...nested, blockedIds: ["light.a"], sections: [
  {...homeView.sections[0], links: [{...jump, standalone: true}]}, homeView.sections[1]
]};
for (const layout of ["tabs", "sections"]) {
  const projection = Store.viewNavigation(Store.viewTabs({...shared, layout})[0], shared, []);
  eq("independent button and associated tap are both available in " + layout,
     [projection.buttons.map(l => l.path), projection.actions["switch.c"].path],
     [["room"], "room"]);
  eq("the selected row stays inert in " + layout, projection.blocked["light.a"], true);
  const conflict = Store.viewNavigation(Store.viewTabs({...shared, layout,
    blockedIds:["switch.c"]})[0], shared, []);
  eq("a blocked tap takes priority over any surviving destination in " + layout,
     [conflict.actions["switch.c"], conflict.blocked["switch.c"]], [undefined,true]);
}
const childBlocked = {...nested, subviews:[{...nested.subviews[0], blockedIds:["sensor.b"]}]};
eq("a nested page applies its own blockers",
   Store.viewNavigation(Store.viewTabs(childBlocked)[0], childBlocked, ["room"]).blocked,
   {"sensor.b":true});

const shortcut = {title:"Shortcut", path:"room"};
const namedButton = Store.viewTabs({...nested, sections:[
  nested.sections[0], {...nested.sections[1], links:[shortcut]}
]})[0];
eq("the visible shortcut's label takes precedence in an inline breadcrumb",
   Store.viewNavigation(namedButton, nested, ["room"]).titles, ["Shortcut"]);

console.log();
if (failures) {
  console.log(`FAILED: ${failures} of ${checks} checks`);
  process.exit(1);
}
console.log(`all ${checks} checks passed`);
