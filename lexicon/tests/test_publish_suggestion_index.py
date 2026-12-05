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
