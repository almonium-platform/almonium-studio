"""One pass of a model over the clauses of grammar notes that no rule reads, written into the entries.

note_forms.py, note_fields.py and note_links.py read a clause only when it is one of their shapes and says nothing
else. What is left says the same things in other words, or says them beside something else ("usually plural, even
for one bar"; "gu > g before a and o"; "town name, used without an article"). A model is shown each such clause
with its word and answers with the keys that say it and with what is left of the clause, and that is written into
the written entry itself: the keys into the grammar the note stands in, the rest back into the note. No table is
kept beside the entries (docs/LEXICON.md, "The fill tables were written into the entries": a new fact needs "a
pass that writes it into the entries that lack it").

  collect   every clause the rules leave that a key could say (a word of TRIGGERS in it), with its word, into
            batches under the work folder
  ask       each batch to a model on the Claude plan (claude -p, no tools), the answers kept beside the batches
  check     a sample of the same batches to a second model that does not see the first one's answers (codex), and
            how often the two agree
  apply     the answers into the written files: a field is put only where the guards allow it (the key fits
            the part of speech and the language, the grammar does not say otherwise, the schema allows the
            result), the rest must be the clause's own words, and an item with one refused field changes nothing.
            Where what is left would not be understood alone, the clause stays whole beside its field

Nothing here is read by ingest: after apply the work folder can be deleted.

Usage (from the studio repository root; ask and check are paid, on a plan):
  note_pass.py collect [--langs en,de,fr,es,it,pt] [--without-trigger]   (LEXICON_NOTE_PASS_DIR names the work folder)
  note_pass.py ask [--model opus] [--effort medium] [--workers 6] [--limit N]
  note_pass.py check [--batches 12]      (0: every batch)
  note_pass.py apply [--dry-run] [--agreed-only]
"""
import argparse, copy, difflib, json, os, re, subprocess, sys, time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import jsonschema  # noqa: E402
import ingest_v4  # noqa: E402
import note_fields  # noqa: E402
import note_forms  # noqa: E402
import note_links  # noqa: E402
import repair_v4  # noqa: E402
import told_twice  # noqa: E402
from current_models import current  # noqa: E402
from prompting import HERE, LANG_NAME  # noqa: E402

OUT = ingest_v4.OUT
WORK = Path(os.environ.get("LEXICON_NOTE_PASS_DIR", Path.home() / ".cache/almonium-note-pass"))
EMPTY = Path(os.environ.get("LEXICON_WRITER_EMPTY_DIR", "/tmp/claude-1000/lexicon-writer-empty"))
CODEX = os.environ.get("CODEX_BINARY", str(Path.home() / ".nvm/versions/node/v24.22.3/bin/codex"))
VALID = jsonschema.Draft202012Validator(json.loads((HERE / "entry.schema.v4.json").read_text(encoding="utf-8")))
BATCH = 40
NOUNS, VERBS, MODIFIERS = ("NOUN", "PROPN"), ("VERB", "AUX"), ("ADJ", "ADV", "NUM", "DET")
SLAVIC = ("pl", "ru", "uk")
# which parts of speech a key is said of, and in which languages; None is any
EVERY = ("NOUN", "PROPN", "VERB", "AUX", "ADJ", "ADV", "NUM", "DET", "PRON", "ADP", "CONJ", "SCONJ", "PART", "INTJ")
# which parts of speech a key is said of, and in which languages; None is any
FITS = {"number": (NOUNS, None), "countability": (("NOUN",), None), "article": (NOUNS, None), "agreement": (NOUNS + ("PRON",), None),
        "position": (("ADJ", "NOUN", "PROPN", "ADV"), None), "placement": (MODIFIERS + NOUNS, note_fields.SIDES), "used_in": (None, None),
        "comparable": (("ADJ", "ADV"), None), "reflexive": (VERBS, None), "gender_also": (NOUNS, None), "loan": (None, None),
        "trademark": (None, None), "italics": (None, None), "sentence_place": (None, None), "parenthetical": (None, None),
        "copula": (("ADJ", "ADV"), ("es", "pt")), "respelling": (note_fields.INFLECTS, None),
        # the keys of prompt v4.21
        "valency": (VERBS, None), "invariable": (NOUNS + MODIFIERS + ("PRON",), None), "not_used_in": (None, None),
        "reflexive_meaning": (VERBS, None), "gender_fixed": (NOUNS, None), "collective": (("NOUN",), None), "address": (None, None),
        "title": (NOUNS + ("ADJ",), None), "stands_alone": (None, None), "proverb": (None, None), "defective": (VERBS, None),
        "num_type": (("NUM", "ADJ", "ADV", "NOUN", "DET", "PRON"), None), "also_as": (None, None),
        "object_case": (VERBS + ("ADJ", "ADP"), ("de",)), "reflexive_case": (VERBS, ("de",)), "mood_after": (None, None),
        "beside": (None, None), "said_of": (None, None),
        # the keys of prompt v4.23, for the Slavic languages
        "aspect": (VERBS, SLAVIC), "animacy": (NOUNS, SLAVIC),
        # the keys of prompt v4.29
        "aspect_also": (VERBS, SLAVIC), "after_number": (("NOUN",), None), "be_with": (VERBS, ("nl",)),
        # 25 December 2026: a verb with another valency that is also used without a subject
        "valency_also": (("VERB",), None)}
# what a clause says that is not a key of the grammar: a form, a spelling, a relation, a region or a label of the sense
ELSEWHERE = {"plural": (NOUNS + ("ADJ", "DET", "PRON", "NUM"), None), "feminine": (NOUNS + ("ADJ", "DET", "PRON", "NUM"), None), "spelling": (None, None),
             "short_form": (None, None), "short_for": (None, None), "region": (None, None), "label": (None, None)}
VALUES = {"number": ("Sing", "Plur"), "countability": ("Count", "Mass", "Both"), "article": ("Def", "Ind", "No"),
          "agreement": ("Sing", "Plur", "Both"), "position": ("Attr", "Pred"), "placement": ("Pre", "Post"),
          "trademark": ("Yes", "Orig"), "copula": ("ser", "estar"), "loan": tuple(sorted(set(note_fields.LANGUAGES.values()))),
          "valency": ("Tr", "Intr", "Both", "Impers"), "reflexive_meaning": ("Self", "Each", "Change", "Fixed", "Passive", "NotSelf"),
          "num_type": ("Card", "Ord", "Frac", "Mult"), "object_case": ("Acc", "Dat", "Gen"), "reflexive_case": ("Acc", "Dat"),
          "mood_after": ("Sub", "Ind"), "aspect": ("Both",), "animacy": ("Anim", "Inan"),
          "aspect_also": ("Imp", "Perf"), "after_number": ("Sing",), "be_with": ("Direction",), "valency_also": ("Impers",)}
FLAGS = {"comparable": False, "reflexive": True, "italics": True, "parenthetical": True, "invariable": True, "gender_fixed": True,
         "collective": True, "address": True, "title": True, "stands_alone": True, "proverb": True, "defective": True}
LISTS = {"gender_also": ("Masc", "Fem", "Neut"), "sentence_place": ("Start", "End"),
         "also_as": ("NOUN", "ADJ", "ADV", "VERB", "INTJ", "PRON", "DET", "ADP", "CONJ", "NUM")}
