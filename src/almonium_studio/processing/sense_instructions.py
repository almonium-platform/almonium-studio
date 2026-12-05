"""Source-language guidance for identifying dictionary units in book text."""

from almonium_studio.languages import normalize_language_code

GUIDANCE = {
    "bg": (
        "Use the first-person singular present citation form for verbs. Recognize lexical "
        "reflexives with се or си and postposed definite articles."
    ),
    "ca": (
        "Recover the infinitive across attached or apostrophized weak pronouns. Include the "
        "pronoun of a lexical pronominal verb and recognize locucions."
    ),
    "cs": (
        "Recover nominative nouns and infinitives. Link se or si to a lexical reflexive "
        "even when other words intervene. Preserve verbal aspect."
    ),
    "da": (
        "Look for particle verbs such as give op and reflexives with sig. Keep solid "
        "nominal compounds as single headwords."
    ),
    "de": (
        "Recover separable infinitives: in sie steht jeden Morgen früh auf, steht and auf "
        "alone form aufstehen. In auf dem Tisch, auf is a preposition. Keep a solid "
        "compound such as Haustür as one headword. Preserve noun capitalization and lexical "
        "sich."
    ),
    "el": (
        "Use the Modern Greek first-person singular citation form for verbs. Recognize "
        "fixed combinations across clitics and recover nouns from case-inflected forms."
    ),
    "en": (
        "Recognize separated phrasal verbs: turned the offer down has headword turn down; "
        "turned down the street uses a direction. Retain obligatory particles or "
        "prepositions."
    ),
    "es": (
        "Recover infinitives and lexical -se even when clitics precede a finite verb or "
        "attach to an infinitive or imperative. Identify locutions such as darse cuenta de."
    ),
    "et": (
        "Use the ma-infinitive for verbs. Recognize particle verbs such as aru saama across "
        "word order changes and recover nouns from inflected cases."
    ),
    "fi": (
        "Recover dictionary infinitives and noun lemmas despite case endings, possessive "
        "suffixes and consonant gradation. Keep established solid compounds intact."
    ),
    "fr": (
        "Restore the infinitive and required se or s’ of pronominal verbs. Link fixed "
        "locutions such as prendre soin de across inflection and distinguish contractions "
        "from lexical parts."
    ),
    "ga": (
        "Undo initial mutation for lookup. Recognize verbal-noun constructions and "
        "inflected prepositions; preserve the components of fixed idioms."
    ),
    "hr": (
        "Recover infinitives and nominatives, retain aspect and identify obligatory se even "
        "across second-position clitics."
    ),
    "hu": (
        "Rejoin a displaced verbal prefix with its verb: nem megy el can realize elmegy. "
        "Use the dictionary third-person singular form and recover stems from case "
        "suffixes."
    ),
    "is": (
        "Recover nominative nouns and infinitives, allowing stem changes. Keep lexical "
        "middle forms in -st and identify verb-particle combinations."
    ),
    "it": (
        "Reconstruct pronominal infinitives including lexical clitics such as andarsene "
        "from finite, separated or enclitic forms. Recognize fixed verb-noun locutions."
    ),
    "ja": (
        "Word spaces are unnecessary. Use the dictionary form across inflection and "
        "auxiliaries; recognize compound verbs, suru constructions and fixed expressions "
        "with particles. Preserve the attested character spans."
    ),
    "ko": (
        "An eojeol may combine a stem with particles or endings. Recover dictionary "
        "predicates in -다, distinguish lexical 하다 compounds, and recognize fixed multi- "
        "eojeol expressions."
    ),
    "lt": (
        "Use infinitives and nominatives; restore reflexive markers displaced by verbal "
        "prefixes. Distinguish lexical combinations from ordinary case government."
    ),
    "lv": (
        "Recover infinitives including reflexive -ties and nominative noun forms. "
        "Distinguish lexical prefix meanings from inflection and recognize fixed word "
        "groups."
    ),
    "mk": (
        "Use third-person singular present verb headwords. Link lexical се across clitics "
        "and recover nouns without their suffixed article."
    ),
    "mt": (
        "Recover the conventional third-person masculine singular perfect verb headword. "
        "Account for attached object pronouns, definite articles and broken plurals."
    ),
    "nl": (
        "Rejoin separable verb particles: hij belt me op realizes opbellen. Retain required "
        "zich and keep solid noun compounds intact."
    ),
    "no": (
        "Respect the source variety, Bokmål or Nynorsk. Identify verb-particle groups and "
        "lexical seg; recover infinitives and uninflected compound nouns."
    ),
    "pl": (
        "Restore infinitives and lexical się even when separated by intervening words. "
        "Preserve aspect and recover nominative nouns."
    ),
    "pt": (
        "Recognize pronominal verbs across proclisis, enclisis and mesoclisis. Restore the "
        "infinitive and required se, preserving Portuguese variety and fixed locutions."
    ),
    "ro": (
        "Restore infinitives and lexical se across clitics, including hyphenated forms. "
        "Recover noun headwords without the suffixed article."
    ),
    "ru": (
        "Use infinitives with their actual aspect and lexical -ся/-сь where required. "
        "Recover nominative nouns and recognize устойчивые выражения across inflection."
    ),
    "sk": (
        "Recover infinitives in -ť and nominatives. Link obligatory sa or si across other "
        "words and preserve verbal aspect."
    ),
    "sl": (
        "Recover infinitives and nominatives from dual, plural and oblique forms. Link "
        "lexical se or si to its verb across clitic clusters."
    ),
    "sr": (
        "Respect Cyrillic or Latin script as encountered. Restore infinitives and "
        "nominatives, retain aspect, and link lexical се/se to its verb across clitics."
    ),
    "sv": (
        "Identify particle verbs such as hälsa på and lexical sig. Keep solid compounds "
        "intact and recover nouns from suffixed definite forms."
    ),
    "tr": (
        "Recover -mak/-mek infinitives and bare noun stems across agglutinative suffixes. "
        "Recognize lexical light-verb combinations such as fark etmek."
    ),
    "uk": (
        "Restore infinitives with lexical -ся/-сь and preserve aspect. Recover nominatives "
        "across case alternations, and recognize fixed expressions in Ukrainian spelling."
    ),
    "zh": (
        "Use Chinese lexical segmentation rather than spaces. Recognize 成语 and separable "
        "verbs (离合词) even with intervening aspect markers, quantities or complements. "
        "Preserve the source script."
    ),
}


def instructions(language: str) -> str:
    code = normalize_language_code(language)
    return f"Source language: {code}. {GUIDANCE[code]}"
