"""The example entries: read from a reviewer's answer, checked, and shown by the prompt. Run from the repository root:
    scripts/.venv/bin/python -m pytest lexicon/tests -q
"""

import json
import re
import sys
from pathlib import Path

import jsonschema
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import check_v4  # noqa: E402
import gold_candidates  # noqa: E402
import ingest_v4  # noqa: E402
import measure  # noqa: E402
import prompting  # noqa: E402

HERE = Path(__file__).resolve().parents[1]
PINNED = {
    ("en", "v4.1"): "13c05636bb59", ("de", "v4.1"): "37779ccdeab0", ("fr", "v4.1"): "11b311efafbd", ("es", "v4.1"): "b7ae78b7d106", ("it", "v4.1"): "46fc6f88d993", ("pt", "v4.1"): "a51ff1e5df59",
    ("en", "v4.2"): "fc17d9bf16b5", ("de", "v4.2"): "b6d36680966c", ("fr", "v4.2"): "6253b994ff5b", ("es", "v4.2"): "2a49019b3872", ("it", "v4.2"): "2fec220b2a1d", ("pt", "v4.2"): "21f761ff10d5",
    ("en", "v4.3"): "e6615ab40a6b", ("de", "v4.3"): "bc8cfbca1124", ("fr", "v4.3"): "5418c0d89d60", ("es", "v4.3"): "7cf0386d9950", ("it", "v4.3"): "0c8f05818753", ("pt", "v4.3"): "58417a4d2947",
    ("en", "v4.4"): "ea3693cc8e6c", ("de", "v4.4"): "264072a754c8", ("fr", "v4.4"): "b42f719d2bef", ("es", "v4.4"): "9f4ac7938249", ("it", "v4.4"): "e0a358f349be", ("pt", "v4.4"): "fb3233860b89",
    ("en", "v4.5"): "01e3c8b0c49c", ("de", "v4.5"): "3a6bbf9411f3", ("fr", "v4.5"): "cb91c0a2c441", ("es", "v4.5"): "49554113c543", ("it", "v4.5"): "1696c5fba6f0", ("pt", "v4.5"): "a55595cc20b8",
    ("en", "v4.6"): "646cc0969f58", ("de", "v4.6"): "46fa8ef481dd", ("fr", "v4.6"): "64d5e683fb3a", ("es", "v4.6"): "a760a331ee23", ("it", "v4.6"): "fc32ca7cc518", ("pt", "v4.6"): "b00e003b42a2",
    ("en", "v4.7"): "7f06d29d61de", ("de", "v4.7"): "a48e9cbea96f", ("fr", "v4.7"): "ecf8f8c27d3b", ("es", "v4.7"): "8a253d1aa72f", ("it", "v4.7"): "01f677cf0983", ("pt", "v4.7"): "635fcd1314f9",
    ("ru", "v4.7"): "1810f2bff60b",  # Russian is a target language from 18 November 2026; its trial entries carry the hash of the text they saw
    ("en", "v4.8"): "f298d9db6658", ("de", "v4.8"): "b59c0058756f", ("fr", "v4.8"): "486527168595", ("es", "v4.8"): "3230c0c6651d", ("it", "v4.8"): "f4d69f46053b", ("pt", "v4.8"): "8aed3b320562",
    ("ru", "v4.8"): "db13d034811d",
    ("en", "v4.9"): "5e602bd929d2", ("de", "v4.9"): "d7c709f42cfb", ("fr", "v4.9"): "43f042aac05d", ("es", "v4.9"): "c6178b955f4a", ("it", "v4.9"): "b7d74e48cacd", ("pt", "v4.9"): "04fee836e73f",
    ("ru", "v4.9"): "ff654aec68b6",
    ("en", "v4.10"): "4b174049fe16", ("de", "v4.10"): "3b83da400282", ("fr", "v4.10"): "a507e377f954", ("es", "v4.10"): "f8933652c84d", ("it", "v4.10"): "39270e0050b8", ("pt", "v4.10"): "6cbc964f09ff",
    ("ru", "v4.10"): "6e0a52496465",
    # v4.10e is v4.10 with a section on the evidence a request may carry: a trial of 280 words, 19 November 2026
    ("en", "v4.10e"): "9cdb06b4b41b", ("de", "v4.10e"): "a411b3cf6fad", ("fr", "v4.10e"): "d5c21856aa6a", ("es", "v4.10e"): "149125cb9743", ("it", "v4.10e"): "db1186932c70", ("pt", "v4.10e"): "78120b967066",
    ("ru", "v4.10e"): "0e5bf0d7ef22",
    # v4.11 is v4.10 with a clause on a way of saying the word: when it is the one said. 19 November 2026
    ("en", "v4.11"): "545c3ad5b3a0", ("de", "v4.11"): "538c084de06c", ("fr", "v4.11"): "04c9a50402d4", ("es", "v4.11"): "7155181f910f", ("it", "v4.11"): "6f801896c2cf", ("pt", "v4.11"): "46b24b58a24d",
    ("ru", "v4.11"): "fd77e02de637",
    # v4.11e is v4.11 with a section on two blocks of evidence, the English Wiktionary's and the language's own: 280 trial words, 19 November 2026
    ("en", "v4.11e"): "ff05df5603d0", ("de", "v4.11e"): "2912ba3a9f4d", ("fr", "v4.11e"): "a4d60b17ad2a", ("es", "v4.11e"): "2db413529493", ("it", "v4.11e"): "2cbb7a9b3db0", ("pt", "v4.11e"): "2e5370a12448",
    ("ru", "v4.11e"): "b741f9f5e9bf",
    # v4.12 is v4.11 with "initial" in place of the French "h_aspire": how the word before treats the start of a word,
    # for every word whose first sound does not decide it. Only the French prompt changed. 22 December 2026
    ("en", "v4.12"): "545c3ad5b3a0", ("de", "v4.12"): "538c084de06c", ("fr", "v4.12"): "1772e8dab3a4", ("es", "v4.12"): "7155181f910f", ("it", "v4.12"): "6f801896c2cf", ("pt", "v4.12"): "46b24b58a24d",
    ("ru", "v4.12"): "fd77e02de637",
    # v4.13 is v4.12 with "initial" asked of an Italian word too: one in h, with the sound of w, with that of y written u,
    # or in sw-. Only the Italian prompt changed. 22 December 2026
    ("en", "v4.13"): "545c3ad5b3a0", ("de", "v4.13"): "538c084de06c", ("fr", "v4.13"): "1772e8dab3a4", ("es", "v4.13"): "7155181f910f", ("it", "v4.13"): "d57f501f63eb", ("pt", "v4.13"): "46b24b58a24d",
    ("ru", "v4.13"): "fd77e02de637",
    # v4.14 is v4.13 with a reading asked to say in code, beside its context, what decides that it is the one said:
    # "before" (Vowel, Cons, Pause) and "weak". Every language's prompt has the sentence; the French one also says that a
    # linking form (grand /ˈɡʁɑ̃t/) is a further reading, where it said that liaison consonants are not written.
    # 22 December 2026
    ("en", "v4.14"): "1ddd72e5fa34", ("de", "v4.14"): "b501b7e4580e", ("fr", "v4.14"): "0bf51ba27e4d", ("es", "v4.14"): "bdbbd4ae8f0e", ("it", "v4.14"): "b0c8722e5be5", ("pt", "v4.14"): "38d063cfa9e0",
    ("ru", "v4.14"): "e95a796b3ec4",
    # v4.15 is v4.14 with a form whose sound the headword does not give listed with its sound, also where it is regular
    # and not said in a note: one sentence in every language's prompt. The Italian one asks a regular verb for its
    # present 1sg with its reading (àbito), the French one for a verb form written like another word (ils couvent).
    # 23 December 2026
    ("en", "v4.15"): "cdc16d0262ae", ("de", "v4.15"): "c0b7337e2348", ("fr", "v4.15"): "2818e3dc9743", ("es", "v4.15"): "6d418839b48e", ("it", "v4.15"): "8e281a8459c0", ("pt", "v4.15"): "99f6cc9a3d39",
    ("ru", "v4.15"): "6c7f68601f5e",
    # v4.16 is v4.15 with one paragraph in every language's prompt: a form of a pronoun, a determiner or an auxiliary
    # that the learner's dictionaries enter as a headword (them, is, ihm, les, sont) is a lexeme of its own and no
    # longer a reject, with a form_of relation that says which form it is. 23 December 2026
    ("en", "v4.16"): "4eced244796d", ("de", "v4.16"): "6f4aa30d5bdc", ("fr", "v4.16"): "3360a7b37be1", ("es", "v4.16"): "55e949e25a1e", ("it", "v4.16"): "888b396c49f4", ("pt", "v4.16"): "42c32f1bab45",
    ("ru", "v4.16"): "35e858c8f81c",
    # v4.17 is v4.16 with one sentence in every language's prompt: the note never names a form or says what the forms
    # are (a feminine, a plural, "same form in the plural" are listed forms; one form for both genders is gender Com;
    # mostly met in one number is number with mainly), and gender Com explained for an adjective. The Spanish and the
    # Portuguese examples, which taught the note ("same form for masculine and feminine; plural enormes"), say it in
    # those fields (gold/v4.17). 23 December 2026
    ("en", "v4.17"): "37c9c7be9dc5", ("de", "v4.17"): "7151c2947ee9", ("fr", "v4.17"): "c6d0588db879", ("es", "v4.17"): "1fd7875173b5", ("it", "v4.17"): "5443a2e77d8e", ("pt", "v4.17"): "8ec535507b27",
    ("ru", "v4.17"): "7f37737ee54f",
    # v4.18 is v4.17 with five grammar keys for what the notes said of how a word is used (article, agreement,
    # placement, used_in, and "often" beside "mainly"), position Attr for a noun used before another noun, and the
    # rule that a note never says what a key, a frame or a second spelling says. 23 December 2026
    ("en", "v4.18"): "50d41d5ff987", ("de", "v4.18"): "db0b62f38ca2", ("fr", "v4.18"): "f566e813c665", ("es", "v4.18"): "dd17050c9ea7", ("it", "v4.18"): "d67f13b947ea", ("pt", "v4.18"): "2bf9249b600a",
    ("ru", "v4.18"): "a18166a86dc9",
    # v4.19 is v4.18 with a spelling's "frequency" (mainly, often), the relations only_in and mainly_in to the phrase
    # a word lives in and inflects_like to the verb a verb is conjugated like, and the note told never to say any of
    # them, nor "declined like an adjective" beside declension adjectival. 23 December 2026
    ("en", "v4.19"): "f9e7935e7bb5", ("de", "v4.19"): "d3d5df20ea59", ("fr", "v4.19"): "307ec01c3551", ("es", "v4.19"): "5f8911d362df", ("it", "v4.19"): "f699c0203976", ("pt", "v4.19"): "48ff1b8289a1",
    ("ru", "v4.19"): "db7260230dc3", ("uk", "v4.19"): "c192b70577e1", ("pl", "v4.19"): "05e928e38f65", ("nl", "v4.19"): "f87eefba1e14",
    # v4.20 is v4.19 with eight grammar keys for what the notes said (gender_also, loan, trademark, italics, respelling,
    # sentence_place, parenthetical, copula) and "sometimes" as the third level beside "mainly" and "often", which
    # reflexive takes too. 23 December 2026
    ("en", "v4.20"): "5c49fbd2f214", ("de", "v4.20"): "bd11f5a16b7d", ("fr", "v4.20"): "897d95d0f13e", ("es", "v4.20"): "5b850a5aa76a", ("it", "v4.20"): "17ae5d731a6b", ("pt", "v4.20"): "358f5042a144",
    ("ru", "v4.20"): "22d23ddeada3", ("uk", "v4.20"): "254e6251e087", ("pl", "v4.20"): "8d9f59b7e7f4", ("nl", "v4.20"): "d41ec6fa0286",
    # v4.21 is v4.20 with the keys for what the notes still said: beside, said_of, reflexive_meaning, not_used_in,
    # gender_fixed, collective, address, title, stands_alone, proverb, defective, num_type, also_as, object_case,
    # reflexive_case and mood_after, a form's "frequency", and the relations short_form and short_for. 24 December 2026
    ("en", "v4.21"): "a71bf28b526d", ("de", "v4.21"): "da35fa56bb80", ("fr", "v4.21"): "c98460aebd48", ("es", "v4.21"): "373e70a504f2", ("it", "v4.21"): "17679c2b74a8", ("pt", "v4.21"): "0b138fbe059d",
    ("ru", "v4.21"): "a06bd15a75e9", ("uk", "v4.21"): "b3409e31508f", ("pl", "v4.21"): "ab4a4c83fc5d", ("nl", "v4.21"): "f504774f411b",
    # v4.22 is v4.21 with every remark a reader reads written in the language of the entry, as the definition is: the
    # note, a form's note, a pronunciation's "context", a relation's "why" and the "words" of said_of were asked for in
    # English until now. The examples that carried such a remark say it in their language (gold/v4.22). 24 December 2026
    ("en", "v4.22"): "e56fb2505cc7", ("de", "v4.22"): "d38ec74d2901", ("fr", "v4.22"): "3410758decaf", ("es", "v4.22"): "defe3c7a09e9", ("it", "v4.22"): "3208405ed7ef", ("pt", "v4.22"): "702321396aa4",
    ("ru", "v4.22"): "de48eee88240", ("uk", "v4.22"): "f078b6d1550c", ("pl", "v4.22"): "8ecf8836f2af", ("nl", "v4.22"): "493a51223a7a",
    # v4.23 is v4.22 with what the notes on Polish, Russian and Ukrainian forms said as values of features, named as
    # the dictionaries of those languages mark them: Gender Vir and Nvir (mos, nmos), Variant Short (кратк. ф.), Case
    # Loc2 (местн.), PrepCase Pre and Npr (з прийм.), and aspect Both for a verb of both aspects. 24 December 2026
    ("en", "v4.23"): "f9670c6cbc70", ("de", "v4.23"): "9910d6657104", ("fr", "v4.23"): "aaa303e39c9f", ("es", "v4.23"): "acc68bfab908", ("it", "v4.23"): "725c6061ff28", ("pt", "v4.23"): "f4645300a6aa",
    ("ru", "v4.23"): "285279bd12d9", ("uk", "v4.23"): "e5c83bfe5687", ("pl", "v4.23"): "ac64651ebe31", ("nl", "v4.23"): "4e216a4738ac",
    # v4.24 is v4.23 with four things the dictionaries of the languages print: a form says what it stands before
    # (Before, Placement), an Italian word that the next consonant is doubled after it (next_start), a French spelling
    # that the 1990 rectifications introduced it (reformed), and Spanish la hache its initial. 25 December 2026
    ("en", "v4.24"): "b8f89c87aeb5", ("de", "v4.24"): "f6cdcc911805", ("fr", "v4.24"): "9567f266ffdd", ("es", "v4.24"): "341e5de240ea", ("it", "v4.24"): "0bb6eaf4cf1b", ("pt", "v4.24"): "c6f05c5e52df",
    ("ru", "v4.24"): "2cb61751c24e", ("uk", "v4.24"): "f397d5486f81", ("pl", "v4.24"): "65b463707612", ("nl", "v4.24"): "9a481aae3868",
    # v4.25 is v4.24 with the Spanish sentence on the article changed and nothing else: a feminine noun in stressed a
    # says which article it takes in initial, Vowel for el agua and Cons for la hache, and not in a note. The other
    # languages' prompts are v4.24's to the letter. 25 December 2026
    ("en", "v4.25"): "b8f89c87aeb5", ("de", "v4.25"): "f6cdcc911805", ("fr", "v4.25"): "9567f266ffdd", ("es", "v4.25"): "5ce03fc42f1a", ("it", "v4.25"): "0bb6eaf4cf1b", ("pt", "v4.25"): "c6f05c5e52df",
    ("ru", "v4.25"): "2cb61751c24e", ("uk", "v4.25"): "f397d5486f81", ("pl", "v4.25"): "65b463707612", ("nl", "v4.25"): "9a481aae3868",
    # v4.26: an abbreviation readers meet in running text is a lemma (etc., z. B., Mme, USA): kind "abbreviation", its
    # lemma written with its points and capitals, short_for the full expression, and "read" in the grammar for how it
    # is said aloud. Offered without its points or capitals (etc, usa) it is still a reject. 25 December 2026
    ("en", "v4.26"): "88702ac1b438", ("de", "v4.26"): "9e69f2511434", ("fr", "v4.26"): "fa62ea497ab9", ("es", "v4.26"): "79e3aaa51dbf", ("it", "v4.26"): "d3704b1ec21e", ("pt", "v4.26"): "3308d18a8bc9",
    ("ru", "v4.26"): "f595864cb19e", ("uk", "v4.26"): "c51e3891a855", ("pl", "v4.26"): "17b8b1487393", ("nl", "v4.26"): "fa270343f4d5",
    # v4.27 is v4.26 with one sentence put right, an hour later: an abbreviation offered in small letters (usa, tv) is
    # written with its capitals, as the entries tv and dvd were; only one offered without its points is a reject.
    ("en", "v4.27"): "3b91544bd765", ("de", "v4.27"): "0710cf72f493", ("fr", "v4.27"): "74dafe2293fb", ("es", "v4.27"): "1d71f4cc4d86", ("it", "v4.27"): "bc199a3f1bc6", ("pt", "v4.27"): "3e4e94c794da",
    ("ru", "v4.27"): "f79a0eddb46a", ("uk", "v4.27"): "d364ea78c0bc", ("pl", "v4.27"): "0114c872a059", ("nl", "v4.27"): "a99e14e9cbdd",
    # v4.28: Swedish and Turkish are written. Their rules stand in the per-language tables; the template gains the cases a
    # Turkish word governs (object_case Abl, Ins, Loc) and the verbs made from verbs (causative_of, passive_of,
    # reciprocal_of, reflexive_of), so the other languages' prompts change by those two passages. 25 December 2026
    ("en", "v4.28"): "a4414df8aa30", ("de", "v4.28"): "c9fefc9a95e8", ("fr", "v4.28"): "75d876ed750f", ("es", "v4.28"): "a92f826baeda", ("it", "v4.28"): "82069b0b86c5", ("pt", "v4.28"): "48c13806f902",
    ("ru", "v4.28"): "e6a4b8995a6d", ("uk", "v4.28"): "7ccb394cd5ba", ("pl", "v4.28"): "f0a5f6964d5d", ("nl", "v4.28"): "7d81186309d4", ("sv", "v4.28"): "49f588905222", ("tr", "v4.28"): "0a799cc25548",
    # v4.29: Polish, Dutch and Ukrainian get full rules of their own (forms, notes, frames, spelling) and Polish and Dutch a
    # closed list of sound symbols; the template gains six fields (Hum, Style, Degree=Dim, after_number, aspect_also,
    # be_with) and the sentence that keeps "us" out of the entry of "US".
    ("en", "v4.29"): "13e349ee1718", ("de", "v4.29"): "7fa44c638c32", ("fr", "v4.29"): "2650e9af811f", ("es", "v4.29"): "b0486b0df9c4", ("it", "v4.29"): "d384536a7934", ("pt", "v4.29"): "eb5ab1941de7",
    ("ru", "v4.29"): "d1b415127b42", ("uk", "v4.29"): "0f660c427920", ("pl", "v4.29"): "d021f35d4e92", ("nl", "v4.29"): "c140df818cdd", ("sv", "v4.29"): "a4c9cda9d210", ("tr", "v4.29"): "e7c1def0490e",
    # v4.30: Polish, Dutch and Ukrainian are shown their five reviewed example entries; the other nine prompts are v4.29's.
    ("en", "v4.30"): "13e349ee1718", ("de", "v4.30"): "7fa44c638c32", ("fr", "v4.30"): "2650e9af811f", ("es", "v4.30"): "b0486b0df9c4", ("it", "v4.30"): "d384536a7934", ("pt", "v4.30"): "eb5ab1941de7",
    ("ru", "v4.30"): "d1b415127b42", ("uk", "v4.30"): "293afe5b26a1", ("pl", "v4.30"): "f5c4130b2bdb", ("nl", "v4.30"): "1c2bd5edd948", ("sv", "v4.30"): "a4c9cda9d210", ("tr", "v4.30"): "e7c1def0490e",
    # v4.31: the template names valency_also, a form's "frequency": "rarely" and Reformed=Yes, so every prompt changes; Swedish
    # and Turkish are shown their five reviewed example entries and told what their trial entries got wrong more than once.
    ("en", "v4.31"): "40b186e8b714", ("de", "v4.31"): "35abe425dd01", ("fr", "v4.31"): "eaed185c12b2", ("es", "v4.31"): "cc1745a861e7", ("it", "v4.31"): "043dd3b1e6f7", ("pt", "v4.31"): "a35c74dcb45b",
    ("ru", "v4.31"): "ed3b2d736329", ("uk", "v4.31"): "0bbfe9727a85", ("pl", "v4.31"): "deee6c9f6d34", ("nl", "v4.31"): "a5b9a55cc98b", ("sv", "v4.31"): "985b1a6fe98b", ("tr", "v4.31"): "a8d4b4c55059",
    # v4.32: the Dutch note says irregular true and no conjugation for zijn, hebben, kunnen, as every written Dutch entry
    # does, where v4.29 named "irregular" as a conjugation; the other eleven prompts are v4.31's.
    ("en", "v4.32"): "40b186e8b714", ("de", "v4.32"): "35abe425dd01", ("fr", "v4.32"): "eaed185c12b2", ("es", "v4.32"): "cc1745a861e7", ("it", "v4.32"): "043dd3b1e6f7", ("pt", "v4.32"): "a35c74dcb45b",
    ("ru", "v4.32"): "ed3b2d736329", ("uk", "v4.32"): "0bbfe9727a85", ("pl", "v4.32"): "deee6c9f6d34", ("nl", "v4.32"): "6a08a50eb3c7", ("sv", "v4.32"): "985b1a6fe98b", ("tr", "v4.32"): "a8d4b4c55059",
    # v4.33: the lexemes of a headword are listed the most used first, as the senses of a lexeme always were; one sentence
    # more in every language's prompt.
    ("en", "v4.33"): "5153e8c902c6", ("de", "v4.33"): "e686a9915834", ("fr", "v4.33"): "4a7d9fdfa57a", ("es", "v4.33"): "938ddbeb202d", ("it", "v4.33"): "19155180e9bf", ("pt", "v4.33"): "4b87744842a5",
    ("ru", "v4.33"): "8c18911bd5c6", ("uk", "v4.33"): "9eb4a515d299", ("pl", "v4.33"): "be08ec20a258", ("nl", "v4.33"): "fdb0e715e159", ("sv", "v4.33"): "eda78d876d73", ("tr", "v4.33"): "c276981ba741",
    # v4.34: a form of Ukrainian or Italian carries its reading and no ipa, as a Russian one always did (prompting.PRONUNCIATION_GUIDE);
    # the other ten prompts are v4.33's.
    ("en", "v4.34"): "5153e8c902c6", ("de", "v4.34"): "e686a9915834", ("fr", "v4.34"): "4a7d9fdfa57a", ("es", "v4.34"): "938ddbeb202d", ("it", "v4.34"): "6c1a5dba06b4", ("pt", "v4.34"): "4b87744842a5",
    ("ru", "v4.34"): "8c18911bd5c6", ("uk", "v4.34"): "cb6574aea92e", ("pl", "v4.34"): "be08ec20a258", ("nl", "v4.34"): "fdb0e715e159", ("sv", "v4.34"): "eda78d876d73", ("tr", "v4.34"): "c276981ba741",
    # v4.35: v4.34's form rule was a mistake and is undone (the voices are driven by the transcription): every prompt is v4.33's again.
    ("en", "v4.35"): "5153e8c902c6", ("de", "v4.35"): "e686a9915834", ("fr", "v4.35"): "4a7d9fdfa57a", ("es", "v4.35"): "938ddbeb202d", ("it", "v4.35"): "19155180e9bf", ("pt", "v4.35"): "4b87744842a5",
    ("ru", "v4.35"): "8c18911bd5c6", ("uk", "v4.35"): "9eb4a515d299", ("pl", "v4.35"): "be08ec20a258", ("nl", "v4.35"): "fdb0e715e159", ("sv", "v4.35"): "eda78d876d73", ("tr", "v4.35"): "c276981ba741",
    ("en", "v4.36"): "a9ec58e2ac24", ("de", "v4.36"): "b5093f4e3643", ("fr", "v4.36"): "8a8ae354e569", ("es", "v4.36"): "c30f0362486f", ("it", "v4.36"): "a45554381948", ("pt", "v4.36"): "b30b8248c9e7",
    ("ru", "v4.36"): "07f24a5d0749", ("uk", "v4.36"): "c1459a000708", ("pl", "v4.36"): "726834a94d81", ("nl", "v4.36"): "056d3c11e05e", ("sv", "v4.36"): "3b4a4553959a", ("tr", "v4.36"): "a6b6b3c57729",
}
ANSWER = """# Review

### 1. hill

**use with corrections** — valley is not a dependable antonym.

```json
{"language": "en", "headword": "hill", "lexemes": [{"lemma": "hill", "pos": "NOUN", "kind": "word",
 "components": [{"text": "hi", "lemma": "hi", "inflection": "fixed"}, {"text": "ll", "lemma": "ll", "inflection": "fixed"}],
 "pronunciations": [{"variety": "en-US", "ipa": "/ˈhɪl/"}],
 "senses": [{"definition": "an area of land that is higher than the land around it", "example": "We climbed to the top of the hill to watch the sunset.", "cefr": "A2"}]}]}
```

### 2. lake (noun)

**use as it is** — clear.

### 3. write

**do not use** — needs rebuilding.
"""