FEATURES = {"Voice": ("Pass",), "Polarity": ("Neg",), "Mood": ("Int", "Imp"), "Person": ("3",), "VerbForm": ("Part", "Inf"), "Aspect": ("Prog",)}
SIDES = ("Before", "After", "With")  # beside: where the word stands to what is named
BESIDE = ("NOUN", "ADJ", "ADV", "VERB", "NUM", "PRON", "PROPN", "ADP", "Inf", "Part", "Ger", "Comp", "Sup", "Poss", "Neg", "Clause", "Bare", "Plur", "Sing")
ROLES = ("Subject", "Object", "Of")  # said_of: Of is stored without a role
SAID_OF = ("Person", "Man", "Woman", "Child", "Animal", "Plant", "Thing", "Place", "Group")
LABELS = {"formality": ("formal", "informal", "slang"), "time": ("dated", "archaic", "historical"), "rare": ("true",),
          "attitude": ("derogatory", "offensive", "vulgar", "humorous", "ironic", "euphemistic", "endearing", "disapproving"),
          "style": ("literary", "poetic", "elevated", "official")}
NAMED = ("plural", "feminine", "spelling", "short_form", "short_for")  # a word or form the clause names, copied from it
UNLEVELLED = ("gender_also", "loan", "trademark", "respelling", "collective", "proverb", "defective", "num_type", "reflexive_case", "feminine",
              "short_form", "short_for", "aspect", "animacy", "aspect_also")
ALSO = ("valency_also",)  # the key is "also": said plainly, or with "often" or "sometimes"; "usually" is the other key's
BARE = ("after_number", "be_with")  # said plainly or with "usually", and written without a level: the key has none
STRONG = ("region", "label")  # said plainly or of most uses, or not at all
LEVELS = {"plain": None, "mainly": "mainly", "often": "often", "sometimes": "sometimes"}
# a clause without one of these says nothing a key here could hold, and is not asked about
TRIGGERS = re.compile(
    r"plural|singular|countable|uncountable|mass noun|article|\bwith(?:out)? (?:the|an?)\b|singular verb|plural verb|"
    r"(?:before|after) (?:a|the|its|another) noun|attributive|predicative|after (?:the verb )?(?:to )?(?:be|ser|estar|être|sein|essere)\b|"
    r"passive|negative|negat|question|interrogat|imperative|third person|participle|infinitive|progressive|continuous|"
    r"compar|gradable|reflexiv|pronominal|masculine|feminine|neuter|loan|borrow|anglicism|gallicism|"
    r"\b(?:" + "|".join(note_fields.LANGUAGES) + r") (?:word|term|phrase|expression)|trademark|brand|proprietary|italic|"
    r"(?:start|beginning|end) of|at the (?:start|beginning|end)|sentence-initial|clause-initial|opens (?:a|the)|comma|parenthe|"
    r"\b(?:ser|estar)\b|becomes|changes to|doubles|doubled| > |→|stem change|spelling change|kept before|"
    # what the keys of prompt v4.29 say, in the words of the Dutch, Polish, Russian and Ukrainian notes
    r"совершенн|доконан|dokonan|aspekt|\bвид[ау]\b|telwoord|\bgetal|enkelvoud|richting|bestemming|\bzijn\b|\bhebben\b|"
    r"безличн|безособов|bezosobow|nieosobow|onpersoonlijk|nieprzechodni|неперехідн|непереходн|onovergankelijk", re.IGNORECASE)

