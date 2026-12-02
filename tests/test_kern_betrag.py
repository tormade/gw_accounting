import pytest

from getraenkeladen_tool.kern.regeln.betrag import parse_euro_cents, parse_euro_cents_or_zero


@pytest.mark.parametrize(
    ("text", "cents"),
    [
        ("12,99", 1299),
        ("12.99", 1299),
        ("12,9", 1290),
        ("12", 1200),
        (" 12 ", 1200),
        ("0,50", 50),
        (",50", 50),
        ("12,99 EUR", 1299),
        ("12,99 €", 1299),
        ("12,99EUR", 1299),
        ("1.234,56", 123456),
        ("1,234.56", 123456),
        ("1.234", 123400),
        ("", 0),
        (None, 0),
        ("   ", 0),
    ],
)
def test_parse_euro_cents_valid(text, cents):
    assert parse_euro_cents(text) == cents


@pytest.mark.parametrize("text", ["abc", "12,999", "1.2.3", "12,99,1", "-3,10", "12 Kisten"])
def test_parse_euro_cents_invalid(text):
    with pytest.raises(ValueError):
        parse_euro_cents(text)


def test_or_zero_variant_swallows_invalid_input():
    assert parse_euro_cents_or_zero("abc") == 0
    assert parse_euro_cents_or_zero("3,30") == 330
