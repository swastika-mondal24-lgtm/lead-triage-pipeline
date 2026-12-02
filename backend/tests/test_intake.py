import pytest

from app.core.errors import ApiError
from app.services.intake import content_hash, is_actionable, normalize_source, parse_ingest_body


@pytest.mark.parametrize(
    "body, field",
    [
        (b"", None),                        # empty body
        (b"{not json", None),               # malformed JSON
        (b"[1, 2]", None),                  # JSON but not an object
        (b"{}", "raw_text"),                # missing
        (b'{"raw_text": null}', "raw_text"),
        (b'{"raw_text": 42}', "raw_text"),  # not a string
        (b'{"raw_text": ["a"]}', "raw_text"),
        (b'{"raw_text": "   "}', "raw_text"),  # only spaces
    ],
)
def test_bad_bodies_are_rejected_with_400(body, field):
    with pytest.raises(ApiError) as caught:
        parse_ingest_body(body)
    assert caught.value.status == 400
    assert caught.value.field == field


def test_valid_body_is_normalized():
    lead = parse_ingest_body(b'{"source": " EMAIL ", "raw_text": "  hello there team  "}')
    assert lead == {"source": "email", "raw_text": "hello there team", "external_id": None}


def test_unknown_source_is_kept_as_unknown():
    assert normalize_source("carrier pigeon") == "unknown"
    assert normalize_source(None) == "unknown"


def test_hash_ignores_case_and_spacing():
    assert content_hash("Hi  Team\nNeed a quote") == content_hash("hi team need a QUOTE")


def test_prefilter():
    assert not is_actionable("!!! 123 ???")
    assert is_actionable("Need a quote for logistics")