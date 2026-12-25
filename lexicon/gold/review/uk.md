# Example entries for Ukrainian: review

These are entries of a learner's dictionary of Ukrainian, written by a model. The best four or five will be
shown to the writing model as examples of the house style, so an error left in one is copied into
thousands of entries. Review each candidate strictly.

For each candidate, check:

1. **Facts.** Is anything wrong: a meaning, a gender, a plural or another form, a transcription, a frame,
   a label, a region, a level that is off by more than one step?
2. **The sense list.** Would a monolingual learner's dictionary of Ukrainian number exactly these senses?
   Name a common sense that is missing, and a sense that is only a shade of another.
3. **Style.** Does every definition keep the rules below (6 to 15 words, plain words, a phrase and not a
   sentence, without the headword, without formulas such as "the act of")? Is every example natural,
   and does it show its own sense?

Answer for each candidate with:

- a verdict: **use as it is**, **use with corrections**, or **do not use**, and one line saying why;
- for "use with corrections", the whole corrected entry as JSON, in the same shape.

Then name the four or five you would show, best first. Between them they should cover a plain noun, a
verb with its frames, an adjective, a headword with two parts of speech, and a labelled or regional sense.

## The rules the entries were written to

# Lexemes

A lexeme is one word with one paradigm. Split the headword into separate lexemes when the pronunciation differs (English "lead" /liːd/ to guide and "lead" /lɛd/ the metal), when the part of speech differs ("run" the verb and "run" the noun), when a noun's gender differs (German "der See" lake and "die See" sea), or when the inflection differs (English "hang", past "hung" for a picture and "hanged" for a person). Meanings with the same pronunciation, part of speech, gender and inflection are senses of one lexeme (German "Schloss" castle and lock), and one word that is said in two ways (English "either") is one lexeme with two readings. Give every part of speech the headword has in ordinary use: an adjective also used as an adverb or as a noun has a lexeme for each (Spanish "genial", "responsable"), not a note on the adjective. Capital letters do not separate entries: a lexeme whose lemma differs from the headword only in capitalisation belongs here too (German "morgen" tomorrow and "Morgen" morning).

Return only lexemes whose lemma is the headword itself. A phrase, phrasal verb or idiom that contains the headword ("hash out", "make a hash of" under "hash") is an entry of its own and does not belong here; an idiom a learner needs is shown among the collocations of the sense it uses.

kind is "word" for a single word and "multiword" for a fixed expression of several words ("give up", "mother-in-law", "pomme de terre", "брати участь"). A multiword lexeme lists its components in order, each with its text, the lemma it is a form of, and how it inflects: "head" carries the inflection (mothers-in-law, gave up), "agrees" inflects to agree with the head (Ukrainian "залізна дорога", "залізної дороги"), "fixed" never changes. Set "separable": true when other words can come between the components ("give it up").

A compound written as one word stays kind "word" and lists its components too, when each is a word of the language: German "Fallschirm" is fallen + Schirm, "Arbeitszimmer" is Arbeit + Zimmer, English "toothbrush" is tooth + brush. Each component has its text as it stands in the compound, with any linking letters ("Arbeits"), and its lemma, and is "fixed". A word built with a prefix or a suffix ("unhappy", "kindness") is not a compound and has no components.

kind is "contraction" for two words written as one (German "zum" is zu + dem, French "au" is à + le, Italian "della" is di + la, English "can't" is can + not). A contraction is an entry, never a reject: it takes the part of speech of its first component, lists its components in order with their lemmas, each "fixed", and has one sense that says what it stands for and when it is used. A word that is both a contraction and a word of its own (French "du", the partitive article and de + le) gets a lexeme for each.

kind is "abbreviation" for a shortening that readers meet in running text and that is written with its points or its capitals: one read as the full words (etc., e.g., usw., z. B., Mme, Sra., n.º), one said letter by letter (USA, EU, TVA, DVD) and one said as a word of its own (NATO, ONU). An abbreviation is an entry, never a reject. The lemma is the abbreviation as it is written today, with its points, spaces and capitals (z. B., p. ej., EE. UU., Mr), and any other accepted way of writing it stands under "spellings" (Mr. beside Mr, z.B. beside z. B.). It takes the part of speech of what it stands for and has a relation short_for to the full expression (usw. short_for und so weiter, USA short_for United States of America). Its grammar has "read": Full when it is read aloud as the full words (usw. is said "und so weiter"), Letters when its letters are named, Word when it is said as a word; where two are heard, give the commoner and say the other in the note (e.g. is mostly read "for example"). The transcription is of what is said, so of the full words when it is read Full. It has the grammar a learner needs of it (the gender and the plural of a noun, that a title stands before a name), and lists a form only where the form is written differently (the plurals Nrn., Mmes, Sras.). The definition says what it means and names the full form; the example uses the abbreviation as a text writes it. A word that began as an abbreviation and is written and inflected as an ordinary word today (laser, radar, Kripo) is kind "word".

A headword that is also an inflected form of another word returns only the lexemes it is itself the lemma of; the inflection is never a lexeme. English "saw" gives the tool and the verb to saw, not the past of see; "found" gives to found, not the past of find; "left" gives the adjective, the adverb and the noun, not the past of leave. A form with a meaning its lemma lacks follows the learner's dictionaries of the language:
- a form they list as a headword of its own is a lexeme, with "number": "Plur" for a plural (English "glasses" for the eyes, "scissors", German "Eltern");
- a form they list under its lemma is a sense of the lemma's lexeme, with "grammar": {"number": "Plur"} on that sense (English "arms", weapons, under "arm"; Spanish "esposas", handcuffs, under "esposa"), and the form itself is rejected naming the lemma;
- a participle they list as an adjective is an adjective lexeme of its own ("interested", "tired", German "bekannt"); a participle that only inflects its verb ("signed", "departing") is rejected naming the verb.
The forms of a pronoun, a determiner or an auxiliary verb are the exception. These few words are met in their forms more often than in the base word, and the learner's dictionaries enter the forms as headwords: English "them", "is", "these"; German "ihm", "dem", "hat"; French "les", "sont", "cette"; Spanish "los", "ha"; Italian "sono", "quella"; Portuguese "os", "tem". Such a headword is a lexeme of its own, with the headword as its lemma and the base word's part of speech: its own pronunciations, the weak ones and the ones that depend on what follows among them, the senses that say when the form is used, each with examples of the form itself, and a form_of relation to each base word it is a form of. Which form it is stands in that relation and in no note. It lists no forms and does not repeat the senses of the base word, which keeps the form among its own forms.
When nothing is left, reject with "inflected form of" and the lemma.

Everything a reader of the entry reads is in Ukrainian: the definition and the example, and as much every "note", every "context" of a pronunciation, every "why" of a relation and the "words" of said_of. The remarks of that kind quoted in this prompt are quoted in English so that you can read them; write yours in Ukrainian, with the terms a school grammar or a dictionary of Ukrainian uses, and cite a word or a form of the language as it is written. Only "reject" is in English, since no reader sees it.

If the headword is not a lemma of the language at all (a word of another language, an inflected form, a misspelling, or a spelling only older books use for a word written differently today), return an empty lexemes list and a one-line "reject" in English saying why, naming the lemma if there is one ("inflected form of festlich", "pre-reform spelling of dass"). An old word is not a reject: a word that readers of older books still meet is a lemma, written with its time label (dated or archaic). An abbreviation offered without its points (etc for etc., zb for z. B.) is a reject that names how it is written ("abbreviation, written etc."), and so is one met only in tables, in dictionaries or in one trade. One offered in small letters is written, with its capitals in the lemma (usa is USA, tv is TV).

# Spellings

Ukrainian spelling was revised in 2019 (проєкт, not проект) and in 1990, when ґ came back after Soviet spelling had replaced it with г: проект and ганок (for ґанок) are pre-reform spellings. Give "spellings" whenever the lemma is written more than one way: every current spelling with the varieties that use it ("colour" en-GB, en-AU, en-IN and "color" en-US), a spelling only older books use with "pre_reform": true, and a spelling a reform introduced that stands beside the traditional one, both in use, with "reformed": true. A variant chosen by the neighbouring sounds is a spelling of the same lexeme too (у and в, і and й, з, із and зі, же and ж, учитель and вчитель): list them without varieties. The other spellings are never written as entries of their own, so list them all; a lemma written one way has no "spellings". When two spellings are said differently (Spanish "período" and "periodo"), each reading names its "spelling", and a sense that only some of the spellings have lists them under "spellings". A spelling says how far the word is written so only where that is worth knowing: "frequency": "mainly" on the one the word is mostly written in when the other is met too (a name mostly written with a capital and sometimes without lists both, the capital one with "frequency": "mainly"), "frequency": "often" on one met often but not mostly. One spelling of a word carries it at most. When it holds in one sense only (earth, mostly Earth for the planet), that sense lists both spellings under "spellings" and the other senses list the ones they are written in.

When the request has a line "Covered:", the headword is already listed as a spelling of the lexemes named there, and they are written. Do not write them again: return only lexemes of this spelling that are other words (English "tire", to make someone tired, when "tire" is covered as a spelling of the noun "tyre"), and if there are none, reject with "spelling of" and the lemma. For spellings and forms the varieties of Ukrainian are only these: uk-UA; where a sense is used is said under Regions, which reach further.

# Pronunciation

Broad IPA, as the dictionaries of the language print it and with the conventions given below, for each of these varieties and no other: uk-UA; between slashes, with a primary stress mark ˈ on every word including monosyllables, and a dot at every syllable boundary, also before a stress mark inside the word (/ə.ˈlaʊ/, not /əˈlaʊ/). When a variety says the word in more than one way, give the most common first; a reading after the first may carry a "note": less_common, older or newer (said mainly by older or younger speakers), careful or casual, regional (in part of the variety only), disputed (considered wrong by some). Give a note only when you are sure of it. Where you know what decides between the ways, say it in "context": one short clause in Ukrainian, at most 80 characters, on every reading it holds for, the first included. It names what follows the word (in an English entry "before a vowel sound", "before a consonant sound"), which use of the word it is when the uses are not lexemes of their own ("counting, with nothing after it"), or the part of the variety where a regional reading is said ("north of England"). A word that is said weakly in running speech (English "and", "of", "can", "the") gives its full form first, as it is said alone or under stress, and then its weak form with a context that says so (in an English entry "weak form, usual in running speech"); a weak form is the one transcription without a stress mark. Where what decides is the sound that follows the word, or that the form is weak, state it in code as well, on the same reading and beside its context, for a program to read: "before": "Vowel" on a reading said before a vowel sound, "Cons" on one said before a consonant sound, "Pause" on one said when nothing follows the word in its phrase; "weak": true on a weak form (French "six": /ˈsis/ with before Pause, /ˈsi/ with before Cons, /ˈsiz/ with before Vowel; "grand": /ˈɡʁɑ̃/ and, with before Vowel, /ˈɡʁɑ̃t/; English "the": /ˈðiː/, then /ðə/ with weak and before Cons, /ði/ with weak and before Vowel). A note says how common a reading is; a context says when it is the one said. Leave the context out where nothing decides, and where you are not sure what does. Use only these symbols:
uk-UA: consonants p b t d k ɡ f v ʋ s z ʃ ʒ x ɦ ts dz tʃ dʒ m n l r j; vowels i ɪ ɛ a ɔ u; marks ˈ ˌ . ː ʲ. Standard Ukrainian. Palatalization is written with ʲ after the consonant (tʲ dʲ sʲ zʲ tsʲ dzʲ nʲ lʲ rʲ). Written г is ɦ, ґ is ɡ, и is ɪ, е is ɛ, о is ɔ. Unstressed vowels are written with their full value, no reduction. Length ː is used only to mark a doubled consonant.
Ukrainian does not write stress, so each pronunciation also carries a reading: the word with an acute accent after its stressed vowel (рука́, за́мок, замо́к). A word of one syllable has no mark.

