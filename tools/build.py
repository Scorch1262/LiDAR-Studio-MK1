"""Baut das Programm mit PyInstaller. Gemeinsam für GitHub Actions und Offline-Kit.

Windows: dist/LiDAR-Studio-MK1.exe (eine Datei)
macOS:   dist/LiDAR-Studio-MK1.app und eine ZIP davon
"""
import os
import platform
import plistlib
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from lidar_studio import __version__  # noqa: E402

NAME = "LiDAR-Studio-MK1"
MAC = sys.platform == "darwin"


def main():
    # Vor dem Import wechseln: PyInstaller legt dist/ und build/ dort an,
    # wo man beim Import steht.
    os.chdir(ROOT)
    import PyInstaller.__main__

    args = ["--noconfirm", "--clean", "--windowed", "--name", NAME]
    if MAC:
        args += ["--icon", "assets/icon.icns", "--osx-bundle-identifier", "local.lidarstudio.mk1"]
    else:
        args += ["--onefile", "--icon", "assets/icon.ico"]
    PyInstaller.__main__.run(args + ["run_lidar_studio.py"])
    if MAC:
        finish_mac()


def finish_mac():
    app = ROOT / "dist" / f"{NAME}.app"
    plist = app / "Contents" / "Info.plist"
    with open(plist, "rb") as handle:
        info = plistlib.load(handle)
    info["CFBundleShortVersionString"] = info["CFBundleVersion"] = __version__
    with open(plist, "wb") as handle:
        plistlib.dump(info, handle)
    # Nach der Änderung neu (ad hoc) signieren, sonst startet die App nicht.
    subprocess.run(["codesign", "--force", "--deep", "--sign", "-", str(app)], check=True)
    archive = ROOT / "dist" / f"{NAME}-v{__version__}-macos-{platform.machine()}.zip"
    archive.unlink(missing_ok=True)
    # ditto erhält Verknüpfungen und Rechte innerhalb der App.
    subprocess.run(["ditto", "-c", "-k", "--keepParent", str(app), str(archive)], check=True)
    print(f"Mac-App: {app}\nZIP:     {archive}")


if __name__ == "__main__":
    main()
