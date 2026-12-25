# Example entries for Dutch: review

These are entries of a learner's dictionary of Dutch, written by a model. The best four or five will be
shown to the writing model as examples of the house style, so an error left in one is copied into
thousands of entries. Review each candidate strictly.

For each candidate, check:

1. **Facts.** Is anything wrong: a meaning, a gender, a plural or another form, a transcription, a frame,
   a label, a region, a level that is off by more than one step?
2. **The sense list.** Would a monolingual learner's dictionary of Dutch number exactly these senses?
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

Everything a reader of the entry reads is in Dutch: the definition and the example, and as much every "note", every "context" of a pronunciation, every "why" of a relation and the "words" of said_of. The remarks of that kind quoted in this prompt are quoted in English so that you can read them; write yours in Dutch, with the terms a school grammar or a dictionary of Dutch uses, and cite a word or a form of the language as it is written. Only "reject" is in English, since no reader sees it.

If the headword is not a lemma of the language at all (a word of another language, an inflected form, a misspelling, or a spelling only older books use for a word written differently today), return an empty lexemes list and a one-line "reject" in English saying why, naming the lemma if there is one ("inflected form of festlich", "pre-reform spelling of dass"). An old word is not a reject: a word that readers of older books still meet is a lemma, written with its time label (dated or archaic). An abbreviation offered without its points (etc for etc., zb for z. B.) is a reject that names how it is written ("abbreviation, written etc."), and so is one met only in tables, in dictionaries or in one trade. One offered in small letters is written, with its capitals in the lemma (usa is USA, tv is TV).

# Spellings

Give "spellings" whenever the lemma is written more than one way: every current spelling with the varieties that use it ("colour" en-GB, en-AU, en-IN and "color" en-US), a spelling only older books use with "pre_reform": true, and a spelling a reform introduced that stands beside the traditional one, both in use, with "reformed": true. The other spellings are never written as entries of their own, so list them all; a lemma written one way has no "spellings". When two spellings are said differently (Spanish "período" and "periodo"), each reading names its "spelling", and a sense that only some of the spellings have lists them under "spellings". A spelling says how far the word is written so only where that is worth knowing: "frequency": "mainly" on the one the word is mostly written in when the other is met too (a name mostly written with a capital and sometimes without lists both, the capital one with "frequency": "mainly"), "frequency": "often" on one met often but not mostly. One spelling of a word carries it at most. When it holds in one sense only (earth, mostly Earth for the planet), that sense lists both spellings under "spellings" and the other senses list the ones they are written in.

When the request has a line "Covered:", the headword is already listed as a spelling of the lexemes named there, and they are written. Do not write them again: return only lexemes of this spelling that are other words (English "tire", to make someone tired, when "tire" is covered as a spelling of the noun "tyre"), and if there are none, reject with "spelling of" and the lemma. For spellings and forms the varieties of Dutch are only these: nl-NL, nl-BE; where a sense is used is said under Regions, which reach further.

# Pronunciation

Give broad IPA between slashes for standard Dutch of the Netherlands (nl-NL) and Belgium (nl-BE). Mark lexical stress and retain vowel length. Attach a regional difference only where it is attested.

# Grammar and forms

