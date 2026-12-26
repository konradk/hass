#!/usr/bin/env python3
"""Optional Omarchy test of the real picker, service and demo protocol."""

from qml_demo import run_demo

QML = """
import QtQuick
import Quickshell
import qs.Commons as Commons
import qs.Ui as Ui
import "plugin" as HA

ShellRoot {
  id: test
  property int step: 0

  function check(condition, message) {
    if (!condition) throw new Error(message)
  }

  function findItem(parent, matches) {
    if (matches(parent)) return parent
    for (const child of parent.children) {
      const found = findItem(child, matches)
      if (found) return found
    }
    return null
  }

  HA.Service { id: hass }
  Commons.Translations { id: strings; directory: Qt.resolvedUrl("plugin/i18n") }
  HA.ViewImport {
    id: picker
    service: hass
    catalog: strings
    width: 900
    height: 500
  }

  function reloadOverview(views) {
    picker.reload()
    picker.receive({ev: "dashboards", requestId: picker.pending,
                    dashboards: [{urlPath: "", title: "Overview"}]})
    picker.receive({ev: "dashboard", requestId: picker.pending, urlPath: "", views: views})
  }

  function checkRetry() {
    picker.choose(picker.views[1])
    const draft = picker.view
    picker.layoutMode = "tabs"
    picker.setChecked([picker.ids[1]], false)
    picker.reload()
    picker.receive({ev: "dashboards", requestId: picker.pending, error: "timeout"})
    const dashboards = [{urlPath: "", title: "Overview"}]
    picker.reload()
    picker.receive({ev: "dashboards", requestId: picker.pending, dashboards: dashboards})
    picker.receive({ev: "dashboard", requestId: picker.pending, error: "timeout"})
    test.reloadOverview([{path: "other", title: "Other", entityIds: []}, draft])
    test.check(picker.view.id === draft.id && picker.layoutMode === "tabs"
               && picker.excluded[draft.entityIds[1]], "retry keeps the view, layout and exclusions")
  }

  function checkDraftChanges() {
    const original = picker.views
    const view = picker.view
    const included = picker.ids[1]
    const skipped = picker.ids[2]
    picker.setChecked([included], true)
    picker.setChecked([skipped], false)
    // Both edited rows disappear from the dashboard, then return after a retry.
    const added = "light.living_room_lamp"
    test.reloadOverview([{path: view.path, title: view.title, entityIds: [view.entityIds[0], added]}])
    test.check(picker.ids.includes(added) && !picker.selected.includes(added),
               "new dashboard entries require an explicit choice on update")
    picker.reload()
    picker.receive({ev: "dashboards", requestId: picker.pending, error: "timeout"})
    test.reloadOverview(original)
    test.check(picker.ids.includes(skipped) && !picker.selected.includes(skipped),
               "temporarily absent exclusion survives a retry")
    test.check(picker.selected.includes(included), "temporarily absent inclusion survives a retry")
    picker.choose(picker.view)
    test.check(picker.selected.includes(skipped) && !picker.selected.includes(included),
               "reopening the view restores the saved selection")
  }

  function checkOfflineSwitch() {
    // Keep the bridge paused throughout. Both servers have the same view path.
    hass.cancelConnection()
    const a = {urlPath: "", path: "home", title: "A", entityIds: ["light.a"],
               origin: "https://a.invalid:443"}
    const b = {urlPath: "", path: "home", title: "B", entityIds: ["light.b"],
               origin: "https://b.invalid:443"}
    hass.saveConfig({demoMode: false, baseUrl: a.origin, views: [a, b]}, true)
    picker.selectDashboard(-1, false)
    const id = picker.view.id
    picker.remove()
    test.check(picker.confirming && picker.view.title === "A", "confirming A")
    hass.saveConfig({baseUrl: b.origin}, true)
    test.check(!picker.confirming && !picker.view && !picker.views.length,
               "switching servers while offline clears the confirmation")
    test.check(!hass.removeView(id, a.origin) && hass.liveViews.length === 2,
               "a stale confirmation cannot remove the second server's view")
    picker.selectDashboard(-1, false)
    test.check(picker.view.title === "B", "only the new server's view is offered")
    picker.remove()
    hass.saveConfig({demoMode: true}, true)
    test.check(!picker.confirming && !picker.view, "demo has its own removal scope")
  }

  Timer {
    running: true
    repeat: true
    interval: 100
    onTriggered: {
      if (!hass.connected || picker.pending) return
      try {
        if (test.step === 0) {
          test.check(picker.views.length === 2, "initial load")
          test.checkRetry()
          const before = JSON.stringify(hass.favorites)
          picker.choose(picker.views[1])
          test.check(picker.view.sections.length === 2, "demo sections")
          const reading = picker.ids[2]
          const state = hass.states[reading]
          const removed = JSON.stringify({ev: "removed", generation: hass.connectionGeneration,
                                          entity_id: reading})
          hass.handleEvent(removed)
          test.check(!picker.selected.includes(reading)
                     && !hass.importView(picker.view, picker.ids, "sections"),
                     "a missing entity cannot enter a new import")
          picker.setChecked(picker.ids, true)
          picker.save()
          test.check(!hass.activeView.entityIds.includes(reading), "first save omits a missing entity")
          hass.applyStateChanged(state)
          test.check(!picker.selected.includes(reading), "a returning unsaved entity stays unchecked")
          picker.save()
          test.check(!hass.activeView.entityIds.includes(reading), "update cannot add it silently")
          picker.setChecked([reading], true)
          picker.setChecked([picker.ids[1]], false)
          picker.save()
          test.check(hass.rows.count === 2 && hass.rows.get(0).sectionTitle === "Climate"
                     && hass.rows.get(1).sectionTitle === "Readings", "inline titles")
          test.check(!hass.liveViews.length && JSON.stringify(hass.favorites) === before,
                     "demo and favorites stay separate")
          test.checkDraftChanges()
          hass.handleEvent(removed)
          test.check(picker.selected.includes(reading), "a saved entity survives a missing state")
          test.check(!hass.importView(picker.views[0], [reading], "sections"),
                     "only the same view may keep a missing entity")
          picker.setChecked([reading], false)
          test.check(!picker.selected.includes(reading), "explicit exclusion still wins")
          picker.setChecked([reading], true)
          picker.layoutMode = "tabs"
          picker.save()
          test.check(hass.tabs.length === 3 && hass.rows.count === 1, "update and split")
          hass.applyStateChanged(state)
          picker.choose(picker.views[1])
          test.check(picker.selected.includes(reading), "a returning entity stays checked")
          hass.setActiveTab(hass.tabs[2].id)
          test.check(hass.rows.get(0).entityId === "sensor.kitchen_temperature"
                     && hass.rows.get(0).sectionTitle === "", "second section tab")
          const parentId = hass.activeView.id
          hass.setViewLayout(parentId, "sections")
          test.check(hass.effectiveTab === parentId && hass.rows.count === 2,
                     "switch back from a child tab")
          picker.reload()
          test.step++
        } else if (test.step === 1) {
          test.check(picker.selected.length === 2, "reload preserves exclusions")
          // Omarchy's Dropdown sets its own value before emitting changed.
          const menu = test.findItem(picker, item => item instanceof Ui.Dropdown)
          menu.value = "1"
          menu.changed(menu.value)
          test.step++
        } else if (test.step === 2) {
          picker.height = 225
          picker.choose(picker.views[2])
          picker.setChecked([picker.ids[0]], false)
          picker.reload()
          test.step++
        } else if (test.step === 3) {
          test.check(picker.view.urlPath === "demo-rooms" && picker.view.path === "garage",
                     "reload keeps the picker dashboard and view, independent of the panel")
          test.check(picker.excluded[picker.ids[0]], "manual reload keeps draft exclusions")
          const list = test.findItem(picker, item => item instanceof ListView
                                    && item.count && item.model[0].id === picker.views[0].id)
          const row = list.itemAtIndex(2)
          test.check(row && list.contentHeight > list.height && row.y >= list.contentY
                     && row.y + row.height <= list.contentY + list.height,
                     "restored choice is visible")
          hass.phase = "connecting"
          test.check(!picker.view && !Object.keys(picker.choices).length, "disconnect clears drafts")
          hass.phase = "connected"
          test.step++
        } else {
          const menu = test.findItem(picker, item => item instanceof Ui.Dropdown)
          test.check(menu.value === "0" && picker.view.id === hass.activeView.id,
                     "dropdown follows automatic selection after a user selection")
          picker.selectDashboard(-1, false)
          picker.layoutMode = "tabs"
          picker.save()
          hass.setActiveTab(hass.tabs[2].id)
          picker.remove()
          test.check(hass.importedViews.length === 1, "removal needs a second click")
          picker.remove()
          test.check(!hass.importedViews.length && hass.effectiveTab === "favorites",
                     "removal falls back to favorites")
          test.checkOfflineSwitch()
          console.log("VIEW_TEST_OK")
          Qt.quit()
        }
      } catch (error) {
        console.error("VIEW_TEST_FAIL", error.message)
        Qt.quit()
      }
    }
  }
}
"""


def main():
    if run_demo(QML, "VIEW_TEST") is not None:
        print("View import, refresh, layout and removal passed")


if __name__ == "__main__":
    main()
