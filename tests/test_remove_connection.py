#!/usr/bin/env python3
"""Exercise connection removal with a demo bridge and a temporary keyring stub."""

import os
from pathlib import Path
import tempfile
from unittest.mock import patch

from qml_demo import run_demo


QML = """
import QtQuick
import Quickshell
import Quickshell.Io
import "plugin" as HA

ShellRoot {
  id: test
  property int step: 0
  readonly property string url: "https://alpha.invalid"
  readonly property var config: ({
    baseUrl: test.url, favorites: ["light.desk"],
    views: [
      { urlPath: "", path: "0", title: "A", entityIds: ["light.a"], origin: "https://alpha.invalid:443" },
      { urlPath: "", path: "0", title: "B", entityIds: ["light.b"], origin: "https://beta.invalid:443" }
    ],
    demoViews: [{ urlPath: "", path: "0", title: "Demo", entityIds: ["light.demo"] }]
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
      if (permissions.running || hass.credentialBusy) return
      try {
        TEST_STEPS
        test.step++
      } catch (error) {
        console.error("REMOVE_TEST_FAIL", error.message)
        Qt.quit()
      }
    }
  }
}
"""

DEMO = """
        if (test.step === 0) {
          if (!hass.connected) return
          test.check(hass.saveConfig(test.config, true), "seed config")
          hass.removeConnection()
        } else {
          test.check(hass.demoMode && hass.connected && hass.baseUrl === test.url
                     && hass.liveViews.length === 2, "demo removed the live connection")
          console.log("REMOVE_TEST_OK")
          Qt.quit()
        }
"""

INVALID_SERVER = """
        if (test.step === 0) {
          if (!hass.connected) return
          hass.cancelConnection()
          const legacy = {urlPath: "", path: "0", title: "Unknown", entityIds: ["light.old"]}
          test.check(hass.saveConfig({baseUrl: "invalid URL", demoMode: false,
                                     views: [legacy, test.config.views[0]]}, true), "seed old config")
          test.check(!hass.importedViews.length, "an unknown origin must remain isolated")
          hass.removeConnection()
        } else {
          test.check(!hass.configured && hass.liveViews.length === 1
                     && hass.liveViews[0].title === "A", "remove only the invalid connection")
          console.log("REMOVE_TEST_OK")
          Qt.quit()
        }
"""

KEYRING_FAILURE = """
        if (test.step === 0) {
          if (!hass.connected) return
          hass.cancelConnection()
          test.check(hass.saveConfig(Object.assign({}, test.config, { demoMode: false }), true),
                     "seed live config")
          hass.removeConnection()
        } else {
          hass.handleEvent(JSON.stringify({ ev: "phase", generation: hass.connectionGeneration,
                                            protocolVersion: 1, phase: "idle" }))
          test.check(hass.phase === "error" && hass.lastErrorKind === "credential"
                     && hass.lastError, "a late disconnect hid the keyring error")
          test.check(hass.configured && !hass.removalSaveFailed && hass.liveViews.length === 2,
                     "a failed keyring operation must leave the config intact")
          console.log("REMOVE_TEST_OK")
          Qt.quit()
        }
"""

RETRY = """
        if (test.step === 0) {
          if (!hass.connected) return
          // Keep the bridge offline throughout the live config simulation.
          hass.cancelConnection()
          permissions.exec(["chmod", "700", hass.configDir])
        } else if (test.step === 1) {
          test.check(hass.saveConfig(Object.assign({}, test.config, { demoMode: false }), true),
                     "seed live config")
          permissions.exec(["chmod", "500", hass.configDir])
        } else if (test.step === 2) {
          hass.removeConnection()
          test.check(hass.tokenClearPending, "expected an asynchronous keyring operation")
          hass.retryConnection()
          test.check(hass.connectionSuppressed, "retry interrupted a pending removal")
          test.check(!hass.applyConnection(test.url, "", "", "", false)
                     && hass.connectionSuppressed, "connect interrupted a pending removal")
        } else if (test.step === 3) {
          disk.reload()
          disk.waitForJob()
          test.check(JSON.parse(disk.text()).views.length === 2, "unwritable file changed")
          test.check(hass.configured && hass.baseUrl === test.url && hass.liveViews.length === 2
                     && hass.liveFavorites.length === 1, "failed removal changed the running config")
          test.check(hass.connectionSuppressed && hass.removalSaveFailed,
                     "failed removal must stay offline and allow a local retry")
          hass.retryConnection()
          test.check(hass.connectionSuppressed && hass.removalSaveFailed,
                     "retry discarded an unfinished local removal")
          test.check(hass.requiresTokenFor(test.url),
                     "the cleared credential cannot be reused for a new connection")
          // A fast keyring can complete before the bridge answers disconnect.
          hass.handleEvent(JSON.stringify({ ev: "phase", generation: hass.connectionGeneration,
                                            protocolVersion: 1, phase: "idle" }))
          test.check(hass.phase === "error" && hass.lastError,
                     "a late disconnect hid the removal error")
          permissions.exec(["chmod", "700", hass.configDir])
        } else if (test.step === 4) {
          hass.removeConnection()
        } else {
          test.check(!hass.configured && !hass.baseUrl && !hass.removalSaveFailed
                     && hass.phase === "idle" && !hass.lastError, "retry did not finish")
          console.log("REMOVE_TEST_OK")
          Qt.quit()
        }
"""


def main():
    with tempfile.TemporaryDirectory() as work:
        stub = Path(work) / "secret-tool"
        stub.write_text("""#!/bin/sh
[ "$1 $2 $3 $4" = 'clear service hass origin' ] || exit 2
printf '%s\\n' "$5" >> "${0%/*}/cleared"
""")
        stub.chmod(0o700)
        cleared = Path(work) / "cleared"
        with patch.dict(os.environ, PATH=work + os.pathsep + os.environ["PATH"]):
            demo = run_demo(QML.replace("TEST_STEPS", DEMO), "REMOVE_TEST", ui=False)
            if demo is None:
                return
            assert demo["demoMode"] and len(demo["views"]) == 2 and not cleared.exists()
            print("Demo mode protects the live credential and views")
            invalid = run_demo(QML.replace("TEST_STEPS", INVALID_SERVER), "REMOVE_TEST", ui=False)
            assert not invalid["baseUrl"] and len(invalid["views"]) == 1 and not cleared.exists()
            print("An invalid server cannot pass its legacy views to the next connection")
            saved = run_demo(QML.replace("TEST_STEPS", RETRY), "REMOVE_TEST",
                             ui=False, read_only=True)
            if saved is not None:
                assert cleared.read_text().splitlines() == ["https://alpha.invalid:443"]
                assert not saved["baseUrl"] and not saved["favorites"]
                assert [v["title"] for v in saved["views"]] == ["B"]
                assert [v["title"] for v in saved["demoViews"]] == ["Demo"]
                print("Removal retry clears one origin and touches the keyring once")
            stub.write_text("#!/bin/sh\nexit 2\n")
            failed = run_demo(QML.replace("TEST_STEPS", KEYRING_FAILURE), "REMOVE_TEST", ui=False)
            assert failed["baseUrl"] and len(failed["views"]) == 2
            print("A failed keyring clear preserves the connection and reports its error")


if __name__ == "__main__":
    main()
