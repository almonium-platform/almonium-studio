"""A word a reader waits for is written, derived and published at once; the service is told only when the word
cannot be written, and a word something got in the way of is left for it to hand out again."""
import hashlib
import hmac
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import answer_wanted  # noqa: E402

WANTED = {"id": "0197-wanted", "language": "en", "word": "doomscroll"}
PUBLICATION = {"writer": "cc-x-v4", "entry": {"headword": "doomscroll", "lexemes": [{"lemma": "doomscroll"}]}, "meta": {}, "zipf": 1.5}


@pytest.fixture
def told(monkeypatch):
    """What the service was told, and a writer and a publisher that only remember being called."""
    monkeypatch.setattr(answer_wanted, "post", lambda *args, **kwargs: {"recorded": True})
    calls = {"deferred": [], "refused": [], "written": [], "published": []}
    monkeypatch.setattr(answer_wanted, "defer", lambda backend, secret, wanted_id, reason: calls["deferred"].append((wanted_id, reason)))
    monkeypatch.setattr(answer_wanted, "refuse", lambda backend, secret, wanted_id, reason: calls["refused"].append((wanted_id, reason)))
    monkeypatch.setattr(answer_wanted, "publish", lambda backend, secret, publication: calls["published"].append(publication))
    return calls


def answered(monkeypatch, told, derived, said="cc-x-v4 en doomscroll 1 lexemes"):
    """Answer the wanted word with a writer that says `said`; `derived` is what derive gives, call after call."""
    gives = iter(derived)

    def derive(lang, word):
        given = next(gives)
        if isinstance(given, Exception):
            raise given
        return given

    def write(lang, word, model, effort):
        told["written"].append((lang, word, model, effort))
        return said

    monkeypatch.setattr(answer_wanted, "derive", derive)
    monkeypatch.setattr(answer_wanted, "write", write)
    return answer_wanted.answer("http://dictionary", "secret", WANTED, "claude-opus-5-5", "high")


def test_a_wanted_word_is_written_and_published(monkeypatch, told):
    line = answered(monkeypatch, told, [None, PUBLICATION])

    assert told["written"] == [("en", "doomscroll", "claude-opus-5-5", "high")]
    assert told["published"] == [PUBLICATION] and told["refused"] == []
    assert line.startswith("en doomscroll: published, 1 lexemes")


def test_a_word_written_before_and_never_published_is_not_bought_again(monkeypatch, told):
    answered(monkeypatch, told, [PUBLICATION])

    assert told["written"] == [] and told["published"] == [PUBLICATION]


def test_a_word_the_gate_stops_is_refused_to_the_service(monkeypatch, told):
    line = answered(monkeypatch, told, [None, None], said="gated")

    assert told["published"] == []
    assert told["refused"] == [("0197-wanted", "the writers' gate stops it: Wiktionary does not have it as a word of its own")]
    assert "not written" in line


def test_a_refusal_of_the_writer_is_told_and_a_broken_entry_is_left(monkeypatch, told):
    answered(monkeypatch, told, [None, answer_wanted.Refused("the writer answered that this is not a word to write an entry for")])
    assert [reason for _, reason in told["refused"]] == ["the writer answered that this is not a word to write an entry for"]

    line = answered(monkeypatch, told, [answer_wanted.Later("the written entry is broken and waits for the mender")])
    assert told["deferred"] == [(WANTED["id"], "the written entry is broken and waits for the mender")]
    assert len(told["refused"]) == 1 and told["published"] == []
    assert line == "en doomscroll: left for another try: the written entry is broken and waits for the mender"


def test_a_writer_that_wrote_nothing_leaves_the_word_for_another_try(monkeypatch, told):
    line = answered(monkeypatch, told, [None, None], said="held at doomscroll ('the account is paused'); waiting ten minutes")

    assert told["refused"] == [] and told["published"] == []
    assert line.startswith("en doomscroll: left for another try: the writer wrote no entry")


