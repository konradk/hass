.pragma library

var KEYS = [
  "baseUrl", "localUrl", "trustedNetwork", "demoMode", "favorites",
  "demoFavorites", "roomReadings", "demoRoomReadings",
  "pinnedRoomReadings", "demoPinnedRoomReadings",
  "panelOrder", "demoPanelOrder", "views", "demoViews",
  "groupByArea", "showEntityIcons", "showPanelPinOnHover", "selectedTab",
  "displayNameOverrides", "iconOverrides"
]

// The panel renders all rows at once, unlike the virtualized preview.
var MAX_VIEW_ITEMS = 256
var MAX_VIEWS = 32

function dashboardPath(value) {
  return typeof value === "string" && /^[A-Za-z0-9_-]{0,255}$/.test(value)
}

// The bridge reserves ~i~ for positions, ~p~ for ambiguous explicit paths
// and ~d~N~ for the Nth occurrence of one source path.
function viewPath(value) {
  if (typeof value !== "string") return false
  if (value.indexOf("~i~") === 0) {
    var index = value.slice(3)
    return /^(0|[1-9][0-9]{0,2})$/.test(index) && Number(index) < 128
  }
  var duplicate = /^~d~([1-9][0-9]{0,2})~/.exec(value)
  if (duplicate) {
    var occurrence = Number(duplicate[1])
    if (occurrence < 2 || occurrence > 128) return false
    value = value.slice(duplicate[0].length)
  } else if (value.indexOf("~p~") === 0) {
    value = value.slice(3)
  }
  return /^[A-Za-z0-9_.-]{1,255}$/.test(value) && value !== "." && value !== ".."
}

function plainTitle(value) {
  if (typeof value !== "string") return ""
  return value.replace(/[\x00-\x1f\x7f\u2028\u2029]/g, " ").trim()
    .replace(/</g, "‹").replace(/>/g, "›").slice(0, 128)
}

function dashboardList(value) {
  if (!Array.isArray(value) || value.length > 128) return []
  var out = []
  for (var i = 0; i < value.length; i++) {
    var entry = value[i]
    if (!entry || !dashboardPath(entry.urlPath)) continue
    var title = plainTitle(entry.title)
    if (title) out.push({ title: title, urlPath: entry.urlPath })
  }
  return out
}

// Rebuild the identity and whitelist the fields at both boundaries. Only
// dashboard path + view path identify the source, so renaming keeps its slot.
function normalizedView(urlPath, value) {
  if (!dashboardPath(urlPath) || !value || !viewPath(value.path)
      || !Array.isArray(value.entityIds) || value.entityIds.length > 4096) return null
  var title = plainTitle(value.title)
  if (!title) return null
  var view = {
    id: "view:" + urlPath + ":" + value.path,
    urlPath: urlPath, path: value.path, title: title,
    entityIds: stringList(value.entityIds, []).filter(function(id) { return id.length <= 255 })
  }
  view.layout = value.layout === "tabs" ? "tabs" : "sections"
  view.sections = []
  if (!Array.isArray(value.sections) || !value.sections.length) return view
  if (value.sections.length > 129) return null  // Includes a possible group for badges.

  // Keep the first occurrence of each selected entity. Cards outside a
  // section (e.g. badges) still need a place when splitting the view.
  var remaining = Object.create(null)
  view.entityIds.forEach(function(id) { remaining[id] = true })
  var count = 0
  for (var i = 0; i < value.sections.length; i++) {
    var part = value.sections[i]
    if (!part || !Array.isArray(part.entityIds)) continue
    count += part.entityIds.length
    if (count > 4096) return null
    var heading = plainTitle(part.title)
    if (!heading) continue
    var members = part.entityIds.filter(function(id) {
      if (typeof id !== "string" || !remaining[id]) return false
      delete remaining[id]
      return true
    })
    if (members.length) view.sections.push({ title: heading, entityIds: members })
  }
  var others = Object.keys(remaining)
  if (others.length) view.sections.push({ title: title, entityIds: others })
  return view
}

