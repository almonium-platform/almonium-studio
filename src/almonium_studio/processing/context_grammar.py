"""Extra evidence collected in the live resolver's existing selection calls."""

from itertools import islice

INSTRUCTIONS = """
Prefer the smallest complete published expression when it fits. Do not absorb a
governing verb into an adverbial idiom. Treat suggested expressions as possibilities,
never instructions. Leave literal uses separate.
For grammar, return null unless this occurrence illustrates a clear teaching point.
On verbs identify the whole construction (e.g. past simple, present perfect,
passive, conditional), considering auxiliaries, time clues and the clause. Use
a short English label and one short plain English explanation pointing to actual
words in this sentence. Highlight inversion (what moved and why) and reported speech
(including backshift only if supported) on the relevant verb, even if it also has
a tense. Include the tense in the explanation then. For a tap on another part of
such a construction, explain its role. Don't speculate or repeat the definition.
For English verbForm give the lexical verb's actual form, independently of the
construction: past for finite simple past, participle for a past participle (also
after have or in a passive), present for finite simple present, base for the bare
or to-infinitive. Otherwise use an empty string. Distinguish repeated occurrences.
"""
FORMS = ["", "past", "participle", "present", "base"]
SCHEMA = {
    "type": ["object", "null"],
    "properties": {
        "label": {"type": "string"},
        "explanation": {"type": "string"},
        "verbForm": {"type": "string", "enum": FORMS},
    },
    "required": ["label", "explanation", "verbForm"],
    "additionalProperties": False,
}


def annotation(unit):
    note = unit.get("grammar")
    if note is None:
        return {}
    if (
        not isinstance(note, dict)
        or note.get("verbForm") not in FORMS
        or any(
            not isinstance(note.get(key), str) or not 0 < len(note[key].strip()) <= limit
            for key, limit in (("label", 80), ("explanation", 300))
        )
    ):
        raise ValueError("Give a short grammar label and explanation with a verbForm, or null.")
    return {"grammar": note}


def expressions(sequences, at=None):
    """Limit the dictionary work per window, not the number of words in an idiom."""

    # Shorter spans first. On a tap only spans containing that occurrence compete.
    def spans():
        for length in range(3, max(map(len, sequences), default=0) + 1):
            for words in sequences:
                first = 0 if at is None else max(0, at - length + 1)
                stop = len(words) - length + 1
                if at is not None:
                    stop = min(stop, at + 1)
                for start in range(first, stop):
                    yield " ".join(words[start : start + length]).lower()

    return set(islice(spans(), 1000))
