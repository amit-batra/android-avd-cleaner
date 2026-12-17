from conftest import build_avd

import discovery


def test_discover_reads_target_and_parts(avd_root, monkeypatch):
    monkeypatch.setattr(discovery, "running_avds", lambda: set())
    build_avd(avd_root, "Pixel8Pro", target="android-37.2",
              parts={"userdata-qemu.img.qcow2": 2048, "snapshots": 512},
              extra_files={"config.ini": 100})

    avds = discovery.discover(avd_root)
    assert [a.name for a in avds] == ["Pixel8Pro"]
    avd = avds[0]
    assert avd.target == "android-37.2"          # from the .ini
    assert avd.running is False

    by_key = {p.key: p for p in avd.parts}
    assert by_key["userdata-qemu.img.qcow2"].exists is True
    assert by_key["userdata-qemu.img.qcow2"].size == 2048
    assert by_key["snapshots"].group == "Snapshots"
    # A runtime marker we did not create must be reported absent.
    assert by_key["bootcompleted.ini"].exists is False
    assert by_key["bootcompleted.ini"].size == 0


def test_discover_ignores_ini_without_matching_dir(avd_root, monkeypatch):
    monkeypatch.setattr(discovery, "running_avds", lambda: set())
    # A lone .ini with no .avd directory must not produce an AVD.
    (avd_root / "Ghost.ini").write_text("target=android-37\n")
    assert discovery.discover(avd_root) == []


def test_running_flag_comes_from_running_avds(avd_root, monkeypatch):
    monkeypatch.setattr(discovery, "running_avds", lambda: {"Pixel8Pro"})
    build_avd(avd_root, "Pixel8Pro")
    [avd] = discovery.discover(avd_root)
    assert avd.running is True