def test_a_reviewers_answer_is_read_by_headword_with_its_verdict():
    answers = gold_candidates.reviewed(ANSWER)
    assert {k: v[0] for k, v in answers.items()} == {"hill": "use with corrections", "lake": "use as it is", "write": "do not use"}
    assert answers["lake"][1] is None and answers["hill"][1]["headword"] == "hill"
    assert gold_candidates.settle(answers["hill"][1])["lexemes"][0]["components"][0] == {"text": "hi", "lemma": "hi", "inflects": "fixed"}


def test_an_answer_with_larger_headings_and_a_closing_section_is_read_too():
    answer = """# Review

| # | Candidate | Verdict |
|---|---|---|
| 1 | lunes | **use as it is** |

## 1. lunes

**use as it is** — clear.

## 2. matar

**do not use** — rebuild.

## Final demonstration set

**use with corrections** is what the others need.

```json
{"not": "an entry"}
```
"""
    assert gold_candidates.reviewed(answer) == {"lunes": ("use as it is", None), "matar": ("do not use", None)}


def test_an_example_gets_the_dots_its_reviewer_left_out(tmp_path, monkeypatch):
    monkeypatch.setattr(gold_candidates, "GOLD", tmp_path)
    (tmp_path / "candidates").mkdir()
    candidate = {"language": "en", "headword": "allow", "lexemes": [{"lemma": "allow", "pos": "VERB", "kind": "word",
                 "pronunciations": [{"variety": "en-US", "ipa": "/əˈlaʊ/"}],
                 "senses": [{"definition": "to let someone do something they want to do", "example": "My parents never allow me to stay out late.", "cefr": "A2"}]}]}
    (tmp_path / "candidates" / "en.json").write_text(json.dumps([{"kind": "verb", "zipf": 5.0, "entry": candidate}]))
    answer = tmp_path / "answer.md"
    answer.write_text("## 1. allow\n\n**use as it is** — fine.\n", encoding="utf-8")
    assert gold_candidates.take("en", answer, ["allow"])[0]["lexemes"][0]["pronunciations"][0]["ipa"] == "/ə.ˈlaʊ/"