def test_a_word_no_file_can_be_named_after_is_refused_unwritten(monkeypatch, told):
    monkeypatch.setattr(answer_wanted, "derive", lambda lang, word: pytest.fail("not derived"))
    answer_wanted.answer("http://dictionary", "secret", {**WANTED, "word": "..\\etc"}, "m", "high")

    assert told["refused"] == [("0197-wanted", "not a word an entry file can be named after")]
    assert not answer_wanted.fit_for_a_file("../etc") and answer_wanted.fit_for_a_file("o'clock") and answer_wanted.fit_for_a_file("flânerie")
    # a slash is written apart in the file's name, so a word with one is a word like any other
    assert answer_wanted.fit_for_a_file("km/h") and answer_wanted.fit_for_a_file("and/or")


def test_a_word_with_a_slash_is_found_in_the_file_named_without_one(tmp_path, monkeypatch):
    monkeypatch.setattr(answer_wanted, "OUT", tmp_path)
    folder = tmp_path / "cc-first-v4" / "en"
    folder.mkdir(parents=True)
    (folder / "km%2Fh.json").write_text(json.dumps({"headword": "km/h", "lexemes": [{"lemma": "km/h"}]}))
    (folder / "km%2Fh.meta.json").write_text(json.dumps({"model": "m"}))

    entry, meta, path = answer_wanted.written("en", "km/h")

    assert entry["headword"] == "km/h" and meta == {"model": "m", "writer": "cc-first-v4"} and path.name == "km%2Fh.json"
    assert not (tmp_path / "cc-first-v4" / "en" / "km").exists()


def test_an_abbreviation_asked_for_without_its_point_is_written_as_the_writer_says_it_is_written(monkeypatch, told):
    assert answer_wanted.written_as("attn", "abbreviation, written attn.") == "attn."
    assert answer_wanted.written_as("vllt", "abbreviation, written vllt. (short for vielleicht)") == "vllt."
    assert answer_wanted.written_as("zb", 'abbreviation, written "z. B."') == "z. B."
    assert answer_wanted.written_as("usa", "abbreviation, written USA") == "USA"
    # another word, the same spelling, a refusal that names no spelling, a misspelling: nothing to write instead
    for word, reject in (("attn", "abbreviation, written attention"), ("attn.", "abbreviation, written attn."),
                         ("recieve", "misspelling of receive"), ("thier", "misspelling, written their"), ("x", None)):
        assert answer_wanted.written_as(word, reject) is None, (word, reject)

    asked = []

    def derive(lang, word):
        asked.append(word)
        if word == "doomscroll":
            raise answer_wanted.WrittenAs("doomscroll.")
        return {**PUBLICATION, "entry": {"headword": word, "lexemes": [{"lemma": word}]}}

    monkeypatch.setattr(answer_wanted, "derive", derive)
    monkeypatch.setattr(answer_wanted, "write", lambda *args: pytest.fail("both were written already"))
    line = answer_wanted.answer("http://dictionary", "secret", WANTED, "m", "high")

    assert asked == ["doomscroll", "doomscroll."] and [p["entry"]["headword"] for p in told["published"]] == ["doomscroll."]
    assert told["refused"] == [("0197-wanted", "the writer answered that it is written doomscroll.: that entry is published")]
    assert line.startswith("en doomscroll: published as doomscroll.")

    # a spelling that is itself sent on is not followed a second time
    told["published"].clear(), told["refused"].clear()
    monkeypatch.setattr(answer_wanted, "derive", lambda lang, word: (_ for _ in ()).throw(answer_wanted.WrittenAs(word + ".")))
    assert "not written" in answer_wanted.answer("http://dictionary", "secret", WANTED, "m", "high")
    assert told["published"] == [] and len(told["refused"]) == 1


