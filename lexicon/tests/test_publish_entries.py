"""What a backend took before, unchanged since, is not sent to it again."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import publish_entries  # noqa: E402


def publication(definition, built_at="2026-12-03T10:00:00+00:00"):
    entry = {"headword": "lead", "lexemes": [{"senses": [{"definition": definition}]}]}
    return {"writer": "cc-x-v4", "entry": entry, "meta": {"model": "x"}, "built_at": built_at, "zipf": 4.5}


def test_the_fingerprint_follows_the_entry_and_not_the_date_of_its_file():
    assert publish_entries.fingerprint(publication("to guide")) == publish_entries.fingerprint(
        publication("to guide", built_at="2027-01-01T00:00:00+00:00")
    )
    assert publish_entries.fingerprint(publication("to guide")) != publish_entries.fingerprint(publication("a metal"))


def test_only_what_changed_is_owed_and_everything_is_without_the_flag():
    lead, sign = Path("out/lexicon-s4/en/lead.json"), Path("out/lexicon-s4/en/sign.json")
    items = [(lead, publication("to guide")), (sign, publication("a mark"))]
    taken = {"en/lead": publish_entries.fingerprint(publication("to guide")), "en/sign": "an older fingerprint"}

    owed = list(publish_entries.to_send(items, taken, True))
    assert [key for _, _, key, _ in owed] == ["en/sign"]
    assert publish_entries.to_send.skipped == 1

    assert len(list(publish_entries.to_send(items, taken, False))) == 2


def test_each_backend_has_its_own_memory(tmp_path, monkeypatch):
    monkeypatch.setattr(publish_entries, "PUBLISHED", tmp_path / "_published")
    publish_entries.remember("https://staging.api.almonium.com/v1", {"en/lead": "a"})

    assert publish_entries.remembered("https://staging.api.almonium.com/v1") == {"en/lead": "a"}
    assert publish_entries.remembered("https://api.almonium.com/v1") == {}
    assert publish_entries.remembered_path("https://api.almonium.com/v1").name == "api-almonium-com-v1.json"


def test_a_clean_file_not_written_since_the_backend_took_it_is_not_read(tmp_path, monkeypatch):
    monkeypatch.setattr(publish_entries, "OUT", tmp_path)
    monkeypatch.setattr(publish_entries, "CLEAN", tmp_path / "lexicon-s4")
    folder = tmp_path / "lexicon-s4" / "en"
    folder.mkdir(parents=True)
    for word in ("lead", "sign"):
        (folder / f"{word}.json").write_text('{"headword": "%s", "source": {"writer": "cc-x-v4"}, "lexemes": []}' % word)

    read = [path.stem for path, _ in publish_entries.publications(["en"], 0, untouched=lambda path: path.stem == "lead")]

    assert read == ["sign"] and publish_entries.publications.unread == 1


def test_an_entry_read_and_found_the_same_is_told_so_that_it_is_not_read_next_time():
    lead = Path("out/lexicon-s4/en/lead.json")
    taken, same = {"en/lead": publish_entries.fingerprint(publication("to guide"))}, []

    assert list(publish_entries.to_send([(lead, publication("to guide"))], taken, True, same=lambda path, key: same.append(key))) == []
    assert same == ["en/lead"]


def test_publication_uses_the_relations_source_senses_and_falls_back_on_ambiguity(tmp_path):
    import json
    from relation_targets import resolve

    def word(lemma, key, number, definitions):
        return {"id": key, "lemma": lemma, "homograph": number, "pos": "NOUN",
                "senses": [{"definition": d} for d in definitions]}
    candidates = [word("crane", "bird", 1, ["a bird with long legs"]),
                  word("crane", "machine", 2, ["equipment lifting freight in a dockyard"])]
    source = word("terminal", "source", 1, ["equipment lifting freight in a dockyard", "a bird with long legs"])
    relation = {"type": "derived_from", "pos": "NOUN", "lemma": "crane", "senses": [1]}
    source["relations"] = [relation]
    entry = {"language": "en", "headword": "terminal", "lexemes": [source]}
    assert resolve(entry, tmp_path) == {"crane": None}
    (tmp_path / "crane.json").write_text(json.dumps({"lexemes": candidates}))
    assert resolve(entry, tmp_path)["crane"]
    assert relation.pop("target") == {"id": "machine", "homograph": 2}
    relation.update(type="confusable", why="often spelled alike")
    resolve(entry, tmp_path)
    assert "target" not in relation
    relation.update(type="derived_from", senses=[2])
    source["senses"][1]["definition"] = "an unrelated place"
    resolve(entry, tmp_path)
    assert "target" not in relation


def test_default_publishers_visit_every_target_language(monkeypatch, tmp_path):
    import pytest
    import prompting
    import publish_spellings

    visited = []
    monkeypatch.setattr(sys, "argv", ["publish_entries.py", "--backend", "https://example.test"])
    monkeypatch.setattr(publish_entries, "publisher_secret", lambda: "fixture")
    monkeypatch.setattr(publish_entries, "PUBLISHED", tmp_path)
    monkeypatch.setattr(publish_entries, "publications", lambda langs, *args: visited.extend(langs) or [])
    with pytest.raises(SystemExit) as stop:
        publish_entries.main()
    assert stop.value.code == 0
    assert visited == list(prompting.TARGET_LANGUAGES)

    visited.clear()
    monkeypatch.setattr(sys, "argv", ["publish_spellings.py", "--backend", "https://example.test", "--dry-run"])
    monkeypatch.setattr(publish_spellings.lemma_gate, "require", lambda langs: None)
    monkeypatch.setattr(publish_spellings, "rows", lambda lang: visited.append(lang) or [])
    publish_spellings.main()
    assert visited == list(prompting.TARGET_LANGUAGES)


def test_a_slow_service_does_not_queue_the_whole_dictionary():
    from concurrent.futures import ThreadPoolExecutor

    processed = []
    def batches():
        for i in range(20):
            assert i - len(processed) < 4
            yield i

    with ThreadPoolExecutor(max_workers=2) as pool:
        publish_entries.dispatch(pool, processed.append, batches(), 2)
    assert sorted(processed) == list(range(20))


def test_a_pass_that_is_cut_off_has_written_down_what_the_backend_took(tmp_path, monkeypatch):
    """The unit's three hours ended a pass of 58,000 changed entries on 24 December 2026, and since what was
    taken was written only at the end, the next pass sent every one of them again."""
    import json

    monkeypatch.setattr(publish_entries, "OUT", tmp_path)
    monkeypatch.setattr(publish_entries, "CLEAN", tmp_path / "lexicon-s4")
    monkeypatch.setattr(publish_entries, "PUBLISHED", tmp_path / "lexicon-s4" / "_published")
    monkeypatch.setattr(publish_entries, "publisher_secret", lambda: "secret")
    folder = tmp_path / "lexicon-s4" / "en"
    folder.mkdir(parents=True)
    for word in ("lead", "sign", "wind"):
        entry = {"headword": word, "source": {"writer": "cc-x-v4"}, "lexemes": [{"lemma": word, "pos": "NOUN", "homograph": 1, "senses": [{"definition": f"what {word} means"}]}]}
        (folder / f"{word}.json").write_text(json.dumps(entry), encoding="utf-8")
    sent = []

    def send(backend, token, batch):
        if sent:  # the second batch: the pass is stopped while it waits for the answer
            raise SystemExit(143)
        sent.append([item[2] for item in batch])
        return [{"accepted": True} for _ in batch]

    monkeypatch.setattr(publish_entries, "send", send)
    monkeypatch.setattr(sys, "argv", ["publish_entries.py", "--backend", "https://dictionary.test/v1", "--langs", "en", "--batch", "2", "--workers", "1", "--changed-only"])
    try:
        publish_entries.main()
    except SystemExit as stop:
        assert stop.code == 143
    assert sent == [["en/lead", "en/sign"]]
    assert sorted(publish_entries.remembered("https://dictionary.test/v1")) == ["en/lead", "en/sign"]

    # the next pass sends only what the first had not: the third word
    again = []
    monkeypatch.setattr(publish_entries, "send", lambda backend, token, batch: again.append([item[2] for item in batch]) or [{"accepted": True} for _ in batch])
    try:
        publish_entries.main()
    except SystemExit as end:
        assert end.code == 0
    assert again == [["en/wind"]]
    assert sorted(publish_entries.remembered("https://dictionary.test/v1")) == ["en/lead", "en/sign", "en/wind"]


def test_the_lookup_audit_has_no_publisher_credential_and_cannot_write_to_the_service(tmp_path, monkeypatch):
    import json
    import publication_audit

    monkeypatch.setattr(publish_entries, "OUT", tmp_path)
    monkeypatch.setattr(publish_entries, "CLEAN", tmp_path / "lexicon-s4")
    monkeypatch.setattr(publish_entries, "PUBLISHED", tmp_path / "lexicon-s4" / "_published")
    monkeypatch.setattr(publish_entries, "publisher_secret", lambda: 1 / 0)
    monkeypatch.setattr(publish_entries, "send", lambda *args: 1 / 0)
    folder = tmp_path / "lexicon-s4/en"
    folder.mkdir(parents=True)
    noun = {"lemma": "Kansas", "pos": "PROPN", "homograph": 1}
    (folder / "Kansas.json").write_text(json.dumps({"lexemes": [noun]}))
    backend = "https://dictionary.test/v1"
    publish_entries.remember(backend, {"en/Kansas": "fingerprint"})
    monkeypatch.setattr(publication_audit, "lookup", lambda backend, key: {("Kansa", 1)})
    monkeypatch.setattr(sys, "argv", ["publish_entries.py", "--backend", backend, "--audit-only"])
    publish_entries.main()
    report = json.loads(publish_entries.remembered_path(backend).with_suffix(".audit.json").read_text())
    assert report["new"] == ["en/Kansas"] and not report["pending"]
