# Example entries for Swedish: review

These are entries of a learner's dictionary of Swedish, written by a model. The best four or five will be
shown to the writing model as examples of the house style, so an error left in one is copied into
thousands of entries. Review each candidate strictly.

For each candidate, check:

1. **Facts.** Is anything wrong: a meaning, a gender, a plural or another form, a transcription, a frame,
   a label, a region, a level that is off by more than one step?
2. **The sense list.** Would a monolingual learner's dictionary of Swedish number exactly these senses?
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

Everything a reader of the entry reads is in Swedish: the definition and the example, and as much every "note", every "context" of a pronunciation, every "why" of a relation and the "words" of said_of. The remarks of that kind quoted in this prompt are quoted in English so that you can read them; write yours in Swedish, with the terms a school grammar or a dictionary of Swedish uses, and cite a word or a form of the language as it is written. Only "reject" is in English, since no reader sees it.

If the headword is not a lemma of the language at all (a word of another language, an inflected form, a misspelling, or a spelling only older books use for a word written differently today), return an empty lexemes list and a one-line "reject" in English saying why, naming the lemma if there is one ("inflected form of festlich", "pre-reform spelling of dass"). An old word is not a reject: a word that readers of older books still meet is a lemma, written with its time label (dated or archaic). An abbreviation offered without its points (etc for etc., zb for z. B.) is a reject that names how it is written ("abbreviation, written etc."), and so is one met only in tables, in dictionaries or in one trade. One offered in small letters is written, with its capitals in the lemma (usa is USA, tv is TV). A headword written in capitals that is an abbreviation gets the abbreviation's lexemes only: the word of the same letters in small letters (us beside US, it beside IT) has a headword of its own.

# Spellings

Swedish spelling was reformed in 1906: hvad, af, godt and rödt are pre-reform spellings of vad, av, gott and rött. A loanword that is written in two ways today (mejl and mail, tejp and tape, sajt and site) gives both spellings, the one Svenska Akademiens ordlista heads the word under first. Give "spellings" whenever the lemma is written more than one way: every current spelling with the varieties that use it ("colour" en-GB, en-AU, en-IN and "color" en-US), a spelling only older books use with "pre_reform": true, and a spelling a reform introduced that stands beside the traditional one, both in use, with "reformed": true. The other spellings are never written as entries of their own, so list them all; a lemma written one way has no "spellings". When two spellings are said differently (Spanish "período" and "periodo"), each reading names its "spelling", and a sense that only some of the spellings have lists them under "spellings". A spelling says how far the word is written so only where that is worth knowing: "frequency": "mainly" on the one the word is mostly written in when the other is met too (a name mostly written with a capital and sometimes without lists both, the capital one with "frequency": "mainly"), "frequency": "often" on one met often but not mostly. One spelling of a word carries it at most. When it holds in one sense only (earth, mostly Earth for the planet), that sense lists both spellings under "spellings" and the other senses list the ones they are written in.

When the request has a line "Covered:", the headword is already listed as a spelling of the lexemes named there, and they are written. Do not write them again: return only lexemes of this spelling that are other words (English "tire", to make someone tired, when "tire" is covered as a spelling of the noun "tyre"), and if there are none, reject with "spelling of" and the lemma. For spellings and forms the varieties of Swedish are only these: sv-SE; where a sense is used is said under Regions, which reach further.

# Pronunciation

Broad IPA, as the dictionaries of the language print it and with the conventions given below, for each of these varieties and no other: sv-SE; between slashes, with a primary stress mark ˈ on every word including monosyllables, and a dot at every syllable boundary, also before a stress mark inside the word (/ə.ˈlaʊ/, not /əˈlaʊ/). When a variety says the word in more than one way, give the most common first; a reading after the first may carry a "note": less_common, older or newer (said mainly by older or younger speakers), careful or casual, regional (in part of the variety only), disputed (considered wrong by some). Give a note only when you are sure of it. Where you know what decides between the ways, say it in "context": one short clause in Swedish, at most 80 characters, on every reading it holds for, the first included. It names what follows the word (in an English entry "before a vowel sound", "before a consonant sound"), which use of the word it is when the uses are not lexemes of their own ("counting, with nothing after it"), or the part of the variety where a regional reading is said ("north of England"). A word that is said weakly in running speech (English "and", "of", "can", "the") gives its full form first, as it is said alone or under stress, and then its weak form with a context that says so (in an English entry "weak form, usual in running speech"); a weak form is the one transcription without a stress mark. Where what decides is the sound that follows the word, or that the form is weak, state it in code as well, on the same reading and beside its context, for a program to read: "before": "Vowel" on a reading said before a vowel sound, "Cons" on one said before a consonant sound, "Pause" on one said when nothing follows the word in its phrase; "weak": true on a weak form (French "six": /ˈsis/ with before Pause, /ˈsi/ with before Cons, /ˈsiz/ with before Vowel; "grand": /ˈɡʁɑ̃/ and, with before Vowel, /ˈɡʁɑ̃t/; English "the": /ˈðiː/, then /ðə/ with weak and before Cons, /ði/ with weak and before Vowel). A note says how common a reading is; a context says when it is the one said. Leave the context out where nothing decides, and where you are not sure what does. Use only these symbols:
sv-SE: consonants p b t d k ɡ f v s ɕ ɧ h m n ŋ l r j ʈ ɖ ɳ ʂ ɭ; vowels iː ɪ yː ʏ eː ɛː ɛ øː œː œ æː æ ʉː ɵ uː ʊ oː ɔ ɑː a; marks ˈ ˌ . ː. Central Standard Swedish. A stressed syllable has a long vowel or a short vowel and a long consonant: mark the long vowel with ː and write the consonant after a short vowel once, without a length mark (tak is /ˈtɑːk/, tack is /ˈtak/, flicka is /ˈflɪ.ka/). Written r with a following t, d, n, s or l is one sound (kort is /ˈkɔʈ/, bord is /ˈbuːɖ/, barn is /ˈbɑːɳ/, kors is /ˈkɔʂ/, Karl is /ˈkɑːɭ/). It takes in every such consonant of a cluster (först is /ˈfœʂʈ/, störst is /ˈstœʂʈ/). The sj sound is ɧ (sju, skjorta, station, choklad) and the tj sound is ɕ (tjugo, kjol, köpa). Before r, ä is æː or æ and ö is œː or œ (här is /ˈhæːr/, dörr is /ˈdœr/); elsewhere long ä is ɛː, short ä and short e are ɛ, long ö is øː and short ö is œ. Short u is ɵ and long u is ʉː; written o is uː, ʊ, oː or ɔ as the word has it (bok is /ˈbuːk/, son is /ˈsoːn/, kort is /ˈkɔʈ/). An unstressed e is ɛ (boken is /ˈbuː.kɛn/). A compound has its main stress on its first part and ˌ on its last (sjukhus is /ˈɧʉːk.ˌhʉːs/). The word accent is not written here: it is the reading's "accent".
Swedish has two word accents, which neither the spelling nor the transcription shows, so the pronunciation of a word of two or more syllables also carries "accent", as Svensk ordbok marks it: 2 for the grave accent (flicka, gata, tala, komma, tomten the gnome, anden the spirit, and nearly every compound: sjukhus) and 1 for the acute accent (boken, vatten, fönster, cykel, tomten the plot, anden the duck, and a word stressed after its first syllable: betala, banan, student). A word of one syllable has none. Leave it out when you are not sure.