def test_our_own_correction_is_applied_on_top_of_the_reviewers_and_must_lead_somewhere(tmp_path, monkeypatch):
    monkeypatch.setattr(gold_candidates, "GOLD", tmp_path)
    (tmp_path / "candidates").mkdir()
    (tmp_path / "candidates" / "en.json").write_text("[]")
    (tmp_path / "own").mkdir()
    answer = tmp_path / "answer.md"
    answer.write_text(ANSWER, encoding="utf-8")
    own = [{"headword": "hill", "path": "lexemes.0.senses.0.cefr", "value": "A1", "why": "a test"}]
    (tmp_path / "own" / "en.json").write_text(json.dumps(own))
    assert gold_candidates.take("en", answer, ["hill"])[0]["lexemes"][0]["senses"][0]["cefr"] == "A1"
    own[0]["path"] = "lexemes.0.senses.0.grammar.note"
    (tmp_path / "own" / "en.json").write_text(json.dumps(own))
    with pytest.raises(KeyError):
        gold_candidates.take("en", answer, ["hill"])


def test_an_entry_the_reviewer_refused_never_becomes_an_example(tmp_path, monkeypatch):
    monkeypatch.setattr(gold_candidates, "GOLD", tmp_path)
    (tmp_path / "candidates").mkdir()
    (tmp_path / "candidates" / "en.json").write_text("[]")
    answer = tmp_path / "answer.md"
    answer.write_text(ANSWER, encoding="utf-8")
    with pytest.raises(SystemExit, match="write: the reviewer's verdict is do not use"):
        gold_candidates.take("en", answer, ["write"])
    with pytest.raises(SystemExit, match="lake: no corrected entry"):
        gold_candidates.take("en", answer, ["lake"])
    assert [e["headword"] for e in gold_candidates.take("en", answer, ["hill"])] == ["hill"]


