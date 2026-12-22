import gzip
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def test_sources_merge_on_normalized_spelling_and_only_the_wordlist_approves(tmp_path):
    from publish_suggestion_index import entries, snapshot
    wiki = tmp_path / "de.tsv"
    wiki.write_text("Straße\tL\t\tnoun\nhäuser\tF\tHaus\t\n")
    approved = tmp_path / "all-de.json"
    approved.write_text(json.dumps([{"headword": "Häuser", "zipf": 3.2}]))
    data = entries([("spelling", wiki), ("approved", approved)])
    lang, batch = gzip.decompress(snapshot("de", data)).decode().splitlines()
    assert lang == "de"
    assert json.loads(batch) == [["straße", "Straße", None, False], ["häuser", "Häuser", 3.2, True]]


def test_standard_evidence_survives_overlap_and_approval(tmp_path):
    from publish_suggestion_index import entries, snapshot

    files = []
    for code, text in [("nb", "ord\nbokmål\n"), ("nn", "ord\nnynorsk\n")]:
        path = tmp_path / f"no.{code}.txt.gz"
        path.write_bytes(gzip.compress(text.encode()))
        files.append(("headword", path))
    approved = tmp_path / "all-no.json"
    approved.write_text(json.dumps([{"headword": "Ord", "zipf": 3.2}]))
    files.append(("approved", approved))
    _, rows = gzip.decompress(snapshot("no", entries(files))).decode().splitlines()
    assert json.loads(rows) == [
        ["ord", "Ord", 3.2, True, ["nb", "nn"]],
        ["bokmål", "bokmål", None, False, ["nb"]],
        ["nynorsk", "nynorsk", None, False, ["nn"]],
    ]
