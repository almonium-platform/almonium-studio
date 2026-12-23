"""The forms of pronouns, determiners and auxiliaries that are to have an entry of their own (closed_forms.py)."""
import json
import sys

sys.path.insert(0, "lexicon")
import closed_forms  # noqa: E402
import lemma_index  # noqa: E402
import prompting  # noqa: E402


def entry(headword, pos, forms=(), kind="word"):
    return {"headword": headword, "lexemes": [{"lemma": headword, "pos": pos, "kind": kind,
                                                "forms": [{"form": f, "features": {}} for f in forms]}]}


def test_the_list_is_the_common_forms_of_closed_class_words_that_have_no_entry():
    entries = [entry("they", "PRON", ["them", "their", "theirselves"]), entry("their", "DET"),
               entry("be", "AUX", ["is"]), entry("leaf", "NOUN", ["leaves"]), entry("this", "DET", ["these", "th'"])]
    rows = closed_forms.wanted("en", 5.0, entries)
    # their has an entry, theirselves is rare, leaves is a noun's form, th' is a piece of the next word's spelling
    assert {row["headword"] for row in rows} == {"them", "is", "these"}
    assert all(row["set"] == "closedforms-en" and row["zipf"] >= 5 for row in rows)
    assert [row["zipf"] for row in rows] == sorted((row["zipf"] for row in rows), reverse=True)


def test_the_lists_on_disk_hold_only_such_forms_and_the_index_calls_them_words():
    for lang in ("en", "de", "fr", "es", "it", "pt"):
        rows = json.loads((prompting.HERE / "headwords" / f"closedforms-{lang}.json").read_text(encoding="utf-8"))
        assert rows and all({"headword", "zipf", "set"} <= set(row) and row["zipf"] >= 5 for row in rows), lang
        assert closed_forms.listed(lang) == [row["headword"] for row in rows]
    marked = lemma_index.with_own_words("en", {"them": ("F", ["they"], ["pron"]), "walked": ("F", ["walk"], [])})
    assert "L" in marked["them"][0] and marked["them"][1] == ["they"]  # a word now, and still a form of they
    assert marked["walked"][0] == "F"


def test_the_schema_lets_a_form_name_its_base_word_with_a_forms_own_values():
    schema = json.loads((prompting.HERE / "entry.schema.v4.json").read_text(encoding="utf-8"))
    relation = schema["$defs"]["relation"]["properties"]
    assert "form_of" in relation["type"]["enum"]
    assert relation["features"]["$ref"] == schema["$defs"]["form"]["properties"]["features"]["$ref"] == "#/$defs/features"
    assert {"Case", "Number", "Person", "Tense", "Mood"} <= set(schema["$defs"]["features"]["properties"])
