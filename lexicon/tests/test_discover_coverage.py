import csv
import io
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from discover_coverage import audit
from publish_suggestion_index import entries


def test_partial_coverage_and_new_language_are_distinct(tmp_path):
    keys = tmp_path / "keys"
    keys.mkdir()
    (keys / "en").write_text("saw\nwent\nzzzz\n")
    records = [
        ("en", "saw", {"glosses": ["a tool"]}),
        ("en", "saw", {"form_of": [{"word": "see"}]}),
        ("en", "went", {"form_of": [{"word": "go"}]}),
        ("xx", "New", {"glosses": ["a word"]}),
        ("xx", "typo", {"alt_of": [{"word": "type"}], "tags": ["misspelling"]}),
    ]
    lines = [json.dumps(dict(lang_code=lang, word=word, pos="verb", senses=[sense])).encode() + b"\n"
             for lang, word, sense in records]
    report = io.StringIO()
    additions = tmp_path / "added"
    audit(lines, keys, {"en", "xx", "yy"}, report, additions, tmp_path)
    rows = list(csv.DictReader(report.getvalue().splitlines()))
    assert [(row["language"], row["own_sense"], row["linked_form"], row["unknown"], row["additional_suggestions"])
            for row in rows] == [("en", "1", "1", "1", "0"), ("xx", "0", "0", "0", "1"),
                                 ("yy", "0", "0", "0", "0")]
    assert entries([("headword", additions / "xx.txt.gz")]) == {"new": ("New", None, False)}
