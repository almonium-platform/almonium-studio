# Example entries for Polish: review

These are entries of a learner's dictionary of Polish, written by a model. The best four or five will be
shown to the writing model as examples of the house style, so an error left in one is copied into
thousands of entries. Review each candidate strictly.

For each candidate, check:

1. **Facts.** Is anything wrong: a meaning, a gender, a plural or another form, a transcription, a frame,
   a label, a region, a level that is off by more than one step?
2. **The sense list.** Would a monolingual learner's dictionary of Polish number exactly these senses?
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

Everything a reader of the entry reads is in Polish: the definition and the example, and as much every "note", every "context" of a pronunciation, every "why" of a relation and the "words" of said_of. The remarks of that kind quoted in this prompt are quoted in English so that you can read them; write yours in Polish, with the terms a school grammar or a dictionary of Polish uses, and cite a word or a form of the language as it is written. Only "reject" is in English, since no reader sees it.

If the headword is not a lemma of the language at all (a word of another language, an inflected form, a misspelling, or a spelling only older books use for a word written differently today), return an empty lexemes list and a one-line "reject" in English saying why, naming the lemma if there is one ("inflected form of festlich", "pre-reform spelling of dass"). An old word is not a reject: a word that readers of older books still meet is a lemma, written with its time label (dated or archaic). An abbreviation offered without its points (etc for etc., zb for z. B.) is a reject that names how it is written ("abbreviation, written etc."), and so is one met only in tables, in dictionaries or in one trade. One offered in small letters is written, with its capitals in the lemma (usa is USA, tv is TV).

# Spellings

Give "spellings" whenever the lemma is written more than one way: every current spelling with the varieties that use it ("colour" en-GB, en-AU, en-IN and "color" en-US), a spelling only older books use with "pre_reform": true, and a spelling a reform introduced that stands beside the traditional one, both in use, with "reformed": true. The other spellings are never written as entries of their own, so list them all; a lemma written one way has no "spellings". When two spellings are said differently (Spanish "período" and "periodo"), each reading names its "spelling", and a sense that only some of the spellings have lists them under "spellings". A spelling says how far the word is written so only where that is worth knowing: "frequency": "mainly" on the one the word is mostly written in when the other is met too (a name mostly written with a capital and sometimes without lists both, the capital one with "frequency": "mainly"), "frequency": "often" on one met often but not mostly. One spelling of a word carries it at most. When it holds in one sense only (earth, mostly Earth for the planet), that sense lists both spellings under "spellings" and the other senses list the ones they are written in.

When the request has a line "Covered:", the headword is already listed as a spelling of the lexemes named there, and they are written. Do not write them again: return only lexemes of this spelling that are other words (English "tire", to make someone tired, when "tire" is covered as a spelling of the noun "tyre"), and if there are none, reject with "spelling of" and the lemma. For spellings and forms the varieties of Polish are only these: pl-PL; where a sense is used is said under Regions, which reach further.

# Pronunciation

Give standard Polish (pl-PL) in broad IPA between slashes. Mark stress on polysyllables, including exceptional stress. Distinguish the retroflex and alveolo-palatal series.

# Grammar and forms

