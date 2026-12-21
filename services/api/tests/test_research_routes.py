import pytest

from quantagent.research.validation import normalize_group_name, normalize_symbol


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("600036.ss", "600036.SS"),
        (" 000001.sz ", "000001.SZ"),
        ("513100", "513100"),
    ],
)
def test_normalize_symbol(raw, expected):
    assert normalize_symbol(raw) == expected


@pytest.mark.parametrize("raw", ["", "600036/SS", "600036 SS", "a" * 33])
def test_normalize_symbol_rejects_invalid_values(raw):
    with pytest.raises(ValueError):
        normalize_symbol(raw)


def test_normalize_group_name_collapses_whitespace():
    assert normalize_group_name("  稳健   银行  ") == "稳健 银行"


@pytest.mark.parametrize("raw", ["", " ", "a" * 65])
def test_normalize_group_name_rejects_invalid_values(raw):
    with pytest.raises(ValueError):
        normalize_group_name(raw)
