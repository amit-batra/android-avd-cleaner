"""Shared pytest fixtures and helpers.

Placed at the repo root so its directory is put on `sys.path` (pytest's default
prepend import mode), which makes the flat top-level modules (discovery, cleanup,
wizard, main) importable from the tests without an install step.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import wizard as wizard_mod  # noqa: E402  (after sys.path tweak)


# --- fake AVD construction ------------------------------------------------

def build_avd(root: Path, name: str, *, running: bool = False,
              target: str = "android-37", parts: dict[str, int] | None = None,
              extra_files: dict[str, int] | None = None) -> Path:
    """Create a minimal but realistic AVD on disk under `root`.

    `parts` maps part key -> size in bytes for cleanable parts that should exist
    (default: a 1 MB userdata overlay). `extra_files` maps filename -> size for
    definition files that must survive a cleanup. Returns the AVD directory.
    """
    ini = root / f"{name}.ini"
    ini.write_text(f"avd.ini.encoding=UTF-8\npath={root / (name + '.avd')}\n"
                   f"target={target}\n")
    avd_dir = root / f"{name}.avd"
    avd_dir.mkdir(parents=True, exist_ok=True)

    # config.ini is the canonical "definition" marker: it must never be deleted.
    (avd_dir / "config.ini").write_text(f"image.sysdir.1=...\ntarget={target}\n")

    parts = parts or {"userdata-qemu.img.qcow2": 1024 * 1024}
    for key, size in parts.items():
        target_path = avd_dir / key
        if key == "snapshots":
            (target_path / "Default").mkdir(parents=True, exist_ok=True)
            (target_path / "Default" / "snap").write_bytes(b"x" * size)
        else:
            target_path.write_bytes(b"x" * size)

    for fname, size in (extra_files or {}).items():
        (avd_dir / fname).write_bytes(b"x" * size)

    return avd_dir


# --- questionary prompt controller ---------------------------------------

class PromptController:
    """Drives questionary's prompts without a TTY, deterministically.

    Each of `.checkbox`, `.confirm`, `.select` is a *list* of answers served in
    order; `None` in the list simulates Ctrl-C (which the wizard turns into a
    `KeyboardInterrupt`). A trailing callable receives `(choices, **kw)` and is
    used for the navigation menu, whose `Continue`/`Back` targets depend on the
    current step and so cannot be hard-coded.
    """

    def __init__(self):
        self.checkbox: list = []
        self.confirm: list = []
        self.select: list = []

    def install(self, monkeypatch):
        controller = self

        class _Promise:
            def __init__(self, value):
                self._value = value

            def ask(self, *args, **kwargs):
                return self._value

        def fake_checkbox(message, choices, **kw):
            return _Promise(controller._next(controller.checkbox, choices, kw))

        def fake_confirm(message, **kw):
            return _Promise(controller._next(controller.confirm, [], kw))

        def fake_select(message, choices, **kw):
            return _Promise(controller._next(controller.select, choices, kw))

        monkeypatch.setattr(wizard_mod.questionary, "checkbox", fake_checkbox)
        monkeypatch.setattr(wizard_mod.questionary, "confirm", fake_confirm)
        monkeypatch.setattr(wizard_mod.questionary, "select", fake_select)

    @staticmethod
    def _next(queue: list, choices: list, kw: dict):
        if not queue:
            raise AssertionError("prompt queue exhausted — test under-specified a run")
        item = queue[0]
        if callable(item):
            # A callable is "sticky": it is reused for every prompt of this type,
            # so one nav_continue_back() drives an unbounded number of menus.
            return item(choices, kw)
        queue.pop(0)
        return item


def _choice_value(choice):
    """The returned value of a navigation choice, whether it is a questionary
    dict (`{"name": ..., "value": ...}`) or a legacy `(label, value)` tuple."""
    if isinstance(choice, dict):
        return choice.get("value")
    return choice[1]


def nav_continue_back():
    """A navigation answer that keeps pressing 'Continue →' through every menu.

    Each navigation `select` returns the label whose value is the `continue:`
    target, so a run marches 1 -> 2 -> 3 -> 4 with no edits.
    """
    def pick(choices, kw):
        for choice in choices:
            value = _choice_value(choice)
            if value.startswith("continue:"):
                return value
        raise AssertionError(f"no continue target in {choices}")
    return pick


@pytest.fixture
def prompts(monkeypatch):
    controller = PromptController()
    controller.install(monkeypatch)
    return controller


@pytest.fixture
def avd_root(tmp_path):
    """A throwaway directory that masquerades as ~/.android/avd."""
    root = tmp_path / "avd"
    root.mkdir()
    return root
