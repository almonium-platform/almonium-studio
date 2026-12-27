"""language_ready.py is the checklist of what a dictionary language needs: these hold it to the code."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import language_ready  # noqa: E402
import prompting  # noqa: E402
import witness  # noqa: E402
from language_ready import AFTER, CLOSED, DECIDE, FIRST, MUST  # noqa: E402


def test_every_table_that_names_languages_is_on_the_list_and_every_line_of_the_list_is_a_table():
    """A table added to the lexicon with a line for two or more languages has to be given its place in PARTS, with
    what it is for: that is what keeps the checklist from going stale. A line whose table is gone is taken out."""
    unlisted, gone = language_ready.unregistered()
    assert unlisted == [], f"say in language_ready.PARTS what these are for and when a language needs them: {unlisted}"
    assert gone == [], f"no such table any more, take the line out of language_ready.PARTS: {gone}"
    assert {stage for stage, _ in language_ready.PARTS.values()} <= {MUST, FIRST, AFTER, DECIDE, CLOSED}
    assert all(what.strip() for _, what in language_ready.PARTS.values())


def test_every_written_language_has_everything_a_writer_or_a_publication_stops_without():
    for lang in prompting.TARGET_LANGUAGES:
        # the Wiktionary index is built on each machine, and the other repositories may not stand beside this one
        lacks = [where + ": " + what for where, what in language_ready.owed(lang)[MUST] if "on this machine" not in what]
        assert lacks == [], f"{lang} is a written language and lacks: {lacks}"


def test_a_language_nobody_has_begun_is_told_every_part(capsys):
    lacks = language_ready.owed("xx")
    musts = {where for where, _ in lacks[MUST]}
    assert {"prompting.py TARGET_LANGUAGES", "prompting.py FORMS_V4", "ingest_v4.py SLOTS", "check_v4.py ARTICLES", "lemma_index.py KAIKKI"} <= musts
    assert any(what.startswith("inventories/") for _, what in lacks[MUST]) and any(what.startswith("gold/xx.json") for _, what in lacks[AFTER])
    assert "witness.py FINER" in {where for where, _ in lacks[AFTER]}
    assert "prompting.py ORTHOGRAPHY_V4" in {where for where, _ in lacks[FIRST]}
    assert all(stage != DECIDE for stage in lacks)  # what is filled only on need is never owed
    states = {(where, state) for _, where, _, state in language_ready.report("ja")}
    assert ("prompting.py PRONUNCIATION_V4", "has") in states and ("prompting.py GLOSS", "has") not in states  # a closed table is not shown


def test_a_line_added_further_down_the_file_counts(tmp_path, monkeypatch):
    script = tmp_path / "some_rule.py"
    script.write_text('RULE = {"en": 1}\nRULE[("pl", "v4.29")] = 2\nRULE.update({"nl": 3})\nRULE |= {"sv-SE": 4}\n'
                      'OTHER = {"en": 1, "red": 2}\nWORDS = {"it": 1, "is": 2, "an": 3}\nOTHER["de"] = 3\nUNKNOWN["fr"] = 1\n', encoding="utf-8")
    monkeypatch.setattr(language_ready, "FILES", (script,))
    assert language_ready.tables({"en", "de", "pl", "nl", "sv", "it"}) == {("some_rule.py", "RULE"): {"en", "pl", "nl", "sv"}, ("some_rule.py", "OTHER"): {"en", "de"}}


def test_the_check_against_sources_runs_for_every_written_language():
    """It crashed on Dutch for want of a line in a table until 26 December 2026: a language without rules of its own
    is compared as it is written."""
    for lang in prompting.TARGET_LANGUAGES:
        assert witness.sounds(lang, "/ˈa.ba/", prompting.VARIETIES[lang][0]) and witness.sounds(lang, "[aˈba] ~ [ˈaba]")


def test_every_language_says_what_tells_a_learner_how_a_word_is_said_and_its_entries_hold_it():
    assert set(prompting.PRONUNCIATION_GUIDE) == set(prompting.LANG_NAME)
    assert set(prompting.PRONUNCIATION_GUIDE.values()) == {"transcription", "stress", "spelling", "reading"}
    for lang, guide in prompting.PRONUNCIATION_GUIDE.items():
        form_rule = prompting.fill_v4(prompting.FORM_SOUND_V4, lang, prompting.PROMPT_VERSION)
        if guide == "stress":
            # the stressed spelling the apps lead with is asked of the headword and of a form. The table says what is
            # shown, never what is kept: the voices are driven by the transcription, so no rule takes it off a form
            assert "carries a reading" in prompting.STRESS_V4[lang], lang
            assert "reading" in form_rule, lang
        elif lang in prompting.STRESS_V4:
            assert "reading" not in prompting.STRESS_V4[lang], lang  # Swedish: an accent number, not a stressed spelling
        if guide == "reading":
            assert '"reading"' in prompting.PRONUNCIATION_V4[lang] or "reading" in form_rule, lang