def test_a_shortening_a_reader_asked_for_is_written_past_the_gate(monkeypatch):
    """Wiktionary's index has one name for an abbreviation and a misspelling, and the gate stops both. The service
    hands such a word out only when a reader asked for its entry, so the writer is the one to say which it is."""
    import collections

    import claude_code_writer
    import lemma_gate

    Verdict = collections.namedtuple("Verdict", "action reason")
    reasons = {"thx": "abbreviation or misspelling", "doomscroll": "lemma", "walked": "inflected form"}
    monkeypatch.setattr(lemma_gate, "verdict", lambda lang, word: Verdict("x", reasons[word]))
    assert answer_wanted.row("en", "thx")["shortening"] is True
    assert "shortening" not in answer_wanted.row("en", "doomscroll") and "shortening" not in answer_wanted.row("en", "walked")

    asked = []
    monkeypatch.setattr(lemma_gate, "stop", lambda lang, row, writer, enabled=True: asked.append((row["headword"], enabled)) or True)
    monkeypatch.setattr(claude_code_writer, "OUT", Path("/nonexistent-for-the-test"))
    monkeypatch.setattr(Path, "mkdir", lambda *args, **kwargs: None)
    monkeypatch.setattr(claude_code_writer, "spoken_for", lambda lang, headword: False)
    for word in ("thx", "walked"):
        claude_code_writer.write_one("m", "high", "en", "system", answer_wanted.row("en", word))
    assert asked == [("thx", False), ("walked", claude_code_writer.GATE)]


def test_the_preferred_writers_entry_is_the_words_unless_it_is_a_refusal(tmp_path, monkeypatch):
    import prompting

    monkeypatch.setattr(answer_wanted, "OUT", tmp_path)
    monkeypatch.setattr(prompting, "writer_rank", lambda name: 0 if name == "cc-first-v4" else 1)
    for writer, lexemes in (("cc-first-v4", []), ("cc-second-v4", [{"lemma": "doomscroll"}])):
        folder = tmp_path / writer / "en"
        folder.mkdir(parents=True)
        (folder / "doomscroll.json").write_text(json.dumps({"headword": "doomscroll", "lexemes": lexemes}))
        (folder / "doomscroll.meta.json").write_text(json.dumps({"model": writer}))
    (tmp_path / "cc-first-v4" / "en" / "broken.json").write_text('{"error": "no answer"}')

    entry, meta, path = answer_wanted.written("en", "doomscroll")

    assert entry["lexemes"] and meta == {"model": "cc-second-v4", "writer": "cc-second-v4"} and path.parent.parent.name == "cc-second-v4"
    assert answer_wanted.written("en", "broken") is None and answer_wanted.written("en", "unwritten") is None


def test_a_call_to_the_service_is_signed_like_a_publication(monkeypatch):
    sent = {}

    class Answer:
        status_code = 200

        def json(self):
            return {"words": [WANTED]}

    def post(url, data, headers, timeout):
        sent.update(url=url, data=data, headers=headers)
        return Answer()

    monkeypatch.setattr(answer_wanted.requests, "post", post)

    assert answer_wanted.take("http://dictionary/v1/", "secret") == [WANTED]
    assert sent["url"] == "http://dictionary/v1/internal/lexicon/wanted/take" and sent["data"] == b'{"limit":1}'
    stamp = sent["headers"]["X-Almonium-Studio-Timestamp"]
    assert sent["headers"]["X-Almonium-Studio-Signature"] == hmac.new(b"secret", f"{stamp}.".encode() + sent["data"], hashlib.sha256).hexdigest()


def test_the_wait_for_the_next_word_is_held_open_by_the_service_and_takes_nothing(monkeypatch):
    sent = {}

    class Answer:
        status_code = 200

        def json(self):
            return {"waiting": True}

    monkeypatch.setattr(answer_wanted.requests, "post", lambda url, data, headers, timeout: sent.update(url=url, data=data, timeout=timeout) or Answer())

    assert answer_wanted.wait_for_one("http://dictionary/v1", "secret") is True
    assert sent["url"].endswith("/internal/lexicon/wanted/wait") and json.loads(sent["data"]) == {"hold": 25}
    assert sent["timeout"] > answer_wanted.HOLD  # the request outlives the hold, or every quiet half minute would read as a failure


