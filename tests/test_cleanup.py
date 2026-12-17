import shutil

from conftest import build_avd
import cleanup
from discovery import discover


def _one_avd(root, name, **kw):
    build_avd(root, name, **kw)
    return discover(root)[0]


def test_perform_deletes_selected_parts_and_keeps_definition(avd_root):
    avd = _one_avd(avd_root, "Pixel8Pro",
                   parts={"userdata-qemu.img.qcow2": 1024, "snapshots": 512},
                   extra_files={"config.ini": 100, "userdata-qemu.img": 40})

    results = cleanup.perform([avd], {"Pixel8Pro": {"userdata-qemu.img.qcow2", "snapshots"}})

    assert len(results) == 1
    r = results[0]
    assert r.removed == ["snapshots/", "userdata-qemu.img.qcow2"]  # sorted order
    assert r.freed == 1536
    assert r.errors == []
    # State parts gone, definition (config.ini + base image) intact.
    assert not (avd.directory / "userdata-qemu.img.qcow2").exists()
    assert not (avd.directory / "snapshots").exists()
    assert (avd.directory / "config.ini").exists()
    assert (avd.directory / "userdata-qemu.img").exists()
    # before/after bracket the freed amount.
    assert r.before - r.after == 1536


def test_perform_tolerates_parts_that_vanished_before_deletion(avd_root, monkeypatch):
    avd = _one_avd(avd_root, "Pixel8Pro",
                   parts={"userdata-qemu.img.qcow2": 1024})
    # Simulate a race: the file disappears between the snapshot and perform().
    monkeypatch.setattr("os.path.lexists", lambda p: False)
    results = cleanup.perform([avd], {"Pixel8Pro": {"userdata-qemu.img.qcow2"}})
    # Tolerated as a no-op: no error, nothing removed.
    assert results[0].errors == []
    assert results[0].removed == []
    assert results[0].freed == 0
    # The real file is still on disk because the deletion was skipped.
    assert (avd.directory / "userdata-qemu.img.qcow2").exists()


def test_perform_records_oserror_as_partial(avd_root, monkeypatch):
    avd = _one_avd(avd_root, "Pixel8Pro",
                   parts={"snapshots": 512, "userdata-qemu.img.qcow2": 1024})

    def boom(*a, **k):
        raise OSError("simulated")
    monkeypatch.setattr(shutil, "rmtree", boom)
    results = cleanup.perform([avd], {"Pixel8Pro": {"snapshots"}})
    # A directory that fails to delete is reported as an error and not counted
    # as removed -- it is not swallowed silently.
    assert results[0].errors
    assert "snapshots/" not in results[0].removed
    assert results[0].freed == 0


def test_perform_skips_avds_with_no_selection(avd_root):
    avd = _one_avd(avd_root, "Pixel8Pro", parts={"userdata-qemu.img.qcow2": 1024})
    results = cleanup.perform([avd], {"Pixel8Pro": set()})
    assert results == []