def test_the_examples_in_the_repository_are_valid_and_faultless():
    schema = json.loads((HERE / "entry.schema.v4.json").read_text())
    for first in sorted((HERE / "gold").glob("??.json")):
        lang = first.stem
        inventories = {v: check_v4.symbols(v) for v in prompting.VARIETIES[lang]}
        for entry in json.loads(first.read_text(encoding="utf-8")):
            jsonschema.validate(entry, schema)
        shown = prompting.gold_path(lang, prompting.PROMPT_VERSION)  # what a writer is shown today has no fault at all
        for entry in json.loads(shown.read_text(encoding="utf-8")):
            jsonschema.validate(entry, schema)
            assert check_v4.check(lang, entry, inventories, None) == [], entry["headword"]


def test_from_v4_8_a_frame_has_an_open_place_and_the_words_company_is_a_collocation():
    assert prompting.gold_path("de", "v4.7").resolve() == HERE / "gold" / "de.json" and prompting.gold_path("de", "v4.8").resolve() == HERE / "gold" / "v4.8" / "de.json"
    for lang in prompting.TARGET_LANGUAGES + prompting.PILOT_LANGUAGES:
        new, old = prompting.system_prompt(lang, "v4.8"), prompting.system_prompt(lang, "v4.7")
        assert "\nCollocations. " in new and "Collocations. " not in old and '"collocations": [' in new and '"collocations"' not in old
        assert prompting.FRAME_PLACES_V4[lang] in new and prompting.COLLOCATIONS_V4[lang] in new and "{" not in new.split("# Output")[0].split("Frames. ")[1][:1500]
        # the three tables agree: what the prompt tells a writer to write is what ingest reads as an open place and leaves as it is
        text = prompting.FRAME_PLACES_V4[lang]
        frames = re.findall(r'"([^"]+)"', text.split(": ", 1)[1]) if lang != "ja" else text.rsplit(": ", 1)[1].rstrip(".").split(", ")
        assert len(frames) >= 3, lang
        for frame in frames:
            lexeme = {"lemma": "x", "senses": [{"definition": "d", "example": "e", "cefr": "B1", "frames": [frame]}]}
            assert ingest_v4.settle_frames(lang, lexeme) == 0 and ingest_v4.sort_frames(lang, lexeme) == 0, (lang, frame)
        for pair in re.findall(r'"([^"]+)"', prompting.COLLOCATIONS_V4[lang]) or prompting.COLLOCATIONS_V4[lang].strip("()").split(", "):
            lexeme = {"lemma": "x", "senses": [{"definition": "d", "example": "e", "cefr": "B1", "frames": [pair]}]}
            assert ingest_v4.sort_frames(lang, lexeme) == 1 and lexeme["senses"][0] == {"definition": "d", "example": "e", "cefr": "B1", "collocations": [pair]}, (lang, pair)
        # v4.9: one pattern to a frame, the common company up to ten, and a note that hedges; v4.8 is as it was
        newest = prompting.system_prompt(lang, "v4.9")
        assert "One frame is one pattern" in newest and "at most ten" in newest and "One frame is one pattern" not in new and "at most ten" not in new
        assert 'A "note" is held to the same' in newest and 'A "note" is held to the same' not in new
    assert prompting.gold_path("es", "v4.9").resolve() == HERE / "gold" / "v4.9" / "es.json" and prompting.gold_path("de", "v4.9").resolve() == HERE / "gold" / "v4.8" / "de.json"
    assert "日本人" in prompting.system_prompt("ja", "v4.9") and "日本人" not in prompting.system_prompt("ja", "v4.8")
    for lang in ("ru", "ja"):  # their notes said how a frame is written before every language was told
        assert "not one collocation filled in" not in prompting.system_prompt("ru", "v4.8") and "〜を勉強する" in prompting.system_prompt("ja", "v4.8")