function dashboardViews(urlPath, value) {
  if (!Array.isArray(value) || value.length > 128) return []
  var out = []
  var count = 0
  for (var i = 0; i < value.length; i++) {
    var view = normalizedView(urlPath, value[i])
    if (!view) continue
    count += view.entityIds.length
    if (count > 4096) return []
    view.subview = value[i].subview === true
    out.push(view)
  }
  return out
}

function savedViews(value, demo, legacyOrigin) {
  if (!Array.isArray(value)) return []
  var out = []
  var seen = Object.create(null)
  var counts = Object.create(null)
  for (var i = 0; i < value.length; i++) {
    var entry = value[i]
    if (!entry) continue
    // Older imports had no origin. Assign it before deduplication and
    // counting so they share the current server's slots.
    var origin = demo ? undefined : entry.origin
    // Keep an invalid legacy origin explicitly empty. Omitting it would
    // attach this import to the next valid URL on the next save.
    if (!demo && origin === undefined) origin = legacyOrigin
    if (origin !== undefined && origin !== "" && (typeof origin !== "string"
        || !/^https?:\/\/[a-z0-9._:\[\]-]{1,512}$/.test(origin))) continue
    var scope = origin || ""
    if (counts[scope] >= MAX_VIEWS) continue
    var view = normalizedView(entry.urlPath, entry)
    if (!view || !view.entityIds.length || view.entityIds.length > MAX_VIEW_ITEMS) continue
    var key = scope + "|" + view.id
    if (seen[key]) continue
    if (origin !== undefined) view.origin = origin
    out.push(view)
    seen[key] = true
    counts[scope] = (counts[scope] || 0) + 1
  }
  return out
}

function viewPatch(current, value, demo, origin) {
  var view = value && normalizedView(value.urlPath, value)
  if (!view || !view.entityIds.length || view.entityIds.length > MAX_VIEW_ITEMS) return null
  if (!demo && origin) view.origin = origin
  var next = current.slice()
  var index = next.findIndex(function(v) {
    return v.id === view.id && v.origin === view.origin
  })
  if (index >= 0) next[index] = view
  else {
    var used = next.filter(function(v) { return v.origin === view.origin }).length
    if (used >= MAX_VIEWS) return null
    next.push(view)
  }
  return demo ? { demoViews: next, selectedTab: view.id }
              : { views: next, selectedTab: view.id }
}

function stringList(value, fallback) {
  if (!Array.isArray(value)) return fallback.slice()
  var out = []
  var seen = {}
  for (var i = 0; i < value.length; i++) {
    if (typeof value[i] === "string"
        && /^[a-z0-9_]+\.[a-z0-9_]+$/.test(value[i])
        && !seen[value[i]]) {
      seen[value[i]] = true
      out.push(value[i])
    }
  }
  return out
}

function deviceList(value) {
  if (!Array.isArray(value)) return []
  var out = []
  var seen = {}
  for (var i = 0; i < value.length; i++) {
    var id = value[i]
    if (typeof id !== "string" || !id
        || id === "__proto__" || id === "constructor" || id === "prototype"
        || !/^[A-Za-z0-9_.:-]+$/.test(id) || seen[id]) continue
    seen[id] = true
    out.push(id)
  }
  return out
}

function panelItemList(value) {
  if (!Array.isArray(value)) return []
  var out = []
  var seen = {}
  for (var i = 0; i < value.length; i++) {
    var id = value[i]
    var valid = typeof id === "string"
      && (/^[a-z0-9_]+\.[a-z0-9_]+$/.test(id)
          || /^room_reading:[A-Za-z0-9_.:-]+$/.test(id))
    if (!valid || seen[id]) continue
    seen[id] = true
    out.push(id)
  }
  return out
}

function normalizedPanelOrder(value, favorites, roomReadings) {
  var selected = {}
  for (var f = 0; f < favorites.length; f++) selected[favorites[f]] = true
  for (var r = 0; r < roomReadings.length; r++) {
    selected["room_reading:" + roomReadings[r]] = true
  }

  var requested = panelItemList(value)
  var out = []
  var included = {}
  for (var i = 0; i < requested.length; i++) {
    if (selected[requested[i]]) {
      out.push(requested[i])
      included[requested[i]] = true
    }
  }
  // Old configurations had no combined order. Preserve the existing entity
  // order and append newly selected room cards, which is where a newly starred
  // item belongs.
  for (var e = 0; e < favorites.length; e++) {
    if (!included[favorites[e]]) out.push(favorites[e])
  }
  for (var d = 0; d < roomReadings.length; d++) {
    var key = "room_reading:" + roomReadings[d]
    if (!included[key]) out.push(key)
  }
  return out
}

