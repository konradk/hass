#!/usr/bin/env python3
"""Exercise keyboard selection, wheel scrolling and clicks through QtTest."""

from qml_demo import run_demo

# The real panel window needs Wayland. Keep its content in the offscreen window.
WINDOW = """
import QtQuick
Item {
  property Item anchorItem
  property QtObject bar
  property Item owner
  property Item focusTarget
  property int contentWidth
  property int contentHeight
  property bool open
  width: contentWidth
  height: contentHeight
  visible: open
  function fittedContentWidth(w) { return w }
  function fittedContentHeight(h) { return h }
  onOpenChanged: if (open) focusTarget.forceActiveFocus()
}
"""

QML = """
import QtQuick
import QtQuick.Controls
import QtTest
import Quickshell
import qs.Ui as Ui
import "plugin" as HA

ShellRoot {
  id: test
  HA.Service { id: hass }
  function serviceFor(plugin) { return hass }
  Ui.PluginBarApi { id: api; pluginId: "hass"; moduleName: "hass"; shell: test }
  TestEvent { id: events }
  FloatingWindow {
    implicitWidth: 420
    implicitHeight: 640
    HA.Panel { id: panel; bar: api }
  }

  property int step: 0
  property point pointer
  function check(condition, message) {
    if (!condition) throw new Error(message)
  }
  function findControl(item, type, label) {
    if (item instanceof type && (label === undefined || item.text === label)) return item
    for (const child of item.children) {
      const control = findControl(child, type, label)
      if (control) return control
    }
    return null
  }
  Timer {
    running: true
    repeat: true
    interval: 80
    onTriggered: {
      if (!hass.connected) return
      try {
        if (test.step === 0) {
          panel.open()
        } else if (test.step === 1) {
          const fan = panel.currentRow().parent.children[1]
          events.mouseMove(fan, 80, fan.height - 5, 1, Qt.NoButton, Qt.NoModifier)
          test.check(panel.cursorIndex === 1 && panel.cursorActive, "initial hover")
        } else if (test.step <= 10) {
          events.keyClick(Qt.Key_Down, Qt.NoModifier, 1)
        } else if (test.step === 11) {
          // The scroll moved the lock under the stationary pointer.
          test.check(panel.currentRow().entityId === "climate.living_room_thermostat",
                     "hover stole keyboard selection: " + panel.currentRow().entityId)
          events.keyClick(Qt.Key_Return, Qt.NoModifier, 1)
        } else if (test.step === 12) {
          test.check(hass.states["lock.garage_side_door"].state === "locked", "lock changed")
          if (hass.states["climate.living_room_thermostat"].state !== "off") return
          const lock = panel.currentRow().parent.children[2]
          events.mouseMove(lock, 90, lock.height / 2, 1, Qt.NoButton, Qt.NoModifier)
          test.check(panel.cursorIndex === 2, "moving the pointer must resume hover")
          const thermostat = lock.parent.children[10]
          events.mouseMove(thermostat, 80, 20, 1, Qt.NoButton, Qt.NoModifier)
          panel.expandCursor()
        } else if (test.step <= 15) {
          const index = test.step === 14 ? 1 : 0
          const selector = panel.currentRow().climate.activeSelectors[index]
          events.mouseMove(selector, 30, selector.height - 8, 1, Qt.NoButton, Qt.NoModifier)
          test.check(panel.expandedControlCursorIndex === index, "hover selector " + index)
          if (test.step === 14) {
            events.mouseClick(selector, 30, selector.height - 8, Qt.LeftButton, Qt.NoModifier, 1)
            test.check(selector.popupOpen && panel.expandedControlCursorIndex === index,
                       "click must keep the selector cursor")
            events.keyClick(Qt.Key_Escape, Qt.NoModifier, 1)
          }
        } else if (test.step === 16) {
          events.mouseMove(panel.currentRow(), 80, 20, 1, Qt.NoButton, Qt.NoModifier)
          test.check(panel.cursorIndex === 10 && panel.expandedControlCursorIndex === -1,
                     "hover returns to thermostat body")
          panel.close()
        } else if (test.step === 17) {
          panel.open()
        } else if (test.step === 18) {
          const lock = panel.currentRow().parent.children[2]
          test.pointer = lock.mapToItem(panel, 80, 18)
          events.mouseMove(lock, 80, 18, 1, Qt.NoButton, Qt.NoModifier)
          const lamp = lock.parent.children[0]
          const arrow = test.findControl(lamp, Ui.PanelActionButton)
          events.mouseMove(arrow, 10, 10, 1, Qt.NoButton, Qt.NoModifier)
          test.check(panel.currentRow() === lamp, "direct arrow hover left the lock selected")
          events.mouseMove(lock, 80, 18, 1, Qt.NoButton, Qt.NoModifier)
          test.check(panel.currentRow() === lock, "select lock before wheel scroll")
          events.mouseWheel(lock, 80, 18, Qt.NoButton, Qt.NoModifier, 0, -240, 1)
        } else if (test.step === 19) {
          const lamp = panel.currentRow().parent.children[6]
          if (test.findControl(panel, ScrollView).contentItem.moving) return
          test.check(lamp.containsBodyPoint(panel, test.pointer),
                     "wheel should put lamp under stationary pointer")
          test.check(panel.cursorIndex === 2, "scrolling alone should preserve selection")
          events.mouseClick(panel, test.pointer.x, test.pointer.y, Qt.LeftButton, Qt.NoModifier, 1)
        } else if (test.step === 20) {
          test.check(panel.expandedEntityId === "light.kitchen_pendant", "lamp didn't expand")
          events.keyClick(Qt.Key_Return, Qt.NoModifier, 1)
          test.check(!hass.pendingToggles["lock.garage_side_door"], "Enter targeted the old lock")
          test.check(panel.currentRow().entityId === "light.kitchen_pendant", "click didn't select lamp")
        } else if (test.step === 21) {
          test.check(hass.states["lock.garage_side_door"].state === "locked", "lock changed")
          if (hass.states["light.kitchen_pendant"].state !== "off") return
          const lamp = panel.currentRow()
          const arrow = test.findControl(lamp, Ui.PanelActionButton)
          events.keyClick(Qt.Key_Up, Qt.NoModifier, 1)
          events.mouseClick(arrow, 10, 10, Qt.LeftButton, Qt.NoModifier, 1)
          test.check(panel.currentRow() === lamp && !lamp.expanded, "chevron didn't select lamp")
        } else if (test.step === 22) {
          const lamp = panel.currentRow()
          const toggle = test.findControl(lamp, Ui.ToggleSwitch)
          events.keyClick(Qt.Key_Up, Qt.NoModifier, 1)
          events.mouseClick(toggle, 10, 10, Qt.LeftButton, Qt.NoModifier, 1)
          test.check(panel.currentRow() === lamp, "switch didn't select lamp")
        } else if (test.step === 23) {
          if (hass.states["light.kitchen_pendant"].state !== "on") return
          panel.close()
          const ids = ["climate.living_room_thermostat", "fan.living_room_ceiling_fan",
                       "lock.garage_side_door"]
          const view = {urlPath: "", path: "test", title: "Test", sections: [
            {title: "Climate", entityIds: ids.slice(0, 1)},
            {title: "Devices", entityIds: ids.slice(1)}
          ]}
          test.check(hass.importView(view, ids, "tabs"), "import test tabs")
        } else if (test.step === 24) {
          panel.open()
        } else if (test.step === 25) {
          // Park just outside the short tab, where the second row will appear.
          const row = panel.currentRow()
          test.pointer = row.mapToItem(panel, 80, row.height + 16)
          events.mouseMove(row, 80, row.height + 16, 1, Qt.NoButton, Qt.NoModifier)
          events.keyClick(Qt.Key_Down, Qt.NoModifier, 1)
          events.keyClick(Qt.Key_Right, Qt.NoModifier, 1)
        } else if (test.step === 26) {
          const rows = panel.currentRow().parent.children
          test.check(rows[1].containsBodyPoint(panel, test.pointer),
                     "new tab should put the lock under the pointer")
          test.check(panel.currentRow() === rows[0], "tab switch moved selection to the lock")
          events.keyClick(Qt.Key_Return, Qt.NoModifier, 1)
          test.check(hass.pendingToggles["fan.living_room_ceiling_fan"], "Enter missed the fan")
          test.check(!hass.pendingToggles["lock.garage_side_door"], "Enter unlocked the door")
          events.mouseMove(rows[1], 90, 18, 1, Qt.NoButton, Qt.NoModifier)
          test.check(panel.currentRow() === rows[1], "moving over the lock should select it")
          const toggle = test.findControl(rows[0], Ui.ToggleSwitch)
          events.mouseMove(toggle, 10, 10, 1, Qt.NoButton, Qt.NoModifier)
          test.check(panel.currentRow() === rows[0], "hovering the fan switch left the lock selected")
          events.keyClick(Qt.Key_Left, Qt.NoModifier, 1)
        } else if (test.step === 27) {
          panel.expandCursor()
        } else if (test.step === 28) {
          const selector = panel.currentRow().climate.activeSelectors[1]
          events.mouseClick(selector, 30, selector.height - 8, Qt.LeftButton, Qt.NoModifier, 1)
          test.check(selector.popupOpen, "selector should own keyboard focus")
          test.check(panel.expandedControlCursorIndex === 1, "direct click lost selector index")
          events.keyClick(Qt.Key_Escape, Qt.NoModifier, 1)
          events.keyClick(Qt.Key_Up, Qt.NoModifier, 1)
          test.check(panel.expandedControlCursorIndex === 0, "Escape did not restore navigation")
          const devices = test.findControl(panel, Ui.Button, "Devices")
          events.mouseClick(devices, 10, 10, Qt.LeftButton, Qt.NoModifier, 1)
        } else {
          test.check(panel.currentRow().entityId === "fan.living_room_ceiling_fan", "clicked tab")
          events.keyClick(Qt.Key_Down, Qt.NoModifier, 1)
          test.check(panel.cursorIndex === 1, "tab switch did not restore arrow navigation")
          events.keyClick(Qt.Key_Left, Qt.NoModifier, 1)
          test.check(panel.currentRow().entityId === "climate.living_room_thermostat",
                     "tab switch did not restore keyboard shortcuts")
          test.check(hass.states["lock.garage_side_door"].state === "locked", "lock changed")
          console.log("CURSOR_TEST_OK")
          Qt.quit()
        }
        test.step++
      } catch (error) {
        console.error("CURSOR_TEST_FAIL", error.message)
        Qt.quit()
      }
    }
  }
}
"""


def main():
    favorites = [
        "light.living_room_lamp", "fan.living_room_ceiling_fan", "lock.garage_side_door",
        "media_player.living_room_tv", "scene.living_room_movie_night", "cover.living_room_blinds",
        "light.kitchen_pendant", "switch.kitchen_coffee_maker", "sensor.kitchen_temperature",
        "cover.garage_door", "climate.living_room_thermostat",
        "input_boolean.kitchen_guest_mode", "humidifier.kitchen_humidifier",
        "camera.garage_driveway", "binary_sensor.garage_motion",
    ]
    if run_demo(QML, "CURSOR_TEST", favorites=favorites, window=WINDOW) is not None:
        print("Keyboard navigation, wheel scrolling and mouse selection passed")


if __name__ == "__main__":
    main()