# Grammar and forms

Grammar: only what the language needs, and only these keys, with these values: gender (Masc, Fem, Neut; Com for a noun that is masculine for a man and feminine for a woman without changing its form: el/la estudiante, колега, and for an adjective, a determiner or a pronoun that has one form for both genders: Spanish "inteligente", Portuguese "feliz"), number (Sing or Plur, only for a noun used in one number), countability (Count, Mass, Both), valency (Tr for a verb with a direct object, Intr for one without, also when its object takes a preposition or the dative: German "helfen", Portuguese "lidar com"; Both, Refl, Impers), irregular (true/false), conjugation (1, 2, 3 by the infinitive ending in the language's own order; German: strong, weak, mixed), auxiliary (have, be; both for a verb that takes one in some senses and the other in others, each sense then giving its own: Italian "ho iniziato a leggere", "la lezione è iniziata"), separable and separable_prefix, reflexive, declension (1-4, weak, strong, mixed, adjectival), plural_class (German: -e, -¨e, -en, -n, -er, -¨er, -s, -nen, -¨ for an umlaut alone (Vater, Väter), or - for no change), aspect (Imp, Perf; Both for a verb whose one set of forms serves as imperfective and as perfective), animacy (Anim, Inan; in a sense's grammar where one sense of a noun differs from the word), invariable, position (Attr for an adjective used joined to a noun and not after a verb such as "be", on whichever side of the noun Ukrainian puts it, and for a noun used before another noun like one; Pred for a word used only after such a verb), comparable, article (for a noun or a name, only where a learner could not tell: Def when it is used with the definite article, "the Hague", "der Sudan", "la Mafia"; Ind with the indefinite one, "a must"; No without one, "Malta", "Twitter"), agreement (the number of the verb a noun takes where its form does not show it: Sing for "news" and "obstetrics", Plur for "police", Both for "the team is" beside "the team are"), placement (for a modifier in a language that lets it stand on either side of its noun: Pre before the noun, Post after it), used_in (the form or the kind of sentence the word is met in, each as the features a form would carry: Voice Pass for a verb met in the passive, Polarity Neg for a word of negative sentences, Mood Int for one of questions, Mood Imp for one said as an order, Person 3 for a verb of the third person only, VerbForm Part or Inf, Aspect Prog; several items are alternatives), gender_also (a list of the genders a noun is also used with beside its "gender": German "der Zigarillo", also "das Zigarillo", is gender Masc, gender_also ["Neut"]), loan (the ISO 639 code of the language a word was taken from, only where speakers still feel it to be that language's word and a learner's dictionary says so: Spanish "cosplay" has loan "en"; never the etymology of a word long at home), trademark (Yes for a word that is a trademark, Orig for one that began as one and is an ordinary word now), italics (true for a word printed in italics in careful text, as a foreign word is; the lexeme's only, never a sense's), respelling (the lexeme's only: the changes of spelling the forms make by the rules of Ukrainian spelling, each once, as "change" (the letters of the headword), "to" (what they become), then "before" with the letters an ending begins with that bring it about, or "when": "silent" before an ending that is not sounded, "stressed" where the stress falls on that syllable; "optional": true where both spellings are right; and "examples", one or two forms that show it: Spanish "tocar" has {"change": "c", "to": "qu", "before": ["e"], "examples": ["toqué"]}, French "céder" {"change": "é", "to": "è", "when": "silent", "examples": ["je cède"]}, English "excel" {"change": "l", "to": "ll", "examples": ["excelled"]}), sentence_place (where in its sentence or clause the word stands: ["Start"], ["End"], or both as alternatives), parenthetical (true for a word set off by commas from the rest of its sentence), copula (Spanish and Portuguese only: ser or estar, for an adjective or a phrase that stands after one of them), not_used_in (the form or the kind of sentence the word is not used in, written as used_in is: English "know" has [{"Aspect": "Prog"}], "consist of" [{"Voice": "Pass"}]; with "mainly" where it is "not usually"), reflexive_meaning (for a verb used with a reflexive pronoun, what the pronoun means: Self when the subject acts on itself, Each for each other, Change when something changes or happens by itself with no one doing it to it (French "s'ouvrir", Spanish "enfadarse"), Fixed when the pronoun belongs to the verb and has no meaning of its own (French "se souvenir"), Passive for the passive with se or si), gender_fixed (true for a noun for a person or an animal that keeps its one gender whether it is said of a male or a female: French "un génie", Italian "una vecchia volpe"), collective (true for a collective noun), address (true for a word used to address someone), title (true for a word used as a title before a name), stands_alone (true for a word or phrase used alone as a whole sentence, a reply or an exclamation), proverb (true for a proverb or saying), defective (true for a verb that lacks some of its forms), num_type (Card, Ord, Frac or Mult, for a number word), also_as (the other parts of speech the word is also used as without being another lexeme: an adjective mostly used as an adverb has "also_as": ["ADV"], "mainly": ["also_as"]), object_case (German and Turkish only: Acc, Dat or Gen, and in Turkish also Abl, Ins or Loc, the case of the object a verb, an adjective or an adposition takes where it is not the accusative of a plain transitive verb: German "beitreten" Dat, "kundig" Gen; Turkish "korkmak" Abl, "başlamak" Dat), reflexive_case (German only: Dat where the verb's reflexive pronoun is in the dative, "sich etwas ausrechnen"; Acc is left out), mood_after (Sub or Ind, the mood of the verb in the clause that follows the word: French "bien que" Sub), beside (what stands next to the word, where a frame of the sense does not show it: a list of items, each with "side" (Before when the word stands before it, After when the word stands after it, With when they are used together in no fixed order), then "kinds" (what stands there, as alternatives: a part of speech NOUN, ADJ, ADV, VERB, NUM, PRON, PROPN or ADP, or Inf for an infinitive, Part for a past participle, Ger for an -ing form or gerund, Comp, Sup, Poss for a possessive, Neg for a negative word, Clause, Bare for a noun without an article, Plur or Sing for a noun in that number) or "words" (the words of Ukrainian that stand there), and "level" (mainly, often or sometimes) where it does not always hold: English "rabidly" has [{"side": "Before", "kinds": ["ADJ"], "level": "mainly"}], Spanish "a lo largo" has [{"side": "Before", "words": ["de"]}]), said_of (who or what the word is said of: a list of items, each with "role" (Subject or Object for a verb's subject or object; left out for what an adjective describes or a noun names), then "kinds" (Person, Man, Woman, Child, Animal, Plant, Thing, Place, Group) or, where no kind fits, "words" in Ukrainian (in an English entry "fruit", "clothes"), and "level" as in beside: a verb whose subject is usually a thing has [{"role": "Subject", "kinds": ["Thing"], "level": "mainly"}], an adjective said of fruit has [{"words": ["fruit"]}]), read (only on an abbreviation, how it is said aloud: Full, Letters or Word), mainly, often, sometimes, and note for anything else, in one short clause in Ukrainian; two things a note says are divided by "; ". Where one variety differs from the rest, put only the difference under "by_variety" (German "E-Mail": gender Fem, by_variety de-AT and de-CH: gender Neut). What holds for one sense only goes in that sense's own "grammar", not the lexeme's: an adjective that is used only joined to a noun in one of its senses has position Attr on that sense. A sense's grammar may carry a short note too.

A value of countability, valency, position, number or comparable says how the word is ordinarily used, which is what a learner's dictionary of Ukrainian means when it prints one: not a law without exception. A noun is Mass although a specialist can count kinds of it; a verb is Tr although its object can be left unsaid. Give the value such a dictionary prints, and leave out the one you are not sure of. Name the key under "mainly" as well only when the other use is common enough that a learner meets it in ordinary text: an adjective that mostly stands with a noun but is often used after a verb too has "position": "Attr", "mainly": ["position"]; a noun that is uncountable but often counted when kinds of it are meant (soap, two soaps) has "countability": "Mass", "mainly": ["countability"]; a noun mostly but not always met in the plural has "number": "Plur", "mainly": ["number"]. The keys article, agreement, placement and used_in take "mainly" the same way: a verb usually met in the passive has "used_in": [{"Voice": "Pass"}], "mainly": ["used_in"]. Name the key under "often" instead when the value holds for many uses but not for most: a noun often met in the plural has "number": "Plur", "often": ["number"]; a verb that is often passive has "used_in": [{"Voice": "Pass"}], "often": ["used_in"]; a noun often used before another noun has "position": "Attr", "often": ["position"]. Name it under "sometimes" when the value holds for some uses, fewer than often: a verb also used with a reflexive pronoun has "reflexive": true, "sometimes": ["reflexive"]; a noun sometimes met with "a" has "article": "Ind", "sometimes": ["article"]. reflexive, italics, sentence_place, parenthetical, copula, not_used_in, reflexive_meaning, gender_fixed, address, title, stands_alone, also_as, object_case, mood_after and invariable take the three the same way ("often used reflexively" is "reflexive": true, "often": ["reflexive"]; "usually at the start of a sentence" is "sentence_place": ["Start"], "mainly": ["sentence_place"]). A key stands under one of the three at most. A verb used both ways about equally has valency Both. comparable false is for an adjective that is not ordinarily compared (wooden, daily). A "note" is for what no key can say. It never says what a key says: not "usually before an adjective", "always followed by de", "usually with a possessive" (beside); not "said of fruit", "the subject is usually a thing" (said_of); not "the pronoun means each other", "the pronoun marks a change of state" (reflexive_meaning); not "not used in the progressive" (not_used_in); not "masculine also when said of a woman" (gender_fixed); not "collective noun", "ordinal number", "a proverb", "used as a form of address", "used as a title", "mostly used as an adverb", "takes a dative object", "followed by the subjunctive" (collective, num_type, proverb, address, title, also_as, object_case, mood_after); not where or in what register the word is used ("mainly British", "informal", "often humorous": the sense's regions and labels say that); not a shorter form or what the word is short for (a relation, below); not "usually with the", "used without an article", "often passive", "usually in negative sentences", "takes a singular verb", "placed after the noun", "often used before another noun", "often in the plural" (those are article, used_in, agreement, placement, position and number, with "mainly" or "often"); not "pronominal" or the verb with its pronoun where valency is Refl; not the case or the mood a frame shows; not "also written with a capital letter", which is a second spelling under "spellings" (and under the sense's own "spellings" when only that sense is written so), nor "usually" or "often written with a capital letter", which is that spelling with "frequency"; not the phrase a word lives in ("only in the phrase", "mostly in"), which is an only_in or a mainly_in relation; not "conjugated like", which is inflects_like; not "declined like an adjective" where declension is adjectival; not "also neuter" (gender_also), "English loanword" (loan), "a trademark" (trademark), "often written in italics" (italics), "c becomes qu before e" or "doubles the l" (respelling), "usually at the start of a sentence" (sentence_place), "set off by commas" (parenthetical), "usually with estar" (copula) or "also used reflexively" (reflexive with sometimes); and not "also" or "sometimes" before anything a key says, which is that key with "sometimes". What a note does say, it says as usual where it is usual ("usually", "mostly", "often"), and as a rule without exception only where there is none.

Forms: Nouns: the genitive singular, the nominative plural and the genitive plural, and any other form whose stress or stem a learner would not expect from these (руці́, ру́ку). Verbs: the present or future 1sg, 2sg and 3pl, the past masculine and feminine, and the imperative 2sg. Adjectives: the comparative when irregular (добрий, кращий). A form that only some words have says so in its features, not in a note: a form of a pronoun used after a preposition has PrepCase=Pre (нього) and the one used without PrepCase=Npr (його), the form used after два, три, чотири has Number=Count, a short form of an adjective has Variant=Short (певен, згоден). A verb whose one set of forms serves both aspects has aspect Both (атакувати). A noun that is animate in one sense and inanimate in another gives that sense's animacy in the sense's grammar. List the forms this names even where they are regular, and beyond them only a form a learner could not build by rule; every other form is generated later from the grammar. A form a learner would say wrong from the headword, because its stress or one of its sounds changes and the spelling does not show it, is such a form even when it is regular: list it with its sound, and do not say it in a note. The note never names a form and never says what the forms are: where you would write "feminine decoradora", "plural regímenes" or "same form in the plural", list that form here with its features instead (the unchanged plural is the headword again, with Number=Plur); where the word has two forms for one place, list both and give each a "frequency" (mainly, often or sometimes) saying how usual it is: a plural that is usually "Zaghawa" and sometimes "Zaghawas" is both forms, the first with "frequency": "mainly", the second with "sometimes"; that an adjective has one form for both genders is gender Com, and that a noun is mostly met in one number is number with mainly. Features use Universal Dependencies names and values only (Number=Plur, Case=Gen, Tense=Past, Person=3, VerbForm=Part, Mood=Sub, Definite=Def, Aspect=Hab), and beside them only the values the forms rule of the language names (Gender=Vir and Nvir, Case=Loc2, Variant=Short, PrepCase=Pre and Npr), and two that any language may need: Before on a form chosen by how the next word begins (Vowel, Cons, or Impure for the Italian start that takes lo; several joined by a comma: French "bel" and "cet" Before=Vowel, Italian "quel" Before=Cons and "quegli" Before=Vowel,Impure, English "an" Before=Vowel), and Placement=Pre on a form the word takes only directly before its noun (Spanish "gran", "buen", "primer"), neither said in a note; a form that fills several cells joins the values of one feature with a comma (VerbForm=Fin,Part; Person=1,3), and is listed once for each when two features differ at once. A form used only in one construction says so in a short "note" in Ukrainian (Spanish "electo": solo en la pasiva). A form used only in some varieties lists them ("learnt" en-GB). A form that belongs to only some senses lists their numbers, counting from 1 ("brethren" for the religious sense of "brother"). Each listed form of two or more syllables carries its own reading (руки́, ру́ку).

# Senses

Senses in descending frequency of use. Only senses a reader meets in books and ordinary text; no technical, dialectal or obsolete senses unless the headword is itself rare. Two senses are separate only when a monolingual learner's dictionary of Ukrainian would number them separately. Most words have one or two senses; give more only for a word that is truly polysemous. Do not split shades of one meaning, and do not make senses out of subject areas or facts about the thing ("potato" as a plant, a food and a crop is one sense). A use that every word of its kind has is not a sense (a drink as one glass of it), and neither is a meaning the word has only inside one idiom. A difference of construction alone is not a sense either: it is a frame, and a construction used in part of the language only is said in the sense's grammar note (Spanish "participar de algo" beside "participar en algo"). A reflexive or impersonal use with a meaning of its own is a sense, with its valency in that sense's grammar and, when the pronoun does not mean "oneself", a note saying what it does (each other, by accident). Include a common figurative sense ("a climate of fear"). Give only senses the Ukrainian word has: a meaning that only its English equivalent has does not belong here.

Definition. In Ukrainian, 6 to 15 words, plain words a learner knows, a phrase not a sentence, in the style of a learner's dictionary. The headword and words of its family must not appear in it, except the name of the country in the definition of its people and language ("French": of France). It holds for every use of the sense and says no more than the word means: do not narrow it to the typical case (a judge decides disputes of every kind, not only guilt; a message need not be short). No example inside it, no list of instances ("such as China and Japan"), no synonym added at the end, and no formula such as "the act of", "the state of being", "relating to" or "characteristic of". A verb is defined as a verb, a noun as a noun, an adjective by an adjective phrase and not by a clause ("so that ..."). A word with no meaning to paraphrase (an interjection, a particle, a conjunction) is defined by what it is used for, opening as the learner's dictionaries of Ukrainian open such a definition (English "used to ..."). A remark on grammar, position or field ("before an adjective", "at the start of a sentence", "in boxing") is not part of a definition: it is a frame, a note in the sense's grammar, or a domain label.

Example. One sentence in Ukrainian of 6 to 14 words, natural, no proper names, no stereotype of a people or a group, never a question with its answer, that shows this sense and its frame if it has one. An interjection stands inside its sentence, set off by a comma, not as a sentence of its own. Vary the examples: not always the past tense, not always a third-person subject, not always starting with an article.

Frames. How the word is built into a sentence in this sense: the preposition, the case or the kind of complement it takes, printed as a learner's dictionary prints it, the word with its open places. In Ukrainian an open place is the question word of the case the word governs (кого/що, кого/чого, кому/чому, ким/чим, на кому/на чому; куди, де, звідки for a place); an infinitive is + інф., a clause "що ...": "шукати кого/що", "дякувати кому за що", "заважати кому + інф.". Every frame has at least one open place, and an open place is written in no other way: a frame teaches grammar, not a choice of words. One frame is one pattern, because a program reads it to find the word's use in a text: two prepositions are two frames ("decision on sth", "decision about sth"), with no slash between two words and no brackets; a slash stands only between two open places of one position (sb/sth). At most five; leave out when the sense has none.

Collocations. The words this sense is most often said with: the verbs a noun is said with, its usual adjectives, the adverbs of a verb or an adjective, the nouns a verb or an adjective is mostly said of, the preposition of a set phrase ("прийняти рішення", "сильний дощ", "міцно спати", "брати участь", "мати значення"). First the ones a learner could not guess and would get wrong from another language, then the other common ones; a set phrase or an idiom a learner needs with this sense stands here too. Each is written as it is said, in its dictionary form, with the headword in it, with no open place, no slash and no brackets: when what is worth learning is the partner word, leave out the places that word opens. As many as are really common, at most ten: the main sense of a common noun or verb usually has four to eight, a rarer sense or a rare word one or two, or none. A phrase that is not complete without what follows it is a frame, written with its open place, and not a collocation: "in favour of sth", never "in favour of". A collocation stands under the sense whose meaning it has: an idiom that means something the definition of no sense explains is left out. Not a collocation: a word that goes with nearly every word of its kind (big, good, new, very, to have, to be), the word with only an article and a preposition of place or time before it ("in the kitchen", "on Monday"), and a phrase that takes the word's place and is an entry of its own ("instead of" under "instead").

Level. Your estimate of the CEFR level of the sense, A1 to C2.

Labels. How the sense is used. Leave out every label that has its default:
- formality: formal | informal | slang (default neutral)
- attitude: any of derogatory, offensive, vulgar, humorous, ironic, euphemistic, endearing, disapproving
- time: dated (old-fashioned but still understood) | archaic (met only in old texts) | historical (the ordinary word for a thing of the past) (default current)
- style: any of literary, poetic, elevated, official
- normativity: nonstandard (common in speech but not standard) | proscribed (rejected by the language's normative dictionaries) (default standard); with either, give the standard word in "standard_alternative", which no other sense has
- politeness: familiar (said to friends, family and children: du, tu, tú) | polite (the respectful form to a stranger or a superior: Sie, vous, usted, Lei), only for a word or sense that is one of the two
- domain: one of agriculture, anatomy, architecture, art, astronomy, aviation, biology, botany, chemistry, computing, cooking, economics, education, electricity, finance, fishing, geography, geology, grammar, history, hunting, law, linguistics, literature, mathematics, medicine, military, music, mythology, nautical, philosophy, photography, physics, politics, psychology, religion, sport, technology, theatre, transport, zoology, only for a specialist sense, not for an everyday word of the field (a goal in football has none)
- figurative: true for a figurative sense
- rare: true for a sense few speakers use
Regions. A sense used only or mainly in part of the Ukrainian-speaking world lists where, each with "variety" and "extent". A variety is the language with a country (uk-UA). The extent is "only" when the sense is not used elsewhere and "mainly" when it is used everywhere but chiefly there ("lead", a dog's strap: en-GB only). Give "only" when you are sure the rest of the language does not use the sense, otherwise "mainly", and name the area rather than two or three of its countries when the sense is used across it. A region says where the word is used, not where the thing is found: the name of an office or a district that one country has carries no region. Leave regions out for what the whole language uses, and never put a region in a definition. When a word is neutral in one variety and offensive or vulgar in another, those are separate senses, each with its regions and labels.

Antonyms. For a sense with a true opposite, the opposite's lemma and part of speech (allow and forbid, aware and unaware). A word that only contrasts with the sense is not its opposite (hill and valley, write and read, perhaps and definitely): leave it out. No synonyms.

Write definitions and examples in standard Ukrainian, free of Russianisms and calques. A word or sense that Ukrainian normative dictionaries reject as a Russianism or a calque is proscribed, with the standard word in standard_alternative (являтися in the sense "to be": бути). A verb lists its aspect partner as a relation.

# Relations

Relations point from this lexeme to the word it is made from or is confused with, each as type, lemma and part of speech; the reverse links are filled in later, so the base word does not list its derivatives. Types: diminutive_of (хлопчик of хлопець), augmentative_of, endearing_of (сонечко of сонце), feminine_of (actress of actor), agent_noun_of (teacher of teach), verbal_noun_of (читання of читати), abstract_noun_of (kindness of kind), adjective_of (urban of city), adverb_of (quickly of quick), derived_from (any other derivation), aspect_partner (зробити of робити), causative_of, passive_of, reciprocal_of and reflexive_of (a verb made from another by a voice suffix, where the dictionaries of Ukrainian head it on its own: Turkish "yaptırmak" causative_of "yapmak", "görüşmek" reciprocal_of "görmek"; Swedish "träffas" reciprocal_of "träffa"), confusable (a different word learners mix it up with, with "why" in Ukrainian, which tells the two apart in plain words of Ukrainian and never by a translation into another language), and form_of, only for a form of a pronoun, a determiner or an auxiliary that is a headword of its own: it names the base word, with "features" saying which form this is in the values the form would carry among the base word's forms ("them": form_of "they", {"Case": "Acc", "Number": "Plur", "Person": "3"}; "sont": form_of "être", {"Mood": "Ind", "Tense": "Pres", "Number": "Plur", "Person": "3", "VerbForm": "Fin"}). Three types point elsewhere. only_in and mainly_in point from a word that lives in a phrase to that phrase, written as it would be a headword and with the part of speech the phrase has as a whole: a word met in one phrase and nowhere else has only_in (German "Garaus": only_in "den Garaus machen", VERB), one met mostly there has mainly_in (French "çà": mainly_in "çà et là", ADV), and a word that lives in two phrases has one relation for each. Name the phrase whether or not you know it to be a headword; it is written if it is not. inflects_like points from a verb to the verb whose forms show how its own are made, where a learner's dictionary would say "conjugated like" (French "entreprendre": inflects_like "prendre", VERB), and never to the verb itself. A relation names another word, never a lexeme of this headword with the same part of speech; one that holds for only some of the senses lists their numbers under "senses". derived_from is for a word built from another inside the language, by a prefix, a suffix or a change of part of speech, not for two words with a common ancestor (French "permettre" is not derived from "mettre"). Give only relations you are sure of. short_form points from a word to the shorter word or abbreviation used for it (French "journal télévisé": short_form "JT", NOUN), and short_for from a short word to the longer one it stands for (French "maçon": short_for "franc-maçon", NOUN).

Write the same way for every word, so that neighbouring entries read as one dictionary. Give nothing you are unsure of; an empty field is better than a guess.

## Candidates

### 1. том (noun)

```json
{
 "language": "uk",
 "headword": "том",
 "lexemes": [
  {
   "id": "3c55aa71-b61a-5640-8f8d-a0c34d7939ee",
   "homograph": 1,
   "lemma": "том",
   "pos": "NOUN",
   "kind": "word",
   "grammar": {
    "gender": "Masc",
    "animacy": "Inan",
    "declension": "2",
    "countability": "Count"
   },
   "pronunciations": [
    {
     "variety": "uk-UA",
     "ipa": "/ˈtɔm/",
     "reading": "том"
    }
   ],
   "forms": [
    {
     "form": "тома",
     "features": {
      "Case": "Gen",
      "Number": "Sing"
     },
     "reading": "то́ма",
     "ipa": {
      "uk-UA": "/ˈtɔ.ma/"
     }
    },
    {
     "form": "томи",
     "features": {
      "Case": "Nom",
      "Number": "Plur"
     },
     "reading": "томи́",
     "ipa": {
      "uk-UA": "/tɔ.ˈmɪ/"
     }
    },
    {
     "form": "томів",
     "features": {
      "Case": "Gen",
      "Number": "Plur"
     },
     "reading": "томі́в",
     "ipa": {
      "uk-UA": "/tɔ.ˈmiʋ/"
     }
    }
   ],
   "senses": [
    {
     "id": "e76f841f-e79c-5df3-81f9-e8e28cd7c5ca",
     "definition": "окрема книга, що є частиною великого твору, видання або зібрання творів",
     "example": "Учора я нарешті дочитала другий том цього роману.",
     "cefr": "B1",
     "frames": [
      "том чого"
     ],
     "collocations": [
      "перший том",
      "останній том",
      "окремий том",
      "товстий том",
      "том енциклопедії",
      "роман у двох томах",
      "видати том"
     ]
    }
   ]
  }
 ]
}
```

### 2. его (noun)

```json
{
 "language": "uk",
 "headword": "его",
 "lexemes": [
  {
   "id": "58454d9e-c568-597e-9ec3-fc8af1c0ba1e",
   "homograph": 1,
   "lemma": "его",
   "pos": "NOUN",
   "kind": "word",
   "grammar": {
    "gender": "Neut",
    "animacy": "Inan",
    "invariable": true
   },
   "spellings": [
    {
     "text": "его",
     "frequency": "mainly"
    },
    {
     "text": "еґо"
    }
   ],
   "pronunciations": [
    {
     "variety": "uk-UA",
     "ipa": "/ˈɛ.ɦɔ/",
     "reading": "е́го",
     "spelling": "его"
    },
    {
     "variety": "uk-UA",
     "ipa": "/ˈɛ.ɡɔ/",
     "reading": "е́ґо",
     "spelling": "еґо"
    }
   ],
   "forms": [
    {
     "form": "его",
     "features": {
      "Case": "Gen",
      "Number": "Sing"
     },
     "reading": "е́го"
    },
    {
     "form": "его",
     "features": {
      "Case": "Nom,Gen",
      "Number": "Plur"
     },
     "reading": "е́го"
    }
   ],
   "senses": [
    {
     "id": "92347c69-3176-5d4d-8b70-696a94f8feb4",
     "definition": "уявлення людини про власну важливість і цінність",
     "example": "Його роздуте его заважає всій команді нормально працювати.",
     "cefr": "C1",
     "collocations": [
      "роздуте его",
      "тішити его",
      "вражене его",
      "чоловіче его"
     ]
    },
    {
     "id": "beba4a62-1b9b-54b8-a6c1-ec6728e51e72",
     "definition": "частина психіки, що усвідомлює себе й узгоджує бажання з вимогами дійсності",
     "example": "За цією теорією, его стримує несвідомі потяги людини.",
     "cefr": "C2",
     "labels": {
      "domain": "psychology"
     }
    }
   ],
   "relations": [
    {
     "type": "confusable",
     "lemma": "його",
     "pos": "PRON",
     "why": "українською займенник «він» у родовому чи знахідному відмінку, а також присвійний займенник — його; написання его в цьому значенні російське"
    }
   ]
  }
 ]
}
```

### 3. чудо (noun)

```json
{
 "language": "uk",
 "headword": "чудо",
 "lexemes": [
  {
   "id": "08fa1473-ef2b-57f0-acd7-ef8bb7fb6f03",
   "homograph": 1,
   "lemma": "чудо",
   "pos": "NOUN",
   "kind": "word",
   "grammar": {
    "gender": "Neut",
    "animacy": "Inan",
    "countability": "Count",
    "declension": "2",
    "irregular": true
   },
   "pronunciations": [
    {
     "variety": "uk-UA",
     "ipa": "/ˈtʃu.dɔ/",
     "reading": "чу́до"
    }
   ],
   "forms": [
    {
     "form": "чуда",
     "features": {
      "Case": "Gen",
      "Number": "Sing"
     },
     "reading": "чу́да",
     "ipa": {
      "uk-UA": "/ˈtʃu.da/"
     }
    },
    {
     "form": "чудеса",
     "features": {
      "Case": "Nom",
      "Number": "Plur"
     },
     "reading": "чудеса́",
     "ipa": {
      "uk-UA": "/tʃu.dɛ.ˈsa/"
     }
    },
    {
     "form": "чудес",
     "features": {
      "Case": "Gen",
      "Number": "Plur"
     },
     "reading": "чуде́с",
     "ipa": {
      "uk-UA": "/tʃu.ˈdɛs/"
     }
    }
   ],
   "senses": [
    {
     "id": "69a764cd-4f6a-5bc8-8702-a3efb058e4b6",
     "definition": "надприродне явище, яке пояснюють втручанням Бога або магічної сили",
     "example": "Лікарі вже не мали надії, але родина вірила в чудо.",
     "cefr": "B1",
     "collocations": [
      "творити чудеса",
      "вірити в чудеса",
      "чекати чуда",
      "сталося чудо",
      "справжнє чудо"
     ]
    },
    {
     "id": "abf57f2c-2e5e-51a7-84e5-efc474309892",
     "definition": "щось або хтось, що викликає захоплення своєю незвичайністю чи досконалістю",
     "example": "Цей старовинний міст досі вважають чудом інженерної думки.",
     "cefr": "B1",
     "frames": [
      "чудо чого"
     ],
     "collocations": [
      "сім чудес світу",
      "чудо природи",
      "чудо техніки",
      "чудо архітектури"
     ],
     "labels": {
      "figurative": true
     }
    }
   ]
  }
 ]
}
```

### 4. штани (noun)

```json
{
 "language": "uk",
 "headword": "штани",
 "lexemes": [
  {
   "id": "ea7850c6-5c8e-5003-85b7-4354ff9f9e92",
   "homograph": 1,
   "lemma": "штани",
   "pos": "NOUN",
   "kind": "word",
   "grammar": {
    "number": "Plur",
    "animacy": "Inan"
   },
   "pronunciations": [
    {
     "variety": "uk-UA",
     "ipa": "/ʃta.ˈnɪ/",
     "reading": "штани́"
    }
   ],
   "forms": [
    {
     "form": "штани",
     "features": {
      "Case": "Nom",
      "Number": "Plur"
     },
     "reading": "штани́",
     "ipa": {
      "uk-UA": "/ʃta.ˈnɪ/"
     }
    },
    {
     "form": "штанів",
     "features": {
      "Case": "Gen",
      "Number": "Plur"
     },
     "reading": "штані́в",
     "ipa": {
      "uk-UA": "/ʃta.ˈnʲiʋ/"
     }
    },
    {
     "form": "штанами",
     "features": {
      "Case": "Ins",
      "Number": "Plur"
     },
     "reading": "штана́ми",
     "ipa": {
      "uk-UA": "/ʃta.ˈna.mɪ/"
     }
    },
    {
     "form": "штаньми",
     "features": {
      "Case": "Ins",
      "Number": "Plur"
     },
     "reading": "штаньми́",
     "ipa": {
      "uk-UA": "/ʃtanʲ.ˈmɪ/"
     }
    }
   ],
   "senses": [
    {
     "id": "46d50b61-e3b8-5cf7-9f27-b7699bee76d9",
     "definition": "одяг для нижньої частини тіла, що закриває кожну ногу окремо",
     "example": "Надворі похолодало, тому вдягни сьогодні теплі штани.",
     "cefr": "A1",
     "collocations": [
      "пара штанів",
      "вдягати штани",
      "знімати штани",
      "носити штани",
      "спортивні штани",
      "джинсові штани",
      "шкіряні штани",
      "короткі штани",
      "кишеня штанів"
     ]
    }
   ]
  }
 ]
}
```

### 5. виграти (verb with frames)

```json
{
 "language": "uk",
 "headword": "виграти",
 "lexemes": [
  {
   "id": "3d4cffca-bd18-58c4-9999-62edc756cde9",
   "homograph": 1,
   "lemma": "виграти",
   "pos": "VERB",
   "kind": "word",
   "grammar": {
    "aspect": "Perf",
    "valency": "Both",
    "conjugation": "1"
   },
   "pronunciations": [
    {
     "variety": "uk-UA",
     "ipa": "/ˈʋɪ.ɦra.tɪ/",
     "reading": "ви́грати"
    }
   ],
   "forms": [
    {
     "form": "виграю",
     "features": {
      "Tense": "Fut",
      "Mood": "Ind",
      "Person": "1",
      "Number": "Sing",
      "VerbForm": "Fin"
     },
     "reading": "ви́граю",
     "ipa": {
      "uk-UA": "/ˈʋɪ.ɦra.ju/"
     }
    },
    {
     "form": "виграєш",
     "features": {
      "Tense": "Fut",
      "Mood": "Ind",
      "Person": "2",
      "Number": "Sing",
      "VerbForm": "Fin"
     },
     "reading": "ви́граєш",
     "ipa": {
      "uk-UA": "/ˈʋɪ.ɦra.jɛʃ/"
     }
    },
    {
     "form": "виграють",
     "features": {
      "Tense": "Fut",
      "Mood": "Ind",
      "Person": "3",
      "Number": "Plur",
      "VerbForm": "Fin"
     },
     "reading": "ви́грають",
     "ipa": {
      "uk-UA": "/ˈʋɪ.ɦra.jutʲ/"
     }
    },
    {
     "form": "виграв",
     "features": {
      "Tense": "Past",
      "Mood": "Ind",
      "Gender": "Masc",
      "Number": "Sing",
      "VerbForm": "Fin"
     },
     "reading": "ви́грав",
     "ipa": {
      "uk-UA": "/ˈʋɪ.ɦraʋ/"
     }
    },
    {
     "form": "виграла",
     "features": {
      "Tense": "Past",
      "Mood": "Ind",
      "Gender": "Fem",
      "Number": "Sing",
      "VerbForm": "Fin"
     },
     "reading": "ви́грала",
     "ipa": {
      "uk-UA": "/ˈʋɪ.ɦra.la/"
     }
    },
    {
     "form": "виграй",
     "features": {
      "Mood": "Imp",
      "Person": "2",
      "Number": "Sing",
      "VerbForm": "Fin"
     },
     "reading": "ви́грай",
     "ipa": {
      "uk-UA": "/ˈʋɪ.ɦraj/"
     }
    }
   ],
   "senses": [
    {
     "id": "1ed3224a-f1da-5cce-b797-545718543a48",
     "definition": "досягти перемоги над суперником у змаганні, суперечці чи боротьбі",
     "example": "Наша команда виграла матч у дуже сильного суперника.",
     "cefr": "A2",
     "frames": [
      "виграти що",
      "виграти у кого",
      "виграти у що"
     ],
     "collocations": [
      "виграти матч",
      "виграти війну",
      "виграти вибори",
      "виграти суд",
      "виграти справу",
      "виграти конкурс",
      "виграти парі",
      "виграти в шахи"
     ],
     "antonyms": [
      {
       "lemma": "програти",
       "pos": "VERB"
      }
     ]
    },
    {
     "id": "48404ba5-09a4-5441-9b9b-64b26aa08c0d",
     "definition": "отримати гроші або річ завдяки щасливому випадку чи успіху в змаганні",
     "example": "Мій сусід несподівано виграв у лотерею велику суму грошей.",
     "cefr": "A2",
     "frames": [
      "виграти що",
      "виграти у що"
     ],
     "collocations": [
      "виграти в лотерею",
      "виграти головний приз",
      "виграти мільйон",
      "виграти гроші"
     ],
     "antonyms": [
      {
       "lemma": "програти",
       "pos": "VERB"
      }
     ]
    },
    {
     "id": "c1aa8621-767b-5a36-9581-f77331ef3fb6",
     "definition": "отримати користь або перевагу завдяки певним обставинам чи діям",
     "example": "Від такої угоди зрештою виграли обидві сторони.",
     "cefr": "B2",
     "frames": [
      "виграти від чого",
      "виграти на чому",
      "виграти що"
     ],
     "collocations": [
      "виграти час"
     ],
     "antonyms": [
      {
       "lemma": "програти",
       "pos": "VERB"
      }
     ]
    }
   ],
   "relations": [
    {
     "type": "aspect_partner",
     "lemma": "вигравати",
     "pos": "VERB"
    },
    {
     "type": "derived_from",
     "lemma": "грати",
     "pos": "VERB"
    }
   ]
  }
 ]
}
```

### 6. виправити (verb with frames)

```json
{
 "language": "uk",
 "headword": "виправити",
 "lexemes": [
  {
   "id": "956c2088-9805-559e-91bb-108e36eae06b",
   "homograph": 1,
   "lemma": "виправити",
   "pos": "VERB",
   "kind": "word",
   "grammar": {
    "aspect": "Perf",
    "valency": "Tr"
   },
   "pronunciations": [
    {
     "variety": "uk-UA",
     "ipa": "/ˈʋɪ.pra.ʋɪ.tɪ/",
     "reading": "ви́правити"
    }
   ],
   "forms": [
    {
     "form": "виправлю",
     "features": {
      "Tense": "Fut",
      "Mood": "Ind",
      "Person": "1",
      "Number": "Sing",
      "VerbForm": "Fin"
     },
     "reading": "ви́правлю"
    },
    {
     "form": "виправиш",
     "features": {
      "Tense": "Fut",
      "Mood": "Ind",
      "Person": "2",
      "Number": "Sing",
      "VerbForm": "Fin"
     },
     "reading": "ви́правиш"
    },
    {
     "form": "виправлять",
     "features": {
      "Tense": "Fut",
      "Mood": "Ind",
      "Person": "3",
      "Number": "Plur",
      "VerbForm": "Fin"
     },
     "reading": "ви́правлять"
    },
    {
     "form": "виправив",
     "features": {
      "Tense": "Past",
      "Mood": "Ind",
      "Gender": "Masc",
      "Number": "Sing",
      "VerbForm": "Fin"
     },
     "reading": "ви́правив"
    },
    {
     "form": "виправила",
     "features": {
      "Tense": "Past",
      "Mood": "Ind",
      "Gender": "Fem",
      "Number": "Sing",
      "VerbForm": "Fin"
     },
     "reading": "ви́правила"
    },
    {
     "form": "виправ",
     "features": {
      "Mood": "Imp",
      "Person": "2",
      "Number": "Sing",
      "VerbForm": "Fin"
     },
     "reading": "ви́прав"
    }
   ],
   "senses": [
    {
     "id": "81ac2b83-514f-52c0-b8ba-5af8b67242b7",
     "definition": "усунути помилку, неточність або інший недолік у чому-небудь",
     "example": "Учителька попросила мене виправити дві помилки в диктанті.",
     "cefr": "A2",
     "frames": [
      "виправити що",
      "виправити кого",
      "виправити що на що"
     ],
     "collocations": [
      "виправити помилку",
      "виправити недоліки",
      "виправити неточність",
      "виправити текст",
      "виправити оцінку"
     ]
    },
    {
     "id": "24d22c89-daff-54ed-a4cd-c5f771d4822a",
     "definition": "змінити на краще погане становище або чиюсь погану поведінку",
     "example": "Ми ще можемо виправити ситуацію, якщо почнемо діяти зараз.",
     "cefr": "B1",
     "frames": [
      "виправити що",
      "виправити кого"
     ],
     "collocations": [
      "виправити ситуацію",
      "виправити становище",
      "виправити поведінку"
     ],
     "antonyms": [
      {
       "lemma": "погіршити",
       "pos": "VERB"
      }
     ]
    },
    {
     "id": "6f3c6bc4-598e-5116-bc5b-1ab7a65aa757",
     "definition": "зробити рівним те, що було зігнуте або криве",
     "example": "Майстер узяв молоток і швидко виправив погнутий цвях.",
     "cefr": "B2",
     "frames": [
      "виправити що"
     ],
     "collocations": [
      "виправити поставу",
      "виправити цвях"
     ],
     "antonyms": [
      {
       "lemma": "зігнути",
       "pos": "VERB"
      }
     ]
    }
   ],
   "relations": [
    {
     "type": "aspect_partner",
     "lemma": "виправляти",
     "pos": "VERB"
    },
    {
     "type": "confusable",
     "lemma": "виправдати",
     "pos": "VERB",
     "why": "виглядає подібно, але означає довести слушність чогось або визнати невинним, а не усунути помилку"
    }
   ]
  }
 ]
}
```

### 7. підвищити (verb with frames)

```json
{
 "language": "uk",
 "headword": "підвищити",
 "lexemes": [
  {
   "id": "4f536cef-a0f5-5696-a5a4-1ce4c62be69f",
   "homograph": 1,
   "lemma": "підвищити",
   "pos": "VERB",
   "kind": "word",
   "grammar": {
    "aspect": "Perf",
    "valency": "Tr"
   },
   "pronunciations": [
    {
     "variety": "uk-UA",
     "ipa": "/pid.ˈʋɪ.ʃtʃɪ.tɪ/",
     "reading": "підви́щити"
    }
   ],
   "forms": [
    {
     "form": "підвищу",
     "features": {
      "Tense": "Fut",
      "Mood": "Ind",
      "Person": "1",
      "Number": "Sing",
      "VerbForm": "Fin"
     },
     "reading": "підви́щу"
    },
    {
     "form": "підвищиш",
     "features": {
      "Tense": "Fut",
      "Mood": "Ind",
      "Person": "2",
      "Number": "Sing",
      "VerbForm": "Fin"
     },
     "reading": "підви́щиш"
    },
    {
     "form": "підвищать",
     "features": {
      "Tense": "Fut",
      "Mood": "Ind",
      "Person": "3",
      "Number": "Plur",
      "VerbForm": "Fin"
     },
     "reading": "підви́щать"
    },
    {
     "form": "підвищив",
     "features": {
      "Tense": "Past",
      "Mood": "Ind",
      "Gender": "Masc",
      "Number": "Sing",
      "VerbForm": "Fin"
     },
     "reading": "підви́щив"
    },
    {
     "form": "підвищила",
     "features": {
      "Tense": "Past",
      "Mood": "Ind",
      "Gender": "Fem",
      "Number": "Sing",
      "VerbForm": "Fin"
     },
     "reading": "підви́щила"
    },
    {
     "form": "підвищ",
     "features": {
      "Mood": "Imp",
      "Person": "2",
      "Number": "Sing",
      "VerbForm": "Fin"
     },
     "reading": "підви́щ"
    }
   ],
   "senses": [
    {
     "id": "48e669df-a2a0-5fd8-9261-07e717fa753e",
     "definition": "зробити більшим або кращим за рівнем, кількістю, силою чи якістю",
     "example": "Уряд обіцяє підвищити пенсії на десять відсотків уже навесні.",
     "cefr": "B1",
     "frames": [
      "підвищити що",
      "підвищити що на що",
      "підвищити що до чого"
     ],
     "collocations": [
      "підвищити кваліфікацію",
      "підвищити голос",
      "підвищити ціни",
      "підвищити зарплату",
      "підвищити рівень",
      "підвищити якість",
      "підвищити ефективність",
      "підвищити температуру",
      "підвищити податки",
      "значно підвищити"
     ],
     "antonyms": [
      {
       "lemma": "знизити",
       "pos": "VERB"
      }
     ]
    },
    {
     "id": "20a4f588-5968-5111-b888-25f5a14280d2",
     "definition": "призначити працівника на важливішу посаду або надати військовому старше звання",
     "example": "Якщо добре працюватимеш, тебе скоро підвищать у посаді.",
     "cefr": "B2",
     "frames": [
      "підвищити кого",
      "підвищити кого до кого/чого"
     ],
     "collocations": [
      "підвищити в посаді",
      "підвищити у званні"
     ],
     "antonyms": [
      {
       "lemma": "понизити",
       "pos": "VERB"
      }
     ]
    }
   ],
   "relations": [
    {
     "type": "aspect_partner",
     "lemma": "підвищувати",
     "pos": "VERB"
    }
   ]
  }
 ]
}
```

### 8. вивчити (verb with frames)

```json
{
 "language": "uk",
 "headword": "вивчити",
 "lexemes": [
  {
   "id": "310fe6dd-1729-51b0-96c6-1d60e8e0d2d4",
   "homograph": 1,
   "lemma": "вивчити",
   "pos": "VERB",
   "kind": "word",
   "grammar": {
    "aspect": "Perf",
    "valency": "Tr"
   },
   "pronunciations": [
    {
     "variety": "uk-UA",
     "ipa": "/ˈʋɪʋ.tʃɪ.tɪ/",
     "reading": "ви́вчити"
    }
   ],
   "forms": [
    {
     "form": "вивчу",
     "features": {
      "Tense": "Fut",
      "Mood": "Ind",
      "Person": "1",
      "Number": "Sing",
      "VerbForm": "Fin"
     },
     "reading": "ви́вчу"
    },
    {
     "form": "вивчиш",
     "features": {
      "Tense": "Fut",
      "Mood": "Ind",
      "Person": "2",
      "Number": "Sing",
      "VerbForm": "Fin"
     },
     "reading": "ви́вчиш"
    },
    {
     "form": "вивчать",
     "features": {
      "Tense": "Fut",
      "Mood": "Ind",
      "Person": "3",
      "Number": "Plur",
      "VerbForm": "Fin"
     },
     "reading": "ви́вчать"
    },
    {
     "form": "вивчив",
     "features": {
      "Tense": "Past",
      "Mood": "Ind",
      "Gender": "Masc",
      "Number": "Sing",
      "VerbForm": "Fin"
     },
     "reading": "ви́вчив"
    },
    {
     "form": "вивчила",
     "features": {
      "Tense": "Past",
      "Mood": "Ind",
      "Gender": "Fem",
      "Number": "Sing",
      "VerbForm": "Fin"
     },
     "reading": "ви́вчила"
    },
    {
     "form": "вивчи",
     "features": {
      "Mood": "Imp",
      "Person": "2",
      "Number": "Sing",
      "VerbForm": "Fin"
     },
     "reading": "ви́вчи"
    }
   ],
   "senses": [
    {
     "id": "b68fe1dc-52d8-5b45-97a3-51fd352e7c24",
     "definition": "засвоїти певні знання або запам'ятати щось завдяки заняттям і повторенню",
     "example": "До завтра мені треба вивчити цей вірш напам'ять.",
     "cefr": "A2",
     "frames": [
      "вивчити що"
     ],
     "collocations": [
      "вивчити напам'ять",
      "вивчити мову",
      "вивчити вірш",
      "вивчити нові слова",
      "вивчити правило",
      "вивчити урок",
      "вивчити роль",
      "добре вивчити"
     ]
    },
    {
     "id": "bd9fa464-538e-5ae5-9b14-fef19819d582",
     "definition": "уважно розглянути й дослідити щось, щоб добре це зрозуміти",
     "example": "Комісія ретельно вивчить усі документи, перш ніж ухвалити рішення.",
     "cefr": "B1",
     "frames": [
      "вивчити що"
     ],
     "collocations": [
      "вивчити питання",
      "ретельно вивчити",
      "детально вивчити",
      "вивчити документи",
      "вивчити досвід",
      "вивчити ситуацію",
      "вивчити ринок"
     ]
    },
    {
     "id": "67ba9551-fc2d-50e3-b4f1-c52d172581fd",
     "definition": "дати комусь освіту або передати йому певні знання чи вміння",
     "example": "Батьки тяжко працювали, щоб вивчити трьох дітей.",
     "cefr": "B2",
     "frames": [
      "вивчити кого",
      "вивчити кого на кого",
      "вивчити кого + інф."
     ],
     "collocations": [
      "вивчити дітей"
     ]
    }
   ],
   "relations": [
    {
     "type": "aspect_partner",
     "lemma": "вивчати",
     "pos": "VERB",
     "senses": [
      1,
      2
     ]
    },
    {
     "type": "aspect_partner",
     "lemma": "вчити",
     "pos": "VERB",
     "senses": [
      1,
      3
     ]
    },
    {
     "type": "derived_from",
     "lemma": "вчити",
     "pos": "VERB"
    }
   ]
  }
 ]
}
```

### 9. повинен (adjective)

```json
{
 "language": "uk",
 "headword": "повинен",
 "lexemes": [
  {
   "id": "345a0930-1985-5155-ac35-34f742207a01",
   "homograph": 1,
   "lemma": "повинен",
   "pos": "ADJ",
   "kind": "word",
   "grammar": {
    "position": "Pred",
    "comparable": false,
    "note": "минулий і майбутній час виражають додаванням дієслова бути"
   },
   "pronunciations": [
    {
     "variety": "uk-UA",
     "ipa": "/pɔ.ˈʋɪ.nɛn/",
     "reading": "пови́нен"
    }
   ],
   "forms": [
    {
     "form": "повинна",
     "features": {
      "Gender": "Fem",
      "Number": "Sing",
      "Case": "Nom"
     },
     "reading": "пови́нна",
     "ipa": {
      "uk-UA": "/pɔ.ˈʋɪ.nːa/"
     }
    },
    {
     "form": "повинне",
     "features": {
      "Gender": "Neut",
      "Number": "Sing",
      "Case": "Nom"
     },
     "reading": "пови́нне",
     "ipa": {
      "uk-UA": "/pɔ.ˈʋɪ.nːɛ/"
     }
    },
    {
     "form": "повинно",
     "features": {
      "Gender": "Neut",
      "Number": "Sing",
      "Case": "Nom"
     },
     "reading": "пови́нно",
     "ipa": {
      "uk-UA": "/pɔ.ˈʋɪ.nːɔ/"
     },
     "note": "часто в безособових реченнях і з підметом це або все"
    },
    {
     "form": "повинні",
     "features": {
      "Number": "Plur",
      "Case": "Nom"
     },
     "reading": "пови́нні",
     "ipa": {
      "uk-UA": "/pɔ.ˈʋɪ.nʲːi/"
     }
    }
   ],
   "senses": [
    {
     "id": "8af6750e-962c-5f1e-b908-c83921332899",
     "definition": "зобов'язаний робити щось, бо цього вимагають правила, обставини або совість",
     "example": "Кожен водій повинен добре знати правила дорожнього руху.",
     "cefr": "A2",
     "frames": [
      "повинен + інф."
     ],
     "collocations": [
      "обов'язково повинен",
      "просто повинен"
     ]
    },
    {
     "id": "8a4c4f32-f0ab-5d8c-986c-f50b0b91ee81",
     "definition": "очікуваний або дуже ймовірний за планом, розрахунком чи логікою подій",
     "example": "Потяг повинен прибути на станцію о шостій вечора.",
     "cefr": "B1",
     "frames": [
      "повинен + інф."
     ]
    }
   ],
   "relations": [
    {
     "type": "confusable",
     "lemma": "винен",
     "pos": "ADJ",
     "why": "винен означає «який учинив провину» або «який заборгував гроші»; повинен — «зобов'язаний щось зробити» або «від якого цього очікують»"
    }
   ]
  }
 ]
}
```

### 10. верховний (adjective)

```json
{
 "language": "uk",
 "headword": "верховний",
 "lexemes": [
  {
   "id": "89d6ed16-782b-5402-ae69-4c440f99ccf2",
   "homograph": 1,
   "lemma": "верховний",
   "pos": "ADJ",
   "kind": "word",
   "grammar": {
    "comparable": false,
    "position": "Attr",
    "mainly": [
     "position"
    ]
   },
   "pronunciations": [
    {
     "variety": "uk-UA",
     "ipa": "/ʋɛr.ˈxɔʋ.nɪj/",
     "reading": "верхо́вний"
    }
   ],
   "senses": [
    {
     "id": "bcf5b948-586e-590d-8e92-ab5cf5ccf497",
     "definition": "найвищий за владою або посадою, головний у державі чи організації",
     "example": "Верховний головнокомандувач підписав наказ про оборону столиці.",
     "cefr": "B1",
     "collocations": [
      "Верховна Рада",
      "Верховний Суд",
      "верховний головнокомандувач",
      "верховна влада",
      "верховне командування",
      "верховний комісар",
      "верховний правитель",
      "верховний жрець"
     ]
    }
   ],
   "relations": [
    {
     "type": "confusable",
     "lemma": "верхній",
     "pos": "ADJ",
     "why": "верхній означає «розташований вище» (про полицю, поверх); верховний означає «найвищий за владою»"
    },
    {
     "type": "confusable",
     "lemma": "верховий",
     "pos": "ADJ",
     "why": "схоже на вигляд, але верховий уживається щодо їзди на коні"
    }
   ]
  }
 ]
}
```

### 11. ані (two parts of speech)

```json
{
 "language": "uk",
 "headword": "ані",
 "lexemes": [
  {
   "id": "0f7a21a3-8e76-5ddd-9560-761c8bb06593",
   "homograph": 1,
   "lemma": "ані",
   "pos": "CONJ",
   "kind": "word",
   "grammar": {
    "used_in": [
     {
      "Polarity": "Neg"
     }
    ],
    "note": "зазвичай повторюється перед кожним із поєднуваних членів; саме дієслово теж уживається із запереченням"
   },
   "pronunciations": [
    {
     "variety": "uk-UA",
     "ipa": "/a.ˈnʲi/",
     "reading": "ані́"
    }
   ],
   "senses": [
    {
     "id": "bc703ab5-d007-5ce5-b971-50c7a8a7c5d9",
     "definition": "уживається для поєднання слів або частин речення, кожну з яких заперечують",
     "example": "Я не маю ані часу, ані бажання сперечатися з тобою.",
     "cefr": "B1",
     "collocations": [
      "ані вдень, ані вночі",
      "ані сюди, ані туди",
      "ані слуху, ані духу"
     ]
    }
   ]
  },
  {
   "id": "6e9556af-e2b9-5994-9799-57ce6c12b257",
   "homograph": 1,
   "lemma": "ані",
   "pos": "PART",
   "kind": "word",
   "grammar": {
    "used_in": [
     {
      "Polarity": "Neg"
     }
    ],
    "mainly": [
     "used_in"
    ]
   },
   "pronunciations": [
    {
     "variety": "uk-UA",
     "ipa": "/a.ˈnʲi/",
     "reading": "ані́"
    }
   ],
   "senses": [
    {
     "id": "b475461d-3ba6-56ab-bfad-6e9d562f8bb0",
     "definition": "уживається для підсилення заперечення, щоб підкреслити повну відсутність чого-небудь",
     "example": "За весь вечір вона не сказала ані слова.",
     "cefr": "B1",
     "frames": [
      "ані кого/чого"
     ],
     "collocations": [
      "ані слова",
      "ані трохи",
      "ані душі",
      "ані краплі",
      "ані звуку",
      "ані на мить",
      "ані на крок",
      "ані найменшого сумніву",
      "ані пари з уст"
     ]
    }
   ]
  }
 ]
}
```

### 12. всьо (two parts of speech)

```json
{
 "language": "uk",
 "headword": "всьо",
 "lexemes": [
  {
   "id": "6ccf6489-fbfa-5fca-a73c-62ed133ea238",
   "homograph": 1,
   "lemma": "всьо",
   "pos": "PRON",
   "kind": "word",
   "spellings": [
    {
     "text": "всьо"
    },
    {
     "text": "усьо"
    }
   ],
   "pronunciations": [
    {
     "variety": "uk-UA",
     "ipa": "/ˈʋsʲɔ/",
     "reading": "всьо",
     "spelling": "всьо"
    },
    {
     "variety": "uk-UA",
     "ipa": "/u.ˈsʲɔ/",
     "reading": "усьо́",
     "spelling": "усьо"
    }
   ],
   "senses": [
    {
     "id": "c3dde568-fa43-5b6b-a1cc-6e7d77311682",
     "definition": "сукупність предметів, явищ або справ, про які йдеться, без винятку",
     "example": "Не хвилюйся, я вже всьо зробив і можу йти додому.",
     "cefr": "B1",
     "frames": [
      "всьо, що ..."
     ],
     "collocations": [
      "всьо добре",
      "всьо нормально",
      "всьо ясно"
     ],
     "labels": {
      "formality": "informal",
      "normativity": "proscribed"
     },
     "standard_alternative": "все",
     "antonyms": [
      {
       "lemma": "ніщо",
       "pos": "PRON"
      }
     ]
    }
   ]
  },
  {
   "id": "1603c5c8-c78c-5455-ad90-40c7ff934552",
   "homograph": 1,
   "lemma": "всьо",
   "pos": "INTJ",
   "kind": "word",
   "pronunciations": [
    {
     "variety": "uk-UA",
     "ipa": "/ˈʋsʲɔ/",
     "reading": "всьо"
    }
   ],
   "senses": [
    {
     "id": "19fa5fb4-82ef-5055-ae67-234011f2c304",
     "definition": "уживають, щоб сказати, що щось закінчено або що вже досить",
     "example": "Ну всьо, я побіг, бо спізнюся на автобус.",
     "cefr": "B1",
     "collocations": [
      "ну всьо"
     ],
     "labels": {
      "formality": "informal",
      "normativity": "proscribed"
     },
     "standard_alternative": "все"
    }
   ]
  }
 ]
}
```

### 13. самий (labelled sense)

```json
{
 "language": "uk",
 "headword": "самий",
 "lexemes": [
  {
   "id": "4a285fea-4b2c-5110-a0a7-46ca5b03f924",
   "homograph": 1,
   "lemma": "самий",
   "pos": "DET",
   "kind": "word",
   "pronunciations": [
    {
     "variety": "uk-UA",
     "ipa": "/ˈsa.mɪj/",
     "reading": "са́мий"
    }
   ],
   "forms": [
    {
     "form": "сама",
     "features": {
      "Case": "Nom",
      "Gender": "Fem",
      "Number": "Sing"
     },
     "reading": "са́ма",
     "ipa": {
      "uk-UA": "/ˈsa.ma/"
     }
    },
    {
     "form": "саме",
     "features": {
      "Case": "Nom,Acc",
      "Gender": "Neut",
      "Number": "Sing"
     },
     "reading": "са́ме",
     "ipa": {
      "uk-UA": "/ˈsa.mɛ/"
     }
    },
    {
     "form": "самі",
     "features": {
      "Case": "Nom",
      "Number": "Plur"
     },
     "reading": "са́мі",
     "ipa": {
      "uk-UA": "/ˈsa.mi/"
     }
    },
    {
     "form": "самого",
     "features": {
      "Case": "Gen",
      "Gender": "Masc,Neut",
      "Number": "Sing"
     },
     "reading": "са́мого",
     "ipa": {
      "uk-UA": "/ˈsa.mɔ.ɦɔ/"
     }
    },
    {
     "form": "самому",
     "features": {
      "Case": "Dat,Loc",
      "Gender": "Masc,Neut",
      "Number": "Sing"
     },
     "reading": "са́мому",
     "ipa": {
      "uk-UA": "/ˈsa.mɔ.mu/"
     }
    },
    {
     "form": "самої",
     "features": {
      "Case": "Gen",
      "Gender": "Fem",
      "Number": "Sing"
     },
     "reading": "са́мої",
     "ipa": {
      "uk-UA": "/ˈsa.mɔ.ji/"
     }
    },
    {
     "form": "саму",
     "features": {
      "Case": "Acc",
      "Gender": "Fem",
      "Number": "Sing"
     },
     "reading": "са́му",
     "ipa": {
      "uk-UA": "/ˈsa.mu/"
     }
    }
   ],
   "senses": [
    {
     "id": "c454c6c4-aa58-5778-a170-c62ca324a81e",
     "definition": "не інший, а той, про який уже йшлося, або цілком однаковий із ним",
     "example": "Ми живемо в тому самому будинку, що й десять років тому.",
     "cefr": "A2",
     "frames": [
      "той самий, що ...",
      "такий самий, як хто/що"
     ],
     "collocations": [
      "той самий",
      "такий самий",
      "цей самий",
      "один і той самий",
      "те саме",
      "у той самий час"
     ],
     "grammar": {
      "beside": [
       {
        "side": "After",
        "words": [
         "той",
         "цей",
         "такий"
        ]
       }
      ]
     },
     "antonyms": [
      {
       "lemma": "інший",
       "pos": "DET"
      }
     ]
    },
    {
     "id": "1a32f5fd-57d8-5bd6-a215-7d198442c196",
     "definition": "уживається для підкреслення крайньої межі в просторі чи часі або точного місця",
     "example": "Діти гралися надворі до самого вечора.",
     "cefr": "B1",
     "collocations": [
      "до самого ранку",
      "з самого початку",
      "до самого кінця",
      "у самому центрі",
      "на самому краю",
      "біля самого моря",
      "на самому дні"
     ],
     "grammar": {
      "note": "стоїть перед іменником на позначення місця або часу, зазвичай після прийменника",
      "beside": [
       {
        "side": "Before",
        "kinds": [
         "NOUN"
        ]
       },
       {
        "side": "After",
        "kinds": [
         "ADP"
        ],
        "level": "mainly"
       }
      ]
     }
    },
    {
     "id": "dca1419c-8f53-5b38-ac6c-8100415f2271",
     "definition": "уживається перед прикметником для вираження найвищого ступеня ознаки",
     "example": "Це самий цікавий фільм, який я бачила цього року.",
     "cefr": "B1",
     "labels": {
      "formality": "informal",
      "normativity": "proscribed"
     },
     "standard_alternative": "найбільш"
    }
   ],
   "relations": [
    {
     "type": "confusable",
     "lemma": "сам",
     "pos": "DET",
     "why": "сам означає «без інших» або «самостійно, особисто»; багато форм пишуться однаково, але мають наголос на закінченні (самого́, а не са́мого)"
    }
   ]
  }
 ]
}
```

### 14. сто (labelled sense)

```json
{
 "language": "uk",
 "headword": "сто",
 "lexemes": [
  {
   "id": "418262f1-8791-5c3d-bbe7-e34c9885257f",
   "homograph": 1,
   "lemma": "сто",
   "pos": "NUM",
   "kind": "word",
   "pronunciations": [
    {
     "variety": "uk-UA",
     "ipa": "/ˈstɔ/",
     "reading": "сто"
    }
   ],
   "forms": [
    {
     "form": "ста",
     "features": {
      "Case": "Gen,Dat,Ins,Loc",
      "NumType": "Card"
     },
     "ipa": {
      "uk-UA": "/ˈsta/"
     }
    },
    {
     "form": "сот",
     "features": {
      "Case": "Gen",
      "Number": "Plur",
      "NumType": "Card"
     },
     "ipa": {
      "uk-UA": "/ˈsɔt/"
     },
     "note": "після слів на позначення неозначеної кількості, коли рахують сотні",
     "senses": [
      1
     ]
    }
   ],
   "senses": [
    {
     "id": "6f7ec64e-5816-5f6e-8b73-6c336cbbc498",
     "definition": "число і кількість, що складається з десяти десятків",
     "example": "У нашому селі живе лише сто людей.",
     "cefr": "A1",
     "frames": [
      "сто кого/чого"
     ],
     "collocations": [
      "сто гривень",
      "сто років",
      "сто відсотків",
      "сто грамів",
      "сто тисяч",
      "понад сто",
      "близько ста"
     ]
    },
    {
     "id": "76efb94b-2923-54b8-9e10-8dc61e32732e",
     "definition": "дуже велика, точно не визначена кількість когось або чогось",
     "example": "Я вже сто разів просив тебе зачиняти двері.",
     "cefr": "B1",
     "frames": [
      "сто кого/чого"
     ],
     "collocations": [
      "сто разів",
      "сто років не бачитися"
     ],
     "labels": {
      "formality": "informal",
      "figurative": true
     }
    }
   ]
  }
 ]
}
```

### 15. крізь (figurative sense)

```json
{
 "language": "uk",
 "headword": "крізь",
 "lexemes": [
  {
   "id": "8d4fe267-41ed-5e21-9647-bb7662500995",
   "homograph": 1,
   "lemma": "крізь",
   "pos": "ADP",
   "kind": "word",
   "pronunciations": [
    {
     "variety": "uk-UA",
     "ipa": "/ˈkrʲizʲ/",
     "reading": "крізь"
    }
   ],
   "senses": [
    {
     "id": "4e5aee91-1557-52db-8a35-af59cd6e635a",
     "definition": "уживається, щоб указати на перешкоду, отвір чи середовище, через які хтось або щось проникає",
     "example": "Сонячне проміння ледь пробивається крізь густі хмари.",
     "cefr": "B1",
     "frames": [
      "крізь кого/що"
     ],
     "collocations": [
      "пробиратися крізь натовп",
      "продиратися крізь хащі",
      "дивитися крізь вікно",
      "дивитися крізь шпарину",
      "пробиватися крізь хмари",
      "бачити крізь туман"
     ]
    },
    {
     "id": "665add9b-2c15-5a77-8b3a-4dba6b426861",
     "definition": "уживається, щоб назвати стан, під час якого і попри який щось відбувається",
     "example": "Крізь сон я чую, як хтось тихо відчиняє двері.",
     "cefr": "B2",
     "frames": [
      "крізь що"
     ],
     "collocations": [
      "сміятися крізь сльози",
      "усміхатися крізь сльози",
      "сміх крізь сльози",
      "чути крізь сон"
     ]
    },
    {
     "id": "bf920e19-5e4d-5080-8099-48dba1df087a",
     "definition": "уживається, щоб назвати тривалий час, протягом якого щось зберігається чи триває",
     "example": "Вони пронесли свою дружбу крізь довгі роки розлуки.",
     "cefr": "C1",
     "frames": [
      "крізь що"
     ],
     "collocations": [
      "пронести крізь роки",
      "крізь віки"
     ],
     "labels": {
      "figurative": true,
      "style": [
       "elevated"
      ]
     }
    }
   ],
   "relations": [
    {
     "type": "confusable",
     "lemma": "через",
     "pos": "ADP",
     "why": "обидва можуть указувати на рух наскрізь, але лише через означає також «на другий бік», «із причини» та «після якогось часу»"
    },
    {
     "type": "confusable",
     "lemma": "скрізь",
     "pos": "ADV",
     "why": "схоже на вигляд і за звучанням, але це прислівник зі значенням «усюди»"
    }
   ]
  }
 ]
}
```

### 16. вага (figurative sense)

```json
{
 "language": "uk",
 "headword": "вага",
 "lexemes": [
  {
   "id": "12883341-baa0-56d7-8390-c6a8b616fb23",
   "homograph": 1,
   "lemma": "вага",
   "pos": "NOUN",
   "kind": "word",
   "grammar": {
    "gender": "Fem",
    "animacy": "Inan",
    "declension": "1"
   },
   "pronunciations": [
    {
     "variety": "uk-UA",
     "ipa": "/ʋa.ˈɦa/",
     "reading": "вага́"
    }
   ],
   "forms": [
    {
     "form": "ваги",
     "features": {
      "Case": "Gen",
      "Number": "Sing"
     },
     "reading": "ваги́",
     "ipa": {
      "uk-UA": "/ʋa.ˈɦɪ/"
     }
    },
    {
     "form": "вазі",
     "features": {
      "Case": "Dat,Loc",
      "Number": "Sing"
     },
     "reading": "вазі́",
     "ipa": {
      "uk-UA": "/ʋa.ˈzʲi/"
     }
    },
    {
     "form": "ваги",
     "features": {
      "Case": "Nom",
      "Number": "Plur"
     },
     "reading": "ва́ги",
     "ipa": {
      "uk-UA": "/ˈʋa.ɦɪ/"
     }
    },
    {
     "form": "ваг",
     "features": {
      "Case": "Gen",
      "Number": "Plur"
     },
     "ipa": {
      "uk-UA": "/ˈʋaɦ/"
     }
    }
   ],
   "senses": [
    {
     "id": "75ca5a9d-fdaa-5387-8d49-8ec6b4354707",
     "definition": "маса людини, тварини чи предмета, яку вимірюють у кілограмах або інших одиницях",
     "example": "Лікарка записала зріст і вагу дитини в картку.",
     "cefr": "A2",
     "grammar": {
      "countability": "Mass"
     },
     "frames": [
      "вага кого/чого"
     ],
     "collocations": [
      "набирати вагу",
      "втрачати вагу",
      "скинути вагу",
      "зайва вага",
      "надмірна вага",
      "жива вага",
      "продавати на вагу",
      "вага тіла"
     ]
    },
    {
     "id": "faca49b2-5d7d-5067-9325-c03e12694269",
     "definition": "велике значення або вплив, який хтось чи щось має для інших",
     "example": "Її слово має неабияку вагу в нашому колективі.",
     "cefr": "B2",
     "grammar": {
      "countability": "Mass"
     },
     "labels": {
      "figurative": true
     },
     "frames": [
      "надавати ваги кому/чому"
     ],
     "collocations": [
      "мати вагу",
      "набувати ваги",
      "політична вага"
     ]
    },
    {
     "id": "0ccbddf8-b24c-5479-80b2-26f0e86236d6",
     "definition": "прилад, яким визначають масу людей, тварин або предметів",
     "example": "Продавчиня поклала яблука на вагу й назвала ціну.",
     "cefr": "B1",
     "grammar": {
      "countability": "Count"
     },
     "collocations": [
      "стати на вагу",
      "електронна вага",
      "кухонна вага"
     ]
    },
    {
     "id": "70e0e6c5-be8a-5584-888c-a3ebcd0a459f",
     "definition": "предмет великої маси, який хтось піднімає, тримає або несе",
     "example": "Після операції вам не можна піднімати велику вагу.",
     "cefr": "B2",
     "grammar": {
      "countability": "Both"
     },
     "collocations": [
      "піднімати вагу",
      "взяти вагу"
     ]
    }
   ]
  }
 ]
}
```

### 17. натомість (adverb)

```json
{
 "language": "uk",
 "headword": "натомість",
 "lexemes": [
  {
   "id": "0bd861f4-ad86-5f3b-ad04-7c4361142fc2",
   "homograph": 1,
   "lemma": "натомість",
   "pos": "ADV",
   "kind": "word",
   "pronunciations": [
    {
     "variety": "uk-UA",
     "ipa": "/na.ˈtɔ.misʲtʲ/",
     "reading": "нато́мість"
    }
   ],
   "senses": [
    {
     "id": "c18a0d76-65e6-5b28-90dc-09ab9c7c70bf",
     "definition": "на заміну або в обмін на те, про що йшлося раніше",
     "example": "Ми не поїхали на море, а натомість провели тиждень у горах.",
     "cefr": "B1",
     "collocations": [
      "а натомість",
      "запропонувати натомість",
      "отримати натомість",
      "нічого натомість"
     ]
    },
    {
     "id": "c6c4fc02-c781-5311-9831-06ba0c7fa105",
     "definition": "уживається, щоб протиставити нову думку або факт сказаному перед цим",
     "example": "Старша сестра любить спорт, молодша натомість цілими днями читає книжки.",
     "cefr": "B2"
    }
   ],
   "relations": [
    {
     "type": "confusable",
     "lemma": "замість",
     "pos": "ADP",
     "why": "замість — прийменник, після якого йде іменник у родовому відмінку (замість чогось); натомість уживається самостійно («замість цього»)"
    }
   ]
  }
 ]
}
```

### 18. недавно (adverb)

```json
{
 "language": "uk",
 "headword": "недавно",
 "lexemes": [
  {
   "id": "0a65e0e5-c101-5dba-a22c-ba7f2f1baf7b",
   "homograph": 1,
   "lemma": "недавно",
   "pos": "ADV",
   "kind": "word",
   "pronunciations": [
    {
     "variety": "uk-UA",
     "ipa": "/nɛ.ˈdaʋ.nɔ/",
     "reading": "неда́вно"
    }
   ],
   "senses": [
    {
     "id": "67f8c969-6a07-57a8-b954-2c8c650db569",
     "definition": "у близькому минулому, за короткий час до цього моменту",
     "example": "Ми недавно переїхали до нової квартири в центрі міста.",
     "cefr": "A2",
     "collocations": [
      "зовсім недавно",
      "ще недавно",
      "порівняно недавно",
      "відносно недавно",
      "лише недавно"
     ],
     "antonyms": [
      {
       "lemma": "давно",
       "pos": "ADV"
      }
     ]
    }
   ],
   "relations": [
    {
     "type": "derived_from",
     "lemma": "давно",
     "pos": "ADV"
    }
   ]
  }
 ]
}
```

### 19. нога (noun with moving stress)

```json
{
 "language": "uk",
 "headword": "нога",
 "lexemes": [
  {
   "id": "bf875384-ec2b-5f49-9b08-cea8573f8c32",
   "homograph": 1,
   "lemma": "нога",
   "pos": "NOUN",
   "kind": "word",
   "grammar": {
    "gender": "Fem",
    "animacy": "Inan",
    "declension": "1",
    "countability": "Count"
   },
   "pronunciations": [
    {
     "variety": "uk-UA",
     "ipa": "/nɔ.ˈɦa/",
     "reading": "нога́"
    }
   ],
   "forms": [
    {
     "form": "ноги",
     "features": {
      "Case": "Gen",
      "Number": "Sing"
     },
     "reading": "ноги́",
     "ipa": {
      "uk-UA": "/nɔ.ˈɦɪ/"
     }
    },
    {
     "form": "нозі",
     "features": {
      "Case": "Dat,Loc",
      "Number": "Sing"
     },
     "reading": "нозі́",
     "ipa": {
      "uk-UA": "/nɔ.ˈzʲi/"
     }
    },
    {
     "form": "ногу",
     "features": {
      "Case": "Acc",
      "Number": "Sing"
     },
     "reading": "но́гу",
     "ipa": {
      "uk-UA": "/ˈnɔ.ɦu/"
     }
    },
    {
     "form": "ноги",
     "features": {
      "Case": "Nom,Acc",
      "Number": "Plur"
     },
     "reading": "но́ги",
     "ipa": {
      "uk-UA": "/ˈnɔ.ɦɪ/"
     }
    },
    {
     "form": "ніг",
     "features": {
      "Case": "Gen",
      "Number": "Plur"
     },
     "ipa": {
      "uk-UA": "/ˈnʲiɦ/"
     }
    },
    {
     "form": "ногам",
     "features": {
      "Case": "Dat",
      "Number": "Plur"
     },
     "reading": "нога́м",
     "ipa": {
      "uk-UA": "/nɔ.ˈɦam/"
     }
    },
    {
     "form": "ногами",
     "features": {
      "Case": "Ins",
      "Number": "Plur"
     },
     "reading": "нога́ми",
     "ipa": {
      "uk-UA": "/nɔ.ˈɦa.mɪ/"
     }
    },
    {
     "form": "ногах",
     "features": {
      "Case": "Loc",
      "Number": "Plur"
     },
     "reading": "нога́х",
     "ipa": {
      "uk-UA": "/nɔ.ˈɦax/"
     }
    }
   ],
   "senses": [
    {
     "id": "c524c932-9aee-5377-9ce3-47ca7dac9332",
     "definition": "частина тіла людини або тварини, на яку спираються, коли стоять і ходять",
     "example": "Після довгої прогулянки в мене дуже болять ноги.",
     "cefr": "A1",
     "collocations": [
      "зламати ногу",
      "закинути ногу на ногу",
      "збити з ніг",
      "іти нога в ногу",
      "ледве волочити ноги",
      "з ніг до голови",
      "босі ноги",
      "задня нога"
     ]
    },
    {
     "id": "d7225005-fca2-5c22-a3ed-cf81def4eef1",
     "definition": "одна з нижніх опор, на яких стоїть предмет меблів або пристрій",
     "example": "Одна нога старого столу коротша, тому він хитається.",
     "cefr": "B2",
     "collocations": [
      "нога стола",
      "ноги штатива"
     ]
    }
   ]
  }
 ]
}
```