def test_v410_says_what_a_grammar_value_claims_and_what_is_a_frame():
    """The second sample's reviewers reported a value as a claim wherever an exception to it exists, a French adjective
    after its noun as wrongly "before a noun", and phrases that need a complement among the collocations. v4.10 says
    what a value states, what Attr means, and which phrases are frames; v4.9 is as it was written."""
    for lang in prompting.TARGET_LANGUAGES + prompting.PILOT_LANGUAGES:
        new, old = prompting.system_prompt(lang, "v4.10"), prompting.system_prompt(lang, "v4.9")
        for said in ("says how the word is ordinarily used", "on whichever side of the noun", '"in favour of sth", never "in favour of"',
                     "A collocation stands under the sense whose meaning it has"):
            assert said in new and said not in old, (lang, said)
        assert "says what holds without exception" in old and "says what holds without exception" not in new
    assert "Report a value" in measure.REVIEW and "ordinarily used" in measure.REVIEW  # the reviewer is told the same


def test_v410e_is_v410_with_the_evidence_section_and_nothing_else():
    for lang in prompting.TARGET_LANGUAGES:
        plain, shown = prompting.system_prompt(lang, "v4.10"), prompting.system_prompt(lang, "v4.10e")
        head, _, rest = shown.partition("# Evidence\n")
        assert rest and "never its notation" in rest and "do not follow its wording" in rest
        assert head + rest.partition("# Examples")[1] + rest.partition("# Examples")[2] == plain if "# Examples" in plain else head + "# Output" + rest.partition("# Output")[2] == plain
    request = prompting.user_prompt("de", {"headword": "Haus", "zipf": 5.9}, evidence="L1 NOUN · Neut\n  1.1 house")
    assert request.endswith("Evidence (Wiktionary):\nL1 NOUN · Neut\n  1.1 house") and "Evidence" not in prompting.user_prompt("de", {"headword": "Haus", "zipf": 5.9})


