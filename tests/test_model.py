from discovery import AVD, PartInfo


def _part(key, *, group="Overlays", size=10, exists=True, removable=True):
    return PartInfo(key=key, label=key, group=group, path="/x/" + key,
                    size=size, exists=exists, removable=removable)


def test_selected_size_counts_only_existing_removable_keys():
    avd = AVD(name="Pixel8Pro", directory=object(), ini_path=object(), size=100,
              parts=[_part("a", size=40, exists=True),
                     _part("b", size=30, exists=True),
                     _part("c", size=20, exists=False)])
    # A non-existent part contributes 0 even if requested.
    assert avd.selected_size({"a", "b", "c"}) == 70
    assert avd.selected_size(set()) == 0


def test_selected_size_ignores_unknown_keys():
    avd = AVD(name="x", directory=object(), ini_path=object(), size=10,
              parts=[_part("a", size=10)])
    assert avd.selected_size({"a", "nope"}) == 10


def test_group_totals_only_removable_existing():
    avd = AVD(name="x", directory=object(), ini_path=object(), size=100,
              parts=[_part("o1", group="Overlays", size=10),
                     _part("o2", group="Overlays", size=5, exists=False),
                     _part("s1", group="Snapshots", size=8),
                     _part("r1", group="Runtime markers", size=2, removable=False)])
    totals = avd.group_totals()
    assert totals["Overlays"] == 10      # the absent o2 is skipped
    assert totals["Snapshots"] == 8
    assert "Runtime markers" not in totals  # non-removable is skipped


def test_part_keys_lists_removable_keys():
    avd = AVD(name="x", directory=object(), ini_path=object(), size=10,
              parts=[_part("a", removable=True),
                     _part("b", removable=False),
                     _part("c", removable=True)])
    assert avd.part_keys() == ["a", "c"]