def test_the_writer_is_loaded_once_and_its_call_is_not_waited_out(monkeypatch):
    import types

    import lemma_gate
    import prompting
    import review_v4

    loaded, calls = [], []

    def write_one(model, effort, lang, system, row):
        calls.append((model, effort, lang, system, row["headword"], row["set"]))
        if row["headword"] == "held":
            raise review_v4.Wall("Claude is off")
        return "1 lexemes"

    writer = types.SimpleNamespace(LIVE=False, write_one=write_one)
    monkeypatch.setitem(sys.modules, "claude_code_writer", writer)
    monkeypatch.setattr(answer_wanted, "_writer", {"systems": {}})
    monkeypatch.setattr(lemma_gate, "require", loaded.append)
    monkeypatch.setattr(lemma_gate, "covered", lambda lang, headword: [])
    monkeypatch.setattr(prompting, "system_prompt", lambda lang: f"rules for {lang}")
    monkeypatch.setattr(answer_wanted, "row", lambda lang, word: {"headword": word, "zipf": 1.0, "set": "wanted"})

    assert answer_wanted.write("en", "doomscroll", "claude-opus-5-5", "high") == "1 lexemes"
    assert answer_wanted.write("en", "flummox", "claude-opus-5-5", "high") == "1 lexemes"
    assert answer_wanted.write("de", "Fernweh", "claude-opus-5-5", "high") == "1 lexemes"
    assert answer_wanted.write("en", "lollygag", "claude-opus-5-5", "high") == "1 lexemes"

    assert writer.LIVE
    assert loaded == [["en"], ["de"]]  # a language's tables are read once and stay, whatever language comes between
    assert calls[0] == ("claude-opus-5-5", "high", "en", "rules for en", "doomscroll", "wanted")
    with pytest.raises(answer_wanted.Later, match="the gateway holds the call: Claude is off"):
        answer_wanted.write("de", "held", "claude-opus-5-5", "high")


def test_words_are_written_side_by_side_and_no_more_are_taken_than_there_are_places():
    import threading

    together = threading.Barrier(2, timeout=5)  # both answers must be in hand at once, or this breaks
    asked, done = [], []

    def take_some(free):
        asked.append(free)
        return [{"id": "a", "language": "en", "word": "lollygag"}, {"id": "b", "language": "en", "word": "flummox"}][:free]

    def answer_one(wanted):
        together.wait()
        done.append(wanted["word"])

    answer_wanted.serve(take_some, answer_one, parallel=2, once=True)

    assert asked == [2] and sorted(done) == ["flummox", "lollygag"]


def test_a_service_that_is_away_is_asked_again_and_the_wait_grows():
    pauses, calls = [], []

    def take_some(free):
        calls.append(free)
        if len(calls) <= 2:
            raise answer_wanted.requests.ConnectionError("cut by a rollout")
        raise KeyboardInterrupt  # the test's way out of a loop that otherwise never ends

    with pytest.raises(KeyboardInterrupt):
        answer_wanted.serve(take_some, lambda wanted: None, parallel=3, pause=pauses.append)

    assert calls == [3, 3, 3] and pauses == [2, 4]


def test_with_nothing_to_take_the_wait_is_held_and_the_word_is_taken_by_a_request_of_its_own():
    said, done = [], []

    def take_some(free):
        said.append("take")
        if said.count("take") == 2:
            return [{"id": "a", "language": "en", "word": "lollygag"}]
        if said.count("take") == 3:
            raise KeyboardInterrupt  # the test's way out of a loop that otherwise never ends
        return []

    with pytest.raises(KeyboardInterrupt):
        answer_wanted.serve(take_some, lambda wanted: done.append(wanted["word"]), parallel=1, wait_for_some=lambda: said.append("wait"))

    assert said == ["take", "wait", "take", "take"] and done == ["lollygag"]


def test_a_service_that_does_not_hold_the_wait_is_not_asked_without_pause():
    pauses, takes = [], []

    def take_some(free):
        takes.append(free)
        if len(takes) == 4:
            raise KeyboardInterrupt
        return []

    with pytest.raises(KeyboardInterrupt):
        answer_wanted.serve(take_some, lambda wanted: None, parallel=1, pause=pauses.append)

    assert pauses == [2, 2]  # the first quick answer may be a word that came between the two requests; after it, a pause
