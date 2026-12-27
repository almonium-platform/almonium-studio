"""An explicit book pass never starts the writer's whole list or confuses a form with a name."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import book_list
import claude_code_writer
import edition_writer
import lemma_gate
import seat_writer


@pytest.mark.parametrize("writer", ["claude", "seat"])
def test_one_book_gets_both_prompts_and_reports_the_real_outcome(monkeypatch, tmp_path, writer):
    table = {"Kansas": ("FN", ("Kansa",)), "Dorothy": ("N", ()), "Oz": ("N", ()),
             "winked": ("F", ("wink",)), "wink": ("L", ())}
    monkeypatch.setattr(lemma_gate, "load", lambda lang: table)
    monkeypatch.setattr(lemma_gate, "kinds", lambda lang: {})
    monkeypatch.setattr(lemma_gate, "covered", lambda lang, word: [])
    monkeypatch.setattr(lemma_gate, "require", lambda langs: None)
    monkeypatch.setattr(lemma_gate, "_names", False)
    shelf = book_list.Shelf("en", {"kansa", "oz"})
    monkeypatch.setattr(book_list, "Shelf", lambda lang: shelf)
    reports = []
    def studio(run_id, result=None):
        assert run_id == 42
        if result:
            reports.append(result)
        return dict(active=True, language="en", names=True, words=True,
                    spellings={w:[3,1,1] for w in ("Kansas", "Dorothy", "Oz", "winked")})
    monkeypatch.setattr(edition_writer, "studio", studio)
    calls = []
    def write(system, row, folder):
        word = row["headword"]
        calls.append((word, "Include PROPN" in system, lemma_gate._names))
        folder.mkdir(parents=True, exist_ok=True)
        if word == "wink":
            return "error"
        answer = {"reject": "unknown"} if word == "Dorothy" else {"lexemes": [{}]}
        (folder / f"{word}.json").write_text(json.dumps(answer))
        return "written"
    args = ["writer", "--book-run", "42", "--workers", "1", "--langs", "en", "--headwords", "books"]
    if writer == "claude":
        mod = claude_code_writer
        monkeypatch.setattr(mod, "DIRECT", False)
        monkeypatch.setattr(mod, "write_one", lambda m,e,l,s,r,*a: write(s,r,tmp_path/f"cc-{m}{mod.WRITER_SUFFIX}"/l))
    else:
        mod = seat_writer
        args.extend(["--seat","agy:test:high","--for-dictionary","--out","review-test"])
        monkeypatch.setattr(mod, "write_one", lambda a,l,s,r: write(s,r,tmp_path/a.out/l))
    monkeypatch.setattr(mod, "OUT", tmp_path)
    monkeypatch.setattr(sys, "argv", args)
    mod.main()
    assert calls == [("Dorothy", True, True), ("Kansas", True, True), ("wink", False, False)]
    assert reports == [{"candidates": 3, "failed": 1, "refused": 1}]


def test_stale_request_never_falls_through_to_the_whole_list(monkeypatch, tmp_path):
    monkeypatch.setattr(edition_writer, "studio", lambda run_id: {"active": False})
    edition_writer.run(1, "en", 1, tmp_path, lambda *args: pytest.fail("No call for stale work"))
