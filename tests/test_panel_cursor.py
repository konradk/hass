#!/usr/bin/env python3
"""Exercise real Qt hover events while keyboard navigation scrolls the panel."""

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
  function check(condition, message) {
    if (!condition) throw new Error(message)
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
        } else {
          events.mouseMove(panel.currentRow(), 80, 20, 1, Qt.NoButton, Qt.NoModifier)
          test.check(panel.cursorIndex === 10 && panel.expandedControlCursorIndex === -1,
                     "hover returns to thermostat body")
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
    ]
    if run_demo(QML, "CURSOR_TEST", favorites=favorites, window=WINDOW) is not None:
        print("Keyboard scrolling and mouse hover passed")


if __name__ == "__main__":
    main()
