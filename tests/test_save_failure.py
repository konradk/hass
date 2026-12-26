#!/usr/bin/env python3
"""Exercise failed view writes and retries with the real FileView and demo bridge."""

from qml_demo import run_demo

QML = """
import QtQuick
import Quickshell
import Quickshell.Io
import "plugin" as HA

ShellRoot {
  id: test
  property int step: 0
  readonly property var view: ({
    urlPath: "", path: "room", title: "Room",
    sections: [{ title: "Lights", entityIds: ["light.living_room_lamp"] },
               { title: "Readings", entityIds: ["sensor.kitchen_temperature"] }]
  })

  HA.Service { id: hass }
  Process { id: permissions }
  FileView { id: disk; path: hass.configPath }

  function check(condition, message) {
    if (!condition) throw new Error(message)
  }

  Timer {
    running: true
    repeat: true
    interval: 100
    onTriggered: {
      if (!hass.connected || permissions.running) return
      const ids = ["light.living_room_lamp", "sensor.kitchen_temperature"]
      try {
        if (test.step < 2) {
          // On the second try even a read to recover the cache will fail.
          test.check(!hass.importView(test.view, ids, "sections"), "import must fail")
          test.check(hass.connected && hass.demoMode && hass.configWriteFailed && !hass.importedViews.length
                     && hass.effectiveTab === "favorites", "failed import changed the panel")
        } else if (test.step === 2) {
          test.check(hass.importView(test.view, ids, "sections"), "identical retry failed")
          test.check(!hass.configWriteFailed && hass.activeView, "retry was not applied")
          disk.reload()
          disk.waitForJob()
          test.check(JSON.parse(disk.text()).demoViews[0].id === hass.activeView.id,
                     "retry did not reach disk")
        } else if (test.step === 3) {
          const id = hass.activeView.id
          test.check(!hass.setViewLayout(id, "tabs") && hass.activeView.layout === "sections",
                     "failed layout change was applied")
          test.check(!hass.removeView(id, hass.viewScope) && hass.configWriteFailed
                     && hass.activeView && hass.activeView.id === id,
                     "failed removal was applied")
        } else {
          hass.setGroupByArea(true)
          hass.configFile.waitForJob()
          console.log("SAVE_FAILURE_TEST_OK")
          Qt.quit()
          return
        }
        permissions.exec(["chmod", ["000", "700", "500", "700"][test.step], hass.configDir])
        test.step++
      } catch (error) {
        console.error("SAVE_FAILURE_TEST_FAIL", error.message)
        Qt.quit()
      }
    }
  }
}
"""


def main():
    saved = run_demo(QML, "SAVE_FAILURE_TEST", ui=False, read_only=True)
    if saved is not None:
        assert saved["groupByArea"] and len(saved["demoViews"]) == 1
        assert saved["demoViews"][0]["layout"] == "sections"
        print("Failed view writes, identical retry and unrelated save passed")


if __name__ == "__main__":
    main()