def test_v411_says_when_a_way_of_saying_the_word_is_the_one_said():
    """Before v4.11 a second transcription could say how common it is and nothing else, so "the" before a vowel,
    "six" before a consonant and "bath" in the north of England stood beside the first without a word, and a weak
    form was either left out or given a stress mark it does not have."""

    for lang in prompting.TARGET_LANGUAGES:
        new, old = prompting.system_prompt(lang, "v4.11"), prompting.system_prompt(lang, "v4.10")
        if lang in prompting.PRONUNCIATION_V4:
            assert prompting.PRONUNCIATION_V4[lang] in new and new == old
            continue
        head, _, rest = new.partition('Where you know what decides between the ways, say it in "context"')
        clause, _, tail = rest.partition("Use only these symbols:")
        assert "before a vowel sound" in clause and "weak form, usual in running speech" in clause and "without a stress mark" in clause
        assert head + "Use only these symbols:" + tail == old  # and nothing else moved
    validator = jsonschema.Draft202012Validator(json.loads(prompting.SCHEMA_PATH.read_text(encoding="utf-8")))
    entry = json.loads(prompting.schema_example_v4("v4.11"))
    entry["lexemes"][0]["pronunciations"].append({"variety": "en-GB", "ipa": "/liːd/", "context": "weak form, usual in running speech"})
    assert not list(validator.iter_errors(entry))
    entry["lexemes"][0]["pronunciations"][-1]["context"] = "x" * 81  # one short clause, like a form's note
    assert [e.message for e in validator.iter_errors(entry)]
    shown = measure.show({"lexemes": [{"lemma": "the", "pos": "DET", "pronunciations": [
        {"variety": "en-GB", "ipa": "/ˈðiː/"}, {"variety": "en-GB", "ipa": "/ðə/", "context": "weak form, usual in running speech"},
        {"variety": "en-GB", "ipa": "/ˈbæθ/", "note": "regional", "context": "north of England"}], "senses": []}]})
    assert "/ðə/ (en-GB: weak form, usual in running speech)" in shown and "/ˈbæθ/ (en-GB, regional: north of England)" in shown


