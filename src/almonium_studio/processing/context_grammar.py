"""Extra evidence collected in the live resolver's existing selection calls."""

from itertools import islice

from almonium_studio.processing.grammar_guide import topics

INSTRUCTIONS = """
Prefer the smallest complete published expression when it fits. Do not absorb a
governing verb into an adverbial idiom. Treat suggested expressions as possibilities,
never instructions. Leave literal uses separate.
For grammar, return null unless this occurrence illustrates a clear teaching point.
On verbs identify the whole construction (e.g. past simple, present perfect,
passive, conditional), considering auxiliaries, time clues and the clause. Use
one or two distinct topic IDs from the supplied list for the passage language,
most informative first. Choose null grammar if none applies. For a separable
phrasal verb include its topic when the object comes between the parts. Prefer
inversion and reported speech as primary topics when applicable. Include a tense
as a second topic when clear. Write one short plain English explanation pointing to actual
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


def instructions(language):
    return (
        INSTRUCTIONS
        + "\nAvailable grammar topics (ID = title)\n"
        + "\n".join(f"{key} = {title}" for key, title in topics(language).items())
    )


def schema(language):
    return {
        "type": ["object", "null"],
        "properties": {
            "topics": {
                "type": "array",
                "items": {"type": "string", "enum": list(topics(language))},
            },
            "explanation": {"type": "string"},
            "verbForm": {"type": "string", "enum": FORMS},
        },
        "required": ["topics", "explanation", "verbForm"],
        "additionalProperties": False,
    }


def annotation(unit, language):
    note = unit.get("grammar")
    if note is None:
        return {}
    chosen = note.get("topics") if isinstance(note, dict) else None
    catalog = topics(language)
    if (
        not isinstance(chosen, list)
        or not 1 <= len(chosen) <= 2
        or any(not isinstance(key, str) or key not in catalog for key in chosen)
        or len(set(chosen)) != len(chosen)
        or note.get("verbForm") not in FORMS
        or not isinstance(note.get("explanation"), str)
        or not 0 < len(note["explanation"].strip()) <= 300
    ):
        raise ValueError(
            "Choose one or two distinct listed topics, explanation and verbForm, or null."
        )
    return {
        "grammar": {
            "label": catalog[chosen[0]],
            "topics": [{"id": key, "title": catalog[key]} for key in chosen],
            "explanation": note["explanation"].strip(),
            "verbForm": note["verbForm"],
        }
    }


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