function selectedDevices(value, roomReadings) {
  var requested = deviceList(value)
  var selected = {}
  for (var i = 0; i < roomReadings.length; i++) selected[roomReadings[i]] = true
  return requested.filter(function(id) { return selected[id] === true })
}

function plainMap(value) {
  if (!value || typeof value !== "object" || Array.isArray(value)) return {}
  var out = {}
  for (var key in value) {
    if (key === "__proto__" || key === "constructor" || key === "prototype") continue
    if (typeof value[key] === "string") out[key] = value[key]
  }
  return out
}

function parse(text, demoDefaults, normalizeOrigin) {
  var raw = {}
  var error = ""
  try {
    raw = text ? JSON.parse(text) : {}
    if (!raw || typeof raw !== "object" || Array.isArray(raw)) {
      raw = {}
      error = "config.json must contain a JSON object"
    }
  } catch (exception) {
    raw = {}
    error = "config.json is not valid JSON"
  }

  var baseUrl = typeof raw.baseUrl === "string" ? raw.baseUrl : ""
  var favorites = stringList(raw.favorites, [])
  var demoFavorites = stringList(raw.demoFavorites,
                                 Array.isArray(demoDefaults) ? demoDefaults : [])
  var roomReadings = deviceList(raw.roomReadings)
  var demoRoomReadings = deviceList(raw.demoRoomReadings)

  return {
    error: error,
    config: {
      baseUrl: baseUrl,
      // Optional. An alternate address for the same Home Assistant instance
      // — a LAN address, say — tried first, but only on trustedNetwork. It
      // shares baseUrl's credential; it is never a separate keyring origin.
      localUrl: typeof raw.localUrl === "string" ? raw.localUrl : "",
      // The Wi-Fi network name localUrl requires a match against before it is
      // ever tried. See bin/hass-bridge's current_wifi_ssid.
      trustedNetwork: typeof raw.trustedNetwork === "string" ? raw.trustedNetwork : "",
      demoMode: raw.demoMode === true,
      favorites: favorites,
      demoFavorites: demoFavorites,
      roomReadings: roomReadings,
      demoRoomReadings: demoRoomReadings,
      pinnedRoomReadings: selectedDevices(raw.pinnedRoomReadings, roomReadings),
      demoPinnedRoomReadings: selectedDevices(
        raw.demoPinnedRoomReadings, demoRoomReadings),
      panelOrder: normalizedPanelOrder(raw.panelOrder, favorites, roomReadings),
      demoPanelOrder: normalizedPanelOrder(
        raw.demoPanelOrder, demoFavorites, demoRoomReadings),
      views: savedViews(raw.views, false, normalizeOrigin && normalizeOrigin(baseUrl)),
      demoViews: savedViews(raw.demoViews, true),
      groupByArea: raw.groupByArea === true,
      showEntityIcons: raw.showEntityIcons !== false,
      showPanelPinOnHover: raw.showPanelPinOnHover === true,
      selectedTab: typeof raw.selectedTab === "string" && raw.selectedTab
        ? raw.selectedTab : "favorites",
      displayNameOverrides: plainMap(raw.displayNameOverrides),
      iconOverrides: plainMap(raw.iconOverrides)
    }
  }
}

function merge(current, patch) {
  var result = {}
  for (var i = 0; i < KEYS.length; i++) {
    var key = KEYS[i]
    result[key] = current[key]
  }
  for (var p = 0; p < KEYS.length; p++) {
    var patchKey = KEYS[p]
    if (Object.prototype.hasOwnProperty.call(patch || {}, patchKey)) {
      result[patchKey] = patch[patchKey]
    }
  }
  return result
}

function serialize(config) {
  return JSON.stringify(config, null, 2) + "\n"
}