def test_v411e_is_v411_with_a_section_on_two_blocks_of_evidence_and_nothing_else():
    """The first evidence trial showed the English Wiktionary's record alone, and the writer wrote as few senses as
    it was shown. v4.11e names the second block and says that a short block is not a word with few meanings."""
    for lang in prompting.TARGET_LANGUAGES:
        plain, shown = prompting.system_prompt(lang, "v4.11"), prompting.system_prompt(lang, "v4.11e")
        head, _, rest = shown.partition("# Evidence\n")
        section, mark, tail = rest.partition("# Examples" if "# Examples" in plain else "# Output")
        assert head + mark + tail == plain
        assert f"Meanings in the {prompting.LANG_NAME[lang]} Wiktionary" in section and "A short block is an editor who stopped" in section
        assert "never its notation" in section and "do not take over a definition" in section


def test_a_language_is_shown_its_examples_from_the_version_that_introduced_them():
    assert "# Examples" in prompting.system_prompt("en", "v4.3") and '"headword": "lake"' in prompting.system_prompt("en", "v4.3")
    assert "# Examples" not in prompting.system_prompt("en", "v4.2")
    assert "# Examples" not in prompting.system_prompt("de", "v4.3") and '"headword": "nötig"' in prompting.system_prompt("de", "v4.4")
    assert "# Examples" not in prompting.system_prompt("es", "v4.3") and '"headword": "lunes"' in prompting.system_prompt("es", "v4.4")
    assert "# Examples" not in prompting.system_prompt("fr", "v4.4") and '"headword": "hôpital"' in prompting.system_prompt("fr", "v4.5")
    assert "# Examples" not in prompting.system_prompt("it", "v4.5") and '"headword": "museo"' in prompting.system_prompt("it", "v4.6")
    assert "# Examples" not in prompting.system_prompt("pt", "v4.5") and '"headword": "computador"' in prompting.system_prompt("pt", "v4.6")
    assert "# Examples" not in prompting.system_prompt("sv", "v4.30") and '"headword": "tycka om"' in prompting.system_prompt("sv", "v4.31")
    assert "# Examples" not in prompting.system_prompt("tr", "v4.30") and '"headword": "rağmen"' in prompting.system_prompt("tr", "v4.31")
    # Every written language has reviewed examples since v4.31; a new one keeps its first prompts until its own ship.
    assert set(prompting.TARGET_LANGUAGES) - set(prompting.GOLD_SINCE) == set()
    for lang in prompting.TARGET_LANGUAGES:
        if lang not in prompting.GOLD_SINCE:
            assert "# Examples" not in prompting.system_prompt(lang)
        else:
            assert (HERE / "gold" / f"{lang}.json").exists()