Grammar: only what the language needs, and only these keys, with these values: gender (Masc, Fem, Neut; Com for a noun that is masculine for a man and feminine for a woman without changing its form: el/la estudiante, колега, and for an adjective, a determiner or a pronoun that has one form for both genders: Spanish "inteligente", Portuguese "feliz"), number (Sing or Plur, only for a noun used in one number), countability (Count, Mass, Both), valency (Tr for a verb with a direct object, Intr for one without, also when its object takes a preposition or the dative: German "helfen", Portuguese "lidar com"; Both, Refl, Impers), irregular (true/false), conjugation (1, 2, 3 by the infinitive ending in the language's own order; German: strong, weak, mixed), auxiliary (have, be; both for a verb that takes one in some senses and the other in others, each sense then giving its own: Italian "ho iniziato a leggere", "la lezione è iniziata"), separable and separable_prefix, reflexive, declension (1-4, weak, strong, mixed, adjectival), plural_class (German: -e, -¨e, -en, -n, -er, -¨er, -s, -nen, -¨ for an umlaut alone (Vater, Väter), or - for no change), aspect (Imp, Perf; Both for a verb whose one set of forms serves as imperfective and as perfective), animacy (Anim, Inan; in a sense's grammar where one sense of a noun differs from the word), invariable, position (Attr for an adjective used joined to a noun and not after a verb such as "be", on whichever side of the noun Polish puts it, and for a noun used before another noun like one; Pred for a word used only after such a verb), comparable, article (for a noun or a name, only where a learner could not tell: Def when it is used with the definite article, "the Hague", "der Sudan", "la Mafia"; Ind with the indefinite one, "a must"; No without one, "Malta", "Twitter"), agreement (the number of the verb a noun takes where its form does not show it: Sing for "news" and "obstetrics", Plur for "police", Both for "the team is" beside "the team are"), placement (for a modifier in a language that lets it stand on either side of its noun: Pre before the noun, Post after it), used_in (the form or the kind of sentence the word is met in, each as the features a form would carry: Voice Pass for a verb met in the passive, Polarity Neg for a word of negative sentences, Mood Int for one of questions, Mood Imp for one said as an order, Person 3 for a verb of the third person only, VerbForm Part or Inf, Aspect Prog; several items are alternatives), gender_also (a list of the genders a noun is also used with beside its "gender": German "der Zigarillo", also "das Zigarillo", is gender Masc, gender_also ["Neut"]), loan (the ISO 639 code of the language a word was taken from, only where speakers still feel it to be that language's word and a learner's dictionary says so: Spanish "cosplay" has loan "en"; never the etymology of a word long at home), trademark (Yes for a word that is a trademark, Orig for one that began as one and is an ordinary word now), italics (true for a word printed in italics in careful text, as a foreign word is; the lexeme's only, never a sense's), respelling (the lexeme's only: the changes of spelling the forms make by the rules of Polish spelling, each once, as "change" (the letters of the headword), "to" (what they become), then "before" with the letters an ending begins with that bring it about, or "when": "silent" before an ending that is not sounded, "stressed" where the stress falls on that syllable; "optional": true where both spellings are right; and "examples", one or two forms that show it: Spanish "tocar" has {"change": "c", "to": "qu", "before": ["e"], "examples": ["toqué"]}, French "céder" {"change": "é", "to": "è", "when": "silent", "examples": ["je cède"]}, English "excel" {"change": "l", "to": "ll", "examples": ["excelled"]}), sentence_place (where in its sentence or clause the word stands: ["Start"], ["End"], or both as alternatives), parenthetical (true for a word set off by commas from the rest of its sentence), copula (Spanish and Portuguese only: ser or estar, for an adjective or a phrase that stands after one of them), not_used_in (the form or the kind of sentence the word is not used in, written as used_in is: English "know" has [{"Aspect": "Prog"}], "consist of" [{"Voice": "Pass"}]; with "mainly" where it is "not usually"), reflexive_meaning (for a verb used with a reflexive pronoun, what the pronoun means: Self when the subject acts on itself, Each for each other, Change when something changes or happens by itself with no one doing it to it (French "s'ouvrir", Spanish "enfadarse"), Fixed when the pronoun belongs to the verb and has no meaning of its own (French "se souvenir"), Passive for the passive with se or si), gender_fixed (true for a noun for a person or an animal that keeps its one gender whether it is said of a male or a female: French "un génie", Italian "una vecchia volpe"), collective (true for a collective noun), address (true for a word used to address someone), title (true for a word used as a title before a name), stands_alone (true for a word or phrase used alone as a whole sentence, a reply or an exclamation), proverb (true for a proverb or saying), defective (true for a verb that lacks some of its forms), num_type (Card, Ord, Frac or Mult, for a number word), also_as (the other parts of speech the word is also used as without being another lexeme: an adjective mostly used as an adverb has "also_as": ["ADV"], "mainly": ["also_as"]), object_case (German and Turkish only: Acc, Dat or Gen, and in Turkish also Abl, Ins or Loc, the case of the object a verb, an adjective or an adposition takes where it is not the accusative of a plain transitive verb: German "beitreten" Dat, "kundig" Gen; Turkish "korkmak" Abl, "başlamak" Dat), reflexive_case (German only: Dat where the verb's reflexive pronoun is in the dative, "sich etwas ausrechnen"; Acc is left out), mood_after (Sub or Ind, the mood of the verb in the clause that follows the word: French "bien que" Sub), beside (what stands next to the word, where a frame of the sense does not show it: a list of items, each with "side" (Before when the word stands before it, After when the word stands after it, With when they are used together in no fixed order), then "kinds" (what stands there, as alternatives: a part of speech NOUN, ADJ, ADV, VERB, NUM, PRON, PROPN or ADP, or Inf for an infinitive, Part for a past participle, Ger for an -ing form or gerund, Comp, Sup, Poss for a possessive, Neg for a negative word, Clause, Bare for a noun without an article, Plur or Sing for a noun in that number) or "words" (the words of Polish that stand there), and "level" (mainly, often or sometimes) where it does not always hold: English "rabidly" has [{"side": "Before", "kinds": ["ADJ"], "level": "mainly"}], Spanish "a lo largo" has [{"side": "Before", "words": ["de"]}]), said_of (who or what the word is said of: a list of items, each with "role" (Subject or Object for a verb's subject or object; left out for what an adjective describes or a noun names), then "kinds" (Person, Man, Woman, Child, Animal, Plant, Thing, Place, Group) or, where no kind fits, "words" in Polish (in an English entry "fruit", "clothes"), and "level" as in beside: a verb whose subject is usually a thing has [{"role": "Subject", "kinds": ["Thing"], "level": "mainly"}], an adjective said of fruit has [{"words": ["fruit"]}]), read (only on an abbreviation, how it is said aloud: Full, Letters or Word), mainly, often, sometimes, and note for anything else, in one short clause in Polish; two things a note says are divided by "; ". Where one variety differs from the rest, put only the difference under "by_variety" (German "E-Mail": gender Fem, by_variety de-AT and de-CH: gender Neut). What holds for one sense only goes in that sense's own "grammar", not the lexeme's: an adjective that is used only joined to a noun in one of its senses has position Attr on that sense. A sense's grammar may carry a short note too.

A value of countability, valency, position, number or comparable says how the word is ordinarily used, which is what a learner's dictionary of Polish means when it prints one: not a law without exception. A noun is Mass although a specialist can count kinds of it; a verb is Tr although its object can be left unsaid. Give the value such a dictionary prints, and leave out the one you are not sure of. Name the key under "mainly" as well only when the other use is common enough that a learner meets it in ordinary text: an adjective that mostly stands with a noun but is often used after a verb too has "position": "Attr", "mainly": ["position"]; a noun that is uncountable but often counted when kinds of it are meant (soap, two soaps) has "countability": "Mass", "mainly": ["countability"]; a noun mostly but not always met in the plural has "number": "Plur", "mainly": ["number"]. The keys article, agreement, placement and used_in take "mainly" the same way: a verb usually met in the passive has "used_in": [{"Voice": "Pass"}], "mainly": ["used_in"]. Name the key under "often" instead when the value holds for many uses but not for most: a noun often met in the plural has "number": "Plur", "often": ["number"]; a verb that is often passive has "used_in": [{"Voice": "Pass"}], "often": ["used_in"]; a noun often used before another noun has "position": "Attr", "often": ["position"]. Name it under "sometimes" when the value holds for some uses, fewer than often: a verb also used with a reflexive pronoun has "reflexive": true, "sometimes": ["reflexive"]; a noun sometimes met with "a" has "article": "Ind", "sometimes": ["article"]. reflexive, italics, sentence_place, parenthetical, copula, not_used_in, reflexive_meaning, gender_fixed, address, title, stands_alone, also_as, object_case, mood_after and invariable take the three the same way ("often used reflexively" is "reflexive": true, "often": ["reflexive"]; "usually at the start of a sentence" is "sentence_place": ["Start"], "mainly": ["sentence_place"]). A key stands under one of the three at most. A verb used both ways about equally has valency Both. comparable false is for an adjective that is not ordinarily compared (wooden, daily). A "note" is for what no key can say. It never says what a key says: not "usually before an adjective", "always followed by de", "usually with a possessive" (beside); not "said of fruit", "the subject is usually a thing" (said_of); not "the pronoun means each other", "the pronoun marks a change of state" (reflexive_meaning); not "not used in the progressive" (not_used_in); not "masculine also when said of a woman" (gender_fixed); not "collective noun", "ordinal number", "a proverb", "used as a form of address", "used as a title", "mostly used as an adverb", "takes a dative object", "followed by the subjunctive" (collective, num_type, proverb, address, title, also_as, object_case, mood_after); not where or in what register the word is used ("mainly British", "informal", "often humorous": the sense's regions and labels say that); not a shorter form or what the word is short for (a relation, below); not "usually with the", "used without an article", "often passive", "usually in negative sentences", "takes a singular verb", "placed after the noun", "often used before another noun", "often in the plural" (those are article, used_in, agreement, placement, position and number, with "mainly" or "often"); not "pronominal" or the verb with its pronoun where valency is Refl; not the case or the mood a frame shows; not "also written with a capital letter", which is a second spelling under "spellings" (and under the sense's own "spellings" when only that sense is written so), nor "usually" or "often written with a capital letter", which is that spelling with "frequency"; not the phrase a word lives in ("only in the phrase", "mostly in"), which is an only_in or a mainly_in relation; not "conjugated like", which is inflects_like; not "declined like an adjective" where declension is adjectival; not "also neuter" (gender_also), "English loanword" (loan), "a trademark" (trademark), "often written in italics" (italics), "c becomes qu before e" or "doubles the l" (respelling), "usually at the start of a sentence" (sentence_place), "set off by commas" (parenthetical), "usually with estar" (copula) or "also used reflexively" (reflexive with sometimes); and not "also" or "sometimes" before anything a key says, which is that key with "sometimes". What a note does say, it says as usual where it is usual ("usually", "mostly", "often"), and as a rule without exception only where there is none.

Forms: Give noun gender and informative case forms. For verbs give aspect and an attested aspect partner as a relation. Include irregular finite forms with their person and number. A plural form of an adjective, a pronoun, a numeral or a past tense that is used of men and of groups that include a man has Gender=Vir (dobrzy, byli), and the plural used of everything else has Gender=Nvir (dobre, były); neither carries a note that says so. A form of a pronoun used after a preposition has PrepCase=Pre (niego), the one used without PrepCase=Npr (jego). A verb whose one set of forms serves both aspects has aspect Both (aresztować). List the forms this names even where they are regular, and beyond them only a form a learner could not build by rule; every other form is generated later from the grammar. A form a learner would say wrong from the headword, because its stress or one of its sounds changes and the spelling does not show it, is such a form even when it is regular: list it with its sound, and do not say it in a note. The note never names a form and never says what the forms are: where you would write "feminine decoradora", "plural regímenes" or "same form in the plural", list that form here with its features instead (the unchanged plural is the headword again, with Number=Plur); where the word has two forms for one place, list both and give each a "frequency" (mainly, often or sometimes) saying how usual it is: a plural that is usually "Zaghawa" and sometimes "Zaghawas" is both forms, the first with "frequency": "mainly", the second with "sometimes"; that an adjective has one form for both genders is gender Com, and that a noun is mostly met in one number is number with mainly. Features use Universal Dependencies names and values only (Number=Plur, Case=Gen, Tense=Past, Person=3, VerbForm=Part, Mood=Sub, Definite=Def, Aspect=Hab), and beside them only the values the forms rule of the language names (Gender=Vir and Nvir, Case=Loc2, Variant=Short, PrepCase=Pre and Npr), and two that any language may need: Before on a form chosen by how the next word begins (Vowel, Cons, or Impure for the Italian start that takes lo; several joined by a comma: French "bel" and "cet" Before=Vowel, Italian "quel" Before=Cons and "quegli" Before=Vowel,Impure, English "an" Before=Vowel), and Placement=Pre on a form the word takes only directly before its noun (Spanish "gran", "buen", "primer"), neither said in a note; a form that fills several cells joins the values of one feature with a comma (VerbForm=Fin,Part; Person=1,3), and is listed once for each when two features differ at once. A form used only in one construction says so in a short "note" in Polish (Spanish "electo": solo en la pasiva). A form used only in some varieties lists them ("learnt" en-GB). A form that belongs to only some senses lists their numbers, counting from 1 ("brethren" for the religious sense of "brother"). Show a listed form's pronunciation when the stress or stem changes unexpectedly.

# Senses

Senses in descending frequency of use. Only senses a reader meets in books and ordinary text; no technical, dialectal or obsolete senses unless the headword is itself rare. Two senses are separate only when a monolingual learner's dictionary of Polish would number them separately. Most words have one or two senses; give more only for a word that is truly polysemous. Do not split shades of one meaning, and do not make senses out of subject areas or facts about the thing ("potato" as a plant, a food and a crop is one sense). A use that every word of its kind has is not a sense (a drink as one glass of it), and neither is a meaning the word has only inside one idiom. A difference of construction alone is not a sense either: it is a frame, and a construction used in part of the language only is said in the sense's grammar note (Spanish "participar de algo" beside "participar en algo"). A reflexive or impersonal use with a meaning of its own is a sense, with its valency in that sense's grammar and, when the pronoun does not mean "oneself", a note saying what it does (each other, by accident). Include a common figurative sense ("a climate of fear"). Give only senses the Polish word has: a meaning that only its English equivalent has does not belong here.

Definition. In Polish, 6 to 15 words, plain words a learner knows, a phrase not a sentence, in the style of a learner's dictionary. The headword and words of its family must not appear in it, except the name of the country in the definition of its people and language ("French": of France). It holds for every use of the sense and says no more than the word means: do not narrow it to the typical case (a judge decides disputes of every kind, not only guilt; a message need not be short). No example inside it, no list of instances ("such as China and Japan"), no synonym added at the end, and no formula such as "the act of", "the state of being", "relating to" or "characteristic of". A verb is defined as a verb, a noun as a noun, an adjective by an adjective phrase and not by a clause ("so that ..."). A word with no meaning to paraphrase (an interjection, a particle, a conjunction) is defined by what it is used for, opening as the learner's dictionaries of Polish open such a definition (English "used to ..."). A remark on grammar, position or field ("before an adjective", "at the start of a sentence", "in boxing") is not part of a definition: it is a frame, a note in the sense's grammar, or a domain label.

Example. One sentence in Polish of 6 to 14 words, natural, no proper names, no stereotype of a people or a group, never a question with its answer, that shows this sense and its frame if it has one. An interjection stands inside its sentence, set off by a comma, not as a sentence of its own. Vary the examples: not always the past tense, not always a third-person subject, not always starting with an article.

Frames. How the word is built into a sentence in this sense: the preposition, the case or the kind of complement it takes, printed as a learner's dictionary prints it, the word with its open places. Use the question word in the case governed by the headword: "szukać kogoś", "pomagać komuś", "czekać na coś". Every frame has at least one open place, and an open place is written in no other way: a frame teaches grammar, not a choice of words. One frame is one pattern, because a program reads it to find the word's use in a text: two prepositions are two frames ("decision on sth", "decision about sth"), with no slash between two words and no brackets; a slash stands only between two open places of one position (sb/sth). At most five; leave out when the sense has none.

Collocations. The words this sense is most often said with: the verbs a noun is said with, its usual adjectives, the adverbs of a verb or an adjective, the nouns a verb or an adjective is mostly said of, the preposition of a set phrase ("podjąć decyzję", "ulewny deszcz", "mocna kawa"). First the ones a learner could not guess and would get wrong from another language, then the other common ones; a set phrase or an idiom a learner needs with this sense stands here too. Each is written as it is said, in its dictionary form, with the headword in it, with no open place, no slash and no brackets: when what is worth learning is the partner word, leave out the places that word opens. As many as are really common, at most ten: the main sense of a common noun or verb usually has four to eight, a rarer sense or a rare word one or two, or none. A phrase that is not complete without what follows it is a frame, written with its open place, and not a collocation: "in favour of sth", never "in favour of". A collocation stands under the sense whose meaning it has: an idiom that means something the definition of no sense explains is left out. Not a collocation: a word that goes with nearly every word of its kind (big, good, new, very, to have, to be), the word with only an article and a preposition of place or time before it ("in the kitchen", "on Monday"), and a phrase that takes the word's place and is an entry of its own ("instead of" under "instead").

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
Regions. A sense used only or mainly in part of the Polish-speaking world lists where, each with "variety" and "extent". A variety is the language with a country (pl-PL). The extent is "only" when the sense is not used elsewhere and "mainly" when it is used everywhere but chiefly there ("lead", a dog's strap: en-GB only). Give "only" when you are sure the rest of the language does not use the sense, otherwise "mainly", and name the area rather than two or three of its countries when the sense is used across it. A region says where the word is used, not where the thing is found: the name of an office or a district that one country has carries no region. Leave regions out for what the whole language uses, and never put a region in a definition. When a word is neutral in one variety and offensive or vulgar in another, those are separate senses, each with its regions and labels.

Antonyms. For a sense with a true opposite, the opposite's lemma and part of speech (allow and forbid, aware and unaware). A word that only contrasts with the sense is not its opposite (hill and valley, write and read, perhaps and definitely): leave it out. No synonyms.

# Relations

Relations point from this lexeme to the word it is made from or is confused with, each as type, lemma and part of speech; the reverse links are filled in later, so the base word does not list its derivatives. Types: diminutive_of (хлопчик of хлопець), augmentative_of, endearing_of (сонечко of сонце), feminine_of (actress of actor), agent_noun_of (teacher of teach), verbal_noun_of (читання of читати), abstract_noun_of (kindness of kind), adjective_of (urban of city), adverb_of (quickly of quick), derived_from (any other derivation), aspect_partner (зробити of робити), causative_of, passive_of, reciprocal_of and reflexive_of (a verb made from another by a voice suffix, where the dictionaries of Polish head it on its own: Turkish "yaptırmak" causative_of "yapmak", "görüşmek" reciprocal_of "görmek"; Swedish "träffas" reciprocal_of "träffa"), confusable (a different word learners mix it up with, with "why" in Polish, which tells the two apart in plain words of Polish and never by a translation into another language), and form_of, only for a form of a pronoun, a determiner or an auxiliary that is a headword of its own: it names the base word, with "features" saying which form this is in the values the form would carry among the base word's forms ("them": form_of "they", {"Case": "Acc", "Number": "Plur", "Person": "3"}; "sont": form_of "être", {"Mood": "Ind", "Tense": "Pres", "Number": "Plur", "Person": "3", "VerbForm": "Fin"}). Three types point elsewhere. only_in and mainly_in point from a word that lives in a phrase to that phrase, written as it would be a headword and with the part of speech the phrase has as a whole: a word met in one phrase and nowhere else has only_in (German "Garaus": only_in "den Garaus machen", VERB), one met mostly there has mainly_in (French "çà": mainly_in "çà et là", ADV), and a word that lives in two phrases has one relation for each. Name the phrase whether or not you know it to be a headword; it is written if it is not. inflects_like points from a verb to the verb whose forms show how its own are made, where a learner's dictionary would say "conjugated like" (French "entreprendre": inflects_like "prendre", VERB), and never to the verb itself. A relation names another word, never a lexeme of this headword with the same part of speech; one that holds for only some of the senses lists their numbers under "senses". derived_from is for a word built from another inside the language, by a prefix, a suffix or a change of part of speech, not for two words with a common ancestor (French "permettre" is not derived from "mettre"). Give only relations you are sure of. short_form points from a word to the shorter word or abbreviation used for it (French "journal télévisé": short_form "JT", NOUN), and short_for from a short word to the longer one it stands for (French "maçon": short_for "franc-maçon", NOUN).

Write the same way for every word, so that neighbouring entries read as one dictionary. Give nothing you are unsure of; an empty field is better than a guess.

## Candidates

### 1. mnóstwo (noun)

```json
{
 "language": "pl",
 "headword": "mnóstwo",
 "lexemes": [
  {
   "id": "ab6d0782-5bc9-5d38-aeee-31d740e8c3ef",
   "homograph": 1,
   "lemma": "mnóstwo",
   "pos": "NOUN",
   "kind": "word",
   "grammar": {
    "gender": "Neut",
    "number": "Sing",
    "agreement": "Sing"
   },
   "pronunciations": [
    {
     "variety": "pl-PL",
     "ipa": "/ˈmnustfɔ/"
    }
   ],
   "forms": [
    {
     "form": "mnóstwa",
     "features": {
      "Case": "Gen",
      "Number": "Sing"
     }
    },
    {
     "form": "mnóstwu",
     "features": {
      "Case": "Dat",
      "Number": "Sing"
     }
    },
    {
     "form": "mnóstwo",
     "features": {
      "Case": "Acc",
      "Number": "Sing"
     }
    },
    {
     "form": "mnóstwem",
     "features": {
      "Case": "Ins",
      "Number": "Sing"
     }
    },
    {
     "form": "mnóstwie",
     "features": {
      "Case": "Loc",
      "Number": "Sing"
     }
    }
   ],
   "senses": [
    {
     "id": "08f0b3c7-70ba-5b95-b378-c5803be5280c",
     "definition": "bardzo duża liczba lub ilość kogoś albo czegoś",
     "example": "Przed świętami mamy w domu mnóstwo pracy.",
     "cefr": "B1",
     "frames": [
      "mnóstwo kogoś",
      "mnóstwo czegoś"
     ],
     "collocations": [
      "całe mnóstwo",
      "mnóstwo ludzi",
      "mnóstwo czasu",
      "mnóstwo pracy",
      "mnóstwo pieniędzy",
      "mnóstwo rzeczy",
      "mnóstwo problemów"
     ]
    }
   ]
  }
 ]
}
```

### 2. ustawa (noun)

```json
{
 "language": "pl",
 "headword": "ustawa",
 "lexemes": [
  {
   "id": "4422a114-46d1-578b-bed9-5c41fbb60238",
   "homograph": 1,
   "lemma": "ustawa",
   "pos": "NOUN",
   "kind": "word",
   "grammar": {
    "gender": "Fem",
    "countability": "Count"
   },
   "pronunciations": [
    {
     "variety": "pl-PL",
     "ipa": "/u.ˈstava/"
    }
   ],
   "forms": [
    {
     "form": "ustawy",
     "features": {
      "Case": "Gen",
      "Number": "Sing"
     }
    },
    {
     "form": "ustawie",
     "features": {
      "Case": "Dat,Loc",
      "Number": "Sing"
     }
    },
    {
     "form": "ustawę",
     "features": {
      "Case": "Acc",
      "Number": "Sing"
     }
    },
    {
     "form": "ustawą",
     "features": {
      "Case": "Ins",
      "Number": "Sing"
     }
    },
    {
     "form": "ustawy",
     "features": {
      "Case": "Nom,Acc,Voc",
      "Number": "Plur"
     }
    },
    {
     "form": "ustaw",
     "features": {
      "Case": "Gen",
      "Number": "Plur"
     },
     "ipa": {
      "pl-PL": "/ˈustaf/"
     }
    }
   ],
   "senses": [
    {
     "id": "26dd9401-95f2-5714-a2b7-034acd8a66f6",
     "definition": "akt prawny uchwalony przez parlament, zawierający przepisy obowiązujące wszystkich obywateli",
     "example": "Sejm uchwalił wczoraj nową ustawę o ochronie zwierząt.",
     "cefr": "B2",
     "frames": [
      "ustawa o czymś"
     ],
     "collocations": [
      "uchwalić ustawę",
      "projekt ustawy",
      "ustawa wchodzi w życie",
      "nowelizacja ustawy",
      "zgodnie z ustawą",
      "na mocy ustawy",
      "podpisać ustawę",
      "zawetować ustawę",
      "ustawa zasadnicza",
      "ustawa budżetowa"
     ]
    }
   ],
   "relations": [
    {
     "type": "confusable",
     "lemma": "ustawka",
     "pos": "NOUN",
     "why": "wygląda jak zdrobnienie od słowa ustawa, ale oznacza umówioną bójkę lub zaaranżowane wydarzenie"
    }
   ]
  }
 ]
}
```

### 3. weekend (noun)

```json
{
 "language": "pl",
 "headword": "weekend",
 "lexemes": [
  {
   "id": "a6044f81-3e39-5e82-a704-ee97f8419cac",
   "homograph": 1,
   "lemma": "weekend",
   "pos": "NOUN",
   "kind": "word",
   "grammar": {
    "gender": "Masc",
    "animacy": "Inan",
    "countability": "Count"
   },
   "pronunciations": [
    {
     "variety": "pl-PL",
     "ipa": "/ˈwikɛnt/"
    }
   ],
   "forms": [
    {
     "form": "weekendu",
     "features": {
      "Case": "Gen",
      "Number": "Sing"
     },
     "ipa": {
      "pl-PL": "/wi.ˈkɛndu/"
     }
    },
    {
     "form": "weekendowi",
     "features": {
      "Case": "Dat",
      "Number": "Sing"
     },
     "ipa": {
      "pl-PL": "/wikɛn.ˈdɔvi/"
     }
    },
    {
     "form": "weekendem",
     "features": {
      "Case": "Ins",
      "Number": "Sing"
     },
     "ipa": {
      "pl-PL": "/wi.ˈkɛndɛm/"
     }
    },
    {
     "form": "weekendzie",
     "features": {
      "Case": "Loc,Voc",
      "Number": "Sing"
     },
     "ipa": {
      "pl-PL": "/wi.ˈkɛɲd͡ʑɛ/"
     }
    },
    {
     "form": "weekendy",
     "features": {
      "Case": "Nom,Acc,Voc",
      "Number": "Plur"
     },
     "ipa": {
      "pl-PL": "/wi.ˈkɛndɨ/"
     }
    },
    {
     "form": "weekendów",
     "features": {
      "Case": "Gen",
      "Number": "Plur"
     },
     "ipa": {
      "pl-PL": "/wi.ˈkɛnduf/"
     }
    }
   ],
   "senses": [
    {
     "id": "9e7debeb-2fa2-5cdd-89af-bda0cd6585b0",
     "definition": "koniec tygodnia, zwykle sobota i niedziela, wolny od pracy i nauki",
     "example": "W ten weekend jedziemy z dziećmi nad jezioro.",
     "cefr": "A1",
     "collocations": [
      "długi weekend",
      "weekend majowy",
      "spędzić weekend",
      "wyjechać na weekend",
      "miłego weekendu",
      "udany weekend",
      "w każdy weekend",
      "plany na weekend"
     ]
    }
   ]
  }
 ]
}
```

### 4. żona (noun)

```json
{
 "language": "pl",
 "headword": "żona",
 "lexemes": [
  {
   "id": "8bf10f43-bf9e-5f1f-bd4a-e4440490d318",
   "homograph": 1,
   "lemma": "żona",
   "pos": "NOUN",
   "kind": "word",
   "grammar": {
    "gender": "Fem",
    "countability": "Count"
   },
   "pronunciations": [
    {
     "variety": "pl-PL",
     "ipa": "/ˈʐɔna/"
    }
   ],
   "forms": [
    {
     "form": "żony",
     "features": {
      "Case": "Gen",
      "Number": "Sing"
     }
    },
    {
     "form": "żonie",
     "features": {
      "Case": "Dat,Loc",
      "Number": "Sing"
     },
     "ipa": {
      "pl-PL": "/ˈʐɔɲɛ/"
     }
    },
    {
     "form": "żonę",
     "features": {
      "Case": "Acc",
      "Number": "Sing"
     }
    },
    {
     "form": "żoną",
     "features": {
      "Case": "Ins",
      "Number": "Sing"
     }
    },
    {
     "form": "żono",
     "features": {
      "Case": "Voc",
      "Number": "Sing"
     }
    },
    {
     "form": "żony",
     "features": {
      "Case": "Nom,Acc,Voc",
      "Number": "Plur"
     }
    },
    {
     "form": "żon",
     "features": {
      "Case": "Gen",
      "Number": "Plur"
     },
     "ipa": {
      "pl-PL": "/ˈʐɔn/"
     }
    }
   ],
   "senses": [
    {
     "id": "bb139844-28ec-5daf-96f2-afd15a52981f",
     "definition": "kobieta, z którą ktoś jest w związku małżeńskim",
     "example": "Moja żona pracuje w szpitalu jako lekarka.",
     "cefr": "A1",
     "frames": [
      "żona kogoś"
     ],
     "collocations": [
      "była żona",
      "przyszła żona",
      "pierwsza żona",
      "mąż i żona",
      "wziąć za żonę",
      "pojąć za żonę",
      "zdradzać żonę",
      "rozwieść się z żoną",
      "zostać żoną"
     ],
     "antonyms": [
      {
       "lemma": "mąż",
       "pos": "NOUN"
      }
     ]
    }
   ]
  }
 ]
}
```

### 5. uczyć (verb with frames)

```json
{
 "language": "pl",
 "headword": "uczyć",
 "lexemes": [
  {
   "id": "df97a590-f7a7-58c7-a0ab-6e1e703ac489",
   "homograph": 1,
   "lemma": "uczyć",
   "pos": "VERB",
   "kind": "word",
   "grammar": {
    "aspect": "Imp"
   },
   "pronunciations": [
    {
     "variety": "pl-PL",
     "ipa": "/ˈut͡ʂɨt͡ɕ/"
    }
   ],
   "forms": [
    {
     "form": "uczę",
     "features": {
      "Mood": "Ind",
      "Tense": "Pres",
      "Person": "1",
      "Number": "Sing",
      "VerbForm": "Fin"
     }
    },
    {
     "form": "uczysz",
     "features": {
      "Mood": "Ind",
      "Tense": "Pres",
      "Person": "2",
      "Number": "Sing",
      "VerbForm": "Fin"
     }
    },
    {
     "form": "uczą",
     "features": {
      "Mood": "Ind",
      "Tense": "Pres",
      "Person": "3",
      "Number": "Plur",
      "VerbForm": "Fin"
     }
    },
    {
     "form": "ucz",
     "features": {
      "Mood": "Imp",
      "Person": "2",
      "Number": "Sing",
      "VerbForm": "Fin"
     }
    }
   ],
   "senses": [
    {
     "id": "5132be42-b8ab-5f14-a687-18075361f5f6",
     "definition": "przekazywać komuś wiedzę lub pomagać mu zdobyć jakąś umiejętność",
     "example": "Moja siostra uczy dzieci matematyki w szkole podstawowej.",
     "cefr": "A1",
     "frames": [
      "uczyć kogoś czegoś",
      "uczyć czegoś",
      "uczyć kogoś coś robić"
     ],
     "collocations": [
      "uczyć w szkole",
      "uczyć matematyki",
      "uczyć języka obcego",
      "uczyć dzieci",
      "uczyć czytać",
      "uczyć pływać",
      "uczyć dobrych manier"
     ],
     "grammar": {
      "valency": "Tr"
     }
    },
    {
     "id": "90f805ec-9fd3-59e6-8da0-d5f7af201dc0",
     "definition": "zdobywać wiedzę lub nabywać umiejętności przez ćwiczenie, lekturę albo doświadczenie",
     "example": "Od roku uczę się polskiego i coraz więcej rozumiem.",
     "cefr": "A1",
     "frames": [
      "uczyć się czegoś",
      "uczyć się coś robić",
      "uczyć się do czegoś",
      "uczyć się od kogoś"
     ],
     "collocations": [
      "uczyć się na pamięć",
      "uczyć się na błędach",
      "uczyć się do egzaminu",
      "dobrze się uczyć",
      "pilnie się uczyć",
      "uczyć się języka",
      "uczyć się pływać"
     ],
     "grammar": {
      "valency": "Refl"
     }
    },
    {
     "id": "ed659e50-05f5-52b2-b84f-41a56fe1ffde",
     "definition": "dawać komuś ważne doświadczenie, z którego może wyciągnąć wnioski na przyszłość",
     "example": "Praca w ogrodzie uczy nas cierpliwości i pokory.",
     "cefr": "B2",
     "frames": [
      "uczyć kogoś czegoś",
      "uczyć czegoś",
      "uczyć, że ..."
     ],
     "collocations": [
      "doświadczenie uczy",
      "historia uczy",
      "życie uczy",
      "uczyć pokory",
      "uczyć cierpliwości"
     ],
     "grammar": {
      "valency": "Tr"
     },
     "labels": {
      "figurative": true
     }
    }
   ],
   "relations": [
    {
     "type": "aspect_partner",
     "lemma": "nauczyć",
     "pos": "VERB"
    },
    {
     "type": "confusable",
     "lemma": "studiować",
     "pos": "VERB",
     "senses": [
      2
     ],
     "why": "studiować znaczy uczyć się na uczelni albo dokładnie coś badać; uczyć się to zdobywać wiedzę lub umiejętności w ogóle"
    }
   ]
  }
 ]
}
```

### 6. szukać (verb with frames)

```json
{
 "language": "pl",
 "headword": "szukać",
 "lexemes": [
  {
   "id": "165d0417-e39a-5f75-87c0-e8e795ff170e",
   "homograph": 1,
   "lemma": "szukać",
   "pos": "VERB",
   "kind": "word",
   "grammar": {
    "aspect": "Imp"
   },
   "pronunciations": [
    {
     "variety": "pl-PL",
     "ipa": "/ˈʂukat͡ɕ/"
    }
   ],
   "forms": [
    {
     "form": "szukam",
     "features": {
      "Mood": "Ind",
      "Tense": "Pres",
      "Number": "Sing",
      "Person": "1",
      "VerbForm": "Fin"
     }
    },
    {
     "form": "szukasz",
     "features": {
      "Mood": "Ind",
      "Tense": "Pres",
      "Number": "Sing",
      "Person": "2",
      "VerbForm": "Fin"
     }
    },
    {
     "form": "szukają",
     "features": {
      "Mood": "Ind",
      "Tense": "Pres",
      "Number": "Plur",
      "Person": "3",
      "VerbForm": "Fin"
     }
    },
    {
     "form": "szukaj",
     "features": {
      "Mood": "Imp",
      "Number": "Sing",
      "Person": "2",
      "VerbForm": "Fin"
     }
    },
    {
     "form": "szukaliśmy",
     "features": {
      "Mood": "Ind",
      "Tense": "Past",
      "Number": "Plur",
      "Person": "1",
      "Gender": "Masc",
      "VerbForm": "Fin"
     },
     "ipa": {
      "pl-PL": "/ʂu.ˈkaliɕmɨ/"
     }
    },
    {
     "form": "szukaliście",
     "features": {
      "Mood": "Ind",
      "Tense": "Past",
      "Number": "Plur",
      "Person": "2",
      "Gender": "Masc",
      "VerbForm": "Fin"
     },
     "ipa": {
      "pl-PL": "/ʂu.ˈkaliɕt͡ɕɛ/"
     }
    }
   ],
   "senses": [
    {
     "id": "69857f73-8e5c-5113-a3e3-e1a3bd9e757c",
     "definition": "starać się znaleźć jakąś osobę, rzecz lub miejsce",
     "example": "Od rana szukam kluczy do samochodu.",
     "cefr": "A1",
     "frames": [
      "szukać kogoś",
      "szukać czegoś",
      "szukać kogoś w czymś",
      "szukać czegoś w czymś"
     ],
     "collocations": [
      "szukać po omacku",
      "szukać wzrokiem",
      "szukać po kieszeniach",
      "szukać kluczy",
      "szukać w internecie",
      "szukać igły w stogu siana"
     ]
    },
    {
     "id": "22af8107-21b7-5256-835f-115bcaf347e5",
     "definition": "starać się coś uzyskać, osiągnąć lub wymyślić",
     "example": "Po studiach długo szukałam pracy w swoim zawodzie.",
     "cefr": "A2",
     "frames": [
      "szukać czegoś",
      "szukać czegoś u kogoś",
      "szukać czegoś w czymś"
     ],
     "collocations": [
      "szukać pracy",
      "szukać pomocy",
      "szukać rozwiązania",
      "szukać schronienia",
      "szukać pocieszenia",
      "szukać zaczepki",
      "szukać okazji",
      "szukać wymówki"
     ]
    }
   ],
   "relations": [
    {
     "type": "aspect_partner",
     "lemma": "poszukać",
     "pos": "VERB"
    }
   ]
  }
 ]
}
```

### 7. czekać (verb with frames)

```json
{
 "language": "pl",
 "headword": "czekać",
 "lexemes": [
  {
   "id": "73a77c97-459a-5455-ae47-3f9d0f201ef7",
   "homograph": 1,
   "lemma": "czekać",
   "pos": "VERB",
   "kind": "word",
   "grammar": {
    "aspect": "Imp"
   },
   "pronunciations": [
    {
     "variety": "pl-PL",
     "ipa": "/ˈt͡ʂɛkat͡ɕ/"
    }
   ],
   "forms": [
    {
     "form": "czekam",
     "features": {
      "Mood": "Ind",
      "Tense": "Pres",
      "Person": "1",
      "Number": "Sing",
      "VerbForm": "Fin"
     }
    },
    {
     "form": "czekasz",
     "features": {
      "Mood": "Ind",
      "Tense": "Pres",
      "Person": "2",
      "Number": "Sing",
      "VerbForm": "Fin"
     }
    },
    {
     "form": "czekają",
     "features": {
      "Mood": "Ind",
      "Tense": "Pres",
      "Person": "3",
      "Number": "Plur",
      "VerbForm": "Fin"
     }
    },
    {
     "form": "czekaliśmy",
     "features": {
      "Mood": "Ind",
      "Tense": "Past",
      "Person": "1",
      "Number": "Plur",
      "Gender": "Masc",
      "VerbForm": "Fin"
     },
     "ipa": {
      "pl-PL": "/t͡ʂɛ.ˈkaliɕmɨ/"
     }
    },
    {
     "form": "czekałyśmy",
     "features": {
      "Mood": "Ind",
      "Tense": "Past",
      "Person": "1",
      "Number": "Plur",
      "Gender": "Fem",
      "VerbForm": "Fin"
     },
     "ipa": {
      "pl-PL": "/t͡ʂɛ.ˈkawɨɕmɨ/"
     }
    }
   ],
   "senses": [
    {
     "id": "8d378a7b-8e73-5f51-b948-62e9a51b885a",
     "definition": "pozostawać gdzieś lub nie działać, aż ktoś przyjdzie lub coś się stanie",
     "example": "Czekam na autobus już od dwudziestu minut.",
     "cefr": "A1",
     "frames": [
      "czekać na kogoś",
      "czekać na coś",
      "czekać, aż coś się stanie",
      "czekać z czymś"
     ],
     "collocations": [
      "czekać w kolejce",
      "czekać na swoją kolej",
      "czekać z niecierpliwością",
      "czekać cierpliwie",
      "czekać na próżno",
      "czekać godzinami",
      "nie ma na co czekać"
     ],
     "grammar": {
      "valency": "Intr"
     }
    },
    {
     "id": "2f35a1a4-fc7e-52e3-9559-b4d93b103a3d",
     "definition": "mieć się komuś wydarzyć w bliższej lub dalszej przyszłości",
     "example": "Jutro czeka nas długa i trudna rozmowa z szefem.",
     "cefr": "B1",
     "frames": [
      "coś czeka kogoś"
     ],
     "grammar": {
      "valency": "Tr",
      "used_in": [
       {
        "Person": "3"
       }
      ]
     }
    },
    {
     "id": "2e42c7eb-9bd0-5858-bbe1-151e54a1c150",
     "definition": "być przygotowanym dla kogoś i gotowym do użycia lub odebrania",
     "example": "Ciepły obiad czeka na ciebie na stole w kuchni.",
     "cefr": "B1",
     "frames": [
      "coś czeka na kogoś"
     ],
     "grammar": {
      "valency": "Intr",
      "used_in": [
       {
        "Person": "3"
       }
      ]
     }
    }
   ],
   "relations": [
    {
     "type": "aspect_partner",
     "lemma": "poczekać",
     "pos": "VERB",
     "senses": [
      1
     ]
    },
    {
     "type": "aspect_partner",
     "lemma": "zaczekać",
     "pos": "VERB",
     "senses": [
      1
     ]
    },
    {
     "type": "confusable",
     "lemma": "oczekiwać",
     "pos": "VERB",
     "why": "oczekiwać łączy się z dopełniaczem i oznacza głównie 'spodziewać się'; czekać na łączy się z biernikiem i oznacza 'być gdzieś, aż ktoś przyjdzie lub coś nastąpi'"
    }
   ]
  }
 ]
}
```

### 8. napisać (verb with frames)

```json
{
 "language": "pl",
 "headword": "napisać",
 "lexemes": [
  {
   "id": "ef5db3d1-714d-57e2-8c53-772fa9ad1380",
   "homograph": 1,
   "lemma": "napisać",
   "pos": "VERB",
   "kind": "word",
   "grammar": {
    "aspect": "Perf"
   },
   "pronunciations": [
    {
     "variety": "pl-PL",
     "ipa": "/na.ˈpisat͡ɕ/"
    }
   ],
   "forms": [
    {
     "form": "napiszę",
     "features": {
      "VerbForm": "Fin",
      "Mood": "Ind",
      "Tense": "Fut",
      "Person": "1",
      "Number": "Sing"
     }
    },
    {
     "form": "napiszesz",
     "features": {
      "VerbForm": "Fin",
      "Mood": "Ind",
      "Tense": "Fut",
      "Person": "2",
      "Number": "Sing"
     }
    },
    {
     "form": "napisze",
     "features": {
      "VerbForm": "Fin",
      "Mood": "Ind",
      "Tense": "Fut",
      "Person": "3",
      "Number": "Sing"
     }
    },
    {
     "form": "napiszemy",
     "features": {
      "VerbForm": "Fin",
      "Mood": "Ind",
      "Tense": "Fut",
      "Person": "1",
      "Number": "Plur"
     }
    },
    {
     "form": "napiszecie",
     "features": {
      "VerbForm": "Fin",
      "Mood": "Ind",
      "Tense": "Fut",
      "Person": "2",
      "Number": "Plur"
     }
    },
    {
     "form": "napiszą",
     "features": {
      "VerbForm": "Fin",
      "Mood": "Ind",
      "Tense": "Fut",
      "Person": "3",
      "Number": "Plur"
     }
    },
    {
     "form": "napisz",
     "features": {
      "VerbForm": "Fin",
      "Mood": "Imp",
      "Person": "2",
      "Number": "Sing"
     }
    },
    {
     "form": "napisał",
     "features": {
      "VerbForm": "Fin",
      "Mood": "Ind",
      "Tense": "Past",
      "Person": "3",
      "Number": "Sing",
      "Gender": "Masc"
     }
    },
    {
     "form": "napisała",
     "features": {
      "VerbForm": "Fin",
      "Mood": "Ind",
      "Tense": "Past",
      "Person": "3",
      "Number": "Sing",
      "Gender": "Fem"
     }
    },
    {
     "form": "napisali",
     "features": {
      "VerbForm": "Fin",
      "Mood": "Ind",
      "Tense": "Past",
      "Person": "3",
      "Number": "Plur",
      "Gender": "Vir"
     }
    },
    {
     "form": "napisaliśmy",
     "features": {
      "VerbForm": "Fin",
      "Mood": "Ind",
      "Tense": "Past",
      "Person": "1",
      "Number": "Plur",
      "Gender": "Vir"
     },
     "ipa": {
      "pl-PL": "/napi.ˈsaliɕmɨ/"
     }
    },
    {
     "form": "napisaliście",
     "features": {
      "VerbForm": "Fin",
      "Mood": "Ind",
      "Tense": "Past",
      "Person": "2",
      "Number": "Plur",
      "Gender": "Vir"
     },
     "ipa": {
      "pl-PL": "/napi.ˈsaliɕt͡ɕɛ/"
     }
    },
    {
     "form": "napisałyśmy",
     "features": {
      "VerbForm": "Fin",
      "Mood": "Ind",
      "Tense": "Past",
      "Person": "1",
      "Number": "Plur",
      "Gender": "Fem"
     },
     "ipa": {
      "pl-PL": "/napi.ˈsawɨɕmɨ/"
     }
    },
    {
     "form": "napisałyście",
     "features": {
      "VerbForm": "Fin",
      "Mood": "Ind",
      "Tense": "Past",
      "Person": "2",
      "Number": "Plur",
      "Gender": "Fem"
     },
     "ipa": {
      "pl-PL": "/napi.ˈsawɨɕt͡ɕɛ/"
     }
    },
    {
     "form": "napisany",
     "features": {
      "VerbForm": "Part",
      "Voice": "Pass",
      "Number": "Sing",
      "Gender": "Masc",
      "Case": "Nom"
     }
    }
   ],
   "senses": [
    {
     "id": "50f820cd-2356-5da7-9175-2ffce7f2afaf",
     "definition": "stworzyć tekst, utwór muzyczny lub program komputerowy",
     "example": "Moja siostra napisała książkę o życiu w małym miasteczku.",
     "cefr": "A2",
     "frames": [
      "napisać coś",
      "napisać coś o czymś",
      "napisać coś dla kogoś"
     ],
     "collocations": [
      "napisać książkę",
      "napisać artykuł",
      "napisać wypracowanie",
      "napisać pracę magisterską",
      "napisać podanie",
      "napisać wiersz",
      "napisać piosenkę",
      "napisać scenariusz",
      "napisać program"
     ],
     "grammar": {
      "valency": "Tr"
     }
    },
    {
     "id": "92687bcf-7849-578f-884a-b5096e2b6f1c",
     "definition": "przesłać komuś wiadomość lub podać informację w formie tekstu",
     "example": "Napisz do mnie, kiedy dojedziesz na miejsce.",
     "cefr": "A1",
     "frames": [
      "napisać do kogoś",
      "napisać coś do kogoś",
      "napisać komuś coś",
      "napisać o czymś",
      "napisać komuś, że..."
     ],
     "collocations": [
      "napisać list",
      "napisać maila",
      "napisać SMS-a",
      "napisać wiadomość",
      "napisać parę słów"
     ],
     "grammar": {
      "valency": "Both"
     }
    },
    {
     "id": "7da12e86-bef2-5b86-a42a-903c459a1674",
     "definition": "umieścić na papierze, ekranie lub innej powierzchni litery, cyfry albo inne znaki",
     "example": "Nauczycielka napisała na tablicy trzy nowe słowa.",
     "cefr": "A1",
     "frames": [
      "napisać coś na czymś",
      "napisać coś czymś"
     ],
     "collocations": [
      "napisać na tablicy",
      "napisać na komputerze",
      "napisać drukowanymi literami",
      "napisać odręcznie",
      "napisać ołówkiem"
     ],
     "grammar": {
      "valency": "Tr"
     }
    }
   ],
   "relations": [
    {
     "type": "aspect_partner",
     "lemma": "pisać",
     "pos": "VERB"
    },
    {
     "type": "confusable",
     "lemma": "zapisać",
     "pos": "VERB",
     "why": "zapisać znaczy zanotować coś, żeby to zachować, lub zachować plik, a nie ułożyć tekst"
    }
   ]
  }
 ]
}
```

### 9. główny (adjective)

```json
{
 "language": "pl",
 "headword": "główny",
 "lexemes": [
  {
   "id": "d0b3b683-0c96-5fef-854e-5b257128e794",
   "homograph": 1,
   "lemma": "główny",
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
     "variety": "pl-PL",
     "ipa": "/ˈɡwuvnɨ/"
    }
   ],
   "senses": [
    {
     "id": "3231152b-7b20-542d-8bb2-66e73dd65d60",
     "definition": "mający największe znaczenie lub najwyższą pozycję wśród innych",
     "example": "Brak pieniędzy to główny powód, dla którego nie jedziemy na wakacje.",
     "cefr": "A2",
     "collocations": [
      "główna rola",
      "główny bohater",
      "danie główne",
      "dworzec główny",
      "główna ulica",
      "główne wejście",
      "główna nagroda",
      "główny powód",
      "główny cel",
      "główny księgowy"
     ],
     "antonyms": [
      {
       "lemma": "drugorzędny",
       "pos": "ADJ"
      }
     ]
    }
   ],
   "relations": [
    {
     "type": "derived_from",
     "lemma": "głowa",
     "pos": "NOUN"
    }
   ]
  }
 ]
}
```

### 10. świetny (adjective)

```json
{
 "language": "pl",
 "headword": "świetny",
 "lexemes": [
  {
   "id": "048dc5e0-aeb7-5088-81ac-2f91200cf994",
   "homograph": 1,
   "lemma": "świetny",
   "pos": "ADJ",
   "kind": "word",
   "grammar": {
    "comparable": true
   },
   "pronunciations": [
    {
     "variety": "pl-PL",
     "ipa": "/ˈɕfjɛtnɨ/"
    }
   ],
   "forms": [
    {
     "form": "świetna",
     "features": {
      "Case": "Nom",
      "Gender": "Fem",
      "Number": "Sing"
     }
    },
    {
     "form": "świetne",
     "features": {
      "Case": "Nom",
      "Gender": "Neut",
      "Number": "Sing"
     }
    },
    {
     "form": "świetni",
     "features": {
      "Case": "Nom",
      "Gender": "Vir",
      "Animacy": "Anim",
      "Number": "Plur"
     },
     "ipa": {
      "pl-PL": "/ˈɕfjɛtɲi/"
     }
    },
    {
     "form": "świetniejszy",
     "features": {
      "Degree": "Cmp"
     },
     "ipa": {
      "pl-PL": "/ɕfjɛt.ˈɲɛjʂɨ/"
     }
    },
    {
     "form": "najświetniejszy",
     "features": {
      "Degree": "Sup"
     },
     "ipa": {
      "pl-PL": "/najɕfjɛt.ˈɲɛjʂɨ/"
     }
    }
   ],
   "senses": [
    {
     "id": "3501a6ff-62cc-5a91-b0bb-f0a3025b712c",
     "definition": "bardzo dobry, zasługujący na najwyższą ocenę",
     "example": "Masz świetny pomysł, zróbmy to jeszcze dzisiaj.",
     "cefr": "A2",
     "frames": [
      "świetny w czymś",
      "świetny z czegoś",
      "świetny do czegoś"
     ],
     "collocations": [
      "świetny pomysł",
      "świetna zabawa",
      "w świetnym humorze",
      "w świetnej formie",
      "świetna okazja",
      "świetny wynik",
      "świetna wiadomość",
      "świetna robota"
     ],
     "antonyms": [
      {
       "lemma": "fatalny",
       "pos": "ADJ"
      }
     ]
    },
    {
     "id": "6d18b2df-20d9-5838-a17c-f42bb726f352",
     "definition": "wspaniały i budzący podziw, pełen chwały lub bogactwa",
     "example": "Stary zamek przypomina o świetnej przeszłości tego miasta.",
     "cefr": "C1",
     "collocations": [
      "świetna przeszłość",
      "świetny ród"
     ],
     "labels": {
      "style": [
       "literary"
      ]
     }
    }
   ],
   "relations": [
    {
     "type": "confusable",
     "lemma": "świetlny",
     "pos": "ADJ",
     "why": "wygląda podobnie, ale znaczy „dotyczący światła”, jak w wyrażeniu rok świetlny"
    }
   ]
  }
 ]
}
```

### 11. normalnie (two parts of speech)

```json
{
 "language": "pl",
 "headword": "normalnie",
 "lexemes": [
  {
   "id": "5055d441-12b2-5234-a24b-4b12d1fb5bc6",
   "homograph": 1,
   "lemma": "normalnie",
   "pos": "ADV",
   "kind": "word",
   "pronunciations": [
    {
     "variety": "pl-PL",
     "ipa": "/nɔr.ˈmalɲɛ/"
    }
   ],
   "senses": [
    {
     "id": "23f4348e-52b5-592e-bb78-34d6c5653b4b",
     "definition": "w sposób zwyczajny, zgodny z tym, czego się oczekuje",
     "example": "Po tygodniu choroby znowu mogę normalnie jeść i spać.",
     "cefr": "A2",
     "grammar": {
      "comparable": true
     },
     "collocations": [
      "zachowywać się normalnie",
      "normalnie funkcjonować",
      "normalnie żyć",
      "wyglądać normalnie",
      "normalnie oddychać",
      "normalnie rozmawiać"
     ],
     "antonyms": [
      {
       "lemma": "nienormalnie",
       "pos": "ADV"
      }
     ]
    },
    {
     "id": "dd147247-26df-5c02-a5cb-0aa458e6d46b",
     "definition": "w większości przypadków, gdy nie dzieje się nic wyjątkowego",
     "example": "Normalnie wstaję o szóstej, ale dzisiaj mam wolne.",
     "cefr": "B1",
     "grammar": {
      "comparable": false
     }
    }
   ],
   "relations": [
    {
     "type": "adverb_of",
     "lemma": "normalny",
     "pos": "ADJ"
    }
   ]
  },
  {
   "id": "a2a960ad-1e8f-5af2-abd7-4aed4f29b0af",
   "homograph": 1,
   "lemma": "normalnie",
   "pos": "PART",
   "kind": "word",
   "pronunciations": [
    {
     "variety": "pl-PL",
     "ipa": "/nɔr.ˈmalɲɛ/"
    }
   ],
   "senses": [
    {
     "id": "63275d82-8986-505b-bc06-0e03589c245e",
     "definition": "używane, żeby wzmocnić wypowiedź i pokazać silne emocje mówiącego",
     "example": "No normalnie nie wierzę, że znowu zgubiłeś klucze!",
     "cefr": "B2",
     "labels": {
      "formality": "informal"
     },
     "collocations": [
      "no normalnie",
      "normalnie szok"
     ]
    }
   ]
  }
 ]
}
```

### 12. byś (two parts of speech)

```json
{
 "language": "pl",
 "headword": "byś",
 "lexemes": [
  {
   "id": "ef383ec3-1a6b-59bc-8643-59bc907ff99a",
   "homograph": 1,
   "lemma": "byś",
   "pos": "PART",
   "kind": "contraction",
   "components": [
    {
     "text": "by",
     "lemma": "by",
     "inflects": "fixed"
    },
    {
     "text": "ś",
     "lemma": "być",
     "inflects": "fixed"
    }
   ],
   "grammar": {
    "note": "stoi przed czasownikiem w formie na -ł; po czasowniku pisze się łącznie z nim",
    "beside": [
     {
      "side": "Before",
      "kinds": [
       "VERB"
      ]
     }
    ]
   },
   "pronunciations": [
    {
     "variety": "pl-PL",
     "ipa": "/bɨɕ/"
    }
   ],
   "senses": [
    {
     "id": "cc13daaf-88ed-55af-9373-32feb4b48619",
     "definition": "używane do tworzenia trybu przypuszczającego, gdy mówi się do jednej osoby",
     "example": "Co byś zrobił na moim miejscu?",
     "cefr": "A2",
     "collocations": [
      "co byś zrobił",
      "co byś powiedział",
      "co byś chciał"
     ]
    }
   ],
   "relations": [
    {
     "type": "confusable",
     "lemma": "być",
     "pos": "VERB",
     "why": "differs only in the last letter; być is the infinitive 'to be'"
    }
   ]
  },
  {
   "id": "fc1079bb-a097-599e-9e73-d6a65cd1d4fd",
   "homograph": 1,
   "lemma": "byś",
   "pos": "SCONJ",
   "kind": "contraction",
   "components": [
    {
     "text": "by",
     "lemma": "by",
     "inflects": "fixed"
    },
    {
     "text": "ś",
     "lemma": "być",
     "inflects": "fixed"
    }
   ],
   "grammar": {
    "note": "po nim następuje czasownik w formie na -ł, która nie ma własnej końcówki osobowej",
    "beside": [
     {
      "side": "Before",
      "kinds": [
       "VERB"
      ]
     }
    ]
   },
   "pronunciations": [
    {
     "variety": "pl-PL",
     "ipa": "/bɨɕ/"
    }
   ],
   "senses": [
    {
     "id": "7e78be35-787d-5be4-9333-c0c4ae528e05",
     "definition": "używane do wprowadzania celu, życzenia lub prośby dotyczących osoby, do której się mówi",
     "example": "Chcę, byś zawsze mówił mi prawdę.",
     "cefr": "B1"
    }
   ]
  }
 ]
}
```

### 13. forum (labelled sense)

```json
{
 "language": "pl",
 "headword": "forum",
 "lexemes": [
  {
   "id": "74061b2f-be6a-5ca7-a38a-2618f8c35943",
   "homograph": 1,
   "lemma": "forum",
   "pos": "NOUN",
   "kind": "word",
   "grammar": {
    "gender": "Neut",
    "countability": "Count"
   },
   "pronunciations": [
    {
     "variety": "pl-PL",
     "ipa": "/ˈfɔrum/"
    }
   ],
   "forms": [
    {
     "form": "forum",
     "features": {
      "Case": "Gen,Dat,Acc,Ins,Loc,Voc",
      "Number": "Sing"
     }
    },
    {
     "form": "fora",
     "features": {
      "Case": "Nom,Acc,Voc",
      "Number": "Plur"
     },
     "ipa": {
      "pl-PL": "/ˈfɔra/"
     }
    },
    {
     "form": "forów",
     "features": {
      "Case": "Gen",
      "Number": "Plur"
     },
     "ipa": {
      "pl-PL": "/ˈfɔruf/"
     }
    },
    {
     "form": "forom",
     "features": {
      "Case": "Dat",
      "Number": "Plur"
     },
     "ipa": {
      "pl-PL": "/ˈfɔrɔm/"
     }
    },
    {
     "form": "forami",
     "features": {
      "Case": "Ins",
      "Number": "Plur"
     },
     "ipa": {
      "pl-PL": "/fɔ.ˈrami/"
     }
    },
    {
     "form": "forach",
     "features": {
      "Case": "Loc",
      "Number": "Plur"
     },
     "ipa": {
      "pl-PL": "/ˈfɔrax/"
     }
    }
   ],
   "senses": [
    {
     "id": "44863ba7-9a23-5814-86b6-0b6f917b1f61",
     "definition": "strona internetowa, na której użytkownicy piszą wiadomości i dyskutują na różne tematy",
     "example": "Znalazłam rozwiązanie tego problemu na forum dla programistów.",
     "cefr": "B1",
     "frames": [
      "forum dla kogoś",
      "forum o czymś"
     ],
     "collocations": [
      "forum internetowe",
      "forum dyskusyjne",
      "użytkownik forum",
      "wpis na forum",
      "pisać na forum",
      "zalogować się na forum",
      "założyć forum"
     ]
    },
    {
     "id": "96e1beac-5e1f-5841-a2a5-a4e5b4e9a5da",
     "definition": "miejsce lub grupa ludzi, wobec której można publicznie przedstawiać i omawiać różne sprawy",
     "example": "Nie lubię mówić o swoich problemach na forum klasy.",
     "cefr": "B2",
     "frames": [
      "forum czegoś",
      "na forum czegoś"
     ],
     "collocations": [
      "na forum publicznym",
      "na forum międzynarodowym",
      "forum dyskusji",
      "forum wymiany poglądów"
     ]
    },
    {
     "id": "d692ecd1-fca1-58a4-9ce2-0aecbe7a05b6",
     "definition": "duże, zorganizowane spotkanie osób, które omawiają ważne sprawy z określonej dziedziny",
     "example": "W przyszłym tygodniu nasza uczelnia organizuje forum młodych naukowców.",
     "cefr": "B2",
     "frames": [
      "forum czegoś"
     ],
     "collocations": [
      "forum ekonomiczne",
      "forum gospodarcze",
      "uczestnik forum",
      "zorganizować forum",
      "wziąć udział w forum"
     ]
    },
    {
     "id": "dcda1524-19bb-5500-a4b8-40dde0fac1f0",
     "definition": "główny plac miasta w starożytnym Rzymie, ośrodek życia publicznego i handlu",
     "example": "Na forum stały świątynie, sądy i pomniki sławnych wodzów.",
     "cefr": "C1",
     "collocations": [
      "forum rzymskie",
      "ruiny forum"
     ],
     "labels": {
      "time": "historical"
     }
    }
   ]
  }
 ]
}
```

### 14. chłopak (labelled sense)

```json
{
 "language": "pl",
 "headword": "chłopak",
 "lexemes": [
  {
   "id": "b8bced83-b3ad-5220-a67f-d983bef6a334",
   "homograph": 1,
   "lemma": "chłopak",
   "pos": "NOUN",
   "kind": "word",
   "grammar": {
    "gender": "Masc",
    "animacy": "Anim",
    "countability": "Count"
   },
   "pronunciations": [
    {
     "variety": "pl-PL",
     "ipa": "/ˈxwɔpak/"
    }
   ],
   "forms": [
    {
     "form": "chłopaka",
     "features": {
      "Case": "Gen,Acc",
      "Number": "Sing"
     }
    },
    {
     "form": "chłopakowi",
     "features": {
      "Case": "Dat",
      "Number": "Sing"
     }
    },
    {
     "form": "chłopakiem",
     "features": {
      "Case": "Ins",
      "Number": "Sing"
     }
    },
    {
     "form": "chłopaku",
     "features": {
      "Case": "Loc,Voc",
      "Number": "Sing"
     }
    },
    {
     "form": "chłopaki",
     "features": {
      "Case": "Nom,Voc",
      "Number": "Plur"
     },
     "note": "w mowie potocznej",
     "frequency": "mainly"
    },
    {
     "form": "chłopacy",
     "features": {
      "Case": "Nom,Voc",
      "Number": "Plur"
     },
     "frequency": "sometimes"
    },
    {
     "form": "chłopaków",
     "features": {
      "Case": "Gen,Acc",
      "Number": "Plur"
     }
    },
    {
     "form": "chłopakom",
     "features": {
      "Case": "Dat",
      "Number": "Plur"
     }
    },
    {
     "form": "chłopakami",
     "features": {
      "Case": "Ins",
      "Number": "Plur"
     }
    },
    {
     "form": "chłopakach",
     "features": {
      "Case": "Loc",
      "Number": "Plur"
     }
    }
   ],
   "senses": [
    {
     "id": "da9bc53b-214e-5cb3-9744-0f0751dd317a",
     "definition": "osoba płci męskiej w wieku dziecięcym lub młodzieńczym",
     "example": "Ten wysoki chłopak w niebieskiej kurtce chodzi ze mną do klasy.",
     "cefr": "A1",
     "collocations": [
      "młody chłopak",
      "przystojny chłopak",
      "nastoletni chłopak",
      "chłopak z sąsiedztwa"
     ],
     "antonyms": [
      {
       "lemma": "dziewczyna",
       "pos": "NOUN"
      }
     ]
    },
    {
     "id": "d70754e0-306b-5a9f-a7f1-4e42a3153558",
     "definition": "mężczyzna, z którym ktoś jest w stałym związku uczuciowym bez ślubu",
     "example": "Moja siostra jedzie na wakacje ze swoim chłopakiem.",
     "cefr": "A1",
     "collocations": [
      "zerwać z chłopakiem",
      "rzucić chłopaka",
      "znaleźć sobie chłopaka",
      "były chłopak",
      "stały chłopak"
     ],
     "antonyms": [
      {
       "lemma": "dziewczyna",
       "pos": "NOUN"
      }
     ]
    },
    {
     "id": "9f4023d7-b09c-539e-8e88-61677e7ed0fc",
     "definition": "dorosły mężczyzna, o którym mówi się z sympatią lub poufałością",
     "example": "Chłopaki z warsztatu naprawią ci samochód do piątku.",
     "cefr": "B1",
     "collocations": [
      "równy chłopak",
      "swój chłopak",
      "porządny chłopak",
      "chłopaki z pracy"
     ],
     "grammar": {
      "number": "Plur",
      "often": [
       "number"
      ]
     },
     "labels": {
      "formality": "informal"
     }
    }
   ],
   "relations": [
    {
     "type": "derived_from",
     "lemma": "chłop",
     "pos": "NOUN"
    },
    {
     "type": "confusable",
     "lemma": "chłopiec",
     "pos": "NOUN",
     "why": "chłopiec to najczęściej małe dziecko płci męskiej; chłopak to zwykle nastolatek lub młody mężczyzna, a także zwykłe określenie partnera, z którym ktoś chodzi"
    }
   ]
  }
 ]
}
```

### 15. nazwisko (figurative sense)

```json
{
 "language": "pl",
 "headword": "nazwisko",
 "lexemes": [
  {
   "id": "77dd973b-fea8-5ce4-bc3f-f6c1c923641c",
   "homograph": 1,
   "lemma": "nazwisko",
   "pos": "NOUN",
   "kind": "word",
   "grammar": {
    "gender": "Neut",
    "countability": "Count"
   },
   "pronunciations": [
    {
     "variety": "pl-PL",
     "ipa": "/na.ˈzviskɔ/"
    }
   ],
   "forms": [
    {
     "form": "nazwiska",
     "features": {
      "Case": "Gen",
      "Number": "Sing"
     }
    },
    {
     "form": "nazwisku",
     "features": {
      "Case": "Dat,Loc",
      "Number": "Sing"
     }
    },
    {
     "form": "nazwiskiem",
     "features": {
      "Case": "Ins",
      "Number": "Sing"
     }
    },
    {
     "form": "nazwiska",
     "features": {
      "Case": "Nom,Acc,Voc",
      "Number": "Plur"
     }
    },
    {
     "form": "nazwisk",
     "features": {
      "Case": "Gen",
      "Number": "Plur"
     }
    }
   ],
   "senses": [
    {
     "id": "e8913dd7-7a0a-5e08-bf8d-6e891d5bae40",
     "definition": "słowo używane obok imienia, zwykle wspólne dla całej rodziny",
     "example": "Proszę wpisać imię i nazwisko drukowanymi literami.",
     "cefr": "A1",
     "frames": [
      "nazwisko po kimś"
     ],
     "collocations": [
      "imię i nazwisko",
      "nazwisko panieńskie",
      "nosić nazwisko",
      "zmienić nazwisko",
      "przyjąć nazwisko męża",
      "podwójne nazwisko",
      "znać z nazwiska",
      "mówić po nazwisku",
      "podać nazwisko",
      "na czyjeś nazwisko"
     ]
    },
    {
     "id": "fea0661e-cce6-5dcf-a557-e0ceb05d8641",
     "definition": "osoba znana i ceniona w swojej dziedzinie",
     "example": "Na festiwal przyjadą w tym roku największe nazwiska światowego kina.",
     "cefr": "B2",
     "collocations": [
      "wielkie nazwisko",
      "znane nazwisko",
      "głośne nazwisko"
     ],
     "labels": {
      "figurative": true
     }
    }
   ],
   "relations": [
    {
     "type": "confusable",
     "lemma": "imię",
     "pos": "NOUN",
     "why": "imię to osobiste miano człowieka, nazwisko to miano rodowe"
    },
    {
     "type": "confusable",
     "lemma": "nazwa",
     "pos": "NOUN",
     "why": "nazwa to określenie rzeczy, miejsca lub organizacji, a nie nazwisko osoby"
    },
    {
     "type": "confusable",
     "lemma": "przezwisko",
     "pos": "NOUN",
     "why": "przezwisko to nieoficjalne określenie osoby, a nie urzędowe nazwisko"
    }
   ]
  }
 ]
}
```

### 16. oglądać (figurative sense)

```json
{
 "language": "pl",
 "headword": "oglądać",
 "lexemes": [
  {
   "id": "6962975f-4712-5904-8544-b773b50eff71",
   "homograph": 1,
   "lemma": "oglądać",
   "pos": "VERB",
   "kind": "word",
   "grammar": {
    "aspect": "Imp"
   },
   "pronunciations": [
    {
     "variety": "pl-PL",
     "ipa": "/ɔ.ˈɡlɔndat͡ɕ/"
    }
   ],
   "forms": [
    {
     "form": "oglądam",
     "features": {
      "Mood": "Ind",
      "Tense": "Pres",
      "Person": "1",
      "Number": "Sing",
      "VerbForm": "Fin"
     }
    },
    {
     "form": "oglądasz",
     "features": {
      "Mood": "Ind",
      "Tense": "Pres",
      "Person": "2",
      "Number": "Sing",
      "VerbForm": "Fin"
     }
    },
    {
     "form": "oglądają",
     "features": {
      "Mood": "Ind",
      "Tense": "Pres",
      "Person": "3",
      "Number": "Plur",
      "VerbForm": "Fin"
     }
    },
    {
     "form": "oglądaliśmy",
     "features": {
      "Mood": "Ind",
      "Tense": "Past",
      "Person": "1",
      "Number": "Plur",
      "Gender": "Masc",
      "VerbForm": "Fin"
     },
     "ipa": {
      "pl-PL": "/ɔɡlɔn.ˈdaliɕmɨ/"
     }
    },
    {
     "form": "oglądałyśmy",
     "features": {
      "Mood": "Ind",
      "Tense": "Past",
      "Person": "1",
      "Number": "Plur",
      "Gender": "Fem",
      "VerbForm": "Fin"
     },
     "ipa": {
      "pl-PL": "/ɔɡlɔn.ˈdawɨɕmɨ/"
     }
    },
    {
     "form": "oglądaliście",
     "features": {
      "Mood": "Ind",
      "Tense": "Past",
      "Person": "2",
      "Number": "Plur",
      "Gender": "Masc",
      "VerbForm": "Fin"
     },
     "ipa": {
      "pl-PL": "/ɔɡlɔn.ˈdaliɕt͡ɕɛ/"
     }
    },
    {
     "form": "oglądałyście",
     "features": {
      "Mood": "Ind",
      "Tense": "Past",
      "Person": "2",
      "Number": "Plur",
      "Gender": "Fem",
      "VerbForm": "Fin"
     },
     "ipa": {
      "pl-PL": "/ɔɡlɔn.ˈdawɨɕt͡ɕɛ/"
     }
    }
   ],
   "senses": [
    {
     "id": "fad28f70-18fe-5ab5-ae98-b36447f6d322",
     "definition": "patrzeć jako widz na to, co dzieje się na ekranie, scenie lub boisku",
     "example": "Wieczorem często oglądamy razem filmy przyrodnicze.",
     "cefr": "A1",
     "frames": [
      "oglądać kogoś",
      "oglądać coś"
     ],
     "collocations": [
      "oglądać telewizję",
      "oglądać film",
      "oglądać serial",
      "oglądać mecz",
      "oglądać wiadomości",
      "oglądać na żywo"
     ],
     "grammar": {
      "valency": "Tr"
     }
    },
    {
     "id": "85b115a1-3da6-5e02-8900-58bf6dd53a01",
     "definition": "patrzeć na coś uważnie, żeby dobrze to poznać lub ocenić",
     "example": "Turyści powoli oglądali stare obrazy w muzeum.",
     "cefr": "A2",
     "frames": [
      "oglądać kogoś",
      "oglądać coś"
     ],
     "collocations": [
      "oglądać zdjęcia",
      "oglądać wystawę",
      "oglądać mieszkanie",
      "oglądać zabytki",
      "oglądać z bliska",
      "oglądać ze wszystkich stron"
     ],
     "grammar": {
      "valency": "Tr"
     }
    },
    {
     "id": "ce1f2fe4-af7d-5bfd-ac91-80e9c84fcf6c",
     "definition": "odwracać głowę, żeby zobaczyć, co jest z tyłu",
     "example": "Szła szybko i co chwilę oglądała się za siebie.",
     "cefr": "B2",
     "frames": [
      "oglądać się na kogoś",
      "oglądać się na coś",
      "oglądać się za kimś",
      "oglądać się za czymś"
     ],
     "collocations": [
      "oglądać się za siebie",
      "oglądać się nerwowo"
     ],
     "grammar": {
      "valency": "Refl",
      "reflexive_meaning": "NotSelf"
     }
    },
    {
     "id": "cdf2e1f0-7ef5-5659-a50a-397d0261d7bb",
     "definition": "widzieć kogoś lub spotykać się z nim",
     "example": "Po tej kłótni nie chcę go więcej oglądać.",
     "cefr": "B2",
     "frames": [
      "oglądać kogoś"
     ],
     "grammar": {
      "valency": "Tr",
      "used_in": [
       {
        "Polarity": "Neg"
       }
      ],
      "mainly": [
       "used_in"
      ]
     }
    },
    {
     "id": "191e555f-5194-5ca8-a1cc-733fd3acb88e",
     "definition": "liczyć na pomoc lub decyzję innych, zamiast działać samemu",
     "example": "Nie oglądaj się na innych, tylko zacznij działać.",
     "cefr": "C1",
     "frames": [
      "oglądać się na kogoś",
      "oglądać się na coś"
     ],
     "collocations": [
      "nie oglądać się na innych"
     ],
     "grammar": {
      "valency": "Refl",
      "used_in": [
       {
        "Polarity": "Neg"
       }
      ],
      "mainly": [
       "used_in"
      ],
      "reflexive_meaning": "NotSelf"
     },
     "labels": {
      "figurative": true
     }
    }
   ],
   "relations": [
    {
     "type": "aspect_partner",
     "lemma": "obejrzeć",
     "pos": "VERB",
     "senses": [
      1,
      2,
      3
     ]
    },
    {
     "type": "confusable",
     "lemma": "patrzeć",
     "pos": "VERB",
     "why": "patrzeć znaczy „kierować wzrok” i łączy się z „na” z biernikiem; oglądać łączy się z dopełnieniem bliższym i znaczy „przyglądać się czemuś lub badać coś wzrokiem”"
    }
   ]
  }
 ]
}
```

### 17. natychmiast (adverb)

```json
{
 "language": "pl",
 "headword": "natychmiast",
 "lexemes": [
  {
   "id": "e5fd1e26-98f3-5580-adfa-4cb63ff4f061",
   "homograph": 1,
   "lemma": "natychmiast",
   "pos": "ADV",
   "kind": "word",
   "grammar": {
    "comparable": false
   },
   "pronunciations": [
    {
     "variety": "pl-PL",
     "ipa": "/na.ˈtɨxmjast/"
    }
   ],
   "senses": [
    {
     "id": "9105e6f8-34ee-5797-9fce-6b095273cbe6",
     "definition": "bez żadnej zwłoki, w tej samej chwili",
     "example": "Jeśli poczujesz dym, natychmiast opuść budynek i wezwij pomoc.",
     "cefr": "A2",
     "frames": [
      "natychmiast po czymś"
     ],
     "collocations": [
      "niemal natychmiast",
      "natychmiast zareagować",
      "natychmiast przerwać",
      "natychmiast wezwać pomoc",
      "natychmiast opuścić",
      "natychmiast zasnąć"
     ]
    }
   ],
   "relations": [
    {
     "type": "confusable",
     "lemma": "natomiast",
     "pos": "CONJ",
     "why": "wygląda i brzmi podobnie, ale natomiast znaczy „zaś, jednak” i łączy dwie przeciwstawione wypowiedzi"
    }
   ]
  }
 ]
}
```

### 18. przykro (adverb)

```json
{
 "language": "pl",
 "headword": "przykro",
 "lexemes": [
  {
   "id": "bf57afe5-5de9-5ff5-866b-5d7a86e92943",
   "homograph": 1,
   "lemma": "przykro",
   "pos": "ADV",
   "kind": "word",
   "grammar": {
    "comparable": true
   },
   "pronunciations": [
    {
     "variety": "pl-PL",
     "ipa": "/ˈpʂɨkrɔ/"
    }
   ],
   "forms": [
    {
     "form": "przykrzej",
     "features": {
      "Degree": "Cmp"
     },
     "ipa": {
      "pl-PL": "/ˈpʂɨkʂɛj/"
     }
    },
    {
     "form": "najprzykrzej",
     "features": {
      "Degree": "Sup"
     },
     "ipa": {
      "pl-PL": "/naj.ˈpʂɨkʂɛj/"
     }
    }
   ],
   "senses": [
    {
     "id": "b221db77-2650-5e6f-937c-20e686dc4728",
     "definition": "używane, aby powiedzieć, że ktoś czuje smutek, żal lub współczucie",
     "example": "Bardzo mi przykro, że nie możesz z nami pojechać.",
     "cefr": "A2",
     "grammar": {
      "position": "Pred",
      "note": "nieosobowe, bez podmiotu; formę czasu teraźniejszego \"jest\" zwykle się pomija"
     },
     "frames": [
      "przykro komuś",
      "przykro komuś, że ...",
      "przykro komuś z powodu czegoś",
      "przykro komuś coś robić"
     ],
     "collocations": [
      "bardzo mi przykro",
      "strasznie mi przykro",
      "niezmiernie mi przykro",
      "robi się przykro",
      "przykro patrzeć",
      "przykro słuchać",
      "przykro to mówić"
     ]
    },
    {
     "id": "40afec8a-7d72-53cd-bd8b-6ac9086bab19",
     "definition": "w sposób niemiły, wywołujący niezadowolenie lub niechęć",
     "example": "Goście byli przykro zaskoczeni wysokością rachunku za kolację.",
     "cefr": "B2",
     "collocations": [
      "przykro zaskoczony",
      "przykro pachnieć"
     ],
     "antonyms": [
      {
       "lemma": "przyjemnie",
       "pos": "ADV"
      },
      {
       "lemma": "miło",
       "pos": "ADV"
      }
     ]
    }
   ],
   "relations": [
    {
     "type": "adverb_of",
     "lemma": "przykry",
     "pos": "ADJ"
    }
   ]
  }
 ]
}
```

### 19. starać się (reflexive verb with an aspect partner)

```json
{
 "language": "pl",
 "headword": "starać się",
 "lexemes": [
  {
   "id": "ab9b467c-96eb-5175-a95d-ee530f0714ee",
   "homograph": 1,
   "lemma": "starać się",
   "pos": "VERB",
   "kind": "multiword",
   "separable": true,
   "components": [
    {
     "text": "starać",
     "lemma": "starać",
     "inflects": "head"
    },
    {
     "text": "się",
     "lemma": "się",
     "inflects": "fixed"
    }
   ],
   "grammar": {
    "aspect": "Imp",
    "valency": "Refl",
    "reflexive": true
   },
   "pronunciations": [
    {
     "variety": "pl-PL",
     "ipa": "/ˈstarat͡ɕ ɕɛ/"
    }
   ],
   "forms": [
    {
     "form": "staram się",
     "features": {
      "Mood": "Ind",
      "Tense": "Pres",
      "Person": "1",
      "Number": "Sing",
      "VerbForm": "Fin"
     }
    },
    {
     "form": "starasz się",
     "features": {
      "Mood": "Ind",
      "Tense": "Pres",
      "Person": "2",
      "Number": "Sing",
      "VerbForm": "Fin"
     }
    },
    {
     "form": "starają się",
     "features": {
      "Mood": "Ind",
      "Tense": "Pres",
      "Person": "3",
      "Number": "Plur",
      "VerbForm": "Fin"
     }
    },
    {
     "form": "staraj się",
     "features": {
      "Mood": "Imp",
      "Person": "2",
      "Number": "Sing",
      "VerbForm": "Fin"
     }
    }
   ],
   "senses": [
    {
     "id": "c783a26c-d647-5df3-b45d-683fe3fdd11b",
     "definition": "wkładać wysiłek w to, żeby coś zrobić lub osiągnąć",
     "example": "Staram się codziennie czytać choć kilka stron po polsku.",
     "cefr": "A2",
     "frames": [
      "starać się coś zrobić",
      "starać się, żeby coś się stało"
     ],
     "collocations": [
      "starać się ze wszystkich sił",
      "starać się z całych sił",
      "usilnie się starać",
      "na próżno się starać"
     ]
    },
    {
     "id": "b20b5776-4d41-5e5e-8fdd-be283895c386",
     "definition": "podejmować działania, żeby coś dostać lub uzyskać",
     "example": "Po studiach będziemy starać się o pracę za granicą.",
     "cefr": "B1",
     "frames": [
      "starać się o coś"
     ],
     "collocations": [
      "starać się o pracę",
      "starać się o wizę",
      "starać się o kredyt",
      "starać się o stypendium",
      "starać się o odszkodowanie",
      "starać się o dziecko"
     ]
    },
    {
     "id": "88ad2de6-0059-5b05-ae5f-2f99501636bb",
     "definition": "okazywać kobiecie zainteresowanie, chcąc zdobyć jej miłość lub się z nią ożenić",
     "example": "Młody nauczyciel od roku starał się o córkę sąsiada.",
     "cefr": "C1",
     "frames": [
      "starać się o kogoś"
     ],
     "collocations": [
      "starać się o rękę"
     ],
     "labels": {
      "time": "dated"
     }
    }
   ],
   "relations": [
    {
     "type": "aspect_partner",
     "lemma": "postarać się",
     "pos": "VERB",
     "senses": [
      1,
      2
     ]
    }
   ]
  }
 ]
}
```

### 20. śmiać się (reflexive verb with an aspect partner)

```json
{
 "language": "pl",
 "headword": "śmiać się",
 "lexemes": [
  {
   "id": "26046048-e9ba-5f8a-9991-67bba54692ec",
   "homograph": 1,
   "lemma": "śmiać się",
   "pos": "VERB",
   "kind": "multiword",
   "separable": true,
   "components": [
    {
     "text": "śmiać",
     "lemma": "śmiać",
     "inflects": "head"
    },
    {
     "text": "się",
     "lemma": "się",
     "inflects": "fixed"
    }
   ],
   "grammar": {
    "aspect": "Imp",
    "valency": "Refl",
    "reflexive": true,
    "irregular": true
   },
   "pronunciations": [
    {
     "variety": "pl-PL",
     "ipa": "/ˈɕmjat͡ɕ ɕɛ/"
    }
   ],
   "forms": [
    {
     "form": "śmieję się",
     "features": {
      "Mood": "Ind",
      "Tense": "Pres",
      "Person": "1",
      "Number": "Sing",
      "VerbForm": "Fin"
     },
     "ipa": {
      "pl-PL": "/ˈɕmjɛjɛ ɕɛ/"
     }
    },
    {
     "form": "śmiejesz się",
     "features": {
      "Mood": "Ind",
      "Tense": "Pres",
      "Person": "2",
      "Number": "Sing",
      "VerbForm": "Fin"
     },
     "ipa": {
      "pl-PL": "/ˈɕmjɛjɛʂ ɕɛ/"
     }
    },
    {
     "form": "śmieje się",
     "features": {
      "Mood": "Ind",
      "Tense": "Pres",
      "Person": "3",
      "Number": "Sing",
      "VerbForm": "Fin"
     },
     "ipa": {
      "pl-PL": "/ˈɕmjɛjɛ ɕɛ/"
     }
    },
    {
     "form": "śmiejemy się",
     "features": {
      "Mood": "Ind",
      "Tense": "Pres",
      "Person": "1",
      "Number": "Plur",
      "VerbForm": "Fin"
     },
     "ipa": {
      "pl-PL": "/ɕmjɛ.ˈjɛmɨ ɕɛ/"
     }
    },
    {
     "form": "śmiejecie się",
     "features": {
      "Mood": "Ind",
      "Tense": "Pres",
      "Person": "2",
      "Number": "Plur",
      "VerbForm": "Fin"
     },
     "ipa": {
      "pl-PL": "/ɕmjɛ.ˈjɛt͡ɕɛ ɕɛ/"
     }
    },
    {
     "form": "śmieją się",
     "features": {
      "Mood": "Ind",
      "Tense": "Pres",
      "Person": "3",
      "Number": "Plur",
      "VerbForm": "Fin"
     },
     "ipa": {
      "pl-PL": "/ˈɕmjɛjɔ̃ ɕɛ/"
     }
    },
    {
     "form": "śmiej się",
     "features": {
      "Mood": "Imp",
      "Person": "2",
      "Number": "Sing",
      "VerbForm": "Fin"
     },
     "ipa": {
      "pl-PL": "/ˈɕmjɛj ɕɛ/"
     }
    },
    {
     "form": "śmiał się",
     "features": {
      "Mood": "Ind",
      "Tense": "Past",
      "Person": "3",
      "Number": "Sing",
      "Gender": "Masc",
      "VerbForm": "Fin"
     },
     "ipa": {
      "pl-PL": "/ˈɕmjaw ɕɛ/"
     }
    },
    {
     "form": "śmiała się",
     "features": {
      "Mood": "Ind",
      "Tense": "Past",
      "Person": "3",
      "Number": "Sing",
      "Gender": "Fem",
      "VerbForm": "Fin"
     },
     "ipa": {
      "pl-PL": "/ˈɕmjawa ɕɛ/"
     }
    },
    {
     "form": "śmiali się",
     "features": {
      "Mood": "Ind",
      "Tense": "Past",
      "Person": "3",
      "Number": "Plur",
      "Gender": "Vir",
      "VerbForm": "Fin"
     },
     "ipa": {
      "pl-PL": "/ˈɕmjali ɕɛ/"
     }
    },
    {
     "form": "śmieli się",
     "features": {
      "Mood": "Ind",
      "Tense": "Past",
      "Person": "3",
      "Number": "Plur",
      "Gender": "Vir",
      "VerbForm": "Fin"
     },
     "ipa": {
      "pl-PL": "/ˈɕmjɛli ɕɛ/"
     },
     "frequency": "sometimes"
    },
    {
     "form": "śmiejąc się",
     "features": {
      "VerbForm": "Conv",
      "Tense": "Pres"
     },
     "ipa": {
      "pl-PL": "/ˈɕmjɛjɔnt͡s ɕɛ/"
     }
    }
   ],
   "senses": [
    {
     "id": "c8fae60b-180a-5e54-a502-9607b3eef2a1",
     "definition": "okazywać wesołość wyrazem twarzy i krótkimi, powtarzającymi się dźwiękami",
     "example": "Dzieci głośno śmiały się z żartów klauna.",
     "cefr": "A1",
     "frames": [
      "śmiać się z czegoś",
      "śmiać się do kogoś"
     ],
     "collocations": [
      "śmiać się do łez",
      "śmiać się do rozpuku",
      "śmiać się w głos",
      "śmiać się na całe gardło",
      "śmiać się pod nosem",
      "śmiać się przez łzy",
      "śmiać się głośno",
      "śmiać się serdecznie"
     ]
    },
    {
     "id": "92e6a5f1-3723-5b5d-a91d-494e28a6f37b",
     "definition": "traktować kogoś lub coś jako powód do kpin",
     "example": "Nie śmiej się ze mnie, dopiero uczę się pływać.",
     "cefr": "A2",
     "frames": [
      "śmiać się z kogoś",
      "śmiać się z czegoś"
     ],
     "collocations": [
      "śmiać się w kułak",
      "śmiać się w twarz",
      "śmiać się za plecami"
     ]
    }
   ],
   "relations": [
    {
     "type": "aspect_partner",
     "lemma": "zaśmiać się",
     "pos": "VERB",
     "senses": [
      1
     ]
    },
    {
     "type": "aspect_partner",
     "lemma": "roześmiać się",
     "pos": "VERB",
     "senses": [
      1
     ]
    },
    {
     "type": "confusable",
     "lemma": "śmieć",
     "pos": "VERB",
     "why": "śmieć znaczy „mieć odwagę”; jego formy czasu przeszłego (śmiał, śmiała, śmieli) wyglądają tak samo, ale występują bez się"
    }
   ]
  }
 ]
}
```
