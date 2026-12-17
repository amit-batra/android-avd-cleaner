"""Discover Android AVDs, measure their disk usage, and detect which are running.

The data model is intentionally split from the UI: this module knows nothing about
questionary and only produces plain dataclasses, so it can be reused by a
non-interactive `--list` mode and by the wizard alike.
"""

from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class PartInfo:
    """A single removable piece of an AVD's on-disk footprint.

    `group` is one of "Overlays" / "Snapshots" / "Runtime markers". `removable`
    is True for every part the tool is allowed to delete; the AVD *definition*
    (config.ini, base images, data/, modem_simulator/) is not modelled as a part
    at all, so it can never be selected for removal.
    """

    key: str
    label: str
    group: str  # "Overlays" / "Snapshots" / "Runtime markers"
    path: str
    size: int  # bytes, as currently on disk (0 if absent)
    exists: bool
    removable: bool
    note: str = ""


@dataclass
class AVD:
    name: str
    directory: Path
    ini_path: Path
    size: int
    parts: list[PartInfo] = field(default_factory=list)
    running: bool = False
    target: str = ""

    def group_totals(self) -> dict[str, int]:
        """Bytes currently on disk per group, over parts that are removable + exist."""
        totals: dict[str, int] = {}
        for p in self.parts:
            if p.removable and p.exists:
                totals[p.group] = totals.get(p.group, 0) + p.size
        return totals

    def selected_size(self, part_keys: set[str]) -> int:
        """Bytes that would be freed by removing exactly `part_keys`."""
        by_key = {p.key: p for p in self.parts}
        return sum(by_key[k].size for k in part_keys if k in by_key and by_key[k].exists)

    def part_keys(self) -> list[str]:
        return [p.key for p in self.parts if p.removable]


# Overlays carry the *mutable* state layered on top of a read-only base image.
# Deleting them is safe and re-creates a fresh cold-boot state; the base image and
# config.ini stay, so the AVD definition is preserved.
OVERLAY_PARTS: list[tuple[str, str]] = [
    ("userdata-qemu.img.qcow2", "userdata-qemu.img.qcow2"),
    ("cache.img.qcow2", "cache.img.qcow2"),
    ("encryptionkey.img.qcow2", "encryptionkey.img.qcow2"),
]

# Per-run runtime markers. These are not state so much as bookkeeping from the last
# launch; removing them forces a clean boot but never corrupts a saved image.
RUNTIME_PARTS: list[tuple[str, str]] = [
    ("bootcompleted.ini", "bootcompleted.ini"),
    ("read-snapshot.txt", "read-snapshot.txt"),
    ("version_num.cache", "version_num.cache"),
    ("emu-launch-params.txt", "emu-launch-params.txt"),
    ("emulator-user.ini", "emulator-user.ini"),
    ("multiinstance.lock", "multiinstance.lock"),
]


def human_size(num_bytes: int) -> str:
    """Render a byte count the way the shell's `du -h` does (binary, 1024-based)."""
    if num_bytes <= 0:
        return "0B"
    size = float(num_bytes)
    for unit in ("B", "K", "M", "G", "T", "P"):
        if size < 1024.0:
            return f"{size:.0f}{unit}" if unit == "B" else f"{size:.1f}{unit}"
        size /= 1024.0
    return f"{size:.1f}E"


def _default_avd_dir() -> Path:
    override = os.environ.get("ANDROID_AVD_HOME")
    if override:
        return Path(override).expanduser()
    return Path.home() / ".android" / "avd"


def _sdk_emulator_dir() -> Path | None:
    for env in ("ANDROID_SDK_ROOT", "ANDROID_HOME"):
        val = os.environ.get(env)
        if val:
            cand = Path(val).expanduser() / "emulator"
            if cand.exists():
                return cand
    # Fall back to the conventional macOS location.
    macos = Path.home() / "Library" / "Android" / "sdk" / "emulator"
    if macos.exists():
        return macos
    return None


def running_avds() -> set[str]:
    """Names of AVDs that currently have a live emulator process.

    We detect two independent signals and take the union, so a miss in one does not
    make us wipe a running AVD:
      * `qemu-system-* -avd <name>` processes (the emulator itself), and
      * the names that `emulator -list-avd-running` reports.
    """
    found: set[str] = set()

    try:
        out = subprocess.run(
            ["ps", "-ax", "-o", "command"],
            capture_output=True, text=True, check=False,
        ).stdout
    except OSError:
        out = ""
    for line in out.splitlines():
        if "qemu-system" in line and "-avd" in line:
            m = re.search(r"-avd\s+(\S+)", line)
            if m:
                found.add(m.group(1))

    emu_dir = _sdk_emulator_dir()
    if emu_dir:
        emu = emu_dir / "emulator"
        if emu.exists():
            try:
                out = subprocess.run(
                    [str(emu), "-list-avd-running"],
                    capture_output=True, text=True, check=False,
                ).stdout
                for line in out.splitlines():
                    line = line.strip()
                    if line and not line.startswith("List of device"):
                        found.add(line.split()[0])
            except OSError:
                pass

    return found


def _path_size(path: Path) -> int:
    """Size of a file (0 if missing). For directories, a recursive walk."""
    if not path.exists():
        return 0
    if path.is_file():
        try:
            return path.stat().st_size
        except OSError:
            return 0
    total = 0
    for p in path.rglob("*"):
        if p.is_file() and not p.is_symlink():
            try:
                total += p.stat().st_size
            except OSError:
                pass
    return total


def _target_from_ini(path: Path) -> str:
    """Best-effort read of `target=` (API level) from the AVD .ini file."""
    try:
        for line in path.read_text().splitlines():
            line = line.strip()
            if line.startswith("target="):
                return line.split("=", 1)[1].strip()
    except OSError:
        pass
    return ""


def discover(avd_dir: Path | str | None = None) -> list[AVD]:
    """Enumerate every AVD on disk, measure it, and attach its cleanable parts."""
    if avd_dir is None:
        root = _default_avd_dir()
    elif isinstance(avd_dir, str):
        root = Path(avd_dir)
    else:
        root = avd_dir
    running = running_avds()
    avds: list[AVD] = []

    for ini in sorted(root.glob("*.ini")):
        name = ini.stem
        avd_dir_path = root / f"{name}.avd"
        if not avd_dir_path.is_dir():
            continue

        parts: list[PartInfo] = []
        for key, label in OVERLAY_PARTS:
            p = avd_dir_path / key
            parts.append(PartInfo(
                key=key, label=label, group="Overlays",
                path=str(p), size=_path_size(p), exists=p.exists(),
                removable=True, note="mutable qcow2 overlay (state)",
            ))
        snapshots = avd_dir_path / "snapshots"
        parts.append(PartInfo(
            key="snapshots", label="snapshots/", group="Snapshots",
            path=str(snapshots), size=_path_size(snapshots),
            exists=snapshots.exists(), removable=True,
            note="saved emulator snapshots",
        ))
        for key, label in RUNTIME_PARTS:
            p = avd_dir_path / key
            parts.append(PartInfo(
                key=key, label=label, group="Runtime markers",
                path=str(p), size=_path_size(p), exists=p.exists(),
                removable=True, note="per-run bookkeeping",
            ))

        avd = AVD(
            name=name,
            directory=avd_dir_path,
            ini_path=ini,
            size=_path_size(avd_dir_path),
            parts=parts,
            running=name in running,
            target=_target_from_ini(ini),
        )
        avds.append(avd)

    # The .ini's `target=` is the short API level (e.g. "android-37"); config.ini
    # carries the full "android-37.2". Prefer the short form for display width.
    return avds