Grammar: only what the language needs, and only these keys, with these values: gender (Masc, Fem, Neut; Com for a noun that is masculine for a man and feminine for a woman without changing its form: el/la estudiante, колега, and for an adjective, a determiner or a pronoun that has one form for both genders: Spanish "inteligente", Portuguese "feliz"), number (Sing or Plur, only for a noun used in one number), countability (Count, Mass, Both), valency (Tr for a verb with a direct object, Intr for one without, also when its object takes a preposition or the dative: German "helfen", Portuguese "lidar com"; Both, Refl, Impers), irregular (true/false), conjugation (1, 2, 3 by the infinitive ending in the language's own order; German: strong, weak, mixed), auxiliary (have, be; both for a verb that takes one in some senses and the other in others, each sense then giving its own: Italian "ho iniziato a leggere", "la lezione è iniziata"), separable and separable_prefix, reflexive, declension (1-4, weak, strong, mixed, adjectival), plural_class (German: -e, -¨e, -en, -n, -er, -¨er, -s, -nen, -¨ for an umlaut alone (Vater, Väter), or - for no change), aspect (Imp, Perf; Both for a verb whose one set of forms serves as imperfective and as perfective), animacy (Anim, Inan; in a sense's grammar where one sense of a noun differs from the word), invariable, position (Attr for an adjective used joined to a noun and not after a verb such as "be", on whichever side of the noun Dutch puts it, and for a noun used before another noun like one; Pred for a word used only after such a verb), comparable, article (for a noun or a name, only where a learner could not tell: Def when it is used with the definite article, "the Hague", "der Sudan", "la Mafia"; Ind with the indefinite one, "a must"; No without one, "Malta", "Twitter"), agreement (the number of the verb a noun takes where its form does not show it: Sing for "news" and "obstetrics", Plur for "police", Both for "the team is" beside "the team are"), placement (for a modifier in a language that lets it stand on either side of its noun: Pre before the noun, Post after it), used_in (the form or the kind of sentence the word is met in, each as the features a form would carry: Voice Pass for a verb met in the passive, Polarity Neg for a word of negative sentences, Mood Int for one of questions, Mood Imp for one said as an order, Person 3 for a verb of the third person only, VerbForm Part or Inf, Aspect Prog; several items are alternatives), gender_also (a list of the genders a noun is also used with beside its "gender": German "der Zigarillo", also "das Zigarillo", is gender Masc, gender_also ["Neut"]), loan (the ISO 639 code of the language a word was taken from, only where speakers still feel it to be that language's word and a learner's dictionary says so: Spanish "cosplay" has loan "en"; never the etymology of a word long at home), trademark (Yes for a word that is a trademark, Orig for one that began as one and is an ordinary word now), italics (true for a word printed in italics in careful text, as a foreign word is; the lexeme's only, never a sense's), respelling (the lexeme's only: the changes of spelling the forms make by the rules of Dutch spelling, each once, as "change" (the letters of the headword), "to" (what they become), then "before" with the letters an ending begins with that bring it about, or "when": "silent" before an ending that is not sounded, "stressed" where the stress falls on that syllable; "optional": true where both spellings are right; and "examples", one or two forms that show it: Spanish "tocar" has {"change": "c", "to": "qu", "before": ["e"], "examples": ["toqué"]}, French "céder" {"change": "é", "to": "è", "when": "silent", "examples": ["je cède"]}, English "excel" {"change": "l", "to": "ll", "examples": ["excelled"]}), sentence_place (where in its sentence or clause the word stands: ["Start"], ["End"], or both as alternatives), parenthetical (true for a word set off by commas from the rest of its sentence), copula (Spanish and Portuguese only: ser or estar, for an adjective or a phrase that stands after one of them), not_used_in (the form or the kind of sentence the word is not used in, written as used_in is: English "know" has [{"Aspect": "Prog"}], "consist of" [{"Voice": "Pass"}]; with "mainly" where it is "not usually"), reflexive_meaning (for a verb used with a reflexive pronoun, what the pronoun means: Self when the subject acts on itself, Each for each other, Change when something changes or happens by itself with no one doing it to it (French "s'ouvrir", Spanish "enfadarse"), Fixed when the pronoun belongs to the verb and has no meaning of its own (French "se souvenir"), Passive for the passive with se or si), gender_fixed (true for a noun for a person or an animal that keeps its one gender whether it is said of a male or a female: French "un génie", Italian "una vecchia volpe"), collective (true for a collective noun), address (true for a word used to address someone), title (true for a word used as a title before a name), stands_alone (true for a word or phrase used alone as a whole sentence, a reply or an exclamation), proverb (true for a proverb or saying), defective (true for a verb that lacks some of its forms), num_type (Card, Ord, Frac or Mult, for a number word), also_as (the other parts of speech the word is also used as without being another lexeme: an adjective mostly used as an adverb has "also_as": ["ADV"], "mainly": ["also_as"]), object_case (German and Turkish only: Acc, Dat or Gen, and in Turkish also Abl, Ins or Loc, the case of the object a verb, an adjective or an adposition takes where it is not the accusative of a plain transitive verb: German "beitreten" Dat, "kundig" Gen; Turkish "korkmak" Abl, "başlamak" Dat), reflexive_case (German only: Dat where the verb's reflexive pronoun is in the dative, "sich etwas ausrechnen"; Acc is left out), mood_after (Sub or Ind, the mood of the verb in the clause that follows the word: French "bien que" Sub), beside (what stands next to the word, where a frame of the sense does not show it: a list of items, each with "side" (Before when the word stands before it, After when the word stands after it, With when they are used together in no fixed order), then "kinds" (what stands there, as alternatives: a part of speech NOUN, ADJ, ADV, VERB, NUM, PRON, PROPN or ADP, or Inf for an infinitive, Part for a past participle, Ger for an -ing form or gerund, Comp, Sup, Poss for a possessive, Neg for a negative word, Clause, Bare for a noun without an article, Plur or Sing for a noun in that number) or "words" (the words of Dutch that stand there), and "level" (mainly, often or sometimes) where it does not always hold: English "rabidly" has [{"side": "Before", "kinds": ["ADJ"], "level": "mainly"}], Spanish "a lo largo" has [{"side": "Before", "words": ["de"]}]), said_of (who or what the word is said of: a list of items, each with "role" (Subject or Object for a verb's subject or object; left out for what an adjective describes or a noun names), then "kinds" (Person, Man, Woman, Child, Animal, Plant, Thing, Place, Group) or, where no kind fits, "words" in Dutch (in an English entry "fruit", "clothes"), and "level" as in beside: a verb whose subject is usually a thing has [{"role": "Subject", "kinds": ["Thing"], "level": "mainly"}], an adjective said of fruit has [{"words": ["fruit"]}]), read (only on an abbreviation, how it is said aloud: Full, Letters or Word), mainly, often, sometimes, and note for anything else, in one short clause in Dutch; two things a note says are divided by "; ". Where one variety differs from the rest, put only the difference under "by_variety" (German "E-Mail": gender Fem, by_variety de-AT and de-CH: gender Neut). What holds for one sense only goes in that sense's own "grammar", not the lexeme's: an adjective that is used only joined to a noun in one of its senses has position Attr on that sense. A sense's grammar may carry a short note too.

A value of countability, valency, position, number or comparable says how the word is ordinarily used, which is what a learner's dictionary of Dutch means when it prints one: not a law without exception. A noun is Mass although a specialist can count kinds of it; a verb is Tr although its object can be left unsaid. Give the value such a dictionary prints, and leave out the one you are not sure of. Name the key under "mainly" as well only when the other use is common enough that a learner meets it in ordinary text: an adjective that mostly stands with a noun but is often used after a verb too has "position": "Attr", "mainly": ["position"]; a noun that is uncountable but often counted when kinds of it are meant (soap, two soaps) has "countability": "Mass", "mainly": ["countability"]; a noun mostly but not always met in the plural has "number": "Plur", "mainly": ["number"]. The keys article, agreement, placement and used_in take "mainly" the same way: a verb usually met in the passive has "used_in": [{"Voice": "Pass"}], "mainly": ["used_in"]. Name the key under "often" instead when the value holds for many uses but not for most: a noun often met in the plural has "number": "Plur", "often": ["number"]; a verb that is often passive has "used_in": [{"Voice": "Pass"}], "often": ["used_in"]; a noun often used before another noun has "position": "Attr", "often": ["position"]. Name it under "sometimes" when the value holds for some uses, fewer than often: a verb also used with a reflexive pronoun has "reflexive": true, "sometimes": ["reflexive"]; a noun sometimes met with "a" has "article": "Ind", "sometimes": ["article"]. reflexive, italics, sentence_place, parenthetical, copula, not_used_in, reflexive_meaning, gender_fixed, address, title, stands_alone, also_as, object_case, mood_after and invariable take the three the same way ("often used reflexively" is "reflexive": true, "often": ["reflexive"]; "usually at the start of a sentence" is "sentence_place": ["Start"], "mainly": ["sentence_place"]). A key stands under one of the three at most. A verb used both ways about equally has valency Both. comparable false is for an adjective that is not ordinarily compared (wooden, daily). A "note" is for what no key can say. It never says what a key says: not "usually before an adjective", "always followed by de", "usually with a possessive" (beside); not "said of fruit", "the subject is usually a thing" (said_of); not "the pronoun means each other", "the pronoun marks a change of state" (reflexive_meaning); not "not used in the progressive" (not_used_in); not "masculine also when said of a woman" (gender_fixed); not "collective noun", "ordinal number", "a proverb", "used as a form of address", "used as a title", "mostly used as an adverb", "takes a dative object", "followed by the subjunctive" (collective, num_type, proverb, address, title, also_as, object_case, mood_after); not where or in what register the word is used ("mainly British", "informal", "often humorous": the sense's regions and labels say that); not a shorter form or what the word is short for (a relation, below); not "usually with the", "used without an article", "often passive", "usually in negative sentences", "takes a singular verb", "placed after the noun", "often used before another noun", "often in the plural" (those are article, used_in, agreement, placement, position and number, with "mainly" or "often"); not "pronominal" or the verb with its pronoun where valency is Refl; not the case or the mood a frame shows; not "also written with a capital letter", which is a second spelling under "spellings" (and under the sense's own "spellings" when only that sense is written so), nor "usually" or "often written with a capital letter", which is that spelling with "frequency"; not the phrase a word lives in ("only in the phrase", "mostly in"), which is an only_in or a mainly_in relation; not "conjugated like", which is inflects_like; not "declined like an adjective" where declension is adjectival; not "also neuter" (gender_also), "English loanword" (loan), "a trademark" (trademark), "often written in italics" (italics), "c becomes qu before e" or "doubles the l" (respelling), "usually at the start of a sentence" (sentence_place), "set off by commas" (parenthetical), "usually with estar" (copula) or "also used reflexively" (reflexive with sometimes); and not "also" or "sometimes" before anything a key says, which is that key with "sometimes". What a note does say, it says as usual where it is usual ("usually", "mostly", "often"), and as a rule without exception only where there is none.

Forms: Give the noun plural, and the singular past tense and past participle of a strong or irregular verb. Keep a separable verb under its joined infinitive and show how its particle separates. List the forms this names even where they are regular, and beyond them only a form a learner could not build by rule; every other form is generated later from the grammar. A form a learner would say wrong from the headword, because its stress or one of its sounds changes and the spelling does not show it, is such a form even when it is regular: list it with its sound, and do not say it in a note. The note never names a form and never says what the forms are: where you would write "feminine decoradora", "plural regímenes" or "same form in the plural", list that form here with its features instead (the unchanged plural is the headword again, with Number=Plur); where the word has two forms for one place, list both and give each a "frequency" (mainly, often or sometimes) saying how usual it is: a plural that is usually "Zaghawa" and sometimes "Zaghawas" is both forms, the first with "frequency": "mainly", the second with "sometimes"; that an adjective has one form for both genders is gender Com, and that a noun is mostly met in one number is number with mainly. Features use Universal Dependencies names and values only (Number=Plur, Case=Gen, Tense=Past, Person=3, VerbForm=Part, Mood=Sub, Definite=Def, Aspect=Hab), and beside them only the values the forms rule of the language names (Gender=Vir and Nvir, Case=Loc2, Variant=Short, PrepCase=Pre and Npr), and two that any language may need: Before on a form chosen by how the next word begins (Vowel, Cons, or Impure for the Italian start that takes lo; several joined by a comma: French "bel" and "cet" Before=Vowel, Italian "quel" Before=Cons and "quegli" Before=Vowel,Impure, English "an" Before=Vowel), and Placement=Pre on a form the word takes only directly before its noun (Spanish "gran", "buen", "primer"), neither said in a note; a form that fills several cells joins the values of one feature with a comma (VerbForm=Fin,Part; Person=1,3), and is listed once for each when two features differ at once. A form used only in one construction says so in a short "note" in Dutch (Spanish "electo": solo en la pasiva). A form used only in some varieties lists them ("learnt" en-GB). A form that belongs to only some senses lists their numbers, counting from 1 ("brethren" for the religious sense of "brother"). Add a form's IPA where its pronunciation is unpredictable.

# Senses

Senses in descending frequency of use. Only senses a reader meets in books and ordinary text; no technical, dialectal or obsolete senses unless the headword is itself rare. Two senses are separate only when a monolingual learner's dictionary of Dutch would number them separately. Most words have one or two senses; give more only for a word that is truly polysemous. Do not split shades of one meaning, and do not make senses out of subject areas or facts about the thing ("potato" as a plant, a food and a crop is one sense). A use that every word of its kind has is not a sense (a drink as one glass of it), and neither is a meaning the word has only inside one idiom. A difference of construction alone is not a sense either: it is a frame, and a construction used in part of the language only is said in the sense's grammar note (Spanish "participar de algo" beside "participar en algo"). A reflexive or impersonal use with a meaning of its own is a sense, with its valency in that sense's grammar and, when the pronoun does not mean "oneself", a note saying what it does (each other, by accident). Include a common figurative sense ("a climate of fear"). Give only senses the Dutch word has: a meaning that only its English equivalent has does not belong here.

Definition. In Dutch, 6 to 15 words, plain words a learner knows, a phrase not a sentence, in the style of a learner's dictionary. The headword and words of its family must not appear in it, except the name of the country in the definition of its people and language ("French": of France). It holds for every use of the sense and says no more than the word means: do not narrow it to the typical case (a judge decides disputes of every kind, not only guilt; a message need not be short). No example inside it, no list of instances ("such as China and Japan"), no synonym added at the end, and no formula such as "the act of", "the state of being", "relating to" or "characteristic of". A verb is defined as a verb, a noun as a noun, an adjective by an adjective phrase and not by a clause ("so that ..."). A word with no meaning to paraphrase (an interjection, a particle, a conjunction) is defined by what it is used for, opening as the learner's dictionaries of Dutch open such a definition (English "used to ..."). A remark on grammar, position or field ("before an adjective", "at the start of a sentence", "in boxing") is not part of a definition: it is a frame, a note in the sense's grammar, or a domain label.

Example. One sentence in Dutch of 6 to 14 words, natural, no proper names, no stereotype of a people or a group, never a question with its answer, that shows this sense and its frame if it has one. An interjection stands inside its sentence, set off by a comma, not as a sentence of its own. Vary the examples: not always the past tense, not always a third-person subject, not always starting with an article.

Frames. How the word is built into a sentence in this sense: the preposition, the case or the kind of complement it takes, printed as a learner's dictionary prints it, the word with its open places. Show the complement with iemand or iets: "wachten op iemand", "denken aan iets", "iemand helpen". Every frame has at least one open place, and an open place is written in no other way: a frame teaches grammar, not a choice of words. One frame is one pattern, because a program reads it to find the word's use in a text: two prepositions are two frames ("decision on sth", "decision about sth"), with no slash between two words and no brackets; a slash stands only between two open places of one position (sb/sth). At most five; leave out when the sense has none.

Collocations. The words this sense is most often said with: the verbs a noun is said with, its usual adjectives, the adverbs of a verb or an adjective, the nouns a verb or an adjective is mostly said of, the preposition of a set phrase ("een besluit nemen", "harde wind", "diep slapen"). First the ones a learner could not guess and would get wrong from another language, then the other common ones; a set phrase or an idiom a learner needs with this sense stands here too. Each is written as it is said, in its dictionary form, with the headword in it, with no open place, no slash and no brackets: when what is worth learning is the partner word, leave out the places that word opens. As many as are really common, at most ten: the main sense of a common noun or verb usually has four to eight, a rarer sense or a rare word one or two, or none. A phrase that is not complete without what follows it is a frame, written with its open place, and not a collocation: "in favour of sth", never "in favour of". A collocation stands under the sense whose meaning it has: an idiom that means something the definition of no sense explains is left out. Not a collocation: a word that goes with nearly every word of its kind (big, good, new, very, to have, to be), the word with only an article and a preposition of place or time before it ("in the kitchen", "on Monday"), and a phrase that takes the word's place and is an entry of its own ("instead of" under "instead").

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
Regions. A sense used only or mainly in part of the Dutch-speaking world lists where, each with "variety" and "extent". A variety is the language with a country (nl-NL, nl-BE). The extent is "only" when the sense is not used elsewhere and "mainly" when it is used everywhere but chiefly there ("lead", a dog's strap: en-GB only). Give "only" when you are sure the rest of the language does not use the sense, otherwise "mainly", and name the area rather than two or three of its countries when the sense is used across it. A region says where the word is used, not where the thing is found: the name of an office or a district that one country has carries no region. Leave regions out for what the whole language uses, and never put a region in a definition. When a word is neutral in one variety and offensive or vulgar in another, those are separate senses, each with its regions and labels.

Antonyms. For a sense with a true opposite, the opposite's lemma and part of speech (allow and forbid, aware and unaware). A word that only contrasts with the sense is not its opposite (hill and valley, write and read, perhaps and definitely): leave it out. No synonyms.

# Relations

Relations point from this lexeme to the word it is made from or is confused with, each as type, lemma and part of speech; the reverse links are filled in later, so the base word does not list its derivatives. Types: diminutive_of (хлопчик of хлопець), augmentative_of, endearing_of (сонечко of сонце), feminine_of (actress of actor), agent_noun_of (teacher of teach), verbal_noun_of (читання of читати), abstract_noun_of (kindness of kind), adjective_of (urban of city), adverb_of (quickly of quick), derived_from (any other derivation), aspect_partner (зробити of робити), causative_of, passive_of, reciprocal_of and reflexive_of (a verb made from another by a voice suffix, where the dictionaries of Dutch head it on its own: Turkish "yaptırmak" causative_of "yapmak", "görüşmek" reciprocal_of "görmek"; Swedish "träffas" reciprocal_of "träffa"), confusable (a different word learners mix it up with, with "why" in Dutch, which tells the two apart in plain words of Dutch and never by a translation into another language), and form_of, only for a form of a pronoun, a determiner or an auxiliary that is a headword of its own: it names the base word, with "features" saying which form this is in the values the form would carry among the base word's forms ("them": form_of "they", {"Case": "Acc", "Number": "Plur", "Person": "3"}; "sont": form_of "être", {"Mood": "Ind", "Tense": "Pres", "Number": "Plur", "Person": "3", "VerbForm": "Fin"}). Three types point elsewhere. only_in and mainly_in point from a word that lives in a phrase to that phrase, written as it would be a headword and with the part of speech the phrase has as a whole: a word met in one phrase and nowhere else has only_in (German "Garaus": only_in "den Garaus machen", VERB), one met mostly there has mainly_in (French "çà": mainly_in "çà et là", ADV), and a word that lives in two phrases has one relation for each. Name the phrase whether or not you know it to be a headword; it is written if it is not. inflects_like points from a verb to the verb whose forms show how its own are made, where a learner's dictionary would say "conjugated like" (French "entreprendre": inflects_like "prendre", VERB), and never to the verb itself. A relation names another word, never a lexeme of this headword with the same part of speech; one that holds for only some of the senses lists their numbers under "senses". derived_from is for a word built from another inside the language, by a prefix, a suffix or a change of part of speech, not for two words with a common ancestor (French "permettre" is not derived from "mettre"). Give only relations you are sure of. short_form points from a word to the shorter word or abbreviation used for it (French "journal télévisé": short_form "JT", NOUN), and short_for from a short word to the longer one it stands for (French "maçon": short_for "franc-maçon", NOUN).

Write the same way for every word, so that neighbouring entries read as one dictionary. Give nothing you are unsure of; an empty field is better than a guess.

## Candidates

### 1. dollar (noun)

```json
{
 "language": "nl",
 "headword": "dollar",
 "lexemes": [
  {
   "id": "d8bc0c0c-54a9-5d60-888a-726f9a002378",
   "homograph": 1,
   "lemma": "dollar",
   "pos": "NOUN",
   "kind": "word",
   "grammar": {
    "gender": "Masc",
    "countability": "Count"
   },
   "pronunciations": [
    {
     "variety": "nl-NL",
     "ipa": "/ˈdɔlɑr/"
    },
    {
     "variety": "nl-BE",
     "ipa": "/ˈdɔlɑr/"
    }
   ],
   "forms": [
    {
     "form": "dollars",
     "features": {
      "Number": "Plur"
     }
    }
   ],
   "senses": [
    {
     "id": "b9987b85-4027-5e66-bc5e-c0a5e864f2f4",
     "definition": "munteenheid van de Verenigde Staten en enkele andere landen, verdeeld in honderd cent",
     "example": "Voor dat oude boek betaalde ze twintig dollar.",
     "cefr": "A2",
     "collocations": [
      "Amerikaanse dollar",
      "Canadese dollar",
      "Australische dollar",
      "in dollars betalen",
      "de koers van de dollar",
      "een miljoen dollar",
      "een sterke dollar"
     ],
     "grammar": {
      "note": "blijft meestal enkelvoud na een getal dat een bedrag aangeeft: twintig dollar"
     }
    }
   ]
  }
 ]
}
```

### 2. woensdag (noun)

```json
{
 "language": "nl",
 "headword": "woensdag",
 "lexemes": [
  {
   "id": "6da9737e-097f-5d9a-934c-25a77d409546",
   "homograph": 1,
   "lemma": "woensdag",
   "pos": "NOUN",
   "kind": "word",
   "grammar": {
    "gender": "Masc",
    "countability": "Count"
   },
   "pronunciations": [
    {
     "variety": "nl-NL",
     "ipa": "/ˈʋunzdɑx/"
    },
    {
     "variety": "nl-BE",
     "ipa": "/ˈβ̞unzdɑx/"
    }
   ],
   "forms": [
    {
     "form": "woensdagen",
     "features": {
      "Number": "Plur"
     },
     "ipa": {
      "nl-NL": "/ˈʋunzdaːɣə(n)/",
      "nl-BE": "/ˈβ̞unzdaːɣə(n)/"
     }
    }
   ],
   "senses": [
    {
     "id": "b3664ed4-b400-573f-85fa-657ae5973c7e",
     "definition": "de derde dag van de week, tussen dinsdag en donderdag",
     "example": "Op woensdag zijn de kinderen 's middags vrij van school.",
     "cefr": "A1",
     "collocations": [
      "op woensdag",
      "komende woensdag",
      "afgelopen woensdag",
      "woensdag over een week",
      "elke woensdag",
      "de eerste woensdag van de maand"
     ]
    }
   ]
  }
 ]
}
```

### 3. dak (noun)

```json
{
 "language": "nl",
 "headword": "dak",
 "lexemes": [
  {
   "id": "7a1aa403-98ab-525a-bffc-39e96eca767c",
   "homograph": 1,
   "lemma": "dak",
   "pos": "NOUN",
   "kind": "word",
   "grammar": {
    "gender": "Neut",
    "countability": "Count"
   },
   "pronunciations": [
    {
     "variety": "nl-NL",
     "ipa": "/ˈdɑk/"
    },
    {
     "variety": "nl-BE",
     "ipa": "/ˈdɑk/"
    }
   ],
   "forms": [
    {
     "form": "daken",
     "features": {
      "Number": "Plur"
     },
     "ipa": {
      "nl-NL": "/ˈdaːkə(n)/",
      "nl-BE": "/ˈdaːkə(n)/"
     }
    }
   ],
   "senses": [
    {
     "id": "9d8fca00-4d7f-515a-b92d-69b5e681de7d",
     "definition": "bovenste buitenkant van een gebouw of voertuig, als bescherming tegen het weer",
     "example": "De kat zit op het dak en durft niet naar beneden.",
     "cefr": "A2",
     "collocations": [
      "een plat dak",
      "een schuin dak",
      "een rieten dak",
      "een dak boven je hoofd hebben",
      "onder één dak wonen",
      "het dak lekt",
      "het dak repareren"
     ]
    }
   ]
  }
 ]
}
```

### 4. noorden (noun)

```json
{
 "language": "nl",
 "headword": "noorden",
 "lexemes": [
  {
   "id": "c42bfde7-376a-541b-86ea-d50cdbc4d0b1",
   "homograph": 1,
   "lemma": "noorden",
   "pos": "NOUN",
   "kind": "word",
   "spellings": [
    {
     "text": "noorden"
    },
    {
     "text": "Noorden"
    }
   ],
   "grammar": {
    "gender": "Neut",
    "number": "Sing",
    "article": "Def"
   },
   "pronunciations": [
    {
     "variety": "nl-NL",
     "ipa": "/ˈnoːrdə(n)/"
    },
    {
     "variety": "nl-BE",
     "ipa": "/ˈnoːrdə(n)/"
    }
   ],
   "senses": [
    {
     "id": "2ec32d05-18ce-528f-b976-2fd76a97b6ba",
     "definition": "windrichting die tegenover het zuiden ligt en op kaarten meestal boven staat",
     "example": "Morgen waait er een koude wind uit het noorden.",
     "cefr": "A2",
     "spellings": [
      "noorden"
     ],
     "frames": [
      "ten noorden van iets"
     ],
     "collocations": [
      "op het noorden liggen",
      "naar het noorden",
      "uit het noorden",
      "pal naar het noorden",
      "het magnetische noorden"
     ],
     "antonyms": [
      {
       "lemma": "zuiden",
       "pos": "NOUN"
      }
     ]
    },
    {
     "id": "032199de-2f15-5280-b0e1-6d0bef50aced",
     "definition": "deel van een land of gebied dat op kaarten bovenaan ligt",
     "example": "Mijn grootouders wonen in het noorden van het land.",
     "cefr": "A2",
     "spellings": [
      "noorden",
      "Noorden"
     ],
     "frames": [
      "het noorden van iets"
     ],
     "collocations": [
      "het hoge noorden",
      "het uiterste noorden"
     ],
     "antonyms": [
      {
       "lemma": "zuiden",
       "pos": "NOUN"
      }
     ]
    }
   ]
  }
 ]
}
```

### 5. redden (verb with frames)

```json
{
 "language": "nl",
 "headword": "redden",
 "lexemes": [
  {
   "id": "a9383c90-22ce-578f-bbd3-dcc47cd3e146",
   "homograph": 1,
   "lemma": "redden",
   "pos": "VERB",
   "kind": "word",
   "grammar": {
    "conjugation": "weak",
    "auxiliary": "have"
   },
   "pronunciations": [
    {
     "variety": "nl-NL",
     "ipa": "/ˈrɛdə(n)/"
    },
    {
     "variety": "nl-BE",
     "ipa": "/ˈrɛdə(n)/"
    }
   ],
   "senses": [
    {
     "id": "62b9c2c5-66ea-53f7-a8f7-d141a2cdd687",
     "definition": "iemand of iets uit gevaar halen of voor de ondergang behoeden",
     "example": "De brandweer kon alle bewoners uit het brandende huis redden.",
     "cefr": "A2",
     "grammar": {
      "valency": "Tr"
     },
     "frames": [
      "iemand redden",
      "iets redden",
      "iemand redden van iets",
      "iets redden van iets",
      "iemand redden uit iets"
     ],
     "collocations": [
      "iemands leven redden",
      "levens redden",
      "het vege lijf redden",
      "de situatie redden",
      "de wereld redden",
      "zijn gezicht redden",
      "van de ondergang redden",
      "redden wat er te redden valt"
     ]
    },
    {
     "id": "cd720f23-cba4-56e1-8802-1113d645650d",
     "definition": "ondanks moeilijkheden in iets slagen, op tijd komen of in leven blijven",
     "example": "Als we nu vertrekken, redden we het nog net.",
     "cefr": "B1",
     "grammar": {
      "valency": "Tr",
      "used_in": [
       {
        "Polarity": "Neg"
       }
      ],
      "often": [
       "used_in"
      ],
      "note": "altijd met \"het\" als lijdend voorwerp",
      "beside": [
       {
        "side": "With",
        "words": [
         "het"
        ]
       }
      ]
     },
     "frames": [
      "het redden met iets",
      "het redden zonder iemand",
      "het redden zonder iets"
     ],
     "collocations": [
      "het niet redden",
      "het net redden",
      "het wel redden",
      "het op tijd redden",
      "het financieel redden"
     ]
    },
    {
     "id": "a0c08dac-4e9e-58f7-86f2-a6a22b4aea42",
     "definition": "zelf voor zich kunnen zorgen en problemen zonder hulp oplossen",
     "example": "Maak je geen zorgen, ik red me wel met dit kleine woordenboek.",
     "cefr": "B1",
     "grammar": {
      "valency": "Refl",
      "reflexive": true
     },
     "frames": [
      "zich redden met iets",
      "zich redden in iets",
      "zich redden zonder iemand",
      "zich redden zonder iets"
     ],
     "collocations": [
      "zich prima redden",
      "zich aardig redden",
      "zich wel redden",
      "zich alleen redden",
      "zich weten te redden"
     ]
    }
   ]
  }
 ]
}
```

### 6. bekijken (verb with frames)

```json
{
 "language": "nl",
 "headword": "bekijken",
 "lexemes": [
  {
   "id": "f9597161-6ad1-567e-89b8-ddd476197ee2",
   "homograph": 1,
   "lemma": "bekijken",
   "pos": "VERB",
   "kind": "word",
   "grammar": {
    "valency": "Tr",
    "irregular": true,
    "conjugation": "strong",
    "auxiliary": "have",
    "separable": false
   },
   "pronunciations": [
    {
     "variety": "nl-NL",
     "ipa": "/bə.ˈkɛikə(n)/"
    },
    {
     "variety": "nl-BE",
     "ipa": "/bə.ˈkɛikə(n)/"
    }
   ],
   "forms": [
    {
     "form": "bekeek",
     "features": {
      "Tense": "Past",
      "Number": "Sing",
      "VerbForm": "Fin"
     }
    },
    {
     "form": "bekeken",
     "features": {
      "Tense": "Past",
      "Number": "Plur",
      "VerbForm": "Fin"
     }
    },
    {
     "form": "bekeken",
     "features": {
      "Tense": "Past",
      "VerbForm": "Part"
     }
    }
   ],
   "senses": [
    {
     "id": "55b97e30-8ba6-5c24-b59a-d0852b5dfa0b",
     "definition": "met aandacht je ogen op iemand of iets richten",
     "example": "We hebben gisteren de foto's van de vakantie bekeken.",
     "cefr": "A2",
     "frames": [
      "iemand bekijken",
      "iets bekijken"
     ],
     "collocations": [
      "een film bekijken",
      "foto's bekijken",
      "een huis bekijken",
      "aandachtig bekijken",
      "van dichtbij bekijken",
      "van top tot teen bekijken",
      "met argusogen bekijken"
     ]
    },
    {
     "id": "4d1b29dd-d32e-5d74-a141-80873857af1c",
     "definition": "over iets nadenken om het te beoordelen of erover te beslissen",
     "example": "Je moet dit probleem eens van een andere kant bekijken.",
     "cefr": "B1",
     "frames": [
      "iets bekijken",
      "bekijken of iets mogelijk is"
     ],
     "collocations": [
      "de mogelijkheden bekijken",
      "een voorstel bekijken",
      "per geval bekijken",
      "van een andere kant bekijken",
      "kritisch bekijken",
      "achteraf bekeken",
      "goed bekeken"
     ]
    }
   ],
   "relations": [
    {
     "type": "derived_from",
     "lemma": "kijken",
     "pos": "VERB"
    },
    {
     "type": "inflects_like",
     "lemma": "kijken",
     "pos": "VERB"
    }
   ]
  }
 ]
}
```

### 7. lachen (verb with frames)

```json
{
 "language": "nl",
 "headword": "lachen",
 "lexemes": [
  {
   "id": "2a4c9c2d-c59c-54ce-9210-f2c219406aa0",
   "homograph": 1,
   "lemma": "lachen",
   "pos": "VERB",
   "kind": "word",
   "grammar": {
    "irregular": true,
    "conjugation": "mixed",
    "auxiliary": "have",
    "valency": "Intr"
   },
   "pronunciations": [
    {
     "variety": "nl-NL",
     "ipa": "/ˈlɑxə(n)/"
    },
    {
     "variety": "nl-BE",
     "ipa": "/ˈlɑxə(n)/"
    }
   ],
   "forms": [
    {
     "form": "lachte",
     "features": {
      "Tense": "Past",
      "Number": "Sing",
      "VerbForm": "Fin"
     }
    },
    {
     "form": "gelachen",
     "features": {
      "Tense": "Past",
      "VerbForm": "Part"
     }
    }
   ],
   "senses": [
    {
     "id": "14eee865-ed8b-5fd5-9b2e-24f6d8c2c3ae",
     "definition": "met geluid en je gezicht laten merken dat je iets leuk vindt",
     "example": "We moesten hard lachen om zijn verhaal over de vakantie.",
     "cefr": "A1",
     "frames": [
      "lachen om iemand",
      "lachen om iets"
     ],
     "collocations": [
      "hard lachen",
      "hardop lachen",
      "moeten lachen",
      "aan het lachen maken",
      "in lachen uitbarsten",
      "zich kapot lachen",
      "zich slap lachen",
      "zich een ongeluk lachen"
     ],
     "antonyms": [
      {
       "lemma": "huilen",
       "pos": "VERB"
      }
     ]
    },
    {
     "id": "0cbe6fa6-8e9c-587f-a3fb-1d141baa7f3c",
     "definition": "je mondhoeken omhoog doen en zo blij of vriendelijk kijken",
     "example": "De baby lacht naar iedereen die in de kinderwagen kijkt.",
     "cefr": "A1",
     "frames": [
      "lachen naar iemand",
      "lachen tegen iemand"
     ],
     "collocations": [
      "vriendelijk lachen",
      "lachen op de foto"
     ]
    },
    {
     "id": "d8ddbccb-68e4-580b-a73b-2fecabba7bbe",
     "definition": "iemand of iets niet serieus nemen en er grappen over maken",
     "example": "Vroeger lachten ze om mijn plannen, maar nu niet meer.",
     "cefr": "B1",
     "frames": [
      "lachen om iemand",
      "lachen om iets",
      "lachen met iemand",
      "lachen met iets"
     ],
     "collocations": [
      "laat me niet lachen"
     ],
     "grammar": {
      "note": "met \"met\" vooral in België"
     }
    }
   ]
  }
 ]
}
```

### 8. reageren (verb with frames)

```json
{
 "language": "nl",
 "headword": "reageren",
 "lexemes": [
  {
   "id": "e0a10b6c-7b4c-5380-b363-1357a287e074",
   "homograph": 1,
   "lemma": "reageren",
   "pos": "VERB",
   "kind": "word",
   "grammar": {
    "valency": "Intr",
    "conjugation": "weak",
    "auxiliary": "have"
   },
   "pronunciations": [
    {
     "variety": "nl-NL",
     "ipa": "/reːaː.ˈɣeːrə(n)/"
    },
    {
     "variety": "nl-BE",
     "ipa": "/reːaː.ˈɣeːrə(n)/"
    }
   ],
   "senses": [
    {
     "id": "418eb44b-c988-5203-aaa4-74c89d8375d8",
     "definition": "iets doen, zeggen of voelen als gevolg van wat er gebeurt",
     "example": "Mijn ouders reageerden heel enthousiast op het goede nieuws.",
     "cefr": "A2",
     "frames": [
      "reageren op iemand",
      "reageren op iets",
      "reageren met iets"
     ],
     "collocations": [
      "reageren op een bericht",
      "reageren op een vacature",
      "boos reageren",
      "positief reageren",
      "verbaasd reageren",
      "geschrokken reageren",
      "heftig reageren",
      "snel reageren",
      "allergisch reageren"
     ]
    },
    {
     "id": "a3a207f6-8ab7-5422-b62b-7b3d5edea43b",
     "definition": "bij contact met een andere stof in een nieuwe stof veranderen",
     "example": "IJzer reageert met zuurstof en water, waardoor er roest ontstaat.",
     "cefr": "C1",
     "frames": [
      "reageren met iets"
     ],
     "collocations": [
      "reageren met zuurstof",
      "chemisch reageren"
     ],
     "labels": {
      "domain": "chemistry"
     }
    }
   ]
  }
 ]
}
```

### 9. afkomstig (adjective)

```json
{
 "language": "nl",
 "headword": "afkomstig",
 "lexemes": [
  {
   "id": "59bc6f77-c0fb-527e-a502-ae91d1a87774",
   "homograph": 1,
   "lemma": "afkomstig",
   "pos": "ADJ",
   "kind": "word",
   "grammar": {
    "comparable": false
   },
   "pronunciations": [
    {
     "variety": "nl-NL",
     "ipa": "/ɑf.ˈkɔmstəx/"
    },
    {
     "variety": "nl-BE",
     "ipa": "/ɑf.ˈkɔmstəx/"
    }
   ],
   "senses": [
    {
     "id": "55012870-9296-5371-a917-abdb7e91ee37",
     "definition": "met een bepaalde plaats, persoon of zaak als oorsprong",
     "example": "Het hout van deze tafel is afkomstig uit een oud schip.",
     "cefr": "B1",
     "frames": [
      "afkomstig uit iets",
      "afkomstig van iemand",
      "afkomstig van iets"
     ],
     "collocations": [
      "oorspronkelijk afkomstig",
      "afkomstig uit het buitenland"
     ]
    }
   ],
   "relations": [
    {
     "type": "derived_from",
     "lemma": "afkomst",
     "pos": "NOUN"
    }
   ]
  }
 ]
}
```

### 10. voormalig (adjective)

```json
{
 "language": "nl",
 "headword": "voormalig",
 "lexemes": [
  {
   "id": "ea88ce5f-1ffe-5d88-a238-058d2271b03b",
   "homograph": 1,
   "lemma": "voormalig",
   "pos": "ADJ",
   "kind": "word",
   "grammar": {
    "position": "Attr",
    "comparable": false,
    "note": "vaak zonder de uitgang -e vóór een zelfstandig naamwoord voor iemands functie of beroep"
   },
   "pronunciations": [
    {
     "variety": "nl-NL",
     "ipa": "/voːr.ˈmaːləx/"
    },
    {
     "variety": "nl-BE",
     "ipa": "/voːr.ˈmaːləx/"
    }
   ],
   "senses": [
    {
     "id": "9f4f6075-ee96-5eaa-a1fc-68c4463d27c9",
     "definition": "vroeger in een bepaalde functie of toestand, maar nu niet meer",
     "example": "In de voormalige fabriek zit nu een modern museum.",
     "cefr": "B2",
     "collocations": [
      "voormalig president",
      "voormalig minister",
      "voormalig voorzitter",
      "voormalige kolonie",
      "voormalige fabriek",
      "voormalig klooster",
      "voormalige werkgever"
     ],
     "antonyms": [
      {
       "lemma": "huidig",
       "pos": "ADJ"
      }
     ]
    }
   ]
  }
 ]
}
```

### 11. absoluut (two parts of speech)

```json
{
 "language": "nl",
 "headword": "absoluut",
 "lexemes": [
  {
   "id": "0767da0d-3bae-59a9-bf1a-ee1fd97eb94c",
   "homograph": 1,
   "lemma": "absoluut",
   "pos": "ADV",
   "kind": "word",
   "pronunciations": [
    {
     "variety": "nl-NL",
     "ipa": "/ˌɑpsoː.ˈlyt/"
    },
    {
     "variety": "nl-BE",
     "ipa": "/ˌɑpsoː.ˈlyt/"
    }
   ],
   "senses": [
    {
     "id": "69c17717-b17b-5e17-93b2-5ed79118725d",
     "definition": "in de hoogste mate of zonder enige twijfel",
     "example": "Deze film moet je absoluut een keer zien.",
     "cefr": "B1",
     "collocations": [
      "absoluut niet",
      "absoluut geen",
      "absoluut niets",
      "absoluut zeker",
      "absoluut noodzakelijk",
      "absoluut onmogelijk",
      "absoluut geen idee hebben"
     ]
    },
    {
     "id": "c60afe9b-8f7f-5a67-9fcf-ff649c075274",
     "definition": "gebruikt om te zeggen dat je het helemaal met iemand eens bent",
     "example": "Absoluut, dat lijkt mij ook de beste oplossing.",
     "cefr": "B1"
    }
   ],
   "relations": [
    {
     "type": "adverb_of",
     "lemma": "absoluut",
     "pos": "ADJ"
    }
   ]
  },
  {
   "id": "6131f404-09d9-51a5-9c6f-496b7ddf1cab",
   "homograph": 1,
   "lemma": "absoluut",
   "pos": "ADJ",
   "kind": "word",
   "grammar": {
    "comparable": false
   },
   "pronunciations": [
    {
     "variety": "nl-NL",
     "ipa": "/ˌɑpsoː.ˈlyt/"
    },
    {
     "variety": "nl-BE",
     "ipa": "/ˌɑpsoː.ˈlyt/"
    }
   ],
   "senses": [
    {
     "id": "3d076686-ccd4-51d5-b191-97027d3dfaf4",
     "definition": "volledig en zonder enige beperking of uitzondering",
     "example": "In de leeszaal heerste een absolute stilte.",
     "cefr": "B1",
     "collocations": [
      "absolute stilte",
      "absolute macht",
      "absolute zekerheid",
      "absolute voorwaarde",
      "absolute prioriteit",
      "absolute noodzaak",
      "absoluut verbod",
      "absoluut minimum",
      "absoluut hoogtepunt"
     ],
     "grammar": {
      "position": "Attr",
      "mainly": [
       "position"
      ]
     }
    },
    {
     "id": "069eb16f-0427-5626-98ad-0cc5e4750bf8",
     "definition": "op zichzelf bekeken en niet in verhouding tot iets anders",
     "example": "In absolute cijfers is het aantal ongevallen licht gestegen.",
     "cefr": "C1",
     "collocations": [
      "in absolute cijfers",
      "in absolute zin",
      "absolute waarde",
      "absoluut gehoor",
      "het absolute nulpunt"
     ],
     "grammar": {
      "position": "Attr",
      "mainly": [
       "position"
      ]
     },
     "antonyms": [
      {
       "lemma": "relatief",
       "pos": "ADJ"
      }
     ]
    }
   ]
  }
 ]
}
```

### 12. zus (two parts of speech)

```json
{
 "language": "nl",
 "headword": "zus",
 "lexemes": [
  {
   "id": "c10108a8-fdf7-5d31-a293-336a9a7db458",
   "homograph": 1,
   "lemma": "zus",
   "pos": "NOUN",
   "kind": "word",
   "grammar": {
    "gender": "Fem",
    "countability": "Count"
   },
   "pronunciations": [
    {
     "variety": "nl-NL",
     "ipa": "/ˈzʏs/"
    },
    {
     "variety": "nl-BE",
     "ipa": "/ˈzʏs/"
    }
   ],
   "forms": [
    {
     "form": "zussen",
     "features": {
      "Number": "Plur"
     }
    }
   ],
   "senses": [
    {
     "id": "5cbeef6b-b2f1-5397-8aa1-540363ee0904",
     "definition": "meisje of vrouw met dezelfde ouders als iemand anders",
     "example": "Mijn oudere zus studeert geneeskunde en woont op kamers.",
     "cefr": "A1",
     "collocations": [
      "broers en zussen",
      "oudere zus",
      "jongere zus",
      "grote zus",
      "oudste zus",
      "jongste zus"
     ]
    }
   ],
   "relations": [
    {
     "type": "derived_from",
     "lemma": "zuster",
     "pos": "NOUN"
    }
   ]
  },
  {
   "id": "9dc7c6fb-874d-58b1-b488-f3e6d4309ac4",
   "homograph": 1,
   "lemma": "zus",
   "pos": "ADV",
   "kind": "word",
   "pronunciations": [
    {
     "variety": "nl-NL",
     "ipa": "/ˈzʏs/"
    },
    {
     "variety": "nl-BE",
     "ipa": "/ˈzʏs/"
    }
   ],
   "senses": [
    {
     "id": "69d4e4a8-20fd-5228-98f6-b749e7de8b7c",
     "definition": "op de ene manier, tegenover een andere manier",
     "example": "De een doet het zus, de ander doet het zo.",
     "cefr": "C1",
     "collocations": [
      "nu eens zus, dan weer zo"
     ],
     "grammar": {
      "note": "gebruikt in tegenstelling tot \"zo\""
     }
    }
   ],
   "relations": [
    {
     "type": "mainly_in",
     "lemma": "zus of zo",
     "pos": "ADV"
    },
    {
     "type": "mainly_in",
     "lemma": "zus en zo",
     "pos": "ADV"
    }
   ]
  }
 ]
}
```

### 13. commissie (labelled sense)

```json
{
 "language": "nl",
 "headword": "commissie",
 "lexemes": [
  {
   "id": "752102d3-3d0a-53d8-9635-002498525178",
   "homograph": 1,
   "lemma": "commissie",
   "pos": "NOUN",
   "kind": "word",
   "grammar": {
    "gender": "Fem"
   },
   "pronunciations": [
    {
     "variety": "nl-NL",
     "ipa": "/kɔ.ˈmɪsi/"
    },
    {
     "variety": "nl-BE",
     "ipa": "/kɔ.ˈmɪsi/"
    }
   ],
   "forms": [
    {
     "form": "commissies",
     "features": {
      "Number": "Plur"
     }
    }
   ],
   "senses": [
    {
     "id": "97c333b4-3cac-5f6c-a956-6bf141635a57",
     "definition": "groep mensen die de taak heeft gekregen om iets te onderzoeken of te regelen",
     "example": "De gemeente heeft een commissie ingesteld die het ongeluk onderzoekt.",
     "cefr": "B1",
     "grammar": {
      "countability": "Count"
     },
     "frames": [
      "een commissie voor iets"
     ],
     "collocations": [
      "een commissie instellen",
      "een commissie benoemen",
      "in een commissie zitten",
      "lid van een commissie",
      "de voorzitter van de commissie",
      "een onafhankelijke commissie",
      "een parlementaire commissie",
      "een commissie van deskundigen",
      "de Europese Commissie"
     ]
    },
    {
     "id": "66837452-8f1f-5229-ba78-25b0ac1031d8",
     "definition": "bedrag dat iemand krijgt voor het regelen van een verkoop of andere zaak",
     "example": "De verkoper krijgt vijf procent commissie over elke verkochte auto.",
     "cefr": "B2",
     "grammar": {
      "countability": "Both"
     },
     "frames": [
      "commissie over iets",
      "commissie op iets"
     ],
     "collocations": [
      "commissie betalen",
      "commissie rekenen",
      "commissie ontvangen",
      "op commissie werken"
     ]
    },
    {
     "id": "1bafee55-01da-59cf-8fbb-e7eaf3b5d34d",
     "definition": "dingen die je in winkels gaat kopen voor het dagelijks leven",
     "example": "Op zaterdag doen we samen onze commissies in het dorp.",
     "cefr": "C1",
     "grammar": {
      "countability": "Count",
      "number": "Plur",
      "mainly": [
       "number"
      ]
     },
     "collocations": [
      "commissies doen"
     ],
     "labels": {
      "formality": "informal"
     },
     "regions": [
      {
       "variety": "nl-BE",
       "extent": "only"
      }
     ]
    }
   ]
  }
 ]
}
```

### 14. reeds (labelled sense)

```json
{
 "language": "nl",
 "headword": "reeds",
 "lexemes": [
  {
   "id": "b762acce-e8b5-5af6-a625-7389d43fe9c5",
   "homograph": 1,
   "lemma": "reeds",
   "pos": "ADV",
   "kind": "word",
   "pronunciations": [
    {
     "variety": "nl-NL",
     "ipa": "/ˈreːts/"
    },
    {
     "variety": "nl-BE",
     "ipa": "/ˈreːts/"
    }
   ],
   "senses": [
    {
     "id": "25e44bda-bf54-58b5-b32d-9b4ff7e9bf85",
     "definition": "op een eerder moment dan nu, of vroeger dan verwacht",
     "example": "De meeste kaarten voor het concert zijn reeds verkocht.",
     "cefr": "B2",
     "collocations": [
      "reeds lang",
      "reeds eerder",
      "reeds jaren",
      "reeds geruime tijd",
      "reeds bestaand",
      "zoals reeds gezegd",
      "zoals reeds vermeld"
     ],
     "labels": {
      "formality": "formal"
     }
    }
   ]
  }
 ]
}
```

### 15. afdeling (regional sense)

```json
{
 "language": "nl",
 "headword": "afdeling",
 "lexemes": [
  {
   "id": "ebf83432-ffaf-57a0-8ba3-6bdb22e7df91",
   "homograph": 1,
   "lemma": "afdeling",
   "pos": "NOUN",
   "kind": "word",
   "grammar": {
    "gender": "Fem",
    "countability": "Count"
   },
   "pronunciations": [
    {
     "variety": "nl-NL",
     "ipa": "/ˈɑvdeːlɪŋ/"
    },
    {
     "variety": "nl-BE",
     "ipa": "/ˈɑvdeːlɪŋ/"
    }
   ],
   "forms": [
    {
     "form": "afdelingen",
     "features": {
      "Number": "Plur"
     }
    }
   ],
   "senses": [
    {
     "id": "0b812671-607b-5c08-a99e-e90e9697fc08",
     "definition": "eenheid met een eigen taak of plaats binnen een bedrijf of andere organisatie",
     "example": "Mijn zus werkt op de afdeling personeelszaken van een groot bedrijf.",
     "cefr": "A2",
     "collocations": [
      "op een afdeling werken",
      "een afdeling leiden",
      "het hoofd van de afdeling",
      "de afdeling verkoop",
      "de afdeling personeelszaken",
      "de afdeling spoedeisende hulp",
      "een gesloten afdeling"
     ]
    },
    {
     "id": "73b8c898-672f-5f09-92f4-e47d0ef23fe9",
     "definition": "plaatselijke of regionale groep van een vereniging, vakbond of politieke partij",
     "example": "De plaatselijke afdeling van de partij vergadert elke maand.",
     "cefr": "B2",
     "collocations": [
      "een plaatselijke afdeling",
      "een lokale afdeling",
      "een afdeling oprichten"
     ]
    },
    {
     "id": "c1f2c3b1-e3a4-5a2e-abc6-bc761a8c4289",
     "definition": "groep soldaten die samen onder één commandant staat",
     "example": "Een kleine afdeling soldaten bewaakte de brug over de rivier.",
     "cefr": "C1",
     "collocations": [
      "een afdeling soldaten",
      "een afdeling infanterie"
     ],
     "labels": {
      "domain": "military"
     }
    },
    {
     "id": "77b88e7e-1ffa-5596-b163-254475aa6828",
     "definition": "niveau waarop sportclubs in een competitie tegen elkaar spelen",
     "example": "Onze voetbalclub speelt volgend seizoen in de tweede afdeling.",
     "cefr": "B2",
     "collocations": [
      "in eerste afdeling spelen",
      "de hoogste afdeling"
     ],
     "labels": {
      "domain": "sport"
     },
     "regions": [
      {
       "variety": "nl-BE",
       "extent": "mainly"
      }
     ]
    }
   ],
   "relations": [
    {
     "type": "derived_from",
     "lemma": "afdelen",
     "pos": "VERB"
    }
   ]
  }
 ]
}
```

### 16. bureau (regional sense)

```json
{
 "language": "nl",
 "headword": "bureau",
 "lexemes": [
  {
   "id": "bf603b0a-4f58-52bf-8388-12e811fd4e50",
   "homograph": 1,
   "lemma": "bureau",
   "pos": "NOUN",
   "kind": "word",
   "grammar": {
    "gender": "Neut",
    "countability": "Count"
   },
   "pronunciations": [
    {
     "variety": "nl-NL",
     "ipa": "/by.ˈroː/"
    },
    {
     "variety": "nl-BE",
     "ipa": "/by.ˈroː/"
    }
   ],
   "forms": [
    {
     "form": "bureaus",
     "features": {
      "Number": "Plur"
     },
     "ipa": {
      "nl-NL": "/by.ˈroːs/",
      "nl-BE": "/by.ˈroːs/"
     }
    },
    {
     "form": "burelen",
     "features": {
      "Number": "Plur"
     },
     "ipa": {
      "nl-NL": "/by.ˈreːlə(n)/",
      "nl-BE": "/by.ˈreːlə(n)/"
     },
     "note": "formeel, voor de kantoren van een organisatie",
     "senses": [
      2
     ]
    }
   ],
   "senses": [
    {
     "id": "7c3e23bb-b09f-56f6-b817-ad1338b5f42d",
     "definition": "tafel waaraan je zit om te werken of te studeren",
     "example": "Ik zit de hele dag achter mijn bureau te werken.",
     "cefr": "A2",
     "collocations": [
      "achter het bureau zitten",
      "aan het bureau zitten",
      "een opgeruimd bureau",
      "een rommelig bureau",
      "een verstelbaar bureau",
      "het bureau opruimen"
     ]
    },
    {
     "id": "b4c3ec3c-ef87-5123-a99d-8af353aa0d79",
     "definition": "organisatie of afdeling die voor anderen bepaald werk of onderzoek doet",
     "example": "De gemeente laat het onderzoek doen door een onafhankelijk bureau.",
     "cefr": "B1",
     "frames": [
      "bureau voor iets"
     ],
     "collocations": [
      "een onafhankelijk bureau",
      "een extern bureau",
      "een gespecialiseerd bureau",
      "een bureau inschakelen",
      "een bureau inhuren"
     ]
    },
    {
     "id": "17220d82-3bb1-58fb-bfda-0f455a70b5e7",
     "definition": "gebouw van waaruit de politie in een stad of wijk werkt",
     "example": "De agenten namen de verdachte mee naar het bureau.",
     "cefr": "B1",
     "collocations": [
      "meenemen naar het bureau",
      "op het bureau aangifte doen",
      "zich melden op het bureau"
     ]
    },
    {
     "id": "37b83b4c-63fa-5f5b-b193-d88fbee793f1",
     "definition": "kamer waarin iemand zijn administratieve of andere zittende werk doet",
     "example": "Haar bureau ligt op de derde verdieping, naast de lift.",
     "cefr": "B1",
     "regions": [
      {
       "variety": "nl-BE",
       "extent": "mainly"
      }
     ]
    }
   ]
  }
 ]
}
```

### 17. gouden (figurative sense)

```json
{
 "language": "nl",
 "headword": "gouden",
 "lexemes": [
  {
   "id": "a9c229f5-dbf7-5cea-9e62-c7e9c0cbcec4",
   "homograph": 1,
   "lemma": "gouden",
   "pos": "ADJ",
   "kind": "word",
   "grammar": {
    "invariable": true,
    "comparable": false,
    "position": "Attr"
   },
   "pronunciations": [
    {
     "variety": "nl-NL",
     "ipa": "/ˈɣɑudə(n)/"
    },
    {
     "variety": "nl-BE",
     "ipa": "/ˈɣɑudə(n)/"
    }
   ],
   "senses": [
    {
     "id": "95d5b7ec-6500-5022-940b-ddb35f04bae1",
     "definition": "geheel of gedeeltelijk gemaakt van een kostbaar geel metaal",
     "example": "Ze droeg een dunne gouden ketting om haar hals.",
     "cefr": "A2",
     "collocations": [
      "gouden ring",
      "gouden ketting",
      "gouden medaille",
      "gouden munt",
      "gouden sieraden",
      "gouden horloge",
      "gouden tand"
     ]
    },
    {
     "id": "4868f2d3-b999-5664-b04a-281259fe14b8",
     "definition": "met een warme, glanzende gele kleur",
     "example": "De avondzon gaf de velden een gouden gloed.",
     "cefr": "B1",
     "collocations": [
      "gouden gloed",
      "gouden haren",
      "gouden licht",
      "gouden letters"
     ]
    },
    {
     "id": "1271e586-cd2d-5815-8c92-d8b89aa505d3",
     "definition": "in hoge mate waardevol, gunstig of succesvol",
     "example": "Voor de bouwbedrijven waren het toen gouden tijden.",
     "cefr": "B2",
     "collocations": [
      "gouden tijden",
      "een gouden kans",
      "een gouden tip",
      "een gouden regel",
      "een gouden greep",
      "een gouden combinatie",
      "gouden handen hebben",
      "een gouden hart hebben"
     ],
     "labels": {
      "figurative": true
     }
    }
   ],
   "relations": [
    {
     "type": "derived_from",
     "lemma": "goud",
     "pos": "NOUN"
    }
   ]
  }
 ]
}
```

### 18. achtergrond (figurative sense)

```json
{
 "language": "nl",
 "headword": "achtergrond",
 "lexemes": [
  {
   "id": "65a2ea82-49e6-5989-8cc5-538a511bec95",
   "homograph": 1,
   "lemma": "achtergrond",
   "pos": "NOUN",
   "kind": "word",
   "grammar": {
    "gender": "Masc",
    "countability": "Count"
   },
   "pronunciations": [
    {
     "variety": "nl-NL",
     "ipa": "/ˈɑxtər.ˌɣrɔnt/"
    },
    {
     "variety": "nl-BE",
     "ipa": "/ˈɑxtər.ˌɣrɔnt/"
    }
   ],
   "components": [
    {
     "text": "achter",
     "lemma": "achter",
     "inflects": "fixed"
    },
    {
     "text": "grond",
     "lemma": "grond",
     "inflects": "fixed"
    }
   ],
   "forms": [
    {
     "form": "achtergronden",
     "features": {
      "Number": "Plur"
     }
    }
   ],
   "senses": [
    {
     "id": "bb1cab1c-fa86-5f21-ac8c-b4264696b009",
     "definition": "deel van een beeld of uitzicht dat het verst weg lijkt",
     "example": "Op de foto zie je bergen op de achtergrond.",
     "cefr": "B1",
     "collocations": [
      "op de achtergrond",
      "een witte achtergrond",
      "een donkere achtergrond",
      "tegen de achtergrond"
     ],
     "antonyms": [
      {
       "lemma": "voorgrond",
       "pos": "NOUN"
      }
     ]
    },
    {
     "id": "8d59807b-f470-5cf1-b031-9e7a28466a87",
     "definition": "afkomst, opleiding en ervaring die iemand hebben gevormd",
     "example": "In onze klas zitten kinderen met heel verschillende achtergronden.",
     "cefr": "B1",
     "frames": [
      "een achtergrond in iets"
     ],
     "collocations": [
      "culturele achtergrond",
      "sociale achtergrond",
      "etnische achtergrond",
      "religieuze achtergrond",
      "een technische achtergrond"
     ]
    },
    {
     "id": "0984b62c-0013-5d15-ac5d-81099f1dba87",
     "definition": "omstandigheden en oorzaken die helpen om een gebeurtenis te begrijpen",
     "example": "De krant schrijft uitgebreid over de achtergronden van het conflict.",
     "cefr": "B2",
     "frames": [
      "de achtergrond van iets",
      "tegen de achtergrond van iets"
     ],
     "collocations": [
      "de historische achtergrond",
      "de politieke achtergrond",
      "achtergronden bij het nieuws"
     ],
     "grammar": {
      "number": "Plur",
      "often": [
       "number"
      ]
     }
    },
    {
     "id": "145cfb11-ef3d-51ab-abf0-b226518aacdd",
     "definition": "positie waarin iemand of iets weinig aandacht krijgt",
     "example": "Zij blijft liever op de achtergrond en laat anderen praten.",
     "cefr": "B2",
     "collocations": [
      "op de achtergrond blijven",
      "naar de achtergrond verdwijnen",
      "op de achtergrond raken",
      "zich op de achtergrond houden",
      "muziek op de achtergrond"
     ],
     "labels": {
      "figurative": true
     },
     "antonyms": [
      {
       "lemma": "voorgrond",
       "pos": "NOUN"
      }
     ]
    }
   ]
  }
 ]
}
```

### 19. neer (adverb)

```json
{
 "language": "nl",
 "headword": "neer",
 "lexemes": [
  {
   "id": "037cd5dd-51e8-5226-88b8-23ffc0f3f1fa",
   "homograph": 1,
   "lemma": "neer",
   "pos": "ADV",
   "kind": "word",
   "grammar": {
    "note": "meestal aangetroffen als het scheidbare deel van werkwoorden zoals neerleggen en neerzetten"
   },
   "pronunciations": [
    {
     "variety": "nl-NL",
     "ipa": "/ˈneːr/"
    },
    {
     "variety": "nl-BE",
     "ipa": "/ˈneːr/"
    }
   ],
   "senses": [
    {
     "id": "831431a6-a904-5c96-ae4c-15b8d8b6b686",
     "definition": "naar een lagere plaats of in de richting van de grond",
     "example": "De kinderen springen vrolijk op en neer op het bed.",
     "cefr": "B1",
     "collocations": [
      "op en neer springen",
      "op en neer gaan",
      "op en neer bewegen",
      "op en neer lopen"
     ],
     "antonyms": [
      {
       "lemma": "omhoog",
       "pos": "ADV"
      },
      {
       "lemma": "op",
       "pos": "ADV"
      }
     ]
    }
   ],
   "relations": [
    {
     "type": "mainly_in",
     "lemma": "op en neer",
     "pos": "ADV"
    }
   ]
  }
 ]
}
```

### 20. binnenkort (adverb)

```json
{
 "language": "nl",
 "headword": "binnenkort",
 "lexemes": [
  {
   "id": "958228ea-6e6e-5edb-8613-55d23dffa66e",
   "homograph": 1,
   "lemma": "binnenkort",
   "pos": "ADV",
   "kind": "word",
   "pronunciations": [
    {
     "variety": "nl-NL",
     "ipa": "/ˌbɪnə(n).ˈkɔrt/"
    },
    {
     "variety": "nl-BE",
     "ipa": "/ˌbɪnə(n).ˈkɔrt/"
    }
   ],
   "components": [
    {
     "text": "binnen",
     "lemma": "binnen",
     "inflects": "fixed"
    },
    {
     "text": "kort",
     "lemma": "kort",
     "inflects": "fixed"
    }
   ],
   "senses": [
    {
     "id": "87b2ed06-0b51-521b-ae30-d85c711ca324",
     "definition": "over niet al te lange tijd, in de nabije toekomst",
     "example": "We gaan binnenkort verhuizen naar een groter huis.",
     "cefr": "A2",
     "collocations": [
      "binnenkort verschijnen",
      "binnenkort beginnen",
      "binnenkort verwacht worden",
      "al binnenkort",
      "binnenkort beschikbaar"
     ]
    }
   ]
  }
 ]
}
```

### 21. aanbieden (separable verb)

```json
{
 "language": "nl",
 "headword": "aanbieden",
 "lexemes": [
  {
   "id": "4ba5aa3c-f0bc-5312-9724-9ae3a51a373b",
   "homograph": 1,
   "lemma": "aanbieden",
   "pos": "VERB",
   "kind": "word",
   "separable": true,
   "grammar": {
    "irregular": true,
    "conjugation": "strong",
    "auxiliary": "have",
    "separable": true,
    "separable_prefix": "aan"
   },
   "pronunciations": [
    {
     "variety": "nl-NL",
     "ipa": "/ˈaːnbidə(n)/"
    },
    {
     "variety": "nl-BE",
     "ipa": "/ˈaːnbidə(n)/"
    }
   ],
   "forms": [
    {
     "form": "biedt aan",
     "features": {
      "Mood": "Ind",
      "Tense": "Pres",
      "Number": "Sing",
      "Person": "2,3",
      "VerbForm": "Fin"
     }
    },
    {
     "form": "bood aan",
     "features": {
      "Mood": "Ind",
      "Tense": "Past",
      "Number": "Sing",
      "VerbForm": "Fin"
     }
    },
    {
     "form": "boden aan",
     "features": {
      "Mood": "Ind",
      "Tense": "Past",
      "Number": "Plur",
      "VerbForm": "Fin"
     }
    },
    {
     "form": "aangeboden",
     "features": {
      "Tense": "Past",
      "VerbForm": "Part"
     }
    }
   ],
   "senses": [
    {
     "id": "2714bd70-81e7-5a8e-9386-6629b67d407f",
     "definition": "zeggen dat je iets aan iemand wilt geven of voor iemand wilt doen",
     "example": "Mijn buurvrouw bood aan om op de kinderen te passen.",
     "cefr": "A2",
     "frames": [
      "iemand iets aanbieden",
      "iets aanbieden aan iemand",
      "aanbieden om iets te doen",
      "zich aanbieden als iets"
     ],
     "collocations": [
      "hulp aanbieden",
      "zijn excuses aanbieden",
      "zijn ontslag aanbieden",
      "een baan aanbieden",
      "een contract aanbieden",
      "een drankje aanbieden"
     ],
     "grammar": {
      "valency": "Tr",
      "mainly": [
       "valency"
      ]
     }
    },
    {
     "id": "4bf32f84-8c4e-5d53-a869-5884756b3f95",
     "definition": "producten of diensten beschikbaar stellen voor klanten of gebruikers",
     "example": "De school biedt dit jaar ook cursussen in de avond aan.",
     "cefr": "B1",
     "frames": [
      "iets aanbieden aan iemand",
      "iets aanbieden voor iets"
     ],
     "collocations": [
      "te koop aanbieden",
      "te huur aanbieden",
      "gratis aanbieden",
      "online aanbieden",
      "diensten aanbieden",
      "een cursus aanbieden"
     ],
     "grammar": {
      "valency": "Tr",
      "mainly": [
       "valency"
      ]
     }
    },
    {
     "id": "39162d28-9087-5cf2-8085-ed7b38d57c17",
     "definition": "iets op een officiële of plechtige manier aan iemand overhandigen",
     "example": "De bewoners hebben de burgemeester gisteren een petitie aangeboden.",
     "cefr": "B2",
     "frames": [
      "iemand iets aanbieden",
      "iets aanbieden aan iemand"
     ],
     "collocations": [
      "een petitie aanbieden",
      "een rapport aanbieden",
      "een geschenk aanbieden"
     ],
     "grammar": {
      "valency": "Tr",
      "mainly": [
       "valency"
      ]
     }
    },
    {
     "id": "28c89149-896d-5776-9497-3bd62183e579",
     "definition": "op een bepaald moment mogelijk of beschikbaar worden",
     "example": "Als er zich een goede kans aanbiedt, moet je die grijpen.",
     "cefr": "C1",
     "grammar": {
      "valency": "Refl",
      "reflexive": true,
      "note": "het onderwerp is meestal een zaak, zoals een kans of een oplossing",
      "said_of": [
       {
        "role": "Subject",
        "kinds": [
         "Thing"
        ],
        "level": "mainly"
       }
      ]
     }
    }
   ],
   "relations": [
    {
     "type": "derived_from",
     "lemma": "bieden",
     "pos": "VERB"
    },
    {
     "type": "inflects_like",
     "lemma": "bieden",
     "pos": "VERB"
    }
   ]
  }
 ]
}
```

### 22. antwoord (het noun)

```json
{
 "language": "nl",
 "headword": "antwoord",
 "lexemes": [
  {
   "id": "4f9fdfe8-02c3-5296-b511-900302baff02",
   "homograph": 1,
   "lemma": "antwoord",
   "pos": "NOUN",
   "kind": "word",
   "grammar": {
    "gender": "Neut",
    "countability": "Count"
   },
   "pronunciations": [
    {
     "variety": "nl-NL",
     "ipa": "/ˈɑntʋoːrt/"
    },
    {
     "variety": "nl-BE",
     "ipa": "/ˈɑntwoːrt/"
    }
   ],
   "forms": [
    {
     "form": "antwoorden",
     "features": {
      "Number": "Plur"
     }
    }
   ],
   "senses": [
    {
     "id": "019a9265-3bcf-5478-93d5-0d3aad21b564",
     "definition": "wat je zegt of schrijft als reactie op een vraag of bericht",
     "example": "Ik heb nog geen antwoord op mijn brief gekregen.",
     "cefr": "A1",
     "frames": [
      "antwoord op iets",
      "iemand antwoord geven",
      "in antwoord op iets"
     ],
     "collocations": [
      "antwoord geven",
      "antwoord krijgen",
      "het juiste antwoord",
      "een fout antwoord",
      "een duidelijk antwoord",
      "een ontwijkend antwoord",
      "op antwoord wachten",
      "het antwoord schuldig blijven",
      "altijd een antwoord klaar hebben"
     ]
    },
    {
     "id": "3a7f387f-42e3-561a-b316-e367c4db87ad",
     "definition": "reactie of maatregel waarmee je een probleem of moeilijke situatie aanpakt",
     "example": "De regering zoekt een antwoord op de stijgende huizenprijzen.",
     "cefr": "B2",
     "frames": [
      "een antwoord op iets"
     ],
     "collocations": [
      "een antwoord zoeken",
      "een antwoord vinden",
      "een passend antwoord"
     ]
    }
   ]
  }
 ]
}
```
