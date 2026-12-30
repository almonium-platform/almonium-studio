import gzip
import hashlib
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from publish_classifications import batches  # noqa: E402


def test_export_checks_provenance_skips_ambiguous_ids_and_keeps_empty_decisions(tmp_path):
    path = tmp_path / "decisions.jsonl.gz"
    with gzip.open(path, "wt") as out:
        for key in ["a", "b", "c"]:
            print(json.dumps(dict(sense_id=key, input_sha256="sha", topics=[], functions=[])), file=out)
    manifest = dict(pending=0, decisions_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                    classifier_sha="classifier", taxonomies={"topic": [2, "t"], "function": [1, "f"]},
                    conflicting_ids=["b"])
    (tmp_path / "manifest.json").write_text(json.dumps(manifest))
    one, two = batches(tmp_path, size=1)
    assert one["topic"] == {"version": 2, "sha": "t"}
    assert one["rows"] == [dict(key="a", sha="sha", topics=[], functions=[])]
    assert two["rows"][0]["key"] == "c"
    path.write_bytes(b"changed")
    with pytest.raises(ValueError):
        list(batches(tmp_path))
