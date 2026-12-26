"""Run a Quickshell test with an isolated home and the demo bridge."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
OMARCHY = Path(os.environ.get("OMARCHY_PATH", "/usr/share/omarchy"))


def run_demo(qml, marker, *, favorites=None, window=None, ui=True, read_only=False):
    if not shutil.which("quickshell") or (ui and not (OMARCHY / "shell/Ui").is_dir()):
        print("Skipped: the required Quickshell or Omarchy installation is missing")
        return None
    if read_only and os.geteuid() == 0:
        print("Skipped: write failure tests require an unprivileged user")
        return None
    with tempfile.TemporaryDirectory() as work:
        home = Path(work)
        config = home / ".config/omarchy"
        plugin = config / "plugins/hass"
        plugin.parent.mkdir(parents=True)
        if ui:
            plugin.symlink_to(ROOT)
        else:
            # Keep the service-only test independent of Omarchy's UI modules.
            plugin.mkdir()
            for name in ["bin", "vendor", "Service.qml", "BridgeController.qml",
                         "CredentialManager.qml", *ROOT.glob("*.js")]:
                (plugin / Path(name).name).symlink_to(ROOT / name)
        (home / "plugin").symlink_to(plugin)
        settings = config / "hass/config.json"
        settings.parent.mkdir()
        initial = {"demoMode": True}
        if favorites is not None:
            initial["demoFavorites"] = favorites
        settings.write_text(json.dumps(initial))
        if ui:
            (home / "Commons").symlink_to(OMARCHY / "shell/Commons")
            if window is None:
                (home / "Ui").symlink_to(OMARCHY / "shell/Ui")
            else:
                shutil.copytree(OMARCHY / "shell/Ui", home / "Ui")
                (home / "Ui/KeyboardPanel.qml").write_text(window)
        (home / "shell.qml").write_text(qml)
        env = {
            "PATH": os.environ["PATH"], "HOME": work, "OMARCHY_PATH": str(OMARCHY),
            "XDG_RUNTIME_DIR": work, "QT_QPA_PLATFORM": "offscreen", "LANG": "C.UTF-8",
            "QT_QUICK_BACKEND": "software", "PYTHONDONTWRITEBYTECODE": "1",
            "DBUS_SESSION_BUS_ADDRESS": "unix:path=" + work + "/bus",
        }
        if read_only:
            settings.parent.chmod(0o500)
        try:
            run = subprocess.run(["quickshell", "-p", work, "--no-color"], env=env,
                                 stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, text=True, timeout=15)
        finally:
            if read_only:
                settings.parent.chmod(0o700)
        if run.returncode or marker + "_OK" not in run.stdout or marker + "_FAIL" in run.stdout:
            raise SystemExit(run.stdout)
        return json.loads(settings.read_text())
