#!/usr/bin/env python3
"""Update a vendor-installed macOS Herdr Core bundle and verify its active launcher."""

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

if __package__:
    from .update_entire import download
else:
    from update_entire import download


RELEASES = "https://releases.herdr.dev"


def version_number(text):
    if not isinstance(text, str) or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", text):
        raise ValueError(f"Unrecognized Herdr Core version {text!r}")
    return tuple(map(int, text.split(".")))


def installed_version(binary):
    output = subprocess.check_output([binary, "--version"], text=True).strip()
    if not output.startswith("hc "):
        raise ValueError(f"Unexpected Herdr Core identity {output!r}")
    return version_number(output[3:])


def update():
    active = shutil.which("herdr-core")
    if not active:
        raise ValueError("herdr-core is missing from PATH")
    binary = Path(active)
    links = Path(os.environ.get("HC_INSTALL_DIR") or Path.home() / ".local/bin")
    bundle = Path.home().resolve() / ".local/share/herdr-core/active/Herdr Core.app"
    bundled_binary = bundle / "Contents/MacOS/herdr-core"
    if (sys.platform != "darwin" or binary != links / "herdr-core"
            or not binary.is_symlink() or binary.resolve() != bundled_binary
            or os.environ.get("HERDR_RELEASES_URL", RELEASES).rstrip("/") != RELEASES):
        return subprocess.call([binary, "update"], stdin=subprocess.DEVNULL)

    # The standalone updater tries to write inside the existing signed app.
    # Herdr's macOS installer verifies and activates a complete signed bundle.
    with tempfile.TemporaryDirectory() as temp:
        manifest = Path(temp) / "manifest.json"
        pinned = os.environ.get("HC_VERSION")
        if pinned:
            version_number(pinned)
        release_path = f"{pinned}/manifest.json" if pinned else "latest.json"
        download(f"{RELEASES}/core/{release_path}", manifest)
        target = json.loads(manifest.read_text())["version"]
        expected = version_number(target)
        if pinned and target != pinned:
            raise ValueError("Herdr Core release manifest does not match the requested version")
        if installed_version(binary) >= expected:
            print(f"Active Herdr Core already meets release {target}.")
            return 0
        installer = Path(temp) / "install.sh"
        download(f"{RELEASES}/core/install.sh", installer)
        subprocess.run(["/bin/sh", installer], stdin=subprocess.DEVNULL, check=True,
                       env={**os.environ, "HC_VERSION": target, "HC_INSTALL_DIR": str(links),
                            "HERDR_RELEASES_URL": RELEASES})
        if binary.resolve() != bundled_binary or installed_version(binary) != expected:
            raise ValueError(f"The active Herdr Core launcher does not report release {target}")
    print(f"Updated Herdr Core to {target}.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(update())
    except (KeyError, OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(f"Herdr Core update failed: {error}")
