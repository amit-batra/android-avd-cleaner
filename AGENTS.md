# AGENTS.md

`android-avd-cleaner` — a small, dependency-light Python TUI that reclaims disk
space from Android AVDs by deleting their *state* (qcow2 overlays, snapshots,
per-run markers) while always preserving the AVD *definition* so it still boots.

## Module map & architecture

- `discovery.py` — the data layer, **no UI**. Produces plain dataclasses
  (`AVD`, `PartInfo`). Owns `human_size`, `running_avds`, `discover`, and the
  `OVERLAY_PARTS` / `RUNTIME_PARTS` tables that enumerate the removable parts.
- `cleanup.py` — `perform(avds, selections)` deletes the selected parts and
  `print_report(results)` formats the before/after output. Knows nothing about the
  UI.
- `wizard.py` — the `questionary` wizard (the 4 steps + navigation). This is the
  only layer that imports `questionary`.
- `main.py` — CLI entry point, argparse, the `--list` non-interactive mode, and
  the `avd-cleaner` console script target (`main:main`).
- `conftest.py` — pytest fixtures: `build_avd` (writes a fake AVD on disk), the
  `avd_root` fixture, and `PromptController` (drives questionary headlessly).
- `tests/` — the pytest suite. `pyproject.toml` sets `testpaths = ["tests"]`.

## Load-bearing invariants (do not break)

- **The AVD definition is never deleted.** The definition (`config.ini`, base
  images, `data/`, `modem_simulator/`) is *not modelled as a `PartInfo` at all*,
  so it can never be selected. Only the three groups — `Overlays`, `Snapshots`,
  `Runtime markers` — are removable. A cleanup must therefore always leave
  `config.ini` behind. `tests/test_cleanup.py` pins this.
- **A running AVD is refused without an explicit confirm.** `running_avds()` takes
  the **union** of two independent signals (the live `qemu-system -avd <name>`
  process and `emulator -list-avd-running`); a miss in one must not let a live
  AVD be wiped. `step_confirm` gates it and `step_execute` re-checks it as a
  final guard.
- **questionary 2.1.1 is synchronous: use `.ask()`, never `.unsafe()`.** The old
  `.unsafe()` API does not exist in this version; `.ask()` returns the value
  directly (a `list` for `checkbox`, a `bool` for `confirm`, the chosen label for
  `select`) and `None` on Ctrl-C. The wizard raises `KeyboardInterrupt` on a
  `None` answer; `main.run()` maps that to exit code 130.
- **`human_size` is binary (1024-based), like `du -h`.** 1024³ bytes is `1.0G`,
  never `1.1G`. The `B` unit is integer (`512B`); all other units are one decimal
  (`1.0K`). `tests/test_human_size.py` pins the rounding.
- **Navigation preserves selection.** `step_select_avds` and `step_select_parts`
  pre-fill `initial_choice` from the user's prior selection, so a **Back** then
  **Continue** round-trip does not wipe the selection. `PromptController` answers
  are a *list served in order*; a callable answer is **sticky** (reused for every
  prompt of that type, so one `nav_continue_back()` drives unbounded menus).
- **The `── group ──` separators in step 2 are not selectable** — they are
  questionary `Separator` objects, which the pointer and the `a`/`i` bindings skip
  automatically. A "picked" separator therefore carries no key and is ignored by
  `label_to_key`.

## Commands

```sh
# Tests (no emulator, no real AVDs touched — everything is monkeypatched/fake):
./.venv/bin/python -m pytest            # full suite
./.venv/bin/python -m pytest -q

# Lint (unused imports/vars; the bar for this repo):
./.venv/bin/python -m pyflakes discovery.py cleanup.py wizard.py main.py conftest.py tests/*.py

# Run it:
./.venv/bin/python main.py --list       # non-interactive listing
./.venv/bin/python main.py              # interactive wizard (needs a TTY)
```

After any edit, re-run `pytest` **and** `pyflakes`; both must be clean. A green
`pytest` is not enough on its own — `pyflakes` catches the unused-variable class
that has bitten this repo (an `initial` computed but never passed to a prompt is a
real back-nav bug, not just a lint nit).

**The prompt layer is only exercised by a real TTY.** The test suite
monkeypatches questionary, so a kwarg questionary rejects at runtime (e.g. the
`use_shortcuts` flag that was removed in 2.x — it crashed `main.py` on first
launch) can never surface in `pytest`, and `--list` mode touches no prompt at all.
After changing any `questionary.*` call, smoke-test the real interactive run
(`./.venv/bin/python main.py`, ideally scripted through a pseudo-TTY) and check the
call against the installed library's signature — the version-pinned prompt bindings
are the source of truth, not memory. Two such crashes have shipped: a bare-list
`STYLE` (prompt_toolkit's `merge_styles` forwards it into the renderer, which then
chokes on its missing `invalidation_hash` — `style=` must be a `Style` object, and
every class name must match `^[a-z0-9.\s_-]*$`), and `select` choices passed as
`(label, value)` tuples (questionary 2.1.1's `Choice.build` accepts `str` / `Choice`
/ `dict` only — `{"name": ..., "value": ...}` — and the monkeypatched suite never
constructs a real `InquirerControl`, so the crash is invisible to it).

## Test conventions

- **Tests must never touch a real `~/.android/avd`.** Build fake AVDs with
  `build_avd(avd_root, ...)` under the `tmp_path`-backed `avd_root` fixture, and
  drive the wizard through the `prompts` fixture (`PromptController`).
- **Script prompts by *order*.** A run through the wizard fires prompts in a
  fixed sequence (step 1 → step 2 → navigate → …). When a test navigates Back,
  the same prompt type fires *twice*, so the queue must list both answers
  (e.g. `checkbox = [avd, parts, avd, parts]`). Under-specifying a queue raises
  `AssertionError` ("prompt queue exhausted") rather than silently mis-driving.
- **`human_size` expectations are binary** — compute them as
  `int(N * 1024**n)` and read the one-decimal result, don't hand-wave the math.
- **`running_avds` is patched, not real** — in `tests/test_discovery.py` it is
  monkeypatched so the running flag is deterministic. The wizard tests patch it on
  `discovery.running_avds` *before* the `Wizard` is constructed (the flag is
  captured at construction time via `discover`).
- **Assert the *effect*, not the transcript.** For a cleanup, assert the state
  files are gone and `config.ini` remains; for a refusal, assert the state file
  survived. Don't assert on printed text.

## Conventions

- Flat top-level module layout (no package dir); `conftest.py` at the repo root
  puts it on `sys.path` for pytest. Do not introduce a package without updating
  the console-script target (`main:main`) and `pyproject.toml`.
- One runtime dependency: `questionary`. Don't add another without updating
  `requirements.txt` and the README.
- `pyproject.toml` is the source of truth for the console script and pytest
  config; keep its `scripts` / `testpaths` in sync with reality.
