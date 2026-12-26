#!/usr/bin/env python3
"""Exercise selection and focus across dashboard updates in an isolated panel."""

from qml_demo import run_demo
from test_panel_cursor import WINDOW

QML = """
import QtQuick
import QtQuick.Controls
import QtTest
import Quickshell
import qs.Ui as Ui
import qs.Commons as Commons
import "plugin" as HA

ShellRoot {
  id: test
  HA.Service { id: hass }
  function serviceFor(plugin) { return hass }
  Ui.PluginBarApi { id: api; pluginId: "hass"; moduleName: "hass"; shell: test }
  TestEvent { id: events }
  FloatingWindow {
    implicitWidth: 420
    implicitHeight: 700
    HA.Panel { id: panel; bar: api }
  }

  readonly property string door: "lock.garage_side_door"
  readonly property string thermostat: "climate.living_room_thermostat"
  readonly property string sensor: "sensor.kitchen_temperature"
  readonly property var details: { "path": "room", "title": "Room" }
  readonly property var other: { "path": "other", "title": "Other" }
  property int step: 0
  property real scrollY: 0

  Component { id: secondPanel; HA.Panel { bar: api } }
  function testDisplays() {
    // Both bars use the same service. Only the leading widget can answer
    // shell commands, and removal must hand over to the remaining widget.
    const handler = Commons.IpcRegistry.handlerFor("hass")
    test.check(handler && handler.status().includes("demo=true"), "missing panel IPC")
    const other = secondPanel.createObject(panel.parent)
    test.check(other && Commons.IpcRegistry.handlerFor("hass") === handler, "lost IPC owner")
    const owners = Commons.IpcRegistry.handlers.filter(h => h.target === "hass" && h.enabled)
    test.check(owners.length === 1, "duplicate IPC handler")
    const result = Commons.IpcRegistry.call("hass", "status", [])
    test.check(result.ran && result.output === handler.status(), "shell status failed")
    Commons.IpcRegistry.unregister(handler)
    test.check(Commons.IpcRegistry.handlerFor("hass") !== handler
               && Commons.IpcRegistry.call("hass", "status", []).ran, "IPC handover failed")
    other.destroy()
    Commons.IpcRegistry.register(handler)
  }
  function check(condition, message) {
    if (!condition) throw new Error(message)
  }
  function find(item, type) {
    if (item instanceof type && item.visible) return item
    for (const child of item.children) {
      const match = find(child, type)
      if (match) return match
    }
    return null
  }
  function key(code) { events.keyClick(code, Qt.NoModifier, 1) }
  function save(ids, links, include) {
    const view = {urlPath: "test", path: "home", title: "Home", links: links}
    if (include) view.subviews = [details, other].map(function(link) {
      return Object.assign({}, link, {urlPath:"test", entityIds:[sensor], subview:true})
    })
    check(hass.importView(view, ids, "sections"), "import failed")
  }
  Timer {
    running: true
    repeat: true
    interval: 100
    onTriggered: {
      if (!hass.connected) return
      try {
        const ids = [test.door, test.thermostat]
        const roomLink = Object.assign({}, test.details, {sourceIds:[test.thermostat]})
        if (test.step === 0) {
          test.save(ids, [roomLink], true)
          panel.open()
        } else if (test.step === 1) {
          test.key(Qt.Key_Down)
          test.key(Qt.Key_Down)
          test.check(panel.currentRow().destination, "expected a navigation tile")
          test.key(Qt.Key_E)
          test.check(!panel.expandedEntityId && !panel.currentRow().climate, "E exposed controls")
          test.key(Qt.Key_Return)
        } else if (test.step === 2) {
          test.key(Qt.Key_Down)
          test.check(panel.cursorActive && panel.currentRow().entityId === test.sensor, "sensor focus")
          // A separate settings surface can remove the open subview.
          test.save(ids, [roomLink], false)
          test.check(!panel.pageTitles.length && panel.currentRow().entityId === test.door, "parent")
          test.key(Qt.Key_Return)
          test.check(!hass.pendingToggles[test.door], "Enter targeted the parent lock")
          test.check(!panel.cursorActive && !panel.returnPositions.length, "stale selection")
        } else if (test.step === 3) {
          test.check(hass.states[test.door].state === "locked", "lock changed")
          test.save(ids, [test.details, test.other], true)
          test.key(Qt.Key_O)
        } else if (test.step === 4) {
          test.check(test.find(panel, Ui.Dropdown).popupOpen, "missing dropdown")
          panel.close()
        } else if (test.step === 5) {
          panel.open()
        } else if (test.step === 6) {
          test.check(!test.find(panel, Ui.Dropdown).popupOpen, "stale menu")
          test.key(Qt.Key_Down)
          test.check(panel.cursorActive, "menu still owns arrows")
          test.key(Qt.Key_Escape)
          test.check(!panel.opened, "menu still owns Escape")
          test.save(Object.keys(hass.states), [test.details], true)
          panel.open()
        } else if (test.step === 7) {
          events.mouseWheel(panel.currentRow(), 80, 18, Qt.NoButton, Qt.NoModifier, 0, -1200, 1)
        } else if (test.step === 8) {
          const flick = test.find(panel, ScrollView).contentItem
          if (flick.moving) return
          test.scrollY = flick.contentY
          test.check(test.scrollY > 0 && !panel.cursorActive, "wheel scroll without selection")
          test.key(Qt.Key_O)
        } else if (test.step === 9) {
          test.check(panel.pageTitles.length === 1, "failed to visit short page")
          test.key(Qt.Key_Escape)
        } else if (test.step === 10) {
          const y = test.find(panel, ScrollView).contentItem.contentY
          test.check(Math.abs(test.scrollY - y) < 1, "scroll changed from " + test.scrollY + " to " + y)
          const order = [test.thermostat].concat(Object.keys(hass.states).filter(k => k !== test.thermostat))
          test.save(order, [roomLink, test.other], true)
        } else if (test.step === 11) {
          test.key(Qt.Key_Down)
          events.mouseWheel(panel.currentRow(), 80, 18, Qt.NoButton, Qt.NoModifier, 0, -1200, 1)
        } else if (test.step === 12) {
          const flick = test.find(panel, ScrollView).contentItem
          if (flick.moving) return
          test.check(flick.contentY > panel.currentRow().height && panel.cursorActive, "row still visible")
          test.key(Qt.Key_O)
          test.check(!panel.pageTitles.length, "opened an off-screen device")
        } else if (test.step === 13 || test.step === 15) {
          // A refresh changes the current page without returning to the root.
          const view = {urlPath:"test", path:"home", title:"Home", links:[test.details], subviews:[
            {urlPath:"test", path:"room", title:"Room", subview:true, links:[test.other],
             entityIds:test.step === 13 ? [test.thermostat] : ids},
            {urlPath:"test", path:"other", title:"Other", subview:true, entityIds:[test.sensor]}
          ]}
          test.check(hass.importView(view, [test.sensor], "sections"), "import failed")
        } else if (test.step === 14) {
          test.key(Qt.Key_O)
        } else if (test.step === 16) {
          test.check(panel.pageTitles.length === 1 && !panel.cursorActive, "refresh lost page")
          test.key(Qt.Key_Down)
          test.key(Qt.Key_Down)
          test.check(panel.currentRow().entityId === test.thermostat, "cursor on wrong row")
          test.key(Qt.Key_O)
        } else if (test.step === 17) {
          test.check(panel.pageTitles.length === 2, "failed to open grandchild")
          test.key(Qt.Key_Escape)
        } else if (test.step === 18) {
          test.check(panel.pageTitles.length === 1 && panel.cursorActive
                     && panel.currentRow().entityId === test.thermostat, "lost parent row")
          test.key(Qt.Key_E)
        } else if (test.step === 19) {
          test.key(Qt.Key_Down)
          test.key(Qt.Key_Return)
          test.check(panel.expandedControlPopupOpen, "missing climate selector")
          hass.applyStates(Object.values(hass.states))
        } else if (test.step === 20) {
          test.check(!panel.expandedControlPopupOpen, "stale selector")
          test.key(Qt.Key_Down)
          test.check(panel.expandedControlCursorIndex === 1, "focus lost on refresh")
          test.key(Qt.Key_Return)
          const original = hass.states[test.thermostat]
          const noFan = JSON.parse(JSON.stringify(original))
          delete noFan.attributes.fan_modes
          delete noFan.attributes.fan_mode
          hass.applyStateChanged(noFan)
          test.check(panel.expandedControlPopupOpen && panel.expandedControlCursorIndex === 0,
                     "open selector lost its cursor when a preceding mode disappeared")
          hass.applyStateChanged(original)
          test.check(panel.expandedControlCursorIndex === 1, "returning mode misplaced cursor")
          test.key(Qt.Key_Escape)
          test.key(Qt.Key_Up)
          test.key(Qt.Key_Return)
          test.check(panel.expandedControlPopupOpen, "missing fan selector")
          const updated = JSON.parse(JSON.stringify(hass.states[test.thermostat]))
          test.key(Qt.Key_Down)
          hass.applyStateChanged(JSON.parse(JSON.stringify(updated)))
          test.check(panel.expandedControlPopupOpen, "identical options closed the menu")
          updated.attributes.fan_modes = ["auto", "medium", "low"]
          hass.applyStateChanged(JSON.parse(JSON.stringify(updated)))
          test.check(!panel.expandedControlPopupOpen, "replacement options inherited a selection")
          test.key(Qt.Key_Return)
          test.check(panel.expandedControlPopupOpen, "could not reopen fan selector")
          const state = JSON.parse(JSON.stringify(hass.states[test.thermostat]))
          delete state.attributes.fan_modes
          delete state.attributes.fan_mode
          hass.applyStateChanged(state)
        } else if (test.step === 21) {
          test.check(!panel.expandedControlPopupOpen, "hidden selector blocking keyboard")
          test.key(Qt.Key_Down)
          test.check(panel.expandedControlCursorIndex === 1, "hidden selector lost focus")
          test.key(Qt.Key_Down)
          test.key(Qt.Key_Return)
          test.check(panel.expandedControlPopupOpen, "missing final selector")
          const state = JSON.parse(JSON.stringify(hass.states[test.thermostat]))
          delete state.attributes.swing_modes
          delete state.attributes.swing_mode
          hass.applyStateChanged(state)
        } else if (test.step === 22) {
          test.check(!panel.expandedControlPopupOpen && panel.expandedControlCursorIndex === 1,
                     "removed last selector left an invisible cursor")
          const unresolved = {urlPath:"test", path:"home", title:"Home", sections:[
            {title:"Readings", entityIds:[test.door]},
            {title:"Details", entityIds:[test.door], blockedIds:[test.door]}
          ]}
          test.check(hass.importView(unresolved, [test.door], "tabs"), "missing destination import")
        } else if (test.step === 23) {
          const row = panel.currentRow()
          test.check(row.entityId === test.door && !row.actionable, "navigation became actionable")
          events.mouseClick(row, 10, row.height - 10, Qt.LeftButton, Qt.NoModifier, 1)
          test.check(!hass.pendingToggles[test.door], "click operated a lock")
        } else {
          test.key(Qt.Key_Return)
          test.check(!hass.pendingToggles[test.door] && hass.states[test.door].state === "locked",
                     "unresolved navigation operated a lock")
          test.testDisplays()
          console.log("NAV_CURSOR_OK")
          Qt.quit()
        }
        test.step++
      } catch (error) {
        console.error("NAV_CURSOR_FAIL", test.step, error.message)
        Qt.quit()
      }
    }
  }
}
"""

if __name__ == "__main__":
    if run_demo(QML, "NAV_CURSOR", window=WINDOW) is not None:
        print("Navigation controls, refresh safety, menu focus and scroll restoration passed")