SYSTEM = """You read clauses taken from the grammar notes of entries in a learner's dictionary (of English, German, French, Spanish, Italian, Portuguese, Dutch, Polish, Russian or Ukrainian; a note is in the language of its entry, and a few are still in English). The entry has keys for some of the things such notes say. For each clause, say which keys say what the clause says, and what is left of the clause that no key says. A program writes your answer into the entry, so a key you give wrongly becomes a wrong fact about the word: when in doubt, give no field.

The keys, the values, and what each says:
- number: Sing or Plur. A noun used in that number ("plural only", "usually in the plural", "normally singular").
- countability: Count, Mass or Both.
- article: Def (used with the definite article), Ind (with the indefinite article), No (without an article). Of a noun or a name.
- agreement: Sing, Plur or Both. The number of the verb a noun takes ("takes a plural verb").
- position: Attr (an adjective used joined to a noun and not after a verb like "be"; also a noun used before another noun like an adjective) or Pred (used only after a verb like "be", not joined to a noun).
- placement: Pre or Post. French, Spanish, Italian and Portuguese only: a modifier that stands before, or after, its noun.
- used_in: the form or the kind of sentence the word is met in, as alternatives joined by commas: Voice=Pass (in the passive), Polarity=Neg (in negative sentences), Mood=Int (in questions), Mood=Imp (as an order), Person=3 (in the third person only), VerbForm=Part (as a participle), VerbForm=Inf (in the infinitive), Aspect=Prog (in the progressive).
- comparable: false. An adjective or adverb that is not compared.
- reflexive: true. A verb used with a reflexive pronoun.
- gender_also: Masc, Fem or Neut (several joined by commas). A second gender the noun is also used with, without a condition.
- loan: the ISO 639 code of the foreign language the word is still felt to belong to ("unadapted English loanword" is en; "anglicism" is en). Never an etymology ("from Latin", "from the name of").
- trademark: Yes (it is a trademark or brand name) or Orig (it began as one).
- italics: true. Printed in italics.
- sentence_place: Start, End, or Start,End. Where in its sentence or clause the word stands.
- parenthetical: true. Set off by commas from the rest of its sentence.
- copula: ser or estar. Spanish and Portuguese only: the verb "be" the adjective stands after.
- aspect: Both. Polish, Russian and Ukrainian only: the verb's one set of forms serves as imperfective and as perfective ("both imperfective and perfective", "biaspectual"). Not for "also used as a perfective verb" or "sometimes perfective", which say less, and not for a verb that merely has no partner.
- aspect_also: Imp or Perf. Polish, Russian and Ukrainian only: the aspect the verb is sometimes also used in, beside the one its grammar gives ("иногда употребляется и как глагол совершенного вида", "буває також доконаного виду", "czasem też dokonany", "also used as a perfective verb"). Always plain. Not where the clause ties it to one tense, one meaning or one kind of text only, not for a partner verb of the other aspect ("парный глагол несовершенного вида пишется так же", "nie ma odpowiednika dokonanego"), and not for a verb of both aspects alike, which is aspect=Both.
- after_number: Sing. A noun of measure, time or money that stays in the singular after a number ("blijft na een telwoord in het enkelvoud": twee jaar, tien euro). plain, or mainly for "meestal" or "usually"; "vaak", "soms" (often, sometimes) give no field.
- be_with: Direction. Dutch only: a verb of movement whose perfect takes zijn when a direction or destination is named and hebben otherwise ("voltooide tijd met zijn als er een richting of bestemming wordt genoemd, anders met hebben"). plain, or mainly for "meestal". Not for zijn or hebben chosen by anything else (an object, a change of state, one meaning).
- animacy: Anim or Inan. Polish, Russian and Ukrainian only: the noun is animate or inanimate in its grammar ("inanimate in this sense", "animate in this sense": of the one sense the clause belongs to). Only where the clause says it plainly, not "usually inanimate".
- valency: Tr (transitive), Intr (intransitive), Both, or Impers (impersonal: the verb, or the one sense the clause belongs to, is used without a subject and only so: "безличный глагол", "czasownik nieosobowy", "безособове дієслово"). Of the verb as a whole, or of the one sense the clause belongs to. Impers is always plain and only for a verb or sense used so and not otherwise: "also used impersonally", "often impersonal" are valency_also.
- valency_also: Impers. The verb, or the one sense the clause belongs to, has another valency and is also used impersonally, without a subject ("также безлично", "употребляется и безлично", "також безособово", "też bezosobowo", "może być użyty nieosobowo"). Its level is not the usual one: plain where the clause says "also" or only that it can be used so; often for "часто", "нередко", "нерідко", "często"; sometimes for "иногда", "іноді", "інколи", "czasem", "niekiedy". "обычно", "зазвичай", "zwykle", "mostly" (usually impersonal) give no valency_also. What the clause adds (what is said so, with which case) stays in "rest" where it is understood alone. Not for an adverb or another word used as the predicate of an impersonal sentence, and not where the clause ties it to one construction only ("с инфинитивом употребляется безлично").
- invariable: true. The word does not change its form (for gender, number or case).
- not_used_in: the form or kind of sentence the word is NOT used in, written as used_in is: Voice=Pass, Aspect=Prog, Mood=Imp, Mood=Int, Polarity=Neg, VerbForm=Part, VerbForm=Inf. "not used in the passive" is plain; "not usually used in the progressive" is mainly.
- reflexive_meaning: what the reflexive pronoun of the verb means. Self (the subject acts on itself: wash oneself), Each (each other), Change (something changes or happens by itself, with no one doing it to it: the door opens, he gets angry; "marks a change of state"), Fixed (the pronoun belongs to the verb and has no meaning of its own), Passive (the passive with se or si), NotSelf (the clause only says that it is not an action on oneself). A clause that only says the pronoun makes the verb intransitive ("się czyni czasownik nieprzechodnim") is Change where the sense given is something that happens to the subject or comes about by itself (a door opens, a plant takes root, something comes into view), and NotSelf otherwise.
- gender_fixed: true. A noun for a person or animal that keeps its one gender whether it is said of a male or a female ("masculine also when said of a woman").
- collective: true. A collective noun.
- address: true. Used to address someone, to call them or speak to them.
- title: true. Used as a title before a name.
- stands_alone: true. Used alone as a whole sentence, reply or exclamation.
- proverb: true. A proverb or saying.
- defective: true. A verb that lacks some of its forms.
- num_type: Card (cardinal number), Ord (ordinal number), Frac (fraction) or Mult (multiplicative: double, twice).
- also_as: the other parts of speech the word is also used as, joined by commas: NOUN, ADJ, ADV, VERB, INTJ, PRON, DET, ADP, CONJ, NUM. "mostly used as an adverb" on an adjective is also_as=ADV mainly.
- object_case: Acc, Dat or Gen. The case of the object a verb, adjective or preposition takes ("takes a dative object").
- reflexive_case: Acc or Dat. German: the case of the reflexive pronoun ("sich in the dative").
- mood_after: Sub or Ind. The mood of the verb in the clause that follows the word ("followed by the subjunctive").
- beside: what stands next to the word. The value is a side, a space, and what stands there. Sides: Before (the word stands before it: "followed by an infinitive", "before an adjective"), After (the word stands after it: "after a number"), With (used together with it, the order not said: "with a possessive"). What stands there is one or more of these kinds, joined by commas as alternatives: NOUN, ADJ, ADV, VERB, NUM, PRON, PROPN (a name), ADP (a preposition), Inf (an infinitive), Part (a past participle), Ger (an -ing form or gerund), Comp (a comparative), Sup (a superlative), Poss (a possessive: my, her, su), Neg (a negative word), Clause (a clause: that..., que...), Bare (a noun without an article), Plur (a plural noun), Sing (a singular noun); or a word of the entry's own language written after an equals sign (=de, =hardly). "always followed by de" is beside=Before =de; "usually before an adjective or adverb" is beside=Before ADJ,ADV mainly. Several things said give several beside fields. Use placement, position, copula, article, used_in or sentence_place instead where one of them says it.
- said_of: who or what the word is said of. The value is a role, a space, and the kinds. Roles: Subject (the subject of the verb), Object (its object), Of (what an adjective describes, what a noun names, what an adverb or a verb with no role given is about). Kinds, joined by commas as alternatives: Person, Man, Woman, Child, Animal, Plant, Thing, Place, Group; or, where no kind fits, the clause's own English words after an equals sign (=fruit; =eyes,=a gaze). "the subject is usually a thing" is said_of=Subject Thing mainly; "said of fruit" is said_of=Of =fruit.
- plural: a plural form of the word that the clause names, as it is spelled. The level says how usual that form is ("plural usually Zaghawa, sometimes Zaghawas" is plural=Zaghawa mainly and plural=Zaghawas sometimes; "plural Skalen" is plain).
- feminine: the feminine form of a noun or adjective that the clause names ("for a woman: noruega"; "feminine tradutora").
- spelling: another way the word itself is written, a capital letter included, when the clause shows the word written so ("also written pintxo" is spelling=pintxo sometimes; "often written Pygmy" is spelling=Pygmy often). Not a plural or another form of the word, not a different word, and not when the clause only says "capitalized" without showing it.
- short_form: a shorter word or abbreviation used for this word, that the clause names ("often shortened to JT").
- short_for: the longer word this word is short for ("short for franc-maçon").
- region: where the word is used, when the clause names whole countries or a continent: the variety codes joined by commas (en-GB, en-US, en-IE, en-AU, en-CA, en-NZ, en-ZA, en-IN, de-DE, de-AT, de-CH, fr-FR, fr-BE, fr-CH, fr-CA, es-ES, es-MX, es-AR, es-419 for Latin America, it-IT, it-CH, pt-PT, pt-BR, and so on). plain when it is used only there, mainly when mainly there. A part of a country (Scotland, the north, Tuscany, Andalusia) has no code: no field.
- label: the register the clause states, as name=value: formality=formal, formality=informal, formality=slang, attitude=derogatory, attitude=offensive, attitude=vulgar, attitude=humorous, attitude=ironic, attitude=euphemistic, attitude=endearing, attitude=disapproving, time=dated, time=archaic, time=historical, style=literary, style=poetic, style=elevated, style=official, rare=true. Only plain or mainly ("often humorous" has no field).

Each field has a level: plain when the clause says it with no hedge or with "always" or "only"; mainly for "usually", "mostly", "normally", "generally", "almost always", "chiefly"; often for "often", "frequently", "commonly"; sometimes for "also", "sometimes", "occasionally", "can be". The hedges of the other languages count the same: обычно, зазвичай, переважно, zwykle, zazwyczaj, meestal, doorgaans are mainly; часто, często, vaak are often; иногда, іноді, інколи, czasem, niekiedy, soms, также, також, też, także, ook are sometimes. gender_also, loan, trademark, collective, proverb, defective, num_type, reflexive_case, aspect_also, feminine, short_form and short_for are always plain.

A change of spelling in the word's forms goes in "respelling", not in "fields": "change" (the letters of the headword), "to" (what they become), "before" (the letters an ending begins with that bring it about, [] if not said), "when" ("silent" before an ending that is not sounded, "stressed" where the stress falls on that syllable, "" otherwise), "optional" (true when both spellings are right), "examples" (the forms the clause shows, [] if none). "c becomes qu before e: toqué"; "gu > g before a and o"; "stem change e > ie in stressed syllables"; "doubles the final p: stopped, stopping"; "e kept before a and o: nous mangeons" is change g, to ge, before a, o. A change of a vowel's sound or accent that is not a rule of spelling for the whole verb class, an irregular form, and a plural are not respellings.

Rules:
1. Give a field only when the clause says exactly that, of the word as it is used in general (or of the one sense the clause belongs to, which is given). When the clause ties it to some cases only (one meaning among several, a region or variety, a register or kind of text, one construction, a comparison with another word), give no field for that part: "usually plural when it means the people" has no field; "with the in British English" has no field; "often passive in formal writing" has no field; "transitive with a body part" has no field; "in Brazil often used without se" has no field.
2. "rarely", "seldom", "less often" give no field (except "less often masculine" beside another gender, which is gender_also). "not", "never" and "not usually" give a field only for not_used_in.
3. There is no key for: a phrase or fixed expression the word is used in, which word of a phrase changes, the forms of a verb or the other cases of a noun, an auxiliary (but for be_with), how the word is said, what it means, a synonym or the usual word, the word another region uses, a subject field (heraldry, poker, law), who uses it (players, children), a history or origin. Such a clause has no fields.
4. Say what the clause says even when the entry's grammar (given) says the same already.
5. "rest" is what is left of the clause when the fields are taken out, in the clause's own words, word for word. Examples that only show the word used that way are dropped ("usually plural, the Blueshirts" leaves ""). What is left must be understood by a reader who sees it alone, after the facts: "often in the Ahaggar Mountains" and "town name" are; "even for one bar", "as the Betawi", "of the drug risedronate", "like a name", "or before Apache" lean on the words you took out, and then "rest" is the whole clause, unchanged. "" when nothing is left. When you give no field and no respelling, "rest" is "".
6. A word or form you give as a value (plural, feminine, spelling, short_form, short_for, a word after =) is copied from the clause, letter for letter.
7. Answer every clause, by its number n, in the order given.

Examples:
- handlebar (NOUN), "usually plural, even for one bar" -> number=Plur mainly; rest "usually plural, even for one bar" (what is left leans on "plural")
- Ahaggar (PROPN), "usually with the, often in the Ahaggar Mountains" -> article=Def mainly; rest "often in the Ahaggar Mountains"
- Blueshirt (NOUN), "usually plural, the Blueshirts" -> number=Plur mainly; rest ""
- Neumarkt (PROPN), "town name, used without an article" -> article=No plain; rest "town name"
- lujazo (NOUN, es), "usually in the singular with un" -> number=Sing mainly, article=Ind mainly; rest ""
- andare giù (VERB), "usually negative, in the third person with an indirect object pronoun" -> used_in=Polarity=Neg mainly; rest "in the third person with an indirect object pronoun"
- quadruplicare (VERB), "also used pronominally as quadruplicarsi" -> reflexive=true sometimes; rest ""
- conseguir (VERB), "gu > g before a and o" -> respelling change gu, to g, before a, o; rest ""
- incuriosire (VERB), "the pronoun marks a change of state" -> reflexive_meaning=Change plain; rest ""
- incontrare (VERB), "the pronoun usually means each other" -> reflexive_meaning=Each mainly; rest ""
- sbagliarsi (VERB), "the pronoun does not mean 'oneself'" -> reflexive_meaning=NotSelf plain; rest ""
- stand for (VERB), "not used in the progressive" -> not_used_in=Aspect=Prog plain; rest ""
- consist in (VERB), "not used in the passive and not usually in the progressive" -> not_used_in=Voice=Pass plain, not_used_in=Aspect=Prog mainly; rest ""
- pezzo grosso (NOUN), "masculine also when it refers to a woman" -> gender_fixed=true plain; rest ""
- yaar (NOUN), "usually used as a form of address" -> address=true mainly; rest ""
- billionth (ADJ), "ordinal number, usually after the" -> num_type=Ord plain, article=Def mainly; rest ""
- Ordnung ist das halbe Leben (NOUN), "a proverb, used as a whole sentence" -> proverb=true plain, stands_alone=true plain; rest ""
- eiskalt (ADJ), "mostly used as an adverb with a verb" -> also_as=ADV mainly; rest "with a verb"
- beitreten (VERB), "takes a dative object" -> object_case=Dat plain; rest ""
- ausrechnen (VERB), "reflexive pronoun in the dative" -> reflexive_case=Dat plain; rest ""
- ché (SCONJ), "followed by the subjunctive" -> mood_after=Sub plain; rest ""
- compulsively (ADV), "usually before an adjective ending in -able" -> beside=Before ADJ mainly; rest "usually before an adjective ending in -able" (what is left leans on "adjective")
- a lo largo (ADV), "always followed by de and a period of time or something that lasts" -> beside=Before =de plain; rest "a period of time or something that lasts" is not understood alone, so rest is the whole clause
- biological clock (NOUN), "usually with a possessive such as her" -> beside=With Poss mainly; rest ""
- catch the light (VERB), "the subject is usually a thing, not a person" -> said_of=Subject Thing mainly; rest ""
- pintão (ADJ), "said of fruit" -> said_of=Of =fruit plain; rest ""
- luxuriantly (ADV), "mostly of plants or hair" -> said_of=Of Plant,=hair mainly; rest ""
- Zaghawa (NOUN), "plural usually Zaghawa, sometimes Zaghawas" -> plural=Zaghawa mainly, plural=Zaghawas sometimes; rest ""
- Frühstadium (NOUN), "plural Frühstadien: -ium is replaced by -ien" -> plural=Frühstadien plain; rest ""
- noruego (NOUN), "for a woman: noruega" -> feminine=noruega plain; rest ""
- pincho (NOUN), "also written pintxo" -> spelling=pintxo sometimes; rest ""
- journal télévisé (NOUN), "often shortened to JT in speech and in the press" -> short_form=JT plain; rest "often shortened to JT in speech and in the press" (how often and where lean on it)
- maçon (NOUN), "short for franc-maçon" -> short_for=franc-maçon plain; rest ""
- capoccione (NOUN), "mostly used in central Italy" -> no fields (a part of a country)
- lapada (NOUN, pt), "used only in Brazil" -> region=pt-BR plain; rest ""
- strack (ADJ), "regional word, rare in standard written German" -> no fields
- emmanché (NOUN), "mostly used as an insult" -> label=attitude=offensive mainly; rest ""
- knifepoint (NOUN), "usually in the phrase at knifepoint, with no article" -> no fields (the article belongs to the phrase)
- descansar (VERB), "transitive with a body part: descansar la vista" -> no fields
- duck (NOUN), "also ducks" -> no fields (it does not say what ducks is)
- straight flush (NOUN), "used in poker" -> no fields
- efecto placebo (NOUN), "only the first word changes" -> no fields
- сочетать (VERB, ru), "иногда употребляется и как глагол совершенного вида" -> aspect_also=Perf plain; rest ""
- всыпать (VERB, ru), "парный глагол несовершенного вида пишется так же, но с ударением на последнем слоге" -> no fields (a partner verb)
- kilometer (NOUN, nl), "blijft na een getal meestal in het enkelvoud" -> after_number=Sing mainly; rest ""
- slenteren (VERB, nl), "voltooide tijd met zijn als er een richting of bestemming wordt genoemd, anders met hebben" -> be_with=Direction plain; rest ""
- starten (VERB, nl), "voltooide tijd met hebben als er een lijdend voorwerp is, met zijn als er geen is" -> no fields
- пересохнуть (VERB, ru), "также безлично, о горле или рте" -> valency_also=Impers plain; rest "о горле или рте"
- попахивать (VERB, ru), "часто употребляется безлично, без подлежащего" -> valency_also=Impers often; rest ""
- насчитываться (VERB, ru), "обычно безличный глагол, с числительным или словом, обозначающим количество" -> no fields (usually impersonal is not "also")
- wyłonić (VERB, pl), "się czyni czasownik nieprzechodnim: sam podmiot zaczyna istnieć", of the sense "zacząć istnieć lub stać się jasnym" -> reflexive_meaning=Change plain; rest ""
- obgadać (VERB, pl), "zwykle z dopełnieniem w bierniku" -> no fields"""

