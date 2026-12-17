# Android AVD Cleaner

A terminal (TUI) wizard for reclaiming disk space from Android emulators. It
measures each AVD, lets you choose **which** AVDs and **which parts** to clean,
shows a confirmation summary, and reports the before/after sizes — all with
keyboard **and** mouse input via [questionary](https://github.com/tmbo/questionary).

It is deliberately conservative: it only ever deletes the *state* of an AVD (the
qcow2 overlays, saved snapshots, and per-run markers). The AVD **definition** —
`config.ini`, the base images, `data/`, `modem_simulator/` — is always kept, so
every AVD still boots afterwards, just fresh.

## Install

```sh
python3 -m venv .venv
./.venv/bin/pip install -r requirements.txt
```

`requirements.txt` pins `questionary` (the only runtime dependency). For the test
suite, install the dev extra instead:

```sh
./.venv/bin/pip install -e '.[test]'
```

## Usage

```sh
./.venv/bin/python main.py                # interactive wizard
./.venv/bin/python main.py --list         # just list AVDs + sizes (non-interactive)
./.venv/bin/python main.py --avd-dir DIR  # override the AVD directory
```

After `pip install -e .` a console script is also available:

```sh
avd-cleaner --list
```

The AVD directory defaults to `~/.android/avd`, or `$ANDROID_AVD_HOME` if set.

## How it works

| Step | What it does |
|------|--------------|
| **1. Select AVDs** | Lists every AVD with its on-disk size and running state; multi-select with `space`/click, `a` for all/none, `i` to invert. |
| **2. Select parts** | For each chosen AVD, pick which *removable* parts to delete, grouped into **Overlays**, **Snapshots**, **Runtime markers**. |
| **3. Confirm** | A full before→after summary. Running AVDs require an explicit confirmation before they can be cleaned. |
| **4. Execute** | Removes the selected parts and prints per-AVD and total freed space. |

Navigation is free-form: after any non-terminal step you can **Continue →**,
**Back**, or open the **Home menu** to jump to any step, so selections can be
edited in either direction. Selections made in a step survive a **Back** and are
pre-filled when you return. `Ctrl-C` cancels the whole run and changes nothing.

## What gets removed

- **Overlays** — `userdata-qemu.img.qcow2`, `cache.img.qcow2`,
  `encryptionkey.img.qcow2` (the mutable state layered on the read-only base).
- **Snapshots** — the `snapshots/` directory.
- **Runtime markers** — `bootcompleted.ini`, `read-snapshot.txt`,
  `version_num.cache`, `emu-launch-params.txt`, `emulator-user.ini`,
  `multiinstance.lock`.

## Safety

- Only removable parts are ever deleted; the AVD definition is preserved.
- A **running** AVD (detected via the live `qemu-system` process **and**
  `emulator -list-avd-running`, taken as a union so a miss in one signal cannot
  wipe a live AVD) is **refused** unless you explicitly confirm you accept a
  forced restart.
- Deleting is not undoable — the confirmation step is there for that reason.

## Tests

The suite drives the wizard **without a TTY** by monkeypatching questionary's
prompts, so it never touches a real `~/.android/avd`:

```sh
./.venv/bin/python -m pytest            # 22 tests, no emulator required
./.venv/bin/python -m pytest -q         # quiet
```

Coverage: `human_size` formatting, the `AVD`/`PartInfo` model, discovery
(incl. the `.ini`-without-`.avd`-dir edge case and the running flag), the
cleanup core (definition preservation, race tolerance, error reporting), and the
full wizard flow (happy path, running-AVD refusal, no-selection short-circuit,
Ctrl-C cancel, and back/forward navigation preserving a selection).

## Project layout

- `discovery.py` — AVD scanning, sizing, running-detection (no UI; the data model).
- `cleanup.py` — performs the wipe and formats the report.
- `wizard.py` — the questionary wizard (steps 1–4 + navigation).
- `main.py` — entry point, CLI flags, `--list` mode.
- `conftest.py` — shared fixtures: a fake-AVD builder and a questionary prompt
  controller that make the interactive flow testable headlessly.
- `tests/` — the pytest suite.
- `pyproject.toml` — project metadata, the `avd-cleaner` console script, and the
  pytest configuration.
