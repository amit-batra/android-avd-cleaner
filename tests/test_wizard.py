import pytest

import wizard as wizard_mod
from conftest import build_avd, nav_continue_back
from discovery import discover


def _run(avd_root, controller):
    avds = discover(avd_root)
    wizard_mod.Wizard(avds).run()
    return avds


# --- full happy path ------------------------------------------------------

def test_happy_path_cleans_selected_parts(avd_root, prompts):
    build_avd(avd_root, "Pixel8Pro",
              parts={"userdata-qemu.img.qcow2": 1024 * 1024, "snapshots": 512 * 1024},
              extra_files={"config.ini": 100, "userdata-qemu.img": 40})

    prompts.checkbox = [
        [wizard_mod.avd_label(discover(avd_root)[0])],                 # step 1: pick it
        [wizard_mod.part_label(discover(avd_root)[0], "userdata-qemu.img.qcow2"),
         wizard_mod.part_label(discover(avd_root)[0], "snapshots")],   # step 2: both state parts
    ]
    prompts.confirm = [True]   # step 3: proceed
    prompts.select = [nav_continue_back()]

    avds = _run(avd_root, prompts)
    avd = avds[0]
    # State parts gone...
    assert not (avd.directory / "userdata-qemu.img.qcow2").exists()
    assert not (avd.directory / "snapshots").exists()
    # ...definition preserved.
    assert (avd.directory / "config.ini").exists()
    assert (avd.directory / "userdata-qemu.img").exists()


# --- running AVD is refused without confirmation --------------------------

def test_running_avd_excluded_when_confirmation_declined(avd_root, prompts, monkeypatch):
    monkeypatch.setattr("discovery.running_avds", lambda: {"Pixel8Pro"})
    build_avd(avd_root, "Pixel8Pro", parts={"userdata-qemu.img.qcow2": 1024 * 1024},
              extra_files={"config.ini": 100})
    # Re-discover so the running flag is applied from the patched detector.
    # (step_select_avds already captured running at construction time, so we patch
    #  before building the Wizard; the Wizard is built inside _run, after the patch.)

    prompts.checkbox = [
        [wizard_mod.avd_label(discover(avd_root)[0])],
        [wizard_mod.part_label(discover(avd_root)[0], "userdata-qemu.img.qcow2")],
    ]
    prompts.confirm = [False, True]   # decline the restart confirm, then proceed
    prompts.select = [nav_continue_back()]

    avds = _run(avd_root, prompts)
    avd = avds[0]
    assert avd.running is True
    # Declined the forced-restart confirm -> the running AVD was excluded, so
    # nothing was deleted.
    assert (avd.directory / "userdata-qemu.img.qcow2").exists()
    assert (avd.directory / "config.ini").exists()


# --- no AVDs selected in step 1 short-circuits to execute ------------------

def test_no_avds_selected_does_nothing(avd_root, prompts):
    build_avd(avd_root, "Pixel8Pro", parts={"userdata-qemu.img.qcow2": 1024})
    prompts.checkbox = [[]]            # step 1: select nothing
    prompts.confirm = [True]
    prompts.select = [nav_continue_back()]
    avds = _run(avd_root, prompts)
    assert (avds[0].directory / "userdata-qemu.img.qcow2").exists()


# --- Ctrl-C in step 1 cancels the whole run and changes nothing -----------

def test_ctrlc_cancels_and_preserves_state(avd_root, prompts):
    build_avd(avd_root, "Pixel8Pro", parts={"userdata-qemu.img.qcow2": 1024})
    prompts.checkbox = [None]          # Ctrl-C in step 1
    with pytest.raises(KeyboardInterrupt):
        _run(avd_root, prompts)
    avds = discover(avd_root)
    assert (avds[0].directory / "userdata-qemu.img.qcow2").exists()


# --- back/forward navigation: a selection made after going Back survives ---

def test_back_then_forward_keeps_selection(avd_root, prompts):
    build_avd(avd_root, "Pixel8Pro",
              parts={"userdata-qemu.img.qcow2": 1024 * 1024},
              extra_files={"config.ini": 100})

    # Prompt order through the loop: step1, step2, (back) step1, step2 ->
    # checkbox: avd, parts, avd, parts.
    prompts.checkbox = [
        [wizard_mod.avd_label(discover(avd_root)[0])],                       # step 1 (1st pass)
        [wizard_mod.part_label(discover(avd_root)[0], "userdata-qemu.img.qcow2")],  # step 2
        [wizard_mod.avd_label(discover(avd_root)[0])],                       # step 1 (after Back)
        [wizard_mod.part_label(discover(avd_root)[0], "userdata-qemu.img.qcow2")],  # step 2
    ]
    prompts.confirm = [True]
    prompts.select = [
        "continue:2",   # step 1 -> step 2
        "back:1",       # step 2 -> back to step 1
        "continue:2",   # step 1 -> step 2
        "continue:3",   # step 2 -> step 3
        # step 3 proceeds -> step 4 executes; no further navigation prompt.
    ]

    _run(avd_root, prompts)
    avds = discover(avd_root)
    # The selection made before the Back was re-applied on the forward pass, so
    # the part is cleaned.
    assert not (avds[0].directory / "userdata-qemu.img.qcow2").exists()
    assert (avds[0].directory / "config.ini").exists()
