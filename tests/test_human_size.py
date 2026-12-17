from discovery import human_size


def test_zero_and_negative_read_as_zero():
    assert human_size(0) == "0B"
    assert human_size(-5) == "0B"


def test_bytes_unit_is_integer():
    assert human_size(512) == "512B"
    assert human_size(1023) == "1023B"


def test_kilobytes_uses_one_decimal():
    assert human_size(1024) == "1.0K"
    assert human_size(1536) == "1.5K"
    assert human_size(512 * 1024) == "512.0K"


def test_megabytes_and_rounding():
    assert human_size(1024 * 1024) == "1.0M"
    assert human_size(10 * 1024 * 1024) == "10.0M"
    # 1.5 MB -> "1.5M"; 2.25 MB (binary) -> "2.2M"
    assert human_size(int(1.5 * 1024 * 1024)) == "1.5M"
    assert human_size(int(2.25 * 1024 * 1024)) == "2.2M"


def test_gigabytes():
    assert human_size(1024 ** 3) == "1.0G"
    assert human_size(14 * 1024 ** 3) == "14.0G"


def test_mismatch_is_binary_not_decimal():
    # 1024 * 1024 * 1024 bytes must be 1.0G (binary), not 1.1G (decimal).
    assert human_size(1024 ** 3) == "1.0G"
    assert human_size(5 * 1024 ** 3) == "5.0G"
