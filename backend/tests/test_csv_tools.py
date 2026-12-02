import pytest

from app.core.errors import ApiError
from app.services.csv_tools import parse_leads_csv, safe_cell, to_csv

GOOD = (b'\xef\xbb\xbfSource,RAW_TEXT,external_id,notes\n'
        b'email,"Hi, I\'m Aarav from Northstar (northstar.ai). aarav@northstar.ai",A1,x\n'
        b'\n'
        b'form,"BUY CHEAP FOLLOWERS NOW CLICK HERE!!!",,\n'
        b'dm,,A3,\n'
        b'dm,an unquoted, comma, breaks this row,,\n'
        b'pigeon,"needs help with billing, no email attached",A5,\n')


def test_good_and_bad_rows_are_separated():
    rows = parse_leads_csv(GOOD)
    assert [r["valid"] for r in rows] == [True, True, False, False, True]
    assert rows[0]["source"] == "email" and rows[0]["external_id"] == "A1"
    assert rows[2]["error"] == "raw_text is empty"
    assert "unquoted comma" in rows[3]["error"]
    assert rows[4]["source"] == "unknown"     # odd source is kept, not fatal
    assert rows[1]["row_number"] == 4          # blank line skipped, line numbers stay true


@pytest.mark.parametrize("data, code", [
    (b"", "empty_file"),
    (b"source,text\nemail,hello\n", "missing_columns"),
    (b"source,raw_text\n", "no_rows"),
    (b"source,raw_text\n" + b"email,hello there\n" * 101, "too_many_rows"),
])
def test_whole_file_errors(data, code):
    with pytest.raises(ApiError) as caught:
        parse_leads_csv(data)
    assert caught.value.code == code


def test_windows_excel_encoding_is_accepted():
    rows = parse_leads_csv("source,raw_text\nemail,Café owner wants a quote\n".encode("cp1252"))
    assert rows[0]["raw_text"] == "Café owner wants a quote"


@pytest.mark.parametrize("value, expected", [
    ("=HYPERLINK(\"http://x\")", "'=HYPERLINK(\"http://x\")"), ("+1 555", "'+1 555"),
    ("-5", "'-5"), ("@SUM(A1)", "'@SUM(A1)"), ("normal", "normal"), (None, ""),
])
def test_formula_injection_is_neutralised(value, expected):
    assert safe_cell(value) == expected


def test_to_csv_quotes_commas():
    assert to_csv(["a"], [["x, y"]]) == 'a\r\n"x, y"\r\n'