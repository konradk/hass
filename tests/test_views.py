#!/usr/bin/env python3
"""Optional Omarchy test of the real picker, service and demo protocol."""

import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
OMARCHY = Path(os.environ.get("OMARCHY_PATH", "/usr/share/omarchy"))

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

  Timer {
    running: true
    repeat: true
    interval: 100
    onTriggered: {
      if (!hass.connected || picker.pending) return
      try {
        if (test.step === 0) {
          test.check(picker.views.length === 2, "initial load")
          const before = JSON.stringify(hass.favorites)
          picker.choose(picker.views[1])
          test.check(picker.view.sections.length === 2, "demo sections")
          picker.setChecked([picker.ids[1]], false)
          picker.save()
          test.check(hass.rows.count === 2 && hass.rows.get(0).sectionTitle === "Climate"
                     && hass.rows.get(1).sectionTitle === "Readings", "inline titles")
          test.check(!hass.liveViews.length && JSON.stringify(hass.favorites) === before,
                     "demo and favorites stay separate")
          picker.layoutMode = "tabs"
          picker.save()
          test.check(hass.tabs.length === 3 && hass.rows.count === 1, "update and split")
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
          test.check(!picker.view && !Object.keys(picker.excluded).length, "disconnect clears drafts")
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
    if not shutil.which("quickshell") or not (OMARCHY / "shell/Ui").is_dir():
        print("Skipped: Omarchy and Quickshell are required")
        return
    with tempfile.TemporaryDirectory() as work:
        home = Path(work)
        config = home / ".config/omarchy"
        plugin = config / "plugins/hass"
        plugin.mkdir(parents=True)
        for folder in ("bin", "vendor", "i18n"):
            shutil.copytree(ROOT / folder, plugin / folder)
        for filename in ["ViewImport.qml", "Service.qml", "BridgeController.qml",
                         "CredentialManager.qml", *ROOT.glob("*.js")]:
            shutil.copy(ROOT / filename, plugin)
        (config / "hass").mkdir()
        (config / "hass/config.json").write_text('{"demoMode":true}')
        (home / "plugin").symlink_to(plugin)
        for folder in ("Commons", "Ui"):
            (home / folder).symlink_to(OMARCHY / "shell" / folder)
        (home / "shell.qml").write_text(QML)
        env = {
            "PATH": os.environ["PATH"], "HOME": work, "OMARCHY_PATH": str(OMARCHY),
            "XDG_RUNTIME_DIR": work, "QT_QPA_PLATFORM": "offscreen",
            "QT_QUICK_BACKEND": "software", "PYTHONDONTWRITEBYTECODE": "1",
            "DBUS_SESSION_BUS_ADDRESS": "unix:path=" + work + "/bus",
        }
        run = subprocess.run(["quickshell", "-p", work, "--no-color"], env=env,
                             stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, text=True, timeout=15)
        if run.returncode or "VIEW_TEST_OK" not in run.stdout or "VIEW_TEST_FAIL" in run.stdout:
            raise SystemExit(run.stdout)
        print("View import, refresh, layout and removal passed")


if __name__ == "__main__":
    main()
