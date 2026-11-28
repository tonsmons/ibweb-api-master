"""The IBKR Client Portal Gateway (a Java program): check it is installed, start it, find it, stop it.
It is installed by hand; see Gateway.install_help()."""
from __future__ import annotations

import csv
import io
import logging
import os
import subprocess
import sys
from pathlib import Path

from .errors import AuthenticationError, IBWebError

logger = logging.getLogger(__name__)

DOWNLOAD_URL = "https://download2.interactivebrokers.com/portal/clientportal.beta.gw.zip"
FOLDER_NAME = "clientportal.beta.gw"
MARKER = "bin/run.bat" if sys.platform == "win32" else "bin/run.sh"
WINDOW_TITLE = "Interactive Brokers Python API"  # how the Windows console is found again


def default_dir() -> Path:
    """$IBWEB_GATEWAY_DIR, else <project root>/_gateway (outside the package, so upgrades keep conf.yaml)."""
    return Path(os.environ.get("IBWEB_GATEWAY_DIR") or Path(__file__).resolve().parent.parent / "_gateway")


class Gateway:
    def __init__(self, folder: str | Path | None = None) -> None:
        self.root = Path(folder or default_dir()).resolve()
        self.folder = self.root / FOLDER_NAME
        self.download_url = DOWNLOAD_URL

    def __repr__(self) -> str:
        return f"Gateway({self.folder})"

    @property
    def installed(self) -> bool:
        return (self.folder / MARKER).exists()

    def install_help(self) -> str:
        return (
            f"The Client Portal Gateway is not installed at {self.folder} (missing {MARKER}).\n"
            "Install it by hand (it is never downloaded automatically):\n"
            f"  1. Install Java 8 or newer (`java -version`).\n"
            f"  2. Download {DOWNLOAD_URL}\n"
            f"  3. Unzip it so that this file exists: {self.folder / MARKER}\n"
            f"     (the folder must be named {FOLDER_NAME} and sit inside {self.root};\n"
            "     set IBWEB_GATEWAY_DIR to use another location).\n"
            f"  4. Check {self.folder / 'root' / 'conf.yaml'}: listenPort must match the store baseurl port."
        )

    def setup(self, force: bool = False) -> None:
        """Check that the gateway is installed. Raises with install instructions when it is not.

        Nothing is downloaded unless the caller passes `force=True`, which fetches and unpacks the gateway from
        `download_url` (also when it is not installed yet, and over an existing install). No service code does this
        by itself: start() and login() call setup() without it. Unpacking over an existing install overwrites its
        files, including root/conf.yaml: keep a copy of your conf.yaml first."""
        if force:
            self.download()
            return
        if not self.installed:
            raise AuthenticationError(self.install_help())

    def download(self) -> None:
        """Download and unpack the gateway into `folder`. Only setup(force=True) calls this."""
        import requests
        import zipfile
        logger.info("Downloading Client Portal Gateway from %s", self.download_url)
        try:
            response = requests.get(self.download_url, timeout=60)
            response.raise_for_status()
        except requests.RequestException as exc:
            raise IBWebError(f"Failed to download the Client Portal Gateway from {self.download_url}") from exc
        try:
            archive = zipfile.ZipFile(io.BytesIO(response.content))
        except zipfile.BadZipFile as exc:
            raise IBWebError("Downloaded gateway is not a valid zip file") from exc
        for name in archive.namelist():
            if ".." in name or name.startswith("/"):
                raise IBWebError(f"Unsafe path in gateway archive: {name!r}")
        self.folder.mkdir(parents=True, exist_ok=True)
        archive.extractall(self.folder)
        logger.info("Gateway unpacked to %s", self.folder)

    def start(self) -> int:
        """Launch the gateway (config: root/conf.yaml) and return the launcher's process id."""
        self.setup()
        if sys.platform == "win32":
            args = ["cmd", "/k", "start", WINDOW_TITLE, r"bin\run.bat", r"root\conf.yaml"]
            process = subprocess.Popen(args, cwd=self.folder, creationflags=subprocess.CREATE_NEW_CONSOLE)
        else:
            process = subprocess.Popen(
                ["bash", "bin/run.sh", "root/conf.yaml"], cwd=self.folder, start_new_session=True
            )
        logger.info("Gateway started, pid %s", process.pid)
        return process.pid

    def find_running(self) -> int | None:
        """Process id of a running gateway, else None."""
        try:
            if sys.platform == "win32":
                out = subprocess.run(
                    ["tasklist", "/fi", f"WindowTitle eq {WINDOW_TITLE}*", "/FO", "CSV", "/NH"],
                    capture_output=True, text=True, timeout=10, check=False,
                ).stdout
                for row in csv.reader(io.StringIO(out)):  # "image","pid",...
                    if len(row) > 1 and row[1].isdigit():
                        return int(row[1])
                return None
            out = subprocess.run(
                ["pgrep", "-f", "clientportal"], capture_output=True, text=True, timeout=10, check=False
            ).stdout.split()
            return int(out[0]) if out else None
        except (subprocess.TimeoutExpired, OSError, ValueError) as exc:
            logger.warning("Could not check for a running gateway: %s", exc)
            return None

    def stop(self, pid: int) -> str:
        """Kill the gateway process (and its children on Windows)."""
        args = ["taskkill", "/F", "/T", "/PID", str(pid)] if sys.platform == "win32" else ["kill", str(pid)]
        return subprocess.run(args, capture_output=True, text=True, check=False).stdout
