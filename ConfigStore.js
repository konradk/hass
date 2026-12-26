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
var MAX_DASHBOARD_VIEWS = 128
var MAX_DASHBOARD_ITEMS = 4096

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

// A tile may occur after a Markdown reference to the same entity. Keep the
// action on the first visible row and an independent shortcut in its own
// section, even when both point to the same page.
function addLink(group, path, title, owner, source) {
  if (!group.links) group.links = []
  var item = group.links.find(function(link) { return link.path === path })
  var shortcut = !owner && !source
  if (!item) {
    item = { path: path, title: title }
    group.links.push(item)
  } else if (shortcut !== (!item.entityId && !item.sourceIds)) {
    if (shortcut && !item.standalone) item.title = title
    item.standalone = true
  }
  if (owner) item.entityId = owner
  if (source) {
    if (!item.sourceIds) item.sourceIds = []
    if (item.sourceIds.indexOf(source) === -1) item.sourceIds.push(source)
  }
  return group.links.length <= MAX_DASHBOARD_VIEWS
}

function copyNavigation(group, raw, rows, blocked) {
  var selected = Object.create(null)
  raw.entityIds.forEach(function(id) {
    if (typeof id === "string" && rows[id]) selected[id] = rows[id]
  })
  if (Array.isArray(raw.blockedIds)) {
    if (raw.blockedIds.length > MAX_DASHBOARD_ITEMS) return false
    raw.blockedIds.forEach(function(id) {
      if (typeof id === "string" && selected[id]) blocked[id] = true
    })
  }
  if (!Array.isArray(raw.links)) return true
  if (raw.links.length > MAX_DASHBOARD_ITEMS) return false
  var refs = 0
  for (var i = 0; i < raw.links.length; i++) {
    var link = raw.links[i]
    if (!link || typeof link !== "object") continue
    refs += Array.isArray(link.sourceIds) ? Math.max(1, link.sourceIds.length) : 1
    if (refs > MAX_DASHBOARD_ITEMS) return false
    var title = plainTitle(link.title)
    var valid = title && viewPath(link.path)
    var sources = stringList(link.sourceIds, [])
    var owner = stringList([link.entityId], [])[0]
    if (valid && selected[owner]
        && !addLink(selected[owner], link.path, title, owner, "")) return false
    for (var j = 0; j < sources.length; j++) {
      var id = sources[j]
      if (!selected[id]) continue
      if (!valid) blocked[id] = true
      else if (!addLink(selected[id], link.path, title, "", id)) return false
    }
    if (valid && (link.standalone === true || (!owner && !sources.length))
        && !addLink(group, link.path, title, "", "")) return false
  }
  return true
}

// Labels alone are ambiguous. A shortcut section keeps its identity when
// HA moves it or reorders its buttons. Position breaks ties for exact copies.
function shortcutSignature(section) {
  var buttons = (section.links || []).filter(function(link) {
    return link.standalone || (!link.entityId && !link.sourceIds)
  }).map(function(link) { return [link.path, link.title] })
  buttons.sort(function(a, b) { return a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0 })
  return JSON.stringify([section.title, buttons])
}

function restoredShortcuts(sections, saved) {
  var selected = new Set()
  var retained = new Set()
  saved.forEach(function(group) {
    group.entityIds.forEach(function(id) { retained.add(id) })
  })
  var keys = sections.map(function(group) {
    return group.entityIds.some(function(id) { return retained.has(id) })
      ? null : shortcutSignature(group)
  })
  saved.forEach(function(group) {
    if (group.entityIds.length || !group.links) return
    var key = shortcutSignature(group)
    var index = group.sourceIndex
    if (keys[index] !== key || selected.has(index))
      index = keys.findIndex(function(k, i) { return k === key && !selected.has(i) })
    if (index >= 0) selected.add(index)
  })
  return selected
}

function viewLinks(view) {
  var links = (view.links || []).slice()
  view.sections.forEach(function(section) {
    if (section.links) links.push.apply(links, section.links)
  })
  return links
}

// A single destination can be referenced by several different tiles.
function linkReferences(links) {
  var total = 0
  for (var i = 0; links && i < links.length; i++)
    total += links[i].sourceIds ? links[i].sourceIds.length : 1
  return total
}