KEYS = sorted((FITS.keys() | set(ELSEWHERE)) - {"respelling"})
ANSWER = {"type": "object", "additionalProperties": False, "required": ["items"], "properties": {"items": {"type": "array", "items": {
    "type": "object", "additionalProperties": False, "required": ["n", "fields", "respelling", "rest"], "properties": {
        "n": {"type": "integer"},
        "fields": {"type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["key", "value", "level"], "properties": {
            "key": {"type": "string", "enum": KEYS}, "value": {"type": "string"}, "level": {"type": "string", "enum": sorted(LEVELS)}}}},
        "respelling": {"type": "array", "items": {"type": "object", "additionalProperties": False,
                                                  "required": ["change", "to", "before", "when", "optional", "examples"], "properties": {
            "change": {"type": "string"}, "to": {"type": "string"}, "before": {"type": "array", "items": {"type": "string"}},
            "when": {"type": "string", "enum": ["", "silent", "stressed"]}, "optional": {"type": "boolean"},
            "examples": {"type": "array", "items": {"type": "string"}}}}},
        "rest": {"type": "string"}}}}}}


def clauses(note):
    return [c.strip() for c in re.split(r"\s*;\s*", note or "") if c.strip()]


def holders(lexeme):
    return [lexeme, *(lexeme.get("senses") or [])]


