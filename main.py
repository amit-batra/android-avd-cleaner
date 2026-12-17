#!/usr/bin/env python3
"""Android AVD cleaner — a TUI wizard for reclaiming disk space from emulator
snapshots and qcow2 overlays while preserving the AVD definitions.

Usage:
    python main.py                # interactive TUI wizard
    python main.py --list         # just print AVDs and their sizes, then exit
    python main.py --avd-dir DIR  # override the AVD directory (default ~/.android/avd)
"""

from __future__ import annotations

import argparse
import sys

from discovery import discover, human_size, running_avds


def _list_mode(avd_dir) -> int:
    avds = discover(avd_dir)
    if not avds:
        print("No AVDs found.")
        return 0
    running = running_avds()
    print(f"{'AVD':<24}{'API':<14}{'size':<10}state")
    print("-" * 56)
    total = 0
    for avd in avds:
        state = "running" if avd.name in running else "stopped"
        api = avd.target or "-"
        print(f"{avd.name:<24}{api:<14}{human_size(avd.size):<10}{state}")
        total += avd.size
    print("-" * 56)
    print(f"{'TOTAL':<24}{'':<14}{human_size(total):<10}{len(avds)} AVD(s)")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Clean up Android AVD disk usage.")
    parser.add_argument("--list", action="store_true",
                        help="List AVDs and sizes, then exit (non-interactive).")
    parser.add_argument("--avd-dir", default=None,
                        help="Override the AVD directory (default: ~/.android/avd "
                             "or $ANDROID_AVD_HOME).")
    args = parser.parse_args()

    if args.list:
        return _list_mode(args.avd_dir)

    from wizard import Wizard
    avds = discover(args.avd_dir)
    if not avds:
        print("No AVDs found in", args.avd_dir or "~/.android/avd")
        return 1

    try:
        Wizard(avds).run()
    except KeyboardInterrupt:
        print("\nCancelled. No changes were made.")
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