// Rebuild the identity and whitelist the fields at both boundaries. Only
// dashboard path + view path identify the source, so renaming keeps its slot.
function normalizedView(urlPath, value) {
  if (!dashboardPath(urlPath) || !value || !viewPath(value.path)
      || !Array.isArray(value.entityIds) || value.entityIds.length > MAX_DASHBOARD_ITEMS) return null
  var title = plainTitle(value.title)
  if (!title) return null
  var view = {
    id: "view:" + urlPath + ":" + value.path,
    urlPath: urlPath, path: value.path, title: title,
    entityIds: stringList(value.entityIds, []).filter(function(id) { return id.length <= 255 })
  }
  view.layout = value.layout === "tabs" ? "tabs" : "sections"
  view.sections = []
  if (value.subview === true) view.subview = true
  var rows = Object.create(null)
  var blocked = Object.create(null)
  view.entityIds.forEach(function(id) { rows[id] = view })
  if (!copyNavigation(view, value, rows, blocked)) return null
  var parts = Array.isArray(value.sections) ? value.sections : []
  if (parts.length > 130) return null  // Plus ungrouped rows before and after the sections.

  // Record the first visible occurrence before dropping duplicate rows.
  // A later reference may supply the only navigation action for a row.
  if (parts.length && parts.length <= 128 && Number.isInteger(value.leadingCount)
      && value.leadingCount > 0 && value.leadingCount <= view.entityIds.length) {
    var badges = { title: title, entityIds: view.entityIds.slice(0, value.leadingCount) }
    badges.entityIds.forEach(function(id) { rows[id] = badges })
    view.sections.push(badges)
  }
  var count = 0
  for (var i = 0; i < parts.length; i++) {
    var part = parts[i]
    if (!part || !Array.isArray(part.entityIds)) continue
    count += part.entityIds.length
    if (count > MAX_DASHBOARD_ITEMS) return null
    var heading = plainTitle(part.title)
    if (!heading) continue
    var section = { title: heading, entityIds: [] }
    var selected = false
    for (var j = 0; j < part.entityIds.length; j++) {
      var id = part.entityIds[j]
      if (typeof id !== "string" || !rows[id]) continue
      selected = true
      if (rows[id] !== view) continue
      rows[id] = section
      section.entityIds.push(id)
    }
    if (!selected && part.entityIds.length) continue
    if (!copyNavigation(section, part, rows, blocked)) return null
    if (!section.entityIds.length && section.links && Number.isInteger(part.sourceIndex)
        && part.sourceIndex >= 0 && part.sourceIndex < 130) section.sourceIndex = part.sourceIndex
    if (section.entityIds.length || section.links) view.sections.push(section)
  }
  if (parts.length) {
    var leading = []
    var trailing = []
    var inSections = false
    view.entityIds.forEach(function(id) {
      if (rows[id] !== view) inSections = true
      else if (inSections) trailing.push(id)
      else leading.push(id)
    })
    if (leading.length) view.sections.unshift({ title: title, entityIds: leading })
    if (trailing.length) view.sections.push({ title: title, entityIds: trailing })
  }
  var blockedIds = Object.keys(blocked)
  if (blockedIds.length) view.blockedIds = blockedIds
  if (linkReferences(viewLinks(view)) > MAX_DASHBOARD_ITEMS) return null
  return view
}

function dashboardViews(urlPath, value) {
  if (!Array.isArray(value) || value.length > MAX_DASHBOARD_VIEWS) return []
  var out = []
  var count = 0
  var links = 0
  for (var i = 0; i < value.length; i++) {
    var view = normalizedView(urlPath, value[i])
    if (!view) continue
    count += view.entityIds.length
    links += linkReferences(viewLinks(view))
    if (count > MAX_DASHBOARD_ITEMS || links > MAX_DASHBOARD_ITEMS) return []
    view.subview = value[i].subview === true
    out.push(view)
  }
  return out
}

// Walk the local dashboard once. Nested links always refer to this flat
// set by path, including when multiple pages share a destination.
function reachableSubviews(root, views) {
  if (!Array.isArray(views) || views.length > MAX_DASHBOARD_VIEWS) return []
  var targets = Object.create(null)
  views.forEach(function(page) {
    if (page && page.subview === true && page.urlPath === root.urlPath
        && viewPath(page.path) && page.path !== root.path && !targets[page.path])
      targets[page.path] = page
  })
  var pages = [root]
  var parents = Object.create(null)
  var remaining = MAX_DASHBOARD_ITEMS - root.entityIds.length
  var linkCount = 0
  for (var i = 0; i < pages.length; i++) {
    var page = pages[i]
    var links = viewLinks(page)
    linkCount += linkReferences(links)
    if (linkCount > MAX_DASHBOARD_ITEMS) return []
    for (var j = 0; j < links.length; j++) {
      var path = links[j].path
      if (!targets[path] || path === page.path) continue
      if (!parents[path]) {
        var child = normalizedView(root.urlPath, targets[path])
        if (!child || child.entityIds.length > MAX_VIEW_ITEMS
            || child.entityIds.length > remaining || pages.length >= MAX_DASHBOARD_VIEWS) {
          delete targets[path]
          continue
        }
        child.layout = "sections"
        remaining -= child.entityIds.length
        pages.push(child)
        parents[path] = []
      }
      parents[path].push(page)
    }
  }

  // Keep navigation-only pages if they lead to content. A cycle of
  // otherwise empty pages cannot make a view importable.
  var pending = pages.filter(function(page) { return page.entityIds.length })
  var keep = Object.create(null)
  while (pending.length) {
    var key = pending.pop().path
    if (keep[key]) continue
    keep[key] = true
    if (parents[key]) pending.push.apply(pending, parents[key])
  }
  return pages.slice(1).filter(function(page) { return keep[page.path] })
}

function withSubviews(view, views) {
  var root = view && normalizedView(view.urlPath, view)
  if (!root) return null
  root.subview = view.subview === true
  root.subviews = reachableSubviews(root, views)
  return root
}

function savedView(value) {
  var view = value && normalizedView(value.urlPath, value)
  if (!view || view.entityIds.length > MAX_VIEW_ITEMS) return null
  var children = reachableSubviews(view, value.subviews)
  if (children.length) view.subviews = children
  else if (value.skipShortcuts === true) view.skipShortcuts = true
  // An excluded or unavailable destination can't support a tab of its own.
  var targets = new Set(children.map(function(child) { return child.path }))
  view.sections = view.sections.filter(function(section) {
    return section.entityIds.length || (section.links || []).some(function(link) {
      return targets.has(link.path)
    })
  })
  return view.entityIds.length || children.length ? view : null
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
    var view = savedView(entry)
    if (!view) continue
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
  var view = savedView(value)
  if (!view) return null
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