def left(lang, lexeme, phrases):
    """The clauses the rules leave of each note of a lexeme: one list for the lexeme, then one for each sense."""
    trial = copy.deepcopy(lexeme)
    note_fields.split(trial)
    note_forms.settle(lang, trial)
    note_fields.settle(lang, trial)
    note_links.settle(lang, trial, phrases)
    told_twice.strip(trial)
    return [clauses((holder.get("grammar") or {}).get("note")) for holder in holders(trial)]


def collect(langs, triggered=True):
    """Write the batches: every clause the rules leave, that stands word for word in the written note and has a
    word of TRIGGERS in it; or, for the second round, has none (one in fourteen of those states a key all the same)."""
    (WORK / "batches").mkdir(parents=True, exist_ok=True)
    counts = Counter()
    for lang in langs:
        raw = ingest_v4.load_raw(lang)
        written = note_links.known((headword, entry) for headword, (entry, _) in raw.items())
        items = []
        for headword, (entry, meta) in sorted(raw.items()):
            if not VALID.is_valid(entry):
                continue  # a broken entry is the repair step's
            phrases = note_links.linked(entry, lang, written)
            for li, lexeme in enumerate(entry.get("lexemes") or []):
                for hi, (holder, kept) in enumerate(zip(holders(lexeme), left(lang, lexeme, phrases))):
                    own = clauses((holder.get("grammar") or {}).get("note"))
                    for clause in kept:
                        counts[lang, "left"] += 1
                        if clause not in own:
                            counts[lang, "not the writer's words any more"] += 1
                        elif triggered is not None and bool(TRIGGERS.search(clause)) != triggered:
                            counts[lang, "no word a key could say" if triggered else "asked about in the first round"] += 1
                        else:
                            grammar = {k: v for k, v in {**(lexeme.get("grammar") or {}), **((holder.get("grammar") or {}) if hi else {})}.items()
                                       if k not in ("note", "by_variety")}
                            items.append({"writer": meta["writer"], "headword": headword, "lexeme": li, "holder": hi, "lemma": lexeme.get("lemma"),
                                          "pos": lexeme.get("pos"), "grammar": grammar,
                                          "sense": (holder.get("definition") or "")[:160] if hi else None, "clause": clause})
        for start in range(0, len(items), BATCH):
            (WORK / "batches" / f"{lang}-{start // BATCH:04d}.json").write_text(
                json.dumps({"lang": lang, "items": items[start:start + BATCH]}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        counts[lang, "asked about"] = len(items)
    return counts


def question(batch):
    lines = [f"The words are {LANG_NAME.get(batch['lang'], batch['lang'])}. The clauses:", ""]
    for n, item in enumerate(batch["items"], 1):
        where = f"of the sense \"{item['sense']}\"" if item["sense"] else "of the word"
        lines.append(json.dumps({"n": n, "word": item["lemma"], "pos": item["pos"], "grammar": item["grammar"], "note": where,
                                 "clause": item["clause"]}, ensure_ascii=False))
    return "\n".join(lines)


def ask_claude(batch, model, effort):
    """(answer, usage) from the Claude plan, waiting out a plan's limit."""
    cmd = ["claude", "-p", question(batch), "--model", model, "--effort", effort, "--tools", "", "--system-prompt", SYSTEM,
           "--json-schema", json.dumps(ANSWER), "--output-format", "json", "--no-session-persistence", "--strict-mcp-config",
           "--mcp-config", "{\"mcpServers\": {}}"]
    EMPTY.mkdir(parents=True, exist_ok=True)
    for attempt in range(40):
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=900, cwd=EMPTY)
            res = json.loads(r.stdout)
        except (subprocess.TimeoutExpired, json.JSONDecodeError) as e:
            res = {"is_error": True, "result": f"{type(e).__name__}"}
        if not res.get("is_error"):
            answer = res.get("structured_output")
            if answer is None:
                try:
                    answer = json.loads((res.get("result") or "").strip().strip("`").removeprefix("json"))
                except json.JSONDecodeError:
                    answer = None
            if answer is not None:
                return answer, {"cost_usd": res.get("total_cost_usd"), "output_tokens": (res.get("usage") or {}).get("output_tokens")}
        limited = re.search(r"limit|usage|quota", str(res.get("result") or ""), re.I)
        print(f"  {'limit' if limited else 'error'}: {str(res.get('result'))[:100]!r}; waiting", flush=True)
        time.sleep(600 if limited else 30)
    raise RuntimeError("no answer")


def ask_codex(batch, model=current("astra"), effort="medium"):
    """The same question to the second model, which sees none of the first one's answers."""
    schema = WORK / "answer.schema.json"
    if not schema.exists() or schema.read_text(encoding="utf-8") != json.dumps(ANSWER):
        schema.write_text(json.dumps(ANSWER), encoding="utf-8")  # once: a call must not read it half written by another
    EMPTY.mkdir(parents=True, exist_ok=True)
    cmd = [CODEX, "exec", "-m", model, "--skip-git-repo-check", "--ephemeral", "--json", "--sandbox", "read-only", "-c", "mcp_servers={}",
           "-c", f"model_reasoning_effort={effort}", "--output-schema", str(schema), "-"]
    r = subprocess.run(cmd, input=SYSTEM + "\n\nDo not search the web: answer from the clauses.\n\n" + question(batch), capture_output=True, text=True,
                       timeout=1500, cwd=EMPTY)
    last = None
    for line in r.stdout.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        item = event.get("item") or {}
        if item.get("type") == "agent_message":
            last = item.get("text")
    if last is None:
        raise RuntimeError("no answer: " + " ".join((r.stdout or r.stderr or "")[-300:].split()))
    return json.loads(last), {}


def run(kind, ask, names, workers):
    """Ask every named batch that has no answer of this kind yet. The answers are files, so a run can be stopped."""
    (WORK / kind).mkdir(parents=True, exist_ok=True)

    def one(name):
        target = WORK / kind / name
        if target.exists():
            return 0
        batch = json.loads((WORK / "batches" / name).read_text(encoding="utf-8"))
        try:
            answer, usage = ask(batch)
        except Exception as e:  # one batch that fails does not end the run
            print(f"  {name}: {type(e).__name__}: {str(e)[:120]}", flush=True)
            return 0
        target.write_text(json.dumps({"answer": answer, "usage": usage}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"  {kind} {name}: {sum(bool(i.get('fields') or i.get('respelling')) for i in answer.get('items', []))} of "
              f"{len(batch['items'])} with a field, ${usage.get('cost_usd') or 0:.3f}", flush=True)
        return usage.get("cost_usd") or 0

    with ThreadPoolExecutor(workers) as pool:
        return sum(pool.map(one, names))


def _named(text, kinds):
    """What a value of beside or said_of names: {"kinds": [...], "words": [...]}, each only when given. A kind is one
    of the list; a word stands after an equals sign. None when it names nothing, or something that is neither."""
    found, words = [], []
    for part in (p.strip() for p in text.split(",")):
        if part.startswith("=") and part[1:].strip():
            words.append(part[1:].strip())
        elif part in kinds and part not in found:
            found.append(part)
        else:
            return None
    return {**({"kinds": sorted(found, key=kinds.index)} if found else {}), **({"words": words} if words else {})}


def read(item, said):
    """What an answer says of one clause, as ([(key, value, level)], rest), the values in the entry's own shape.
    None when the answer is not one the keys allow."""
    fields = []
    for field in said.get("fields") or []:
        key, value, level = field.get("key"), (field.get("value") or "").strip(), LEVELS.get(field.get("level"), "?")
        if level == "?" or (level and key in UNLEVELLED):
            return None
        if key in VALUES:
            if value not in VALUES[key] or (key in BARE and level not in (None, "mainly")) or (key in ALSO and level == "mainly"):
                return None
        elif key in FLAGS:
            if value.lower() != str(FLAGS[key]).lower():
                return None
            value = FLAGS[key]
        elif key in LISTS:
            value = [v.strip() for v in value.split(",") if v.strip()]
            if not value or any(v not in LISTS[key] for v in value) or len(set(value)) != len(value):
                return None
            value = sorted(value, key=LISTS[key].index)
        elif key in ("used_in", "not_used_in"):
            pairs = [tuple(p.strip() for p in v.split("=", 1)) for v in value.split(",") if v.strip()]
            if not pairs or any(len(p) != 2 or p[1] not in FEATURES.get(p[0], ()) for p in pairs):
                return None
            value = [{name: v} for name, v in pairs]
        elif key in ("beside", "said_of"):
            first, _, what = value.partition(" ")
            named = _named(what, BESIDE if key == "beside" else SAID_OF)
            if first not in (SIDES if key == "beside" else ROLES) or named is None:
                return None
            if key == "said_of" and "words" in named:  # "the eyes" and "eyes" are one answer
                named["words"] = [re.sub(r"^(?:the|an?) ", "", word) for word in named["words"]]
            value = {**({"side": first} if key == "beside" else {"role": first} if first != "Of" else {}), **named}
        elif key in NAMED:
            if not value or value not in (item.get("clause") or value) or value == item.get("lemma"):
                return None
        elif key == "region":
            value = sorted({v.strip() for v in value.split(",") if v.strip()})
            if not value or level not in (None, "mainly") or any(
                    not re.fullmatch(rf"{re.escape(item.get('lang') or '[a-z]{2}')}-(?:[A-Z]{{2}}|\d{{3}})", v) for v in value):
                return None
        elif key == "label":
            name, _, said_so = value.partition("=")
            if said_so not in LABELS.get(name, ()) or level not in (None, "mainly"):
                return None
            value = [name, said_so]
        else:
            return None
        fields.append((key, value, level))
    for change in said.get("respelling") or []:
        one = {"change": change.get("change") or "", "to": change.get("to") or ""}
        if change.get("before"):
            one["before"] = [b.strip("-").lower() for b in change["before"] if b.strip("-")]
        if change.get("when"):
            one["when"] = change["when"]
        if change.get("optional"):
            one["optional"] = True
        if change.get("examples"):
            one["examples"] = [e.strip() for e in change["examples"] if e.strip()]
        fields.append(("respelling", one, None))
    return fields, (said.get("rest") or "").strip()


def own_words(rest, clause):
    """Whether what is left is the clause's own words, in their order: nothing is put into a note that the writer did
    not write."""
    words = iter(re.findall(r"[^\W_]+", clause.casefold()))
    return all(word in words for word in re.findall(r"[^\W_]+", rest.casefold()))


def put(lang, lexeme, holder, key, value, level, said=()):
    """Put one field where the clause stood. False, and nothing changed, when the key does not fit the word, the grammar
    says otherwise, or the value cannot be so. `said` is which notes of the lexeme give the same key in this run
    (0 the word's, 1 the first sense's): a key of the word that a sense's note states is put only where every sense
    it would be read of states it."""
    kinds, languages = FITS.get(key) or ELSEWHERE[key]
    if (kinds and lexeme.get("pos") not in kinds) or (languages and lang not in languages):
        return False
    if key in ELSEWHERE:
        return put_elsewhere(lang, lexeme, holder, key, value, level)
    if key in ("italics", "invariable") and holder is not lexeme:
        return False  # how a word is printed, and whether it changes, is said of the word, not of one meaning
    target = lexeme if key == "respelling" else holder
    own = {**(lexeme.get("grammar") or {}), **(holder.get("grammar") or {})}
    if key == "gender_also":
        if own.get("gender") not in LISTS[key] or own["gender"] in value or "gender_also" in own:
            return False
    elif key == "loan" and value == lang:
        return False
    elif key == "reflexive" and (note_fields._is_reflexive(own) or "reflexive" in own):
        told = "reflexive" if "reflexive" in own else "valency"
        stands = next((name for name in note_fields.LEVEL_KEYS if told in (own.get(name) or [])), None)
        return own.get("reflexive") is not False and stands == level  # said already, and as far: the clause goes, nothing is added
    elif key == "respelling":
        lemma = note_forms._plain(lexeme.get("lemma") or "")
        starts = {note_forms._plain(word)[:1] for word in re.findall(note_fields.WORD, lexeme.get("lemma") or "")}
        if "examples" in value and not value.get("optional"):  # a form shown for contrast (ruedo, rodamos) is not an example of the change
            value = {**value, "examples": [e for e in value["examples"] if value["to"].casefold() in e.casefold()]}
        if (not (1 <= len(value["change"]) <= 3 and 1 <= len(value["to"]) <= 3) or value["change"] == value["to"]
                or note_forms._plain(value["change"]) not in lemma or any(not 1 <= len(b) <= 2 for b in value.get("before") or [])
                or value.get("examples") == []
                or any(len(e.split()) > 3 or not any(note_forms._plain(w)[:1] in starts for w in re.findall(note_fields.WORD, re.sub("['’]", " ", e)))
                       for e in value.get("examples") or [])):
            return False
        listed = target.setdefault("grammar", {}).setdefault("respelling", [])
        if not any((each["change"], each["to"]) == (value["change"], value["to"]) for each in listed):
            listed.append(value)
        return True
    elif key in ("beside", "said_of"):
        listed = target.setdefault("grammar", {}).setdefault(key, [])
        said = [each for each in listed if {k: v for k, v in each.items() if k != "level"} == value]
        if said:
            return said[0].get("level") == level  # said already, and as far
        listed.append({**value, **({"level": level} if level else {})})
        return True
    elif key == "aspect":
        if (holder is not lexeme or (lexeme.get("grammar") or {}).get("aspect") not in (None, "Imp", "Perf", "Both")
                or "aspect_also" in (lexeme.get("grammar") or {})):
            return False  # of the verb, not of one meaning; and not of a verb said to be of the other aspect only at times
        lexeme.setdefault("grammar", {})["aspect"] = value  # Both takes the place of the one aspect the entry gave
        return True
    elif key == "aspect_also":
        grammar = lexeme.get("grammar") or {}
        if ((holder is not lexeme and len(lexeme.get("senses") or []) != 1) or grammar.get("aspect") not in ("Imp", "Perf")
                or grammar["aspect"] == value or grammar.get("aspect_also", value) != value):
            return False  # of the verb, beside the one aspect it has, and never that aspect again
        grammar["aspect_also"] = value
        return True
    elif key == "after_number":
        if level not in (None, "mainly") or own.get("number") == "Plur":
            return False
        if "after_number" not in own:
            target.setdefault("grammar", {})["after_number"] = value
        return True
    elif key == "be_with":
        grammar, senses = lexeme.get("grammar") or {}, lexeme.get("senses") or []
        aux = lambda sense: (sense.get("grammar") or {}).get("auxiliary") or grammar.get("auxiliary")
        if level not in (None, "mainly"):
            return False
        if holder is lexeme:
            if grammar.get("auxiliary") == "have" and not any((sense.get("grammar") or {}).get("auxiliary") for sense in senses):
                grammar["auxiliary"] = "both"  # "with zijn when a direction is named" of a verb marked hebben: it takes both
            elif grammar.get("auxiliary") != "both":
                return False
        elif grammar.get("auxiliary") != "both" or aux(holder) != "both" or any(
                aux(sense) == "both" and n not in said and 0 not in said for n, sense in enumerate(senses, 1) if sense is not holder):
            return False  # the key is the word's: another meaning that takes both verbs, and does not say why, would be read so too
        grammar["be_with"] = value
        return True
    elif key == "valency_also":
        if own.get("valency") == value or level == "mainly":
            return False  # a verb, or a meaning, that is impersonal already says more; "usually" is that key's too
    elif key == "valency" and value == "Impers" and level:
        return False  # "also impersonal" beside another valency is more than the one value can say
    elif key == "gender_fixed" and own.get("gender") not in ("Masc", "Fem", "Neut"):
        return False
    elif key == "not_used_in" and any(feature in (own.get("used_in") or []) for feature in value):
        return False  # the grammar says it is used so
    elif key in ("not_used_in", "also_as") and key in (target.get("grammar") or {}):
        grammar = target["grammar"]
        stands = next((name for name in note_fields.LEVEL_KEYS if key in (grammar.get(name) or [])), None)
        if stands != level:
            return False  # one key has one level: "not in the passive, and not usually in the progressive" stays a note
        grammar[key] = grammar[key] + [each for each in value if each not in grammar[key]]
        return True
    elif key == "also_as" and lexeme.get("pos") in value:
        return False
    return note_fields._set(target.setdefault("grammar", {}), key, value, level)


def _like(form, lemma):
    """Whether a form or spelling a clause names can be the word's: as many words, and most of its letters."""
    a, b = note_forms._plain(form), note_forms._plain(lemma)
    return len(form.split()) == len(lemma.split()) and difflib.SequenceMatcher(None, a, b).ratio() >= 0.6


def put_elsewhere(lang, lexeme, holder, key, value, level):
    """Put what is not a key of the grammar where the entry keeps it: a plural or a feminine among the forms, a
    spelling among the spellings, a short form among the relations, a region or a label on the senses. False, and
    nothing to keep, when the entry says otherwise or the value cannot be the word's."""
    lemma = lexeme.get("lemma") or ""
    senses = lexeme.get("senses") or []
    sense = holder if holder is not lexeme else None
    number = [senses.index(sense) + 1] if sense is not None and len(senses) > 1 else None
    if key in ("plural", "feminine"):
        forms = lexeme.get("forms") or []

        def rival(form):  # a form that stands where the named one would
            features = form.get("features") or {}
            return features.get("Number") == "Plur" if key == "plural" else features.get("Gender") == "Fem"

        # the cell, and whether the form can be the word's, as the reader of notes judges them of a word without one
        steps = note_forms.read(f"{key} {value}", {**lexeme, "forms": [form for form in forms if not rival(form)]}, lang, sense is not None)
        if not steps or len(steps) != 1 or steps[0][0] != "form":
            return False
        _, named, cell = steps[0]
        found = next((form for form in forms if note_forms._plain(form.get("form") or "") == note_forms._plain(named)
                      and note_forms._in_cell(form.get("features"), cell)), None)
        if found is None:
            if level is None and any(note_forms._in_cell(form.get("features"), cell) for form in forms):
                return False  # another form stands there, and the clause does not say which is the usual one
            found = {"form": named, "features": dict(cell), **({"senses": number} if number else {})}
            lexeme["forms"] = [*forms, found]
        if level:
            if found.get("frequency", level) != level:
                return False
            found["frequency"] = level
        return True
    if key == "spelling":
        if value == lemma or not _like(value, lemma):
            return False
        listed = lexeme.get("spellings") or [{"text": lemma}]
        found = next((each for each in listed if each.get("text") == value), None)
        if found is None:
            found = {"text": value}
            listed = [*listed, found]
        if level in ("mainly", "often"):
            if found.get("frequency", level) != level:
                return False
            found["frequency"] = level
        lexeme["spellings"] = listed
        if number:  # the senses not spoken of are written as the word was
            before = [each["text"] for each in listed if each["text"] != value]
            for other in senses:
                if other is not sense and not other.get("spellings"):
                    other["spellings"] = before
            own = sense.get("spellings") or before
            sense["spellings"] = [*own, *([] if value in own else [value])]
        return True
    if key in ("short_form", "short_for"):
        if value == lemma or len(value.split()) > 6:
            return False
        if (key == "short_form") != (len(value) < len(lemma)):
            return False  # the short one is the shorter
        relations = lexeme.get("relations") or []
        if not any(each.get("type") == key and each.get("lemma") == value for each in relations):
            relations.append({"type": key, "lemma": value, "pos": "CONJ" if lexeme.get("pos") == "CCONJ" else lexeme.get("pos"),
                              **({"senses": number} if number else {})})
        lexeme["relations"] = relations
        return True
    spoken_of = [sense] if sense is not None else senses
    if not spoken_of:
        return False
    if key == "region":
        items = [code if level is None else {"variety": code, "extent": "mainly"} for code in value]
        if any(each.get("regions") not in (None, items) for each in spoken_of):
            return False
        for each in spoken_of:
            each["regions"] = items
        return True
    name, said = value  # a label
    for each in spoken_of:
        labels = each.get("labels") or {}
        if name in ("attitude", "style"):
            labels[name] = [*(labels.get(name) or []), *([] if said in (labels.get(name) or []) else [said])]
        elif name == "rare":
            labels["rare"] = True
        elif labels.get(name, said) != said:
            return False
        else:
            labels[name] = said
        each["labels"] = labels
    return True


def mend(lang, entry, item, fields, rest):
    """The entry with one clause read into its fields, or None when it cannot be: the clause is not there any more,
    a field is refused, the rest is not the clause's words, or the schema does not allow the result."""
    if not fields or not own_words(rest, item["clause"]):
        return None
    trial = copy.deepcopy(entry)
    try:
        lexeme = trial["lexemes"][item["lexeme"]]
        holder = holders(lexeme)[item["holder"]]
    except (IndexError, KeyError):
        return None
    grammar = holder.get("grammar") or {}
    kept = clauses(grammar.get("note"))
    if item["clause"] not in kept or lexeme.get("lemma") != item["lemma"]:
        return None
    if not all(put(lang, lexeme, holder, key, value, level, (item.get("said") or {}).get(key, ())) for key, value, level in fields):
        return None
    grammar = holder["grammar"]
    at = kept.index(item["clause"])
    kept[at:at + 1] = [rest] if rest else []
    if kept:
        grammar["note"] = "; ".join(kept)
    else:
        grammar.pop("note", None)
    for each in (holder, lexeme):
        if "grammar" in each and not each["grammar"]:
            del each["grammar"]
    return trial if VALID.is_valid(trial) else None


def same(a, b):
    """Whether two answers say the same of a clause: the same fields, whatever they leave as the rest."""
    norm = lambda fields: sorted(json.dumps(f, ensure_ascii=False, sort_keys=True) for f in fields)
    return a is not None and b is not None and norm(a[0]) == norm(b[0])


def shared(a, b):
    """The fields two answers both give, where they do not say the same of a clause."""
    return [f for f in a[0] if f in b[0]] if a is not None and b is not None else []


def there(entry, item):
    """Whether the clause still stands in the note it was read from."""
    try:
        holder = holders(entry["lexemes"][item["lexeme"]])[item["holder"]]
    except (IndexError, KeyError):
        return False
    return item["clause"] in clauses((holder.get("grammar") or {}).get("note"))


def answers(kind):
    """(batch name, item, what the answer says of it) for every answered clause."""
    for path in sorted((WORK / kind).glob("*.json")):
        batch = json.loads((WORK / "batches" / path.name).read_text(encoding="utf-8"))
        said = {i.get("n"): i for i in json.loads(path.read_text(encoding="utf-8"))["answer"].get("items", [])}
        for n, item in enumerate(batch["items"], 1):
            if n in said:
                yield path.name, n, batch["lang"], item, read({**item, "lang": batch["lang"]}, said[n])


def healthy(lang, path, entry):
    """Whether the dictionary would still take the entry: what ingest makes of it has no fault the check names."""
    meta_path = path.with_name(path.stem + ".meta.json")
    meta = {**(json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}), "writer": path.parent.parent.name}
    try:
        return not repair_v4.clean_faults(lang, repair_v4.cleaned(lang, entry, meta))
    except repair_v4.PROGRAM_FAULTS:
        # The program's fault, not the entry's. Answering "no" here for the new entry and the old one alike made
        # them look equally sound, and a pass that writes "unless the new one is worse" wrote unchecked. Stop.
        raise
    except Exception:
        return False


def apply(dry_run=False, agreed_only=False):
    """Write the first model's answers into the written files. Says what was done, by key. Where the second model
    gives other fields, only those both give are written, and the clause stays whole."""
    second = {(name, n): got for name, n, _, _, got in answers("second")} if (WORK / "second").exists() else {}
    counts, files, chosen, said = Counter(), {}, [], {}
    for name, n, lang, item, got in answers("first"):
        if got is None:
            counts["an answer the keys do not allow"] += 1
            continue
        fields, rest = got
        if not fields:
            counts["no field"] += 1
            continue
        part = False
        if (name, n) in second and not same(got, second[name, n]):
            fields, rest, part = shared(got, second[name, n]), item["clause"], True  # what both give, beside the clause as it stands
            if not fields:
                counts["the second model reads it otherwise"] += 1
                continue
        if agreed_only and (name, n) not in second:
            counts["not read by the second model"] += 1
            continue
        chosen.append((lang, item, fields, rest, part))
        for key, _, _ in fields:  # which notes of a lexeme state a key of the word
            said.setdefault((item["writer"], lang, item["headword"], item["lexeme"]), {}).setdefault(key, set()).add(item["holder"])
    for lang, item, fields, rest, part in chosen:
        item = {**item, "said": said[item["writer"], lang, item["headword"], item["lexeme"]]}
        path = OUT / item["writer"] / lang / f"{item['headword']}.json"
        if path not in files:
            text = path.read_text(encoding="utf-8")
            files[path] = (lang, json.loads(text), [], text)
        if not there(files[path][1], item):
            counts["not in the note any more"] += 1
            continue
        if part:
            counts["the two differ: the fields both give, beside the clause as it stands"] += 1
        mended = mend(lang, files[path][1], item, fields, rest)
        if mended is None:
            counts["refused by a guard"] += 1
            for key, _, _ in fields:
                counts[f"  refused with {key}"] += 1
            continue
        files[path] = (lang, mended, files[path][2] + [fields], files[path][3])
    changed = 0
    for path, (lang, entry, read_in, loaded) in files.items():
        text = json.dumps(entry, ensure_ascii=False, indent=1) + "\n"
        before = path.read_text(encoding="utf-8")
        if text == before:
            continue
        if before != loaded:
            counts["left as it was: the file was written by someone else meanwhile"] += len(read_in)
            continue
        if not healthy(lang, path, entry) and healthy(lang, path, json.loads(before)):
            counts["left as it was: the dictionary's check would keep the entry out"] += len(read_in)
            continue
        changed += 1
        counts["clauses read into fields"] += len(read_in)
        for fields in read_in:
            for key, _, _ in fields:
                counts[f"  {key}"] += 1
        if not dry_run:
            path.write_text(text, encoding="utf-8")
    counts["files changed" if not dry_run else "files that would change"] = changed
    return counts


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["collect", "ask", "check", "apply"])
    ap.add_argument("--langs", default="en,de,fr,es,it,pt")
    ap.add_argument("--model", default="opus")
    ap.add_argument("--effort", default="medium")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--limit", type=int, default=0, help="ask: the most batches of this run")
    ap.add_argument("--batches", type=int, default=12, help="check: how many batches the second model reads, spread over the languages; 0 is all")
    ap.add_argument("--without-trigger", action="store_true", help="collect: the clauses with no trigger word (into a folder of their own)")
    ap.add_argument("--every-clause", action="store_true", help="collect: every clause the rules leave, with a trigger word or without")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--agreed-only", action="store_true", help="apply: only the clauses the second model read too, and read the same")
    a = ap.parse_args()
    if a.step == "collect":
        for (lang, what), n in sorted(collect(a.langs.split(","), None if a.every_clause else not a.without_trigger).items()):
            print(f"{lang} {what}: {n}")
    elif a.step == "ask":
        names = sorted(p.name for p in (WORK / "batches").glob("*.json"))
        names = [n for n in names if not (WORK / "first" / n).exists()]
        cost = run("first", lambda batch: ask_claude(batch, a.model, a.effort), names[:a.limit] if a.limit else names, a.workers)
        print(f"asked {len(names[:a.limit] if a.limit else names)} batches, ${cost:.2f} of plan usage as the CLI counts it")
    elif a.step == "check":
        names = sorted(p.name for p in (WORK / "first").glob("*.json"))
        step = max(1, len(names) // a.batches) if a.batches else 1
        run("second", ask_codex, names[::step][:a.batches or None], a.workers)
        second = {(name, n): got for name, n, _, _, got in answers("second")}
        agree = Counter()
        for name, n, _, item, got in answers("first"):
            if (name, n) in second:
                other = second[name, n]
                has = lambda g: bool(g and g[0])
                agree["both give no field" if not has(got) and not has(other) else "the same fields" if same(got, other)
                      else "only the first gives a field" if has(got) and not has(other)
                      else "only the second gives a field" if has(other) and not has(got) else "different fields"] += 1
        for what, n in agree.most_common():
            print(f"{what}: {n}")
    else:
        for what, n in apply(dry_run=a.dry_run, agreed_only=a.agreed_only).items():
            print(f"{what}: {n}")