# Grammar and forms

Grammar: only what the language needs, and only these keys, with these values: gender (Masc, Fem, Neut; Com for a noun that is masculine for a man and feminine for a woman without changing its form: el/la estudiante, колега, and for an adjective, a determiner or a pronoun that has one form for both genders: Spanish "inteligente", Portuguese "feliz"), number (Sing or Plur, only for a noun used in one number), countability (Count, Mass, Both), valency (Tr for a verb with a direct object, Intr for one without, also when its object takes a preposition or the dative: German "helfen", Portuguese "lidar com"; Both, Refl, Impers), irregular (true/false), conjugation (1, 2, 3 by the infinitive ending in the language's own order, and 4 where the language counts four; German and Dutch: strong, weak, mixed), auxiliary (have, be; both for a verb that takes one in some senses and the other in others, each sense then giving its own: Italian "ho iniziato a leggere", "la lezione è iniziata"), be_with (Direction, on a verb of movement whose auxiliary is both because it takes "be" when where it goes is said and "have" otherwise: Dutch "ik heb gelopen", "ik ben naar huis gelopen"), separable and separable_prefix, reflexive, declension (1-4, weak, strong, mixed, adjectival), plural_class (German: -e, -¨e, -en, -n, -er, -¨er, -s, -nen, -¨ for an umlaut alone (Vater, Väter), or - for no change), aspect (Imp, Perf; Both for a verb whose one set of forms serves as imperfective and as perfective), aspect_also (Imp or Perf: the aspect a verb is sometimes also used in beside its "aspect", where it is not plainly Both: Russian "обещать" is aspect Imp, aspect_also Perf), animacy (Anim, Inan, and in Polish Hum for a masculine noun for a man; in a sense's grammar where one sense of a noun differs from the word), after_number (Sing for a noun of measure, time or money that stays in the singular after a number: Dutch "twee jaar", "tien euro", German "fünf Euro"), invariable, position (Attr for an adjective used joined to a noun and not after a verb such as "be", on whichever side of the noun Swedish puts it, and for a noun used before another noun like one; Pred for a word used only after such a verb), comparable, article (for a noun or a name, only where a learner could not tell: Def when it is used with the definite article, "the Hague", "der Sudan", "la Mafia"; Ind with the indefinite one, "a must"; No without one, "Malta", "Twitter"), agreement (the number of the verb a noun takes where its form does not show it: Sing for "news" and "obstetrics", Plur for "police", Both for "the team is" beside "the team are"), placement (for a modifier in a language that lets it stand on either side of its noun: Pre before the noun, Post after it), used_in (the form or the kind of sentence the word is met in, each as the features a form would carry: Voice Pass for a verb met in the passive, Polarity Neg for a word of negative sentences, Mood Int for one of questions, Mood Imp for one said as an order, Person 3 for a verb of the third person only, VerbForm Part or Inf, Aspect Prog; several items are alternatives), gender_also (a list of the genders a noun is also used with beside its "gender": German "der Zigarillo", also "das Zigarillo", is gender Masc, gender_also ["Neut"]), loan (the ISO 639 code of the language a word was taken from, only where speakers still feel it to be that language's word and a learner's dictionary says so: Spanish "cosplay" has loan "en"; never the etymology of a word long at home), trademark (Yes for a word that is a trademark, Orig for one that began as one and is an ordinary word now), italics (true for a word printed in italics in careful text, as a foreign word is; the lexeme's only, never a sense's), respelling (the lexeme's only: the changes of spelling the forms make by the rules of Swedish spelling, each once, as "change" (the letters of the headword), "to" (what they become), then "before" with the letters an ending begins with that bring it about, or "when": "silent" before an ending that is not sounded, "stressed" where the stress falls on that syllable; "optional": true where both spellings are right; and "examples", one or two forms that show it: Spanish "tocar" has {"change": "c", "to": "qu", "before": ["e"], "examples": ["toqué"]}, French "céder" {"change": "é", "to": "è", "when": "silent", "examples": ["je cède"]}, English "excel" {"change": "l", "to": "ll", "examples": ["excelled"]}), sentence_place (where in its sentence or clause the word stands: ["Start"], ["End"], or both as alternatives), parenthetical (true for a word set off by commas from the rest of its sentence), copula (Spanish and Portuguese only: ser or estar, for an adjective or a phrase that stands after one of them), not_used_in (the form or the kind of sentence the word is not used in, written as used_in is: English "know" has [{"Aspect": "Prog"}], "consist of" [{"Voice": "Pass"}]; with "mainly" where it is "not usually"), reflexive_meaning (for a verb used with a reflexive pronoun, what the pronoun means: Self when the subject acts on itself, Each for each other, Change when something changes or happens by itself with no one doing it to it (French "s'ouvrir", Spanish "enfadarse"), Fixed when the pronoun belongs to the verb and has no meaning of its own (French "se souvenir"), Passive for the passive with se or si), gender_fixed (true for a noun for a person or an animal that keeps its one gender whether it is said of a male or a female: French "un génie", Italian "una vecchia volpe"), collective (true for a collective noun), address (true for a word used to address someone), title (true for a word used as a title before a name), stands_alone (true for a word or phrase used alone as a whole sentence, a reply or an exclamation), proverb (true for a proverb or saying), defective (true for a verb that lacks some of its forms), num_type (Card, Ord, Frac or Mult, for a number word), also_as (the other parts of speech the word is also used as without being another lexeme: an adjective mostly used as an adverb has "also_as": ["ADV"], "mainly": ["also_as"]), object_case (German and Turkish only: Acc, Dat or Gen, and in Turkish also Abl, Ins or Loc, the case of the object a verb, an adjective or an adposition takes where it is not the accusative of a plain transitive verb: German "beitreten" Dat, "kundig" Gen; Turkish "korkmak" Abl, "başlamak" Dat), reflexive_case (German only: Dat where the verb's reflexive pronoun is in the dative, "sich etwas ausrechnen"; Acc is left out), mood_after (Sub or Ind, the mood of the verb in the clause that follows the word: French "bien que" Sub), beside (what stands next to the word, where a frame of the sense does not show it: a list of items, each with "side" (Before when the word stands before it, After when the word stands after it, With when they are used together in no fixed order), then "kinds" (what stands there, as alternatives: a part of speech NOUN, ADJ, ADV, VERB, NUM, PRON, PROPN or ADP, or Inf for an infinitive, Part for a past participle, Ger for an -ing form or gerund, Comp, Sup, Poss for a possessive, Neg for a negative word, Clause, Bare for a noun without an article, Plur or Sing for a noun in that number) or "words" (the words of Swedish that stand there), and "level" (mainly, often or sometimes) where it does not always hold: English "rabidly" has [{"side": "Before", "kinds": ["ADJ"], "level": "mainly"}], Spanish "a lo largo" has [{"side": "Before", "words": ["de"]}]), said_of (who or what the word is said of: a list of items, each with "role" (Subject or Object for a verb's subject or object; left out for what an adjective describes or a noun names), then "kinds" (Person, Man, Woman, Child, Animal, Plant, Thing, Place, Group) or, where no kind fits, "words" in Swedish (in an English entry "fruit", "clothes"), and "level" as in beside: a verb whose subject is usually a thing has [{"role": "Subject", "kinds": ["Thing"], "level": "mainly"}], an adjective said of fruit has [{"words": ["fruit"]}]), read (only on an abbreviation, how it is said aloud: Full, Letters or Word), mainly, often, sometimes, and note for anything else, in one short clause in Swedish; two things a note says are divided by "; ". Where one variety differs from the rest, put only the difference under "by_variety" (German "E-Mail": gender Fem, by_variety de-AT and de-CH: gender Neut). What holds for one sense only goes in that sense's own "grammar", not the lexeme's: an adjective that is used only joined to a noun in one of its senses has position Attr on that sense. A sense's grammar may carry a short note too.

A value of countability, valency, position, number or comparable says how the word is ordinarily used, which is what a learner's dictionary of Swedish means when it prints one: not a law without exception. A noun is Mass although a specialist can count kinds of it; a verb is Tr although its object can be left unsaid. Give the value such a dictionary prints, and leave out the one you are not sure of. Name the key under "mainly" as well only when the other use is common enough that a learner meets it in ordinary text: an adjective that mostly stands with a noun but is often used after a verb too has "position": "Attr", "mainly": ["position"]; a noun that is uncountable but often counted when kinds of it are meant (soap, two soaps) has "countability": "Mass", "mainly": ["countability"]; a noun mostly but not always met in the plural has "number": "Plur", "mainly": ["number"]. The keys article, agreement, placement and used_in take "mainly" the same way: a verb usually met in the passive has "used_in": [{"Voice": "Pass"}], "mainly": ["used_in"]. Name the key under "often" instead when the value holds for many uses but not for most: a noun often met in the plural has "number": "Plur", "often": ["number"]; a verb that is often passive has "used_in": [{"Voice": "Pass"}], "often": ["used_in"]; a noun often used before another noun has "position": "Attr", "often": ["position"]. Name it under "sometimes" when the value holds for some uses, fewer than often: a verb also used with a reflexive pronoun has "reflexive": true, "sometimes": ["reflexive"]; a noun sometimes met with "a" has "article": "Ind", "sometimes": ["article"]. reflexive, italics, sentence_place, parenthetical, copula, not_used_in, reflexive_meaning, gender_fixed, address, title, stands_alone, also_as, object_case, mood_after and invariable take the three the same way ("often used reflexively" is "reflexive": true, "often": ["reflexive"]; "usually at the start of a sentence" is "sentence_place": ["Start"], "mainly": ["sentence_place"]). A key stands under one of the three at most. A verb used both ways about equally has valency Both. comparable false is for an adjective that is not ordinarily compared (wooden, daily). A "note" is for what no key can say. It never says what a key says: not "usually before an adjective", "always followed by de", "usually with a possessive" (beside); not "said of fruit", "the subject is usually a thing" (said_of); not "the pronoun means each other", "the pronoun marks a change of state" (reflexive_meaning); not "not used in the progressive" (not_used_in); not "masculine also when said of a woman" (gender_fixed); not "collective noun", "ordinal number", "a proverb", "used as a form of address", "used as a title", "mostly used as an adverb", "takes a dative object", "followed by the subjunctive" (collective, num_type, proverb, address, title, also_as, object_case, mood_after); not where or in what register the word is used ("mainly British", "informal", "often humorous": the sense's regions and labels say that); not a shorter form or what the word is short for (a relation, below); not "usually with the", "used without an article", "often passive", "usually in negative sentences", "takes a singular verb", "placed after the noun", "often used before another noun", "often in the plural" (those are article, used_in, agreement, placement, position and number, with "mainly" or "often"); not "pronominal" or the verb with its pronoun where valency is Refl; not the case or the mood a frame shows; not "also written with a capital letter", which is a second spelling under "spellings" (and under the sense's own "spellings" when only that sense is written so), nor "usually" or "often written with a capital letter", which is that spelling with "frequency"; not the phrase a word lives in ("only in the phrase", "mostly in"), which is an only_in or a mainly_in relation; not "conjugated like", which is inflects_like; not "declined like an adjective" where declension is adjectival; not "also neuter" (gender_also), "English loanword" (loan), "a trademark" (trademark), "often written in italics" (italics), "c becomes qu before e" or "doubles the l" (respelling), "usually at the start of a sentence" (sentence_place), "set off by commas" (parenthetical), "usually with estar" (copula) or "also used reflexively" (reflexive with sometimes); and not "also" or "sometimes" before anything a key says, which is that key with "sometimes". What a note does say, it says as usual where it is usual ("usually", "mostly", "often"), and as a rule without exception only where there is none.

Forms: Nouns: the definite singular, the indefinite plural and the definite plural, each with its Number and with Definite=Def or Definite=Ind (bil: bilen, bilar, bilarna; hus: huset, hus, husen; äpple: äpplet, äpplen, äpplena; lärare: läraren, lärare, lärarna), with gender in grammar; a noun with no plural gives the definite singular alone, and no declension number is given. Verbs: the present with Tense=Pres, the preterite with Tense=Past, the supine with VerbForm=Sup and the imperative with Mood=Imp, each with that one feature and no other (tala: talar, talade, talat, tala; köpa: köper, köpte, köpt, köp; bo: bor, bodde, bott, bo; skriva: skriver, skrev, skrivit, skriv), and the past participle in its en form where the verb has one, with VerbForm=Part and Tense=Past (skriven, köpt; its ett form and its form in -a follow by rule), with conjugation in grammar: 1 (-ar, -ade, -at), 2 (-er, -de or -te, -t), 3 (-r, -dde, -tt) or strong, and irregular true for a verb that follows none of them (vara, ha, veta, kunna). A verb in -s gives the same forms (hoppas: hoppas, hoppades, hoppats). Adjectives: the ett form with Gender=Neut alone, and the form in -a twice, once with Number=Plur and once with Definite=Def, since it is both (stor: stort, stora, stora; ny: nytt, nya, nya; liten: litet, små with Number=Plur, lilla with Definite=Def), and the comparative and superlative where they are not made with -are and -ast (stor: större, störst; gammal: äldre, äldst; bra: bättre, bäst). The form in -e said of a man (store, gamle) and the definite superlative (största) follow by rule and are not listed. An adjective that never changes (bra, extra, gratis) has invariable true and lists no ett form or plural. Pronouns and determiners: every form (den: det, de, dem, dess; min: mitt, mina). List the forms this names even where they are regular, and beyond them only a form a learner could not build by rule; every other form is generated later from the grammar. A form a learner would say wrong from the headword, because its stress or one of its sounds changes and the spelling does not show it, is such a form even when it is regular: list it with its sound, and do not say it in a note. The note never names a form and never says what the forms are: where you would write "feminine decoradora", "plural regímenes" or "same form in the plural", list that form here with its features instead (the unchanged plural is the headword again, with Number=Plur); where the word has two forms for one place, list both and give each a "frequency" (mainly, often or sometimes) saying how usual it is: a plural that is usually "Zaghawa" and sometimes "Zaghawas" is both forms, the first with "frequency": "mainly", the second with "sometimes"; that an adjective has one form for both genders is gender Com, and that a noun is mostly met in one number is number with mainly. Features use Universal Dependencies names and values only (Number=Plur, Case=Gen, Tense=Past, Person=3, VerbForm=Part, Mood=Sub, Definite=Def, Aspect=Hab), and beside them only the values the forms rule of the language names (Gender=Vir and Nvir, Case=Loc2, Variant=Short, PrepCase=Pre and Npr, Degree=Dim), and three that any language may need: Style on a form that belongs to another register than the word itself (Coll for a colloquial form, Form for a bookish or official one, Arch for a dated one, Vrnc for a dialect form, Nstd for one the standard rejects: Polish "se" beside "sobie" Style=Coll, Russian "ехай" beside "поезжай" Style=Nstd), Before on a form chosen by how the next word begins (Vowel, Cons, or Impure for the Italian start that takes lo; several joined by a comma: French "bel" and "cet" Before=Vowel, Italian "quel" Before=Cons and "quegli" Before=Vowel,Impure, English "an" Before=Vowel), and Placement=Pre on a form the word takes only directly before its noun (Spanish "gran", "buen", "primer"), none of the three said in a note; a form that fills several cells joins the values of one feature with a comma (VerbForm=Fin,Part; Person=1,3), and is listed once for each when two features differ at once. A form used only in one construction says so in a short "note" in Swedish (Spanish "electo": solo en la pasiva). A form used only in some varieties lists them ("learnt" en-GB). A form that belongs to only some senses lists their numbers, counting from 1 ("brethren" for the religious sense of "brother"). A listed form carries its own ipa, since vowel length and quality change between the forms of a word (god /ˈɡuːd/, gott /ˈɡɔt/; skriva /ˈskriː.va/, skrev /ˈskreːv/); it carries no accent.

# Senses

Senses in descending frequency of use. Only senses a reader meets in books and ordinary text; no technical, dialectal or obsolete senses unless the headword is itself rare. Two senses are separate only when a monolingual learner's dictionary of Swedish would number them separately. Most words have one or two senses; give more only for a word that is truly polysemous. Do not split shades of one meaning, and do not make senses out of subject areas or facts about the thing ("potato" as a plant, a food and a crop is one sense). A use that every word of its kind has is not a sense (a drink as one glass of it), and neither is a meaning the word has only inside one idiom. A difference of construction alone is not a sense either: it is a frame, and a construction used in part of the language only is said in the sense's grammar note (Spanish "participar de algo" beside "participar en algo"). A reflexive or impersonal use with a meaning of its own is a sense, with its valency in that sense's grammar and, when the pronoun does not mean "oneself", a note saying what it does (each other, by accident). Include a common figurative sense ("a climate of fear"). Give only senses the Swedish word has: a meaning that only its English equivalent has does not belong here.

Definition. In Swedish, 6 to 15 words, plain words a learner knows, a phrase not a sentence, in the style of a learner's dictionary. The headword and words of its family must not appear in it, except the name of the country in the definition of its people and language ("French": of France). It holds for every use of the sense and says no more than the word means: do not narrow it to the typical case (a judge decides disputes of every kind, not only guilt; a message need not be short). No example inside it, no list of instances ("such as China and Japan"), no synonym added at the end, and no formula such as "the act of", "the state of being", "relating to" or "characteristic of". A verb is defined as a verb, a noun as a noun, an adjective by an adjective phrase and not by a clause ("so that ..."). A word with no meaning to paraphrase (an interjection, a particle, a conjunction) is defined by what it is used for, opening as the learner's dictionaries of Swedish open such a definition (English "used to ..."). A remark on grammar, position or field ("before an adjective", "at the start of a sentence", "in boxing") is not part of a definition: it is a frame, a note in the sense's grammar, or a domain label.

Example. One sentence in Swedish of 6 to 14 words, natural, no proper names, no stereotype of a people or a group, never a question with its answer, that shows this sense and its frame if it has one. An interjection stands inside its sentence, set off by a comma, not as a sentence of its own. Vary the examples: not always the past tense, not always a third-person subject, not always starting with an article.

Frames. How the word is built into a sentence in this sense: the preposition, the case or the kind of complement it takes, printed as a learner's dictionary prints it, the word with its open places. In Swedish a person is ngn and a thing is ngt (ngns for a possessive), as Swedish dictionaries write them; an infinitive is "att + inf", a clause "att ..."; any other kind of word is named after a plus sign (+ adj, + adv): "tycka om ngn/ngt", "vänta på ngn/ngt", "be ngn om ngt", "lova att + inf", "vara rädd för ngn/ngt". Every frame has at least one open place, and an open place is written in no other way: a frame teaches grammar, not a choice of words. One frame is one pattern, because a program reads it to find the word's use in a text: two prepositions are two frames ("decision on sth", "decision about sth"), with no slash between two words and no brackets; a slash stands only between two open places of one position (sb/sth). At most five; leave out when the sense has none.

Collocations. The words this sense is most often said with: the verbs a noun is said with, its usual adjectives, the adverbs of a verb or an adjective, the nouns a verb or an adjective is mostly said of, the preposition of a set phrase ("fatta ett beslut", "kraftigt regn", "sova djupt", "ta en dusch", "ha rätt"). First the ones a learner could not guess and would get wrong from another language, then the other common ones; a set phrase or an idiom a learner needs with this sense stands here too. Each is written as it is said, in its dictionary form, with the headword in it, with no open place, no slash and no brackets: when what is worth learning is the partner word, leave out the places that word opens. As many as are really common, at most ten: the main sense of a common noun or verb usually has four to eight, a rarer sense or a rare word one or two, or none. A phrase that is not complete without what follows it is a frame, written with its open place, and not a collocation: "in favour of sth", never "in favour of". A collocation stands under the sense whose meaning it has: an idiom that means something the definition of no sense explains is left out. Not a collocation: a word that goes with nearly every word of its kind (big, good, new, very, to have, to be), the word with only an article and a preposition of place or time before it ("in the kitchen", "on Monday"), and a phrase that takes the word's place and is an entry of its own ("instead of" under "instead").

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
Regions. A sense used only or mainly in part of the Swedish-speaking world lists where, each with "variety" and "extent". A variety is the language with a country (sv-SE, sv-FI). The extent is "only" when the sense is not used elsewhere and "mainly" when it is used everywhere but chiefly there ("lead", a dog's strap: en-GB only). Give "only" when you are sure the rest of the language does not use the sense, otherwise "mainly", and name the area rather than two or three of its countries when the sense is used across it. A region says where the word is used, not where the thing is found: the name of an office or a district that one country has carries no region. Leave regions out for what the whole language uses, and never put a region in a definition. When a word is neutral in one variety and offensive or vulgar in another, those are separate senses, each with its regions and labels.

Antonyms. For a sense with a true opposite, the opposite's lemma and part of speech (allow and forbid, aware and unaware). A word that only contrasts with the sense is not its opposite (hill and valley, write and read, perhaps and definitely): leave it out. No synonyms.

A noun's gender is Com for an en word (utrum: en bil, en flicka) and Neut for an ett word (neutrum: ett hus); Masc and Fem are not used. A verb with a stressed particle (tycka om, hälsa på, komma ihåg, känna igen) is an entry of its own, kind multiword with separable true, and not a sense of the plain verb. A verb always said with sig (bete sig, skynda sig, gifta sig) has reflexive true and shows sig in its frames. A verb in -s that has no plain verb beside it, or a meaning of its own, is a lemma (hoppas, andas, finnas, trivas, lyckas, minnas, träffas, ses), with a relation reciprocal_of or passive_of to the plain verb where it has that meaning (träffas reciprocal_of träffa; finnas passive_of finna) and none where there is no such verb (hoppas); the passive in -s that every transitive verb makes (skrivas, byggas) is not a lemma. A compound lists its components, the first with its linking letter (arbetsdag: arbets and dag; kvinnoläkare: kvinno and läkare). A word or sense of the Swedish of Finland (kiva, rådda) has the region sv-FI.

# Relations

Relations point from this lexeme to the word it is made from or is confused with, each as type, lemma and part of speech; the reverse links are filled in later, so the base word does not list its derivatives. Types: diminutive_of (хлопчик of хлопець), augmentative_of, endearing_of (сонечко of сонце), feminine_of (actress of actor), agent_noun_of (teacher of teach), verbal_noun_of (читання of читати), abstract_noun_of (kindness of kind), adjective_of (urban of city), adverb_of (quickly of quick), derived_from (any other derivation), aspect_partner (зробити of робити), causative_of, passive_of, reciprocal_of and reflexive_of (a verb made from another by a voice suffix, where the dictionaries of Swedish head it on its own: Turkish "yaptırmak" causative_of "yapmak", "görüşmek" reciprocal_of "görmek"; Swedish "träffas" reciprocal_of "träffa"), confusable (a different word learners mix it up with, with "why" in Swedish, which tells the two apart in plain words of Swedish and never by a translation into another language), and form_of, only for a form of a pronoun, a determiner or an auxiliary that is a headword of its own: it names the base word, with "features" saying which form this is in the values the form would carry among the base word's forms ("them": form_of "they", {"Case": "Acc", "Number": "Plur", "Person": "3"}; "sont": form_of "être", {"Mood": "Ind", "Tense": "Pres", "Number": "Plur", "Person": "3", "VerbForm": "Fin"}). Three types point elsewhere. only_in and mainly_in point from a word that lives in a phrase to that phrase, written as it would be a headword and with the part of speech the phrase has as a whole: a word met in one phrase and nowhere else has only_in (German "Garaus": only_in "den Garaus machen", VERB), one met mostly there has mainly_in (French "çà": mainly_in "çà et là", ADV), and a word that lives in two phrases has one relation for each. Name the phrase whether or not you know it to be a headword; it is written if it is not. inflects_like points from a verb to the verb whose forms show how its own are made, where a learner's dictionary would say "conjugated like" (French "entreprendre": inflects_like "prendre", VERB), and never to the verb itself. A relation names another word, never a lexeme of this headword with the same part of speech; one that holds for only some of the senses lists their numbers under "senses". derived_from is for a word built from another inside the language, by a prefix, a suffix or a change of part of speech, not for two words with a common ancestor (French "permettre" is not derived from "mettre"). Give only relations you are sure of. short_form points from a word to the shorter word or abbreviation used for it (French "journal télévisé": short_form "JT", NOUN), and short_for from a short word to the longer one it stands for (French "maçon": short_for "franc-maçon", NOUN).

Write the same way for every word, so that neighbouring entries read as one dictionary. Give nothing you are unsure of; an empty field is better than a guess.

## Candidates

### 1. bil (pilot)

```json
{
 "language": "sv",
 "headword": "bil",
 "lexemes": [
  {
   "id": "66504f42-9091-5089-bc22-e0040dc7ed41",
   "homograph": 1,
   "lemma": "bil",
   "pos": "NOUN",
   "kind": "word",
   "grammar": {
    "gender": "Com",
    "countability": "Count"
   },
   "pronunciations": [
    {
     "variety": "sv-SE",
     "ipa": "/ˈbiːl/"
    }
   ],
   "forms": [
    {
     "form": "bilen",
     "features": {
      "Number": "Sing",
      "Definite": "Def"
     },
     "ipa": {
      "sv-SE": "/ˈbiː.lɛn/"
     }
    },
    {
     "form": "bilar",
     "features": {
      "Number": "Plur",
      "Definite": "Ind"
     },
     "ipa": {
      "sv-SE": "/ˈbiː.lar/"
     }
    },
    {
     "form": "bilarna",
     "features": {
      "Number": "Plur",
      "Definite": "Def"
     },
     "ipa": {
      "sv-SE": "/ˈbiː.la.ɳa/"
     }
    }
   ],
   "senses": [
    {
     "id": "d8c68066-7ee3-5eb1-bade-1e9b67d08c96",
     "definition": "motordrivet fordon med fyra hjul för transport av personer eller varor på väg",
     "example": "Vi tar bilen till stugan på fredag kväll.",
     "cefr": "A1",
     "collocations": [
      "köra bil",
      "åka bil",
      "ta bilen",
      "parkera bilen",
      "starta bilen",
      "tvätta bilen",
      "hyra bil",
      "begagnad bil",
      "sätta sig i bilen"
     ]
    }
   ],
   "relations": [
    {
     "type": "short_for",
     "lemma": "automobil",
     "pos": "NOUN"
    }
   ]
  }
 ]
}
```

### 2. hus (pilot)

```json
{
 "language": "sv",
 "headword": "hus",
 "lexemes": [
  {
   "id": "b01446ef-3e7a-59c3-9769-69c068035dc6",
   "homograph": 1,
   "lemma": "hus",
   "pos": "NOUN",
   "kind": "word",
   "grammar": {
    "gender": "Neut",
    "countability": "Count"
   },
   "pronunciations": [
    {
     "variety": "sv-SE",
     "ipa": "/ˈhʉːs/"
    }
   ],
   "forms": [
    {
     "form": "huset",
     "features": {
      "Number": "Sing",
      "Definite": "Def"
     },
     "ipa": {
      "sv-SE": "/ˈhʉː.sɛt/"
     }
    },
    {
     "form": "hus",
     "features": {
      "Number": "Plur",
      "Definite": "Ind"
     },
     "ipa": {
      "sv-SE": "/ˈhʉːs/"
     }
    },
    {
     "form": "husen",
     "features": {
      "Number": "Plur",
      "Definite": "Def"
     },
     "ipa": {
      "sv-SE": "/ˈhʉː.sɛn/"
     }
    }
   ],
   "senses": [
    {
     "id": "1d19946b-88f0-53d5-843d-d2cb9f5bb873",
     "definition": "byggnad med väggar och tak där människor bor eller arbetar",
     "example": "Vi bor i ett gammalt hus nära skogen.",
     "cefr": "A1",
     "collocations": [
      "bygga hus",
      "köpa hus",
      "hyra ett hus",
      "riva ett hus",
      "renovera ett hus",
      "bo i hus",
      "fristående hus",
      "hus till salu",
      "gå från hus och hem"
     ]
    },
    {
     "id": "ee2f7c84-1953-57b9-998d-5ecb2247db98",
     "definition": "restaurang, hotell eller annat företag sett som värd för sina gäster",
     "example": "I kväll bjuder huset på kaffe efter maten.",
     "cefr": "B2",
     "grammar": {
      "number": "Sing",
      "used_in": [
       {
        "Definite": "Def"
       }
      ]
     },
     "collocations": [
      "husets vin",
      "husets specialitet",
      "huset bjuder"
     ]
    },
    {
     "id": "2ac63bd2-c01e-5292-bc84-ed57ef8259c3",
     "definition": "hårt hölje som skyddar ett djur eller delarna i en apparat",
     "example": "Snigeln drog sig snabbt in i sitt hus.",
     "cefr": "B2"
    },
    {
     "id": "3b7c3fe2-6cce-5f0e-a610-2ef75cf86162",
     "definition": "kunglig eller adlig släkt genom flera generationer",
     "example": "Drottningen var den sista av sitt hus på tronen.",
     "cefr": "C1",
     "collocations": [
      "det kungliga huset"
     ]
    }
   ]
  }
 ]
}
```

### 3. skriva (pilot)

```json
{
 "language": "sv",
 "headword": "skriva",
 "lexemes": [
  {
   "id": "37554bec-ff1b-544f-a8b0-8a8908d6b15e",
   "homograph": 1,
   "lemma": "skriva",
   "pos": "VERB",
   "kind": "word",
   "grammar": {
    "conjugation": "strong",
    "valency": "Both"
   },
   "pronunciations": [
    {
     "variety": "sv-SE",
     "ipa": "/ˈskriː.va/",
     "accent": 2
    }
   ],
   "forms": [
    {
     "form": "skriver",
     "features": {
      "Tense": "Pres"
     },
     "ipa": {
      "sv-SE": "/ˈskriː.vɛr/"
     }
    },
    {
     "form": "skrev",
     "features": {
      "Tense": "Past"
     },
     "ipa": {
      "sv-SE": "/ˈskreːv/"
     }
    },
    {
     "form": "skrivit",
     "features": {
      "VerbForm": "Sup"
     },
     "ipa": {
      "sv-SE": "/ˈskriː.vɪt/"
     }
    },
    {
     "form": "skriv",
     "features": {
      "Mood": "Imp"
     },
     "ipa": {
      "sv-SE": "/ˈskriːv/"
     }
    },
    {
     "form": "skriven",
     "features": {
      "VerbForm": "Part",
      "Tense": "Past"
     },
     "ipa": {
      "sv-SE": "/ˈskriː.vɛn/"
     }
    }
   ],
   "senses": [
    {
     "id": "dc5a52cc-58c7-54d7-a96b-f11337080782",
     "definition": "forma bokstäver, ord eller siffror för hand eller med tangenter",
     "example": "Kan du skriva ditt namn och din adress här?",
     "cefr": "A1",
     "frames": [
      "skriva ngt på ngt",
      "skriva med ngt"
     ],
     "collocations": [
      "skriva för hand",
      "skriva på dator",
      "läsa och skriva",
      "lära sig skriva",
      "skriva sitt namn",
      "skriva på tavlan",
      "skriva med stora bokstäver",
      "skriva prov"
     ]
    },
    {
     "id": "96046f82-5711-539c-a770-2d34449ce58f",
     "definition": "tänka ut och skapa en text eller ett stycke musik",
     "example": "Min dröm är att skriva en roman om havet.",
     "cefr": "A2",
     "frames": [
      "skriva ngt om ngn/ngt",
      "skriva om ngn/ngt",
      "skriva för ngn/ngt"
     ],
     "collocations": [
      "skriva en bok",
      "skriva dikter",
      "skriva en artikel",
      "skriva en uppsats",
      "skriva musik",
      "skriva en låt",
      "skriva dagbok"
     ]
    },
    {
     "id": "a2564364-9bc2-5b87-a46e-af3b582e56c6",
     "definition": "meddela eller berätta något i text i stället för i tal",
     "example": "Hon skrev till mig att tåget var försenat.",
     "cefr": "A2",
     "frames": [
      "skriva till ngn",
      "skriva ngt till ngn",
      "skriva att ..."
     ],
     "collocations": [
      "skriva brev",
      "skriva ett mejl",
      "skriva ett meddelande"
     ]
    },
    {
     "id": "2b7029b2-0125-52bd-afda-6317a476621a",
     "definition": "anmäla en viss adress som sin officiella bostad",
     "example": "Du måste skriva dig på den nya adressen när du flyttar.",
     "cefr": "B2",
     "frames": [
      "skriva sig på ngt",
      "skriva sig hos ngn",
      "vara skriven på ngt",
      "vara skriven hos ngn"
     ],
     "grammar": {
      "valency": "Refl",
      "reflexive": true,
      "reflexive_meaning": "Self"
     }
    }
   ]
  }
 ]
}
```

### 4. liten (pilot)

```json
{
 "language": "sv",
 "headword": "liten",
 "lexemes": [
  {
   "id": "dec1c6d8-82cf-55c2-9125-f88a688ca38a",
   "homograph": 1,
   "lemma": "liten",
   "pos": "ADJ",
   "kind": "word",
   "grammar": {
    "irregular": true
   },
   "pronunciations": [
    {
     "variety": "sv-SE",
     "ipa": "/ˈliː.tɛn/",
     "accent": 2
    }
   ],
   "forms": [
    {
     "form": "litet",
     "features": {
      "Gender": "Neut"
     },
     "ipa": {
      "sv-SE": "/ˈliː.tɛt/"
     }
    },
    {
     "form": "små",
     "features": {
      "Number": "Plur"
     },
     "ipa": {
      "sv-SE": "/ˈsmoː/"
     }
    },
    {
     "form": "lilla",
     "features": {
      "Definite": "Def"
     },
     "ipa": {
      "sv-SE": "/ˈlɪ.la/"
     }
    },
    {
     "form": "mindre",
     "features": {
      "Degree": "Cmp"
     },
     "ipa": {
      "sv-SE": "/ˈmɪn.drɛ/"
     }
    },
    {
     "form": "minst",
     "features": {
      "Degree": "Sup"
     },
     "ipa": {
      "sv-SE": "/ˈmɪnst/"
     }
    }
   ],
   "senses": [
    {
     "id": "9c1c5154-ac15-5c39-874f-be0e77a44912",
     "definition": "under det vanliga i storlek, längd eller antal",
     "example": "Vi bor i en liten lägenhet nära stationen.",
     "cefr": "A1",
     "frames": [
      "för liten för ngn/ngt"
     ],
     "collocations": [
      "liten stad",
      "liten lägenhet",
      "litet hus",
      "liten grupp",
      "liten bokstav",
      "en liten bit",
      "en liten stund",
      "liten till växten"
     ],
     "antonyms": [
      {
       "lemma": "stor",
       "pos": "ADJ"
      }
     ]
    },
    {
     "id": "5660056c-17ed-506a-82fe-4e61ce1a40d4",
     "definition": "mycket ung och långt ifrån vuxen",
     "example": "När jag var liten ville jag bli brandman.",
     "cefr": "A1",
     "frames": [
      "för liten för att + inf"
     ],
     "collocations": [
      "små barn",
      "liten flicka",
      "liten pojke",
      "när jag var liten"
     ],
     "grammar": {
      "said_of": [
       {
        "kinds": [
         "Person",
         "Animal"
        ]
       }
      ]
     },
     "antonyms": [
      {
       "lemma": "stor",
       "pos": "ADJ"
      }
     ]
    },
    {
     "id": "05e30c90-fdfe-5643-adee-ff8fcaa2ff61",
     "definition": "utan större betydelse, styrka eller verkan",
     "example": "Det finns bara en liten skillnad mellan de två förslagen.",
     "cefr": "A2",
     "collocations": [
      "liten skillnad",
      "litet problem",
      "litet misstag",
      "liten chans",
      "liten risk",
      "liten förändring"
     ],
     "antonyms": [
      {
       "lemma": "stor",
       "pos": "ADJ"
      }
     ]
    },
    {
     "id": "ba4d4ec2-4979-5dee-b1e2-a1f665a89295",
     "definition": "kär för talaren eller värd ömhet och medlidande",
     "example": "Kom hit, lilla vän, så ska jag trösta dig.",
     "cefr": "B1",
     "collocations": [
      "lilla vän",
      "lilla gumman",
      "lille gubben",
      "stackars liten"
     ],
     "grammar": {
      "position": "Attr",
      "used_in": [
       {
        "Definite": "Def"
       }
      ],
      "mainly": [
       "position",
       "used_in"
      ]
     },
     "labels": {
      "attitude": [
       "endearing"
      ]
     }
    }
   ],
   "relations": [
    {
     "type": "confusable",
     "lemma": "lite",
     "pos": "ADV",
     "why": "lite anger mängd eller grad (lite trött), liten beskriver storlek eller ålder (en liten bil)"
    }
   ]
  }
 ]
}
```

### 5. hos (pilot)

```json
{
 "language": "sv",
 "headword": "hos",
 "lexemes": [
  {
   "lemma": "hos",
   "pos": "ADP",
   "kind": "word",
   "pronunciations": [
    {
     "variety": "sv-SE",
     "ipa": "/ˈhʊs/"
    }
   ],
   "senses": [
    {
     "definition": "i någons hem eller på platsen där någon tar emot besökare",
     "example": "Vi åt middag hemma hos mina föräldrar i söndags.",
     "cefr": "A1",
     "frames": [
      "hemma hos ngn",
      "bo hos ngn",
      "vara hos ngn",
      "sova över hos ngn"
     ],
     "collocations": [
      "hos doktorn",
      "hos tandläkaren",
      "hos frisören"
     ]
    },
    {
     "definition": "som en egenskap, en känsla eller ett drag som någon har",
     "example": "Det jag gillar mest hos honom är hans humor.",
     "cefr": "B1",
     "frames": [
      "ngt hos ngn/ngt",
      "uppskatta ngt hos ngn",
      "väcka ngt hos ngn"
     ],
     "collocations": [
      "vanlig hos barn"
     ]
    },
    {
     "definition": "vid ett företag eller en myndighet, som anställd, kund eller sökande",
     "example": "Hon har arbetat hos samma företag i tjugo år.",
     "cefr": "A2",
     "frames": [
      "arbeta hos ngn/ngt",
      "vara anställd hos ngn/ngt",
      "ansöka om ngt hos ngt",
      "beställa ngt hos ngn/ngt"
     ],
     "collocations": [
      "hos polisen"
     ]
    },
    {
     "definition": "i någons omedelbara närhet, ofta som sällskap eller stöd",
     "example": "Kan du stanna hos mig tills jag somnar?",
     "cefr": "A2",
     "frames": [
      "stanna hos ngn",
      "sitta hos ngn"
     ]
    },
    {
     "definition": "i de verk som en viss författare eller konstnär har skapat",
     "example": "Samma tema finns hos flera av tidens stora författare.",
     "cefr": "C1",
     "frames": [
      "läsa ngt hos ngn"
     ]
    }
   ],
   "relations": [
    {
     "type": "confusable",
     "lemma": "till",
     "pos": "ADP",
     "why": "till anger rörelse mot en person (gå till läkaren), hos att man är där (vara hos läkaren)",
     "senses": [
      1
     ]
    },
    {
     "type": "confusable",
     "lemma": "vid",
     "pos": "ADP",
     "why": "vid används mest om saker och platser (sitta vid bordet), hos mest om personer (sitta hos mormor)",
     "senses": [
      1,
      4
     ]
    }
   ]
  }
 ]
}
```

### 6. tycka om (pilot)

```json
{
 "language": "sv",
 "headword": "tycka om",
 "lexemes": [
  {
   "id": "adcde1b7-c41c-5e73-8b6d-d6e39003bb9f",
   "homograph": 1,
   "lemma": "tycka om",
   "pos": "VERB",
   "kind": "multiword",
   "separable": true,
   "components": [
    {
     "text": "tycka",
     "lemma": "tycka",
     "inflects": "head"
    },
    {
     "text": "om",
     "lemma": "om",
     "inflects": "fixed"
    }
   ],
   "grammar": {
    "conjugation": "2",
    "valency": "Tr"
   },
   "pronunciations": [
    {
     "variety": "sv-SE",
     "ipa": "/ˌtʏ.ka ˈɔm/"
    }
   ],
   "forms": [
    {
     "form": "tycker om",
     "features": {
      "Tense": "Pres"
     },
     "ipa": {
      "sv-SE": "/ˌtʏ.kɛr ˈɔm/"
     }
    },
    {
     "form": "tyckte om",
     "features": {
      "Tense": "Past"
     },
     "ipa": {
      "sv-SE": "/ˌtʏk.tɛ ˈɔm/"
     }
    },
    {
     "form": "tyckt om",
     "features": {
      "VerbForm": "Sup"
     },
     "ipa": {
      "sv-SE": "/ˌtʏkt ˈɔm/"
     }
    },
    {
     "form": "tyck om",
     "features": {
      "Mood": "Imp"
     },
     "ipa": {
      "sv-SE": "/ˌtʏk ˈɔm/"
     }
    },
    {
     "form": "omtyckt",
     "features": {
      "Tense": "Past",
      "VerbForm": "Part"
     },
     "ipa": {
      "sv-SE": "/ˈɔm.ˌtʏkt/"
     }
    }
   ],
   "senses": [
    {
     "id": "ac1096c4-76a5-5dca-8f0c-71b25e909c8e",
     "definition": "uppleva någon eller något som bra, trevligt eller behagligt",
     "example": "Jag tycker om att läsa i sängen på kvällarna.",
     "cefr": "A1",
     "frames": [
      "tycka om ngn/ngt",
      "tycka om att + inf",
      "tycka om att ..."
     ],
     "collocations": [
      "tycka mycket om",
      "tycka bättre om",
      "tycka mest om",
      "tycka om varandra",
      "lära sig tycka om"
     ],
     "antonyms": [
      {
       "lemma": "ogilla",
       "pos": "VERB"
      }
     ]
    }
   ],
   "relations": [
    {
     "type": "confusable",
     "lemma": "tycka",
     "pos": "VERB",
     "why": "tycka med obetonat om betyder att ha en åsikt (Vad tycker du om filmen?); i tycka om är om betonat"
    }
   ]
  }
 ]
}
```

### 7. ofta (pilot)

```json
{
 "language": "sv",
 "headword": "ofta",
 "lexemes": [
  {
   "lemma": "ofta",
   "pos": "ADV",
   "kind": "word",
   "grammar": {
    "comparable": true
   },
   "pronunciations": [
    {
     "variety": "sv-SE",
     "ipa": "/ˈɔf.ta/",
     "accent": 2
    }
   ],
   "senses": [
    {
     "definition": "många gånger, med korta mellanrum eller i många fall",
     "example": "Vi äter ofta middag hos mina föräldrar på söndagar.",
     "cefr": "A1",
     "collocations": [
      "hur ofta",
      "ganska ofta",
      "alltför ofta",
      "inte så ofta",
      "så ofta som möjligt",
      "allt oftare",
      "titt och ofta",
      "ofta förekommande"
     ],
     "antonyms": [
      {
       "lemma": "sällan",
       "pos": "ADV"
      }
     ]
    }
   ]
  }
 ]
}
```

## Questions about the shape

Swedish is new to this dictionary. After the candidates, answer each of these in a few lines, from what the entries show:

1. The transcription marks stress and vowel length but not the word accent (accent 1 and accent 2). Is that the right
   depth for a learner, and are the unstressed vowels and the retroflex sounds (bilarna /ˈbiː.la.ɳa/) written without mistakes?
2. A noun lists its definite singular, indefinite plural and definite plural; a verb its present, preterite, supine,
   imperative and the en form of its past participle; an adjective its ett form, its form in -a twice (plural and
   definite), and its comparative and superlative only where they are not made with -are and -ast. Is anything a
   learner needs missing, or anything listed needlessly?
3. A verb with a stressed particle (tycka om) is an entry of its own, a multiword that can be separated; a verb in -s
   with a meaning of its own (hoppas, träffas) is a lemma. Is that how a learner's dictionary of Swedish heads them?
4. Frames are written with ngn and ngt, "att + inf" and "att ...". Are they the ones a Swedish dictionary would print?