def test_a_text_changed_in_a_version_does_not_reach_the_older_ones():
    assert "das Sterben" in prompting.system_prompt("de", "v4.4") and "das Sterben" not in prompting.system_prompt("de", "v4.3")
    assert "fallschirm" in prompting.system_prompt("de", "v4.3") and "fallschirm" in prompting.system_prompt("de", "v4.4")
    assert "1959" in prompting.system_prompt("es", "v4.4") and "1959" not in prompting.system_prompt("es", "v4.3")
    assert "sólo as an adverb, guión and fué are pre-reform" in prompting.system_prompt("es", "v4.3")
    for lang, word in (("fr", "être"), ("it", "essere")):
        assert f"is conjugated with {word}" in prompting.system_prompt(lang, "v4.5")
        assert f"is conjugated with {word}" not in prompting.system_prompt(lang, "v4.4")


def test_polish_and_dutch_have_a_closed_list_of_symbols_and_rules_of_their_own_from_v4_29():
    for lang, variety, word in (("pl", "pl-PL", "t͡ɕ"), ("nl", "nl-NL", "œy")):
        new, old = prompting.system_prompt_v4(lang, "v4.29"), prompting.system_prompt_v4(lang, "v4.28")
        assert f"Use only these symbols:\n{variety}: consonants" in new and word in new.split("Use only these symbols:")[1].split("\n")[1]
        assert "Use only these symbols" not in old and prompting.PRONUNCIATION_V4[lang] in old and prompting.PRONUNCIATION_V4[lang] not in new
    assert "studenci" in prompting.system_prompt_v4("pl", "v4.29") and "studenci" not in prompting.system_prompt_v4("pl", "v4.28")
    assert "Degree=Dim (huisje" in prompting.system_prompt_v4("nl", "v4.29") and "be_with Direction" in prompting.system_prompt_v4("nl", "v4.29")
    assert "conjugation 1 where the 3pl ends in -уть" in prompting.system_prompt_v4("uk", "v4.29")
    assert "us beside US" in prompting.system_prompt_v4("en", "v4.29") and "us beside US" not in prompting.system_prompt_v4("en", "v4.28")


def test_a_variety_keeps_its_old_sound_conventions_in_the_older_prompts():
    assert "ll as ʎ" in prompting.sounds_v4("es-ES", "v4.5") and " ʎ " in prompting.sounds_v4("es-ES", "v4.5")
    assert "ll and y are both ʝ" in prompting.sounds_v4("es-ES", "v4.6") and " ʎ " not in prompting.sounds_v4("es-ES", "v4.6").split(";")[0]
    assert "/ˈfatːo/" in prompting.sounds_v4("it-IT", "v4.5") and "/ˈfat.to/" in prompting.sounds_v4("it-IT", "v4.6")
    assert "ː" not in prompting.sounds_v4("it-IT", "v4.6") and prompting.sounds_v4("en-US", "v4.5") == prompting.sounds_v4("en-US", "v4.6")
    assert "unstressed o is u" in prompting.sounds_v4("pt-PT", "v4.6") and "never the rule alone" in prompting.sounds_v4("pt-PT", "v4.7")
    assert " i u; marks" in prompting.sounds_v4("en-GB", "v4.7") and "happy" not in prompting.sounds_v4("en-GB", "v4.6")
    assert '"mainly": ["position"]' in prompting.system_prompt("en", "v4.7") and '"mainly": [' not in prompting.system_prompt("en", "v4.6")


def test_a_prompt_that_entries_were_written_with_still_renders_to_the_letter():
    """The hash is in every entry's meta. A change to a prompt file, a rule table or an example file that moves
    one of these belongs in a new version."""
    assert {(lang, v): prompting.prompt_sha(lang, v) for lang, v in PINNED} == PINNED


def test_a_language_without_an_alphabet_gets_a_reading_and_limits_in_characters():
    ja = prompting.system_prompt("ja")
    assert "Broad IPA" not in ja and "Use only these symbols" not in ja and '"notation": "kana"' in ja
    assert "10 to 35 characters" in ja and "of 12 to 40 characters" in ja and "6 to 15 words" not in ja
    assert ja.index("# Spellings") < ja.index("# Pronunciation") < ja.index("# Grammar and forms") < ja.index("# Senses")
    assert "Broad IPA" in prompting.system_prompt("ru") and "6 to 15 words" in prompting.system_prompt("en")
    assert set(prompting.PILOT_LANGUAGES).isdisjoint(prompting.TARGET_LANGUAGES)


def test_verdicts_given_only_in_a_table_are_read_and_the_reviewers_numbered_prose_is_not_an_entry():
    answer = """## Verdicts

| Candidate | Verdict | Finding |
|---|---|---|
| 1. **вода** | **do not use** | Misses a sense. |
| 2. **возле** | **use with corrections** | Repeats synonyms. |

| No. | Headword | Verdict |
|---:|---|---|
| 3 | 鉛筆 | **use as it is** |

## Decisions

### 1. Pronunciation

Keep the broad transcription.

### 2. возле

```json
{"language": "ru", "headword": "возле", "lexemes": []}
```
"""
    read = gold_candidates.reviewed(answer)
    assert read == {"вода": ("do not use", None), "возле": ("use with corrections", {"language": "ru", "headword": "возле", "lexemes": []}),
                    "鉛筆": ("use as it is", None)}


def test_an_own_correction_with_a_null_value_takes_the_key_out():
    entry = {"lexemes": [{"grammar": {"countability": "Count", "classifier": "本"}}]}
    gold_candidates.amend(entry, "lexemes.0.grammar.countability", None)
    assert entry == {"lexemes": [{"grammar": {"classifier": "本"}}]}
