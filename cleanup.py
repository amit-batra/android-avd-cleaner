"""Perform the actual cleanup. Only removable parts are ever deleted; the AVD
definition (config.ini, base images, data/, modem_simulator/) is always preserved.
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass

from discovery import AVD, human_size


@dataclass
class RemoveResult:
    name: str
    removed: list[str]
    freed: int
    errors: list[str]
    before: int
    after: int


def _remove_part(part_path: str, is_dir: bool) -> None:
    import os
    if is_dir:
        shutil.rmtree(part_path, ignore_errors=False)
    else:
        os.remove(part_path)


def perform(avds: list[AVD], selections: dict[str, set[str]]) -> list[RemoveResult]:
    """Remove the selected parts for each AVD in `selections` (name -> part keys).

    Returns one result per AVD that had any part selected. Parts that vanish between
    the size snapshot and the deletion are tolerated (reported as no-op, not error).
    """
    results: list[RemoveResult] = []

    for avd in avds:
        chosen = selections.get(avd.name)
        if not chosen:
            continue

        removable = {p.key: p for p in avd.parts if p.removable}
        before = avd.size
        removed: list[str] = []
        freed = 0
        errors: list[str] = []

        for key in sorted(chosen):
            part = removable.get(key)
            if part is None:
                continue
            if not part.exists:
                continue
            # Re-check existence at delete time so a race can't throw a loud error.
            import os
            exists = os.path.lexists(part.path)
            if not exists:
                continue
            try:
                _remove_part(part.path, part.group == "Snapshots")
                removed.append(part.label)
                freed += part.size
            except OSError as exc:
                errors.append(f"{part.label}: {exc.strerror or exc}")

        after = avd.size
        # Refresh the on-disk total so the report is accurate even if a part was
        # already gone.
        from discovery import _path_size
        after = _path_size(avd.directory)

        results.append(RemoveResult(
            name=avd.name,
            removed=removed,
            freed=freed,
            errors=errors,
            before=before,
            after=after,
        ))

    return results


def print_report(results: list[RemoveResult]) -> None:
    total_freed = sum(r.freed for r in results)
    for r in results:
        status = "OK" if not r.errors else "PARTIAL"
        print(f"\n  {r.name}: {status}")
        print(f"    {human_size(r.before)}  ->  {human_size(r.after)}   "
              f"(freed {human_size(r.freed)})")
        for label in r.removed:
            print(f"      - {label}")
        for err in r.errors:
            print(f"      ! {err}")

    if total_freed > 0:
        print(f"\n  Total freed: {human_size(total_freed)}")
    else:
        print("\n  Nothing was removed (selected parts were already absent).")
