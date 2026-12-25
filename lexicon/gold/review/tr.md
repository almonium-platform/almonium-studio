# Example entries for Turkish: review

These are entries of a learner's dictionary of Turkish, written by a model. The best four or five will be
shown to the writing model as examples of the house style, so an error left in one is copied into
thousands of entries. Review each candidate strictly.

For each candidate, check:

1. **Facts.** Is anything wrong: a meaning, a gender, a plural or another form, a transcription, a frame,
   a label, a region, a level that is off by more than one step?
2. **The sense list.** Would a monolingual learner's dictionary of Turkish number exactly these senses?
   Name a common sense that is missing, and a sense that is only a shade of another.
3. **Style.** Does every definition keep the rules below (3 to 15 words, plain words, a phrase and not a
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

Everything a reader of the entry reads is in Turkish: the definition and the example, and as much every "note", every "context" of a pronunciation, every "why" of a relation and the "words" of said_of. The remarks of that kind quoted in this prompt are quoted in English so that you can read them; write yours in Turkish, with the terms a school grammar or a dictionary of Turkish uses, and cite a word or a form of the language as it is written. Only "reject" is in English, since no reader sees it.

If the headword is not a lemma of the language at all (a word of another language, an inflected form, a misspelling, or a spelling only older books use for a word written differently today), return an empty lexemes list and a one-line "reject" in English saying why, naming the lemma if there is one ("inflected form of festlich", "pre-reform spelling of dass"). An old word is not a reject: a word that readers of older books still meet is a lemma, written with its time label (dated or archaic). An abbreviation offered without its points (etc for etc., zb for z. B.) is a reject that names how it is written ("abbreviation, written etc."), and so is one met only in tables, in dictionaries or in one trade. One offered in small letters is written, with its capitals in the lemma (usa is USA, tv is TV). A headword written in capitals that is an abbreviation gets the abbreviation's lexemes only: the word of the same letters in small letters (us beside US, it beside IT) has a headword of its own.

# Spellings

Turkish dictionaries write a circumflex where it tells two words apart or shows a long vowel or a soft consonant (kâr beside kar, hâlâ beside hala, âdet beside adet, kâğıt, rüzgâr), and much print leaves it out. Write the lemma as the dictionary of the Türk Dil Kurumu writes it and list the spelling without the circumflex beside it, without varieties, unless that spelling is another word (kar, hala, adet); the headword may arrive in either. A word written in the Arabic script before 1928 is not given in it. Give "spellings" whenever the lemma is written more than one way: every current spelling with the varieties that use it ("colour" en-GB, en-AU, en-IN and "color" en-US), a spelling only older books use with "pre_reform": true, and a spelling a reform introduced that stands beside the traditional one, both in use, with "reformed": true. A variant chosen by vowel harmony is a spelling of the same lexeme too (de and da; mi, mı, mu and mü): list them without varieties, the one with e or i as the lemma. The other spellings are never written as entries of their own, so list them all; a lemma written one way has no "spellings". When two spellings are said differently (Spanish "período" and "periodo"), each reading names its "spelling", and a sense that only some of the spellings have lists them under "spellings". A spelling says how far the word is written so only where that is worth knowing: "frequency": "mainly" on the one the word is mostly written in when the other is met too (a name mostly written with a capital and sometimes without lists both, the capital one with "frequency": "mainly"), "frequency": "often" on one met often but not mostly. One spelling of a word carries it at most. When it holds in one sense only (earth, mostly Earth for the planet), that sense lists both spellings under "spellings" and the other senses list the ones they are written in.

When the request has a line "Covered:", the headword is already listed as a spelling of the lexemes named there, and they are written. Do not write them again: return only lexemes of this spelling that are other words (English "tire", to make someone tired, when "tire" is covered as a spelling of the noun "tyre"), and if there are none, reject with "spelling of" and the lemma. For spellings and forms the varieties of Turkish are only these: tr-TR; where a sense is used is said under Regions, which reach further.

# Pronunciation

Broad IPA, as the dictionaries of the language print it and with the conventions given below, for each of these varieties and no other: tr-TR; between slashes, with a primary stress mark ˈ on every word including monosyllables, and a dot at every syllable boundary, also before a stress mark inside the word (/ə.ˈlaʊ/, not /əˈlaʊ/). When a variety says the word in more than one way, give the most common first; a reading after the first may carry a "note": less_common, older or newer (said mainly by older or younger speakers), careful or casual, regional (in part of the variety only), disputed (considered wrong by some). Give a note only when you are sure of it. Where you know what decides between the ways, say it in "context": one short clause in Turkish, at most 80 characters, on every reading it holds for, the first included. It names what follows the word (in an English entry "before a vowel sound", "before a consonant sound"), which use of the word it is when the uses are not lexemes of their own ("counting, with nothing after it"), or the part of the variety where a regional reading is said ("north of England"). A word that is said weakly in running speech (English "and", "of", "can", "the") gives its full form first, as it is said alone or under stress, and then its weak form with a context that says so (in an English entry "weak form, usual in running speech"); a weak form is the one transcription without a stress mark. Where what decides is the sound that follows the word, or that the form is weak, state it in code as well, on the same reading and beside its context, for a program to read: "before": "Vowel" on a reading said before a vowel sound, "Cons" on one said before a consonant sound, "Pause" on one said when nothing follows the word in its phrase; "weak": true on a weak form (French "six": /ˈsis/ with before Pause, /ˈsi/ with before Cons, /ˈsiz/ with before Vowel; "grand": /ˈɡʁɑ̃/ and, with before Vowel, /ˈɡʁɑ̃t/; English "the": /ˈðiː/, then /ðə/ with weak and before Cons, /ði/ with weak and before Vowel). A note says how common a reading is; a context says when it is the one said. Leave the context out where nothing decides, and where you are not sure what does. Use only these symbols:
tr-TR: consonants p b t d k ɡ c ɟ tʃ dʒ f v s z ʃ ʒ h m n ɾ l ɫ j; vowels a e i ɯ o ø u y aː eː iː uː øː; marks ˈ ˌ . ː. Standard Turkish of Istanbul. Most words are stressed on their last syllable; mark the stress wherever it falls, also where it is not last (masa is /ˈma.sa/, lokanta is /lo.ˈkan.ta/, Ankara is /ˈan.ka.ɾa/, şimdi is /ˈʃim.di/). Written ğ is no consonant: at the end of a syllable it makes the vowel before it long (dağ is /ˈdaː/, öğle is /øː.ˈle/, written øː only there), and between vowels it is nothing, or j between front vowels (soğuk is /so.ˈuk/, diğer is /di.ˈjeɾ/). A long vowel of a word from Arabic or Persian is written with ː (âlim is /aː.ˈlim/, memur is /meː.ˈmuɾ/, şair is /ʃaː.ˈiɾ/). Written k and g are c and ɟ in a syllable with a front vowel and where a circumflex shows it (kedi is /ce.ˈdi/, gül is /ˈɟyl/, kâr is /ˈcaɾ/), k and ɡ with a back vowel (kız is /ˈkɯz/, gaz is /ˈɡaz/). Written l is l with a front vowel and in the loanwords that keep it soft (lale is /laː.ˈle/, rol is /ˈɾol/), ɫ with a back vowel (kol is /ˈkoɫ/). Written r is ɾ, c is dʒ, ç is tʃ, ş is ʃ, j is ʒ, y is j, ı is ɯ, ö is ø, ü is y. A doubled consonant is written twice with the syllable boundary between (hakkı is /hak.ˈkɯ/).

# Grammar and forms

Grammar: only what the language needs, and only these keys, with these values: gender (Masc, Fem, Neut; Com for a noun that is masculine for a man and feminine for a woman without changing its form: el/la estudiante, колега, and for an adjective, a determiner or a pronoun that has one form for both genders: Spanish "inteligente", Portuguese "feliz"), number (Sing or Plur, only for a noun used in one number), countability (Count, Mass, Both), valency (Tr for a verb with a direct object, Intr for one without, also when its object takes a preposition or the dative: German "helfen", Portuguese "lidar com"; Both, Refl, Impers), irregular (true/false), conjugation (1, 2, 3 by the infinitive ending in the language's own order, and 4 where the language counts four; German and Dutch: strong, weak, mixed), auxiliary (have, be; both for a verb that takes one in some senses and the other in others, each sense then giving its own: Italian "ho iniziato a leggere", "la lezione è iniziata"), be_with (Direction, on a verb of movement whose auxiliary is both because it takes "be" when where it goes is said and "have" otherwise: Dutch "ik heb gelopen", "ik ben naar huis gelopen"), separable and separable_prefix, reflexive, declension (1-4, weak, strong, mixed, adjectival), plural_class (German: -e, -¨e, -en, -n, -er, -¨er, -s, -nen, -¨ for an umlaut alone (Vater, Väter), or - for no change), aspect (Imp, Perf; Both for a verb whose one set of forms serves as imperfective and as perfective), aspect_also (Imp or Perf: the aspect a verb is sometimes also used in beside its "aspect", where it is not plainly Both: Russian "обещать" is aspect Imp, aspect_also Perf), animacy (Anim, Inan, and in Polish Hum for a masculine noun for a man; in a sense's grammar where one sense of a noun differs from the word), after_number (Sing for a noun of measure, time or money that stays in the singular after a number: Dutch "twee jaar", "tien euro", German "fünf Euro"), invariable, position (Attr for an adjective used joined to a noun and not after a verb such as "be", on whichever side of the noun Turkish puts it, and for a noun used before another noun like one; Pred for a word used only after such a verb), comparable, article (for a noun or a name, only where a learner could not tell: Def when it is used with the definite article, "the Hague", "der Sudan", "la Mafia"; Ind with the indefinite one, "a must"; No without one, "Malta", "Twitter"), agreement (the number of the verb a noun takes where its form does not show it: Sing for "news" and "obstetrics", Plur for "police", Both for "the team is" beside "the team are"), placement (for a modifier in a language that lets it stand on either side of its noun: Pre before the noun, Post after it), used_in (the form or the kind of sentence the word is met in, each as the features a form would carry: Voice Pass for a verb met in the passive, Polarity Neg for a word of negative sentences, Mood Int for one of questions, Mood Imp for one said as an order, Person 3 for a verb of the third person only, VerbForm Part or Inf, Aspect Prog; several items are alternatives), gender_also (a list of the genders a noun is also used with beside its "gender": German "der Zigarillo", also "das Zigarillo", is gender Masc, gender_also ["Neut"]), loan (the ISO 639 code of the language a word was taken from, only where speakers still feel it to be that language's word and a learner's dictionary says so: Spanish "cosplay" has loan "en"; never the etymology of a word long at home), trademark (Yes for a word that is a trademark, Orig for one that began as one and is an ordinary word now), italics (true for a word printed in italics in careful text, as a foreign word is; the lexeme's only, never a sense's), respelling (the lexeme's only: the changes of spelling the forms make by the rules of Turkish spelling, each once, as "change" (the letters of the headword), "to" (what they become), then "before" with the letters an ending begins with that bring it about, or "when": "silent" before an ending that is not sounded, "stressed" where the stress falls on that syllable; "optional": true where both spellings are right; and "examples", one or two forms that show it: Spanish "tocar" has {"change": "c", "to": "qu", "before": ["e"], "examples": ["toqué"]}, French "céder" {"change": "é", "to": "è", "when": "silent", "examples": ["je cède"]}, English "excel" {"change": "l", "to": "ll", "examples": ["excelled"]}), sentence_place (where in its sentence or clause the word stands: ["Start"], ["End"], or both as alternatives), parenthetical (true for a word set off by commas from the rest of its sentence), copula (Spanish and Portuguese only: ser or estar, for an adjective or a phrase that stands after one of them), not_used_in (the form or the kind of sentence the word is not used in, written as used_in is: English "know" has [{"Aspect": "Prog"}], "consist of" [{"Voice": "Pass"}]; with "mainly" where it is "not usually"), reflexive_meaning (for a verb used with a reflexive pronoun, what the pronoun means: Self when the subject acts on itself, Each for each other, Change when something changes or happens by itself with no one doing it to it (French "s'ouvrir", Spanish "enfadarse"), Fixed when the pronoun belongs to the verb and has no meaning of its own (French "se souvenir"), Passive for the passive with se or si), gender_fixed (true for a noun for a person or an animal that keeps its one gender whether it is said of a male or a female: French "un génie", Italian "una vecchia volpe"), collective (true for a collective noun), address (true for a word used to address someone), title (true for a word used as a title before a name), stands_alone (true for a word or phrase used alone as a whole sentence, a reply or an exclamation), proverb (true for a proverb or saying), defective (true for a verb that lacks some of its forms), num_type (Card, Ord, Frac or Mult, for a number word), also_as (the other parts of speech the word is also used as without being another lexeme: an adjective mostly used as an adverb has "also_as": ["ADV"], "mainly": ["also_as"]), object_case (German and Turkish only: Acc, Dat or Gen, and in Turkish also Abl, Ins or Loc, the case of the object a verb, an adjective or an adposition takes where it is not the accusative of a plain transitive verb: German "beitreten" Dat, "kundig" Gen; Turkish "korkmak" Abl, "başlamak" Dat), reflexive_case (German only: Dat where the verb's reflexive pronoun is in the dative, "sich etwas ausrechnen"; Acc is left out), mood_after (Sub or Ind, the mood of the verb in the clause that follows the word: French "bien que" Sub), beside (what stands next to the word, where a frame of the sense does not show it: a list of items, each with "side" (Before when the word stands before it, After when the word stands after it, With when they are used together in no fixed order), then "kinds" (what stands there, as alternatives: a part of speech NOUN, ADJ, ADV, VERB, NUM, PRON, PROPN or ADP, or Inf for an infinitive, Part for a past participle, Ger for an -ing form or gerund, Comp, Sup, Poss for a possessive, Neg for a negative word, Clause, Bare for a noun without an article, Plur or Sing for a noun in that number) or "words" (the words of Turkish that stand there), and "level" (mainly, often or sometimes) where it does not always hold: English "rabidly" has [{"side": "Before", "kinds": ["ADJ"], "level": "mainly"}], Spanish "a lo largo" has [{"side": "Before", "words": ["de"]}]), said_of (who or what the word is said of: a list of items, each with "role" (Subject or Object for a verb's subject or object; left out for what an adjective describes or a noun names), then "kinds" (Person, Man, Woman, Child, Animal, Plant, Thing, Place, Group) or, where no kind fits, "words" in Turkish (in an English entry "fruit", "clothes"), and "level" as in beside: a verb whose subject is usually a thing has [{"role": "Subject", "kinds": ["Thing"], "level": "mainly"}], an adjective said of fruit has [{"words": ["fruit"]}]), read (only on an abbreviation, how it is said aloud: Full, Letters or Word), mainly, often, sometimes, and note for anything else, in one short clause in Turkish; two things a note says are divided by "; ". Where one variety differs from the rest, put only the difference under "by_variety" (German "E-Mail": gender Fem, by_variety de-AT and de-CH: gender Neut). What holds for one sense only goes in that sense's own "grammar", not the lexeme's: an adjective that is used only joined to a noun in one of its senses has position Attr on that sense. A sense's grammar may carry a short note too.

A value of countability, valency, position, number or comparable says how the word is ordinarily used, which is what a learner's dictionary of Turkish means when it prints one: not a law without exception. A noun is Mass although a specialist can count kinds of it; a verb is Tr although its object can be left unsaid. Give the value such a dictionary prints, and leave out the one you are not sure of. Name the key under "mainly" as well only when the other use is common enough that a learner meets it in ordinary text: an adjective that mostly stands with a noun but is often used after a verb too has "position": "Attr", "mainly": ["position"]; a noun that is uncountable but often counted when kinds of it are meant (soap, two soaps) has "countability": "Mass", "mainly": ["countability"]; a noun mostly but not always met in the plural has "number": "Plur", "mainly": ["number"]. The keys article, agreement, placement and used_in take "mainly" the same way: a verb usually met in the passive has "used_in": [{"Voice": "Pass"}], "mainly": ["used_in"]. Name the key under "often" instead when the value holds for many uses but not for most: a noun often met in the plural has "number": "Plur", "often": ["number"]; a verb that is often passive has "used_in": [{"Voice": "Pass"}], "often": ["used_in"]; a noun often used before another noun has "position": "Attr", "often": ["position"]. Name it under "sometimes" when the value holds for some uses, fewer than often: a verb also used with a reflexive pronoun has "reflexive": true, "sometimes": ["reflexive"]; a noun sometimes met with "a" has "article": "Ind", "sometimes": ["article"]. reflexive, italics, sentence_place, parenthetical, copula, not_used_in, reflexive_meaning, gender_fixed, address, title, stands_alone, also_as, object_case, mood_after and invariable take the three the same way ("often used reflexively" is "reflexive": true, "often": ["reflexive"]; "usually at the start of a sentence" is "sentence_place": ["Start"], "mainly": ["sentence_place"]). A key stands under one of the three at most. A verb used both ways about equally has valency Both. comparable false is for an adjective that is not ordinarily compared (wooden, daily). A "note" is for what no key can say. It never says what a key says: not "usually before an adjective", "always followed by de", "usually with a possessive" (beside); not "said of fruit", "the subject is usually a thing" (said_of); not "the pronoun means each other", "the pronoun marks a change of state" (reflexive_meaning); not "not used in the progressive" (not_used_in); not "masculine also when said of a woman" (gender_fixed); not "collective noun", "ordinal number", "a proverb", "used as a form of address", "used as a title", "mostly used as an adverb", "takes a dative object", "followed by the subjunctive" (collective, num_type, proverb, address, title, also_as, object_case, mood_after); not where or in what register the word is used ("mainly British", "informal", "often humorous": the sense's regions and labels say that); not a shorter form or what the word is short for (a relation, below); not "usually with the", "used without an article", "often passive", "usually in negative sentences", "takes a singular verb", "placed after the noun", "often used before another noun", "often in the plural" (those are article, used_in, agreement, placement, position and number, with "mainly" or "often"); not "pronominal" or the verb with its pronoun where valency is Refl; not the case or the mood a frame shows; not "also written with a capital letter", which is a second spelling under "spellings" (and under the sense's own "spellings" when only that sense is written so), nor "usually" or "often written with a capital letter", which is that spelling with "frequency"; not the phrase a word lives in ("only in the phrase", "mostly in"), which is an only_in or a mainly_in relation; not "conjugated like", which is inflects_like; not "declined like an adjective" where declension is adjectival; not "also neuter" (gender_also), "English loanword" (loan), "a trademark" (trademark), "often written in italics" (italics), "c becomes qu before e" or "doubles the l" (respelling), "usually at the start of a sentence" (sentence_place), "set off by commas" (parenthetical), "usually with estar" (copula) or "also used reflexively" (reflexive with sometimes); and not "also" or "sometimes" before anything a key says, which is that key with "sometimes". What a note does say, it says as usual where it is usual ("usually", "mostly", "often"), and as a rule without exception only where there is none.

Forms: Nouns: the accusative, with Case=Acc, wherever the stem changes before an ending that begins with a vowel, or the ending does not take the vowel harmony would give it: a final p, ç, t or k that softens (kitap: kitabı; ağaç: ağacı; kâğıt: kâğıdı; çocuk: çocuğu; renk: rengi), a vowel that drops (burun: burnu; oğul: oğlu; şehir: şehri), a consonant that doubles (hak: hakkı; his: hissi), a front vowel after a back one (saat: saati; harf: harfi; rol: rolü; kalp: kalbi), a vowel said long before the ending (zaman: zamanı; hayat: hayatı; cevap: cevabı), and su: suyu. Give it too for a noun of one syllable in p, ç, t or k that keeps its consonant (top: topu; at: atı; saç: saçı; ok: oku), so that a learner sees that it does. A noun whose accusative follows from its spelling by rule lists none. Verbs: always the aorist third person singular, with Tense=Pres, Aspect=Hab, Person=3 and Number=Sing, since the infinitive does not give its vowel (gelmek: gelir; yapmak: yapar; almak: alır; görmek: görür; istemek: ister), and the present in -iyor third person singular, with Tense=Pres and Aspect=Prog, where the stem changes in it (gitmek: gider, gidiyor; etmek: eder, ediyor; demek: der, diyor; yemek: yer, yiyor). Pronouns: every case form that is not built by rule, each with its Case (ben: beni, bana, benim, bende, benden; o: onu, ona, onun, onda, ondan; bu: bunu, buna, bunun; ne: neyi, neye, neyin). Adjectives, adverbs and postpositions list no forms. The plural, the possessive forms, the other cases and the other tenses follow by rule and are never listed. List the forms this names even where they are regular, and beyond them only a form a learner could not build by rule; every other form is generated later from the grammar. A form a learner would say wrong from the headword, because its stress or one of its sounds changes and the spelling does not show it, is such a form even when it is regular: list it with its sound, and do not say it in a note. The note never names a form and never says what the forms are: where you would write "feminine decoradora", "plural regímenes" or "same form in the plural", list that form here with its features instead (the unchanged plural is the headword again, with Number=Plur); where the word has two forms for one place, list both and give each a "frequency" (mainly, often or sometimes) saying how usual it is: a plural that is usually "Zaghawa" and sometimes "Zaghawas" is both forms, the first with "frequency": "mainly", the second with "sometimes"; that an adjective has one form for both genders is gender Com, and that a noun is mostly met in one number is number with mainly. Features use Universal Dependencies names and values only (Number=Plur, Case=Gen, Tense=Past, Person=3, VerbForm=Part, Mood=Sub, Definite=Def, Aspect=Hab), and beside them only the values the forms rule of the language names (Gender=Vir and Nvir, Case=Loc2, Variant=Short, PrepCase=Pre and Npr, Degree=Dim), and three that any language may need: Style on a form that belongs to another register than the word itself (Coll for a colloquial form, Form for a bookish or official one, Arch for a dated one, Vrnc for a dialect form, Nstd for one the standard rejects: Polish "se" beside "sobie" Style=Coll, Russian "ехай" beside "поезжай" Style=Nstd), Before on a form chosen by how the next word begins (Vowel, Cons, or Impure for the Italian start that takes lo; several joined by a comma: French "bel" and "cet" Before=Vowel, Italian "quel" Before=Cons and "quegli" Before=Vowel,Impure, English "an" Before=Vowel), and Placement=Pre on a form the word takes only directly before its noun (Spanish "gran", "buen", "primer"), none of the three said in a note; a form that fills several cells joins the values of one feature with a comma (VerbForm=Fin,Part; Person=1,3), and is listed once for each when two features differ at once. A form used only in one construction says so in a short "note" in Turkish (Spanish "electo": solo en la pasiva). A form used only in some varieties lists them ("learnt" en-GB). A form that belongs to only some senses lists their numbers, counting from 1 ("brethren" for the religious sense of "brother"). A listed form carries its own ipa, with its stress, which the endings move (kitabı /ci.ta.ˈbɯ/, zamanı /za.maː.ˈnɯ/, gelir /ɟe.ˈliɾ/, gidiyor /ɟi.ˈdi.joɾ/).

# Senses

Senses in descending frequency of use. Only senses a reader meets in books and ordinary text; no technical, dialectal or obsolete senses unless the headword is itself rare. Two senses are separate only when a monolingual learner's dictionary of Turkish would number them separately. Most words have one or two senses; give more only for a word that is truly polysemous. Do not split shades of one meaning, and do not make senses out of subject areas or facts about the thing ("potato" as a plant, a food and a crop is one sense). A use that every word of its kind has is not a sense (a drink as one glass of it), and neither is a meaning the word has only inside one idiom. A difference of construction alone is not a sense either: it is a frame, and a construction used in part of the language only is said in the sense's grammar note (Spanish "participar de algo" beside "participar en algo"). A reflexive or impersonal use with a meaning of its own is a sense, with its valency in that sense's grammar and, when the pronoun does not mean "oneself", a note saying what it does (each other, by accident). Include a common figurative sense ("a climate of fear"). Give only senses the Turkish word has: a meaning that only its English equivalent has does not belong here.

Definition. In Turkish, 3 to 15 words, plain words a learner knows, a phrase not a sentence, in the style of a learner's dictionary. The headword and words of its family must not appear in it, except the name of the country in the definition of its people and language ("French": of France). It holds for every use of the sense and says no more than the word means: do not narrow it to the typical case (a judge decides disputes of every kind, not only guilt; a message need not be short). No example inside it, no list of instances ("such as China and Japan"), no synonym added at the end, and no formula such as "the act of", "the state of being", "relating to" or "characteristic of". A verb is defined as a verb, a noun as a noun, an adjective by an adjective phrase and not by a clause ("so that ..."). A word with no meaning to paraphrase (an interjection, a particle, a conjunction) is defined by what it is used for, opening as the learner's dictionaries of Turkish open such a definition (English "used to ..."). A remark on grammar, position or field ("before an adjective", "at the start of a sentence", "in boxing") is not part of a definition: it is a frame, a note in the sense's grammar, or a domain label.

Example. One sentence in Turkish of 4 to 14 words, natural, no proper names, no stereotype of a people or a group, never a question with its answer, that shows this sense and its frame if it has one. An interjection stands inside its sentence, set off by a comma, not as a sentence of its own. Vary the examples: not always the past tense, not always a third-person subject, not always starting with an article.

Frames. How the word is built into a sentence in this sense: the preposition, the case or the kind of complement it takes, printed as a learner's dictionary prints it, the word with its open places. In Turkish an open place is biri for a person and bir şey for a thing, with the case ending the word governs (birini, birine, birinden, biriyle; bir şeyi, bir şeye, bir şeyden, bir şeyle), and bir yer for a place (bir yere, bir yerde, bir yerden); a verb in an open place is "bir şey yapmak" in the form the word takes (bir şey yapmayı, bir şey yapmaya), a clause "...": "birine yardım etmek", "bir şeyden korkmak", "birini/bir şeyi beklemek", "biriyle evlenmek", "bir şey yapmaya başlamak". Every frame has at least one open place, and an open place is written in no other way: a frame teaches grammar, not a choice of words. One frame is one pattern, because a program reads it to find the word's use in a text: two prepositions are two frames ("decision on sth", "decision about sth"), with no slash between two words and no brackets; a slash stands only between two open places of one position (sb/sth). At most five; leave out when the sense has none.

Collocations. The words this sense is most often said with: the verbs a noun is said with, its usual adjectives, the adverbs of a verb or an adjective, the nouns a verb or an adjective is mostly said of, the preposition of a set phrase ("karar vermek", "şiddetli yağmur", "söz vermek", "rol oynamak", "duş almak"). First the ones a learner could not guess and would get wrong from another language, then the other common ones; a set phrase or an idiom a learner needs with this sense stands here too. Each is written as it is said, in its dictionary form, with the headword in it, with no open place, no slash and no brackets: when what is worth learning is the partner word, leave out the places that word opens. As many as are really common, at most ten: the main sense of a common noun or verb usually has four to eight, a rarer sense or a rare word one or two, or none. A phrase that is not complete without what follows it is a frame, written with its open place, and not a collocation: "in favour of sth", never "in favour of". A collocation stands under the sense whose meaning it has: an idiom that means something the definition of no sense explains is left out. Not a collocation: a word that goes with nearly every word of its kind (big, good, new, very, to have, to be), the word with only an article and a preposition of place or time before it ("in the kitchen", "on Monday"), and a phrase that takes the word's place and is an entry of its own ("instead of" under "instead").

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
Regions. A sense used only or mainly in part of the Turkish-speaking world lists where, each with "variety" and "extent". A variety is the language with a country (tr-TR, tr-CY). The extent is "only" when the sense is not used elsewhere and "mainly" when it is used everywhere but chiefly there ("lead", a dog's strap: en-GB only). Give "only" when you are sure the rest of the language does not use the sense, otherwise "mainly", and name the area rather than two or three of its countries when the sense is used across it. A region says where the word is used, not where the thing is found: the name of an office or a district that one country has carries no region. Leave regions out for what the whole language uses, and never put a region in a definition. When a word is neutral in one variety and offensive or vulgar in another, those are separate senses, each with its regions and labels.

Antonyms. For a sense with a true opposite, the opposite's lemma and part of speech (allow and forbid, aware and unaware). A word that only contrasts with the sense is not its opposite (hill and valley, write and read, perhaps and definitely): leave it out. No synonyms.

Turkish has no gender and no articles: give neither. A verb is headed under its infinitive in -mek or -mak. object_case says the case of a verb's object where it is not the accusative, and the case a postposition or an adjective governs: Dat (bakmak, başlamak, yardım etmek; göre, kadar, doğru, rağmen), Abl (korkmak, hoşlanmak, nefret etmek; sonra, önce, beri, dolayı), Ins for a word said with ile or -le (evlenmek, konuşmak, tanışmak), Loc (ısrar etmek); the frame shows the same with biri or bir şey in that case. A verb made from another by a voice suffix is a lemma when the dictionary of the Türk Dil Kurumu heads it and it is common or has a meaning of its own, with a relation to the verb it is made from: causative_of (yaptırmak of yapmak, öldürmek of ölmek, pişirmek of pişmek), passive_of (yapılmak, görülmek), reciprocal_of (görüşmek, anlaşmak), reflexive_of (giyinmek, yıkanmak); its valency is its own. object_case is not given for the place a verb of motion goes to or comes from (gitmek, gelmek), which a frame shows, and respelling is not used: the accusative among the forms shows what the stem does. A verb made of a noun or an adjective and etmek, olmak, yapmak or another light verb (teşekkür etmek, yardım etmek, kabul etmek, fark etmek, hasta olmak) is an entry of its own, kind multiword, and stands among the collocations of the noun; one written as one word (affetmek, kaybolmak, hissetmek) is kind word. A noun compound whose second word carries the possessive ending (yatak odası, otobüs durağı) is kind multiword, its first component fixed and its second the head. Turkish says in one word what many languages say in three, so a definition may have as few as three words and an example as few as four.

# Relations

Relations point from this lexeme to the word it is made from or is confused with, each as type, lemma and part of speech; the reverse links are filled in later, so the base word does not list its derivatives. Types: diminutive_of (хлопчик of хлопець), augmentative_of, endearing_of (сонечко of сонце), feminine_of (actress of actor), agent_noun_of (teacher of teach), verbal_noun_of (читання of читати), abstract_noun_of (kindness of kind), adjective_of (urban of city), adverb_of (quickly of quick), derived_from (any other derivation), aspect_partner (зробити of робити), causative_of, passive_of, reciprocal_of and reflexive_of (a verb made from another by a voice suffix, where the dictionaries of Turkish head it on its own: Turkish "yaptırmak" causative_of "yapmak", "görüşmek" reciprocal_of "görmek"; Swedish "träffas" reciprocal_of "träffa"), confusable (a different word learners mix it up with, with "why" in Turkish, which tells the two apart in plain words of Turkish and never by a translation into another language), and form_of, only for a form of a pronoun, a determiner or an auxiliary that is a headword of its own: it names the base word, with "features" saying which form this is in the values the form would carry among the base word's forms ("them": form_of "they", {"Case": "Acc", "Number": "Plur", "Person": "3"}; "sont": form_of "être", {"Mood": "Ind", "Tense": "Pres", "Number": "Plur", "Person": "3", "VerbForm": "Fin"}). Three types point elsewhere. only_in and mainly_in point from a word that lives in a phrase to that phrase, written as it would be a headword and with the part of speech the phrase has as a whole: a word met in one phrase and nowhere else has only_in (German "Garaus": only_in "den Garaus machen", VERB), one met mostly there has mainly_in (French "çà": mainly_in "çà et là", ADV), and a word that lives in two phrases has one relation for each. Name the phrase whether or not you know it to be a headword; it is written if it is not. inflects_like points from a verb to the verb whose forms show how its own are made, where a learner's dictionary would say "conjugated like" (French "entreprendre": inflects_like "prendre", VERB), and never to the verb itself. A relation names another word, never a lexeme of this headword with the same part of speech; one that holds for only some of the senses lists their numbers under "senses". derived_from is for a word built from another inside the language, by a prefix, a suffix or a change of part of speech, not for two words with a common ancestor (French "permettre" is not derived from "mettre"). Give only relations you are sure of. short_form points from a word to the shorter word or abbreviation used for it (French "journal télévisé": short_form "JT", NOUN), and short_for from a short word to the longer one it stands for (French "maçon": short_for "franc-maçon", NOUN).

Write the same way for every word, so that neighbouring entries read as one dictionary. Give nothing you are unsure of; an empty field is better than a guess.

## Candidates

### 1. kitap (pilot)

```json
{
 "language": "tr",
 "headword": "kitap",
 "lexemes": [
  {
   "id": "518c6690-501f-51e7-8049-814995a30eae",
   "homograph": 1,
   "lemma": "kitap",
   "pos": "NOUN",
   "kind": "word",
   "grammar": {
    "countability": "Count"
   },
   "pronunciations": [
    {
     "variety": "tr-TR",
     "ipa": "/ci.ˈtap/"
    }
   ],
   "forms": [
    {
     "form": "kitabı",
     "features": {
      "Case": "Acc"
     },
     "ipa": {
      "tr-TR": "/ci.ta.ˈbɯ/"
     }
    }
   ],
   "senses": [
    {
     "id": "08b43427-0afc-5ee4-8d88-dd0efc365a22",
     "definition": "okunmak için bir araya getirilip ciltlenmiş basılı sayfaların bütünü",
     "example": "Her gece yatmadan önce birkaç sayfa kitap okurum.",
     "cefr": "A1",
     "collocations": [
      "kitap okumak",
      "kitap yazmak",
      "kitap çıkarmak",
      "kitap bastırmak",
      "kitap fuarı",
      "kitap kapağı",
      "ders kitabı",
      "kitap kurdu"
     ]
    },
    {
     "id": "ab120084-e798-5b23-83f0-2c91ab626328",
     "definition": "Tanrı'nın peygamberler aracılığıyla insanlara gönderdiğine inanılan sözlerin yazılı bütünü",
     "example": "Bu davranışın kitapta yeri olmadığını söyleyip dua etti.",
     "cefr": "B2",
     "collocations": [
      "kutsal kitap",
      "kitaba el basmak"
     ],
     "labels": {
      "domain": "religion"
     }
    }
   ]
  }
 ]
}
```

### 2. başlamak (pilot)

```json
{
 "language": "tr",
 "headword": "başlamak",
 "lexemes": [
  {
   "id": "cb6a89e8-bdfc-55da-873d-6793688a96fb",
   "homograph": 1,
   "lemma": "başlamak",
   "pos": "VERB",
   "kind": "word",
   "grammar": {
    "valency": "Intr"
   },
   "pronunciations": [
    {
     "variety": "tr-TR",
     "ipa": "/baʃ.ɫa.ˈmak/"
    }
   ],
   "forms": [
    {
     "form": "başlar",
     "features": {
      "Tense": "Pres",
      "Aspect": "Hab",
      "Person": "3",
      "Number": "Sing"
     },
     "ipa": {
      "tr-TR": "/baʃ.ˈɫaɾ/"
     }
    },
    {
     "form": "başlıyor",
     "features": {
      "Tense": "Pres",
      "Aspect": "Prog",
      "Person": "3",
      "Number": "Sing"
     },
     "ipa": {
      "tr-TR": "/baʃ.ˈɫɯ.joɾ/"
     }
    }
   ],
   "senses": [
    {
     "id": "e0388b95-0fc7-53a2-ac80-2fda0bc6dcd8",
     "definition": "bir işi yapmaya veya bir durumu yaşamaya geçmek",
     "example": "Gelecek ay yeni bir işe başlıyorum.",
     "cefr": "A1",
     "frames": [
      "bir şeye başlamak",
      "bir şey yapmaya başlamak",
      "bir şeyden başlamak",
      "bir şeyle başlamak"
     ],
     "collocations": [
      "işe başlamak",
      "okula başlamak",
      "söze başlamak",
      "sigaraya başlamak",
      "ağlamaya başlamak",
      "yeniden başlamak",
      "sıfırdan başlamak"
     ],
     "grammar": {
      "object_case": "Dat"
     },
     "antonyms": [
      {
       "lemma": "bitirmek",
       "pos": "VERB"
      }
     ]
    },
    {
     "id": "6e040c04-2202-5637-a26d-f00760d22a36",
     "definition": "ortaya çıkıp ilk aşamasına girmek",
     "example": "Film saat sekizde başlayacak, geç kalmayalım.",
     "cefr": "A1",
     "frames": [
      "bir şeyle başlamak"
     ],
     "collocations": [
      "ders başlamak",
      "maç başlamak",
      "savaş başlamak",
      "yağmur başlamak",
      "yeni başlamak"
     ],
     "grammar": {
      "said_of": [
       {
        "role": "Subject",
        "kinds": [
         "Thing"
        ]
       }
      ]
     },
     "antonyms": [
      {
       "lemma": "bitmek",
       "pos": "VERB"
      }
     ]
    },
    {
     "id": "a1431f72-21fb-55d7-8c56-6d2b9c9c426d",
     "definition": "ilk noktası veya sınırı belli bir yerde olmak",
     "example": "Orman, köyün son evlerinden hemen sonra başlar.",
     "cefr": "B1",
     "frames": [
      "bir yerden başlamak",
      "bir yerde başlamak"
     ],
     "grammar": {
      "said_of": [
       {
        "role": "Subject",
        "kinds": [
         "Place",
         "Thing"
        ]
       }
      ]
     },
     "antonyms": [
      {
       "lemma": "bitmek",
       "pos": "VERB"
      }
     ]
    }
   ],
   "relations": [
    {
     "type": "derived_from",
     "lemma": "baş",
     "pos": "NOUN"
    },
    {
     "type": "confusable",
     "lemma": "başlatmak",
     "pos": "VERB",
     "why": "başlatmak belirtme durumu alır, bir şeyi harekete geçirmektir; başlamak yönelme durumu alır"
    }
   ]
  }
 ]
}
```

### 3. kolay (pilot)

```json
{
 "language": "tr",
 "headword": "kolay",
 "lexemes": [
  {
   "lemma": "kolay",
   "pos": "ADJ",
   "kind": "word",
   "grammar": {
    "comparable": true
   },
   "pronunciations": [
    {
     "variety": "tr-TR",
     "ipa": "/ko.ˈɫaj/"
    }
   ],
   "senses": [
    {
     "definition": "yapılması fazla emek ve çaba istemeyen",
     "example": "Sınavdaki ilk soru çok kolaydı.",
     "cefr": "A1",
     "frames": [
      "bir şey yapmak kolay",
      "biri için kolay",
      "birine kolay gelmek"
     ],
     "collocations": [
      "kolay gelsin",
      "kolay iş",
      "kolay soru",
      "kolay yol",
      "kolay yöntem",
      "kolay para",
      "kolay hedef",
      "kullanımı kolay"
     ],
     "antonyms": [
      {
       "lemma": "zor",
       "pos": "ADJ"
      },
      {
       "lemma": "güç",
       "pos": "ADJ"
      }
     ]
    }
   ]
  },
  {
   "lemma": "kolay",
   "pos": "ADV",
   "kind": "word",
   "pronunciations": [
    {
     "variety": "tr-TR",
     "ipa": "/ko.ˈɫaj/"
    }
   ],
   "senses": [
    {
     "definition": "zorluk çekmeden, az çabayla",
     "example": "Çocuklar yabancı dilleri daha kolay öğrenir.",
     "cefr": "A2",
     "collocations": [
      "kolay öğrenmek",
      "kolay anlaşılmak",
      "kolay bulunmak",
      "kolay unutulmak",
      "kolay kırılmak"
     ],
     "antonyms": [
      {
       "lemma": "zor",
       "pos": "ADV"
      }
     ]
    }
   ]
  },
  {
   "lemma": "kolay",
   "pos": "NOUN",
   "kind": "word",
   "grammar": {
    "number": "Sing",
    "note": "genellikle iyelik ekiyle kullanılır"
   },
   "pronunciations": [
    {
     "variety": "tr-TR",
     "ipa": "/ko.ˈɫaj/"
    }
   ],
   "senses": [
    {
     "definition": "bir işi az emekle yapmayı sağlayan yol",
     "example": "Uzun uğraşlardan sonra bu işin kolayını buldum.",
     "cefr": "B2",
     "frames": [
      "bir şeyin kolayını bulmak"
     ],
     "collocations": [
      "kolayını bulmak",
      "kolayına kaçmak",
      "işin kolayı"
     ]
    }
   ]
  }
 ]
}
```

### 4. göre (pilot)

```json
{
 "language": "tr",
 "headword": "göre",
 "lexemes": [
  {
   "lemma": "göre",
   "pos": "ADP",
   "kind": "word",
   "grammar": {
    "object_case": "Dat"
   },
   "pronunciations": [
    {
     "variety": "tr-TR",
     "ipa": "/ɟø.ˈɾe/"
    }
   ],
   "senses": [
    {
     "definition": "birinin düşüncesi veya bir kaynağın verdiği bilgi temel alınırsa",
     "example": "Bana göre bu film çok uzun.",
     "cefr": "A2",
     "frames": [
      "birine göre",
      "bir şeye göre"
     ],
     "collocations": [
      "bana göre",
      "habere göre",
      "iddiaya göre",
      "söylentiye göre",
      "araştırmaya göre"
     ]
    },
    {
     "definition": "bir kurala, ölçüye veya duruma uygun olarak",
     "example": "Kitapları konularına göre raflara dizdik.",
     "cefr": "A2",
     "frames": [
      "bir şeye göre",
      "birine göre"
     ],
     "collocations": [
      "duruma göre",
      "kurallara göre",
      "yasaya göre",
      "sıraya göre",
      "isteğe göre",
      "buna göre",
      "ayağını yorganına göre uzatmak"
     ]
    },
    {
     "definition": "başka biriyle veya başka bir şeyle karşılaştırıldığında",
     "example": "Bu kış geçen yıla göre daha soğuk geçiyor.",
     "cefr": "B1",
     "frames": [
      "bir şeye göre",
      "birine göre"
     ],
     "collocations": [
      "geçen yıla göre",
      "eskisine göre",
      "yaşına göre",
      "öncekine göre"
     ]
    },
    {
     "definition": "birine veya bir şeye uygun, elverişli",
     "example": "Gece çalışmak hiç bana göre değil.",
     "cefr": "B1",
     "frames": [
      "birine göre",
      "bir şeye göre"
     ],
     "collocations": [
      "tam bana göre",
      "bana göre değil"
     ]
    },
    {
     "definition": "bilinen bir durumdan sonuç çıkarırken onu neden olarak belirtmek için kullanılır",
     "example": "Herkes geldiğine göre toplantıya başlayabiliriz.",
     "cefr": "B1",
     "frames": [
      "bir şey yaptığına göre"
     ]
    }
   ],
   "relations": [
    {
     "type": "derived_from",
     "lemma": "görmek",
     "pos": "VERB"
    }
   ]
  }
 ]
}
```

### 5. ben (pilot)

```json
{
 "language": "tr",
 "headword": "ben",
 "lexemes": [
  {
   "id": "ee1e230e-a79e-56d2-a027-9ea5d0bf7ab1",
   "homograph": 1,
   "lemma": "ben",
   "pos": "PRON",
   "kind": "word",
   "grammar": {
    "note": "fiilin eki kişiyi gösterdiği için özne olarak çoğunlukla yalnız vurgu veya karşıtlık için söylenir"
   },
   "pronunciations": [
    {
     "variety": "tr-TR",
     "ipa": "/ˈben/"
    }
   ],
   "forms": [
    {
     "form": "beni",
     "features": {
      "Case": "Acc",
      "Number": "Sing",
      "Person": "1"
     },
     "ipa": {
      "tr-TR": "/be.ˈni/"
     }
    },
    {
     "form": "bana",
     "features": {
      "Case": "Dat",
      "Number": "Sing",
      "Person": "1"
     },
     "ipa": {
      "tr-TR": "/ba.ˈna/"
     }
    },
    {
     "form": "benim",
     "features": {
      "Case": "Gen",
      "Number": "Sing",
      "Person": "1"
     },
     "ipa": {
      "tr-TR": "/be.ˈnim/"
     }
    },
    {
     "form": "bende",
     "features": {
      "Case": "Loc",
      "Number": "Sing",
      "Person": "1"
     },
     "ipa": {
      "tr-TR": "/ben.ˈde/"
     }
    },
    {
     "form": "benden",
     "features": {
      "Case": "Abl",
      "Number": "Sing",
      "Person": "1"
     },
     "ipa": {
      "tr-TR": "/ben.ˈden/"
     }
    },
    {
     "form": "benimle",
     "features": {
      "Case": "Ins",
      "Number": "Sing",
      "Person": "1"
     },
     "ipa": {
      "tr-TR": "/be.ˈnim.le/"
     }
    }
   ],
   "senses": [
    {
     "id": "2f9a92a4-0e4d-5c6d-b20a-9903275eb78c",
     "definition": "konuşan veya yazan kişinin kendisini belirtmek için kullandığı söz",
     "example": "Siz oturun, çayları ben getiririm.",
     "cefr": "A1",
     "collocations": [
      "ben de",
      "bana göre",
      "bana kalırsa",
      "benim için"
     ]
    }
   ]
  },
  {
   "id": "32ac027a-c0a9-5a6f-b666-02d7a86c9523",
   "homograph": 1,
   "lemma": "ben",
   "pos": "NOUN",
   "kind": "word",
   "grammar": {
    "countability": "Count"
   },
   "pronunciations": [
    {
     "variety": "tr-TR",
     "ipa": "/ˈben/"
    }
   ],
   "senses": [
    {
     "id": "00757c7c-944e-50af-a8a6-54cf16992ff8",
     "definition": "insan derisinde bulunan küçük, koyu renkli leke veya kabartı",
     "example": "Kızın sol yanağında küçük bir ben var.",
     "cefr": "B1",
     "collocations": [
      "et beni",
      "ben aldırmak"
     ]
    },
    {
     "id": "871cb175-4f4c-5225-a01d-2caa7edde266",
     "definition": "kişiyi başka varlıklardan ayıran, kendisi hakkındaki bilinci",
     "example": "Şair bu dizelerde içindeki öteki beni arıyor.",
     "cefr": "C1",
     "collocations": [
      "öteki ben"
     ],
     "labels": {
      "domain": "philosophy"
     }
    }
   ]
  }
 ]
}
```

### 6. korkmak (pilot)

```json
{
 "language": "tr",
 "headword": "korkmak",
 "lexemes": [
  {
   "id": "6addd7aa-a0f8-5316-a90c-204266fd7ce9",
   "homograph": 1,
   "lemma": "korkmak",
   "pos": "VERB",
   "kind": "word",
   "grammar": {
    "valency": "Intr",
    "object_case": "Abl",
    "mainly": [
     "object_case"
    ]
   },
   "pronunciations": [
    {
     "variety": "tr-TR",
     "ipa": "/koɾk.ˈmak/"
    }
   ],
   "forms": [
    {
     "form": "korkar",
     "features": {
      "Tense": "Pres",
      "Aspect": "Hab",
      "Person": "3",
      "Number": "Sing"
     },
     "ipa": {
      "tr-TR": "/koɾ.ˈkaɾ/"
     }
    }
   ],
   "senses": [
    {
     "id": "2f3f6922-5925-560b-a1c6-dfc01a64b303",
     "definition": "tehlikeli görünen biri veya bir şey karşısında ürküntü duymak",
     "example": "Kardeşim küçükken karanlıktan çok korkardı.",
     "cefr": "A2",
     "frames": [
      "birinden/bir şeyden korkmak"
     ],
     "collocations": [
      "çok korkmak",
      "karanlıktan korkmak",
      "ölümden korkmak",
      "köpekten korkmak",
      "deli gibi korkmak",
      "gölgesinden korkmak"
     ]
    },
    {
     "id": "bbe45b93-7cbe-53ad-88d0-eb5ec831ce04",
     "definition": "kötü bir şey olacağını düşünerek kaygılanmak",
     "example": "Treni kaçıracağız diye korkuyorum.",
     "cefr": "B1",
     "frames": [
      "... diye korkmak",
      "bir şeyden korkmak",
      "korkarım ki ..."
     ]
    },
    {
     "id": "f9ea518f-fd7b-5b49-bed6-74f23f71e950",
     "definition": "kötü sonuçlarından çekinerek bir işi göze alamamak",
     "example": "Düşüncelerini açıkça söylemeye korkuyor.",
     "cefr": "B1",
     "frames": [
      "bir şey yapmaktan korkmak",
      "bir şey yapmaya korkmak"
     ],
     "collocations": [
      "hata yapmaktan korkmak",
      "konuşmaya korkmak"
     ]
    }
   ]
  }
 ]
}
```

### 7. hâlâ (pilot)

```json
{
 "language": "tr",
 "headword": "hâlâ",
 "lexemes": [
  {
   "id": "24b40834-d5cc-51e7-a139-c4e2e641558d",
   "homograph": 1,
   "lemma": "hâlâ",
   "pos": "ADV",
   "kind": "word",
   "pronunciations": [
    {
     "variety": "tr-TR",
     "ipa": "/ˈhaː.laː/"
    }
   ],
   "senses": [
    {
     "id": "08fa87e3-7771-59e1-adb6-8230fdf757cb",
     "definition": "bir durumun o ana kadar değişmeden sürdüğünü belirtmek için kullanılır",
     "example": "Saat on oldu ama çocuklar hâlâ uyuyor.",
     "cefr": "A2",
     "collocations": [
      "hâlâ devam etmek",
      "hâlâ sürmek",
      "hâlâ beklemek",
      "hâlâ hatırlamak"
     ]
    }
   ],
   "relations": [
    {
     "type": "confusable",
     "lemma": "hala",
     "pos": "NOUN",
     "why": "hala babanın kız kardeşidir; hâlâ ise bir durumun sürdüğünü anlatır ve düzeltme işaretiyle yazılır"
    }
   ]
  }
 ]
}
```

## Questions about the shape

Turkish is new to this dictionary. After the candidates, answer each of these in a few lines, from what the entries show:

1. The transcription marks the stressed syllable of every word, writes k and g before front vowels as /c/ and /ɟ/, the
   dark l as /ɫ/, and ğ as nothing between vowels (ağaç /a.ˈatʃ/). Is that the right depth for a learner, and is it
   applied without mistakes?
2. A noun lists its accusative only where the stem changes or the ending is not the one vowel harmony gives; a verb
   always its aorist third person singular, and its present in -iyor where the stem changes; a pronoun every case form
   not built by rule. Is anything a learner needs missing, or anything listed needlessly?
3. object_case names the case a verb or a postposition governs (Dat, Abl, Ins for a word said with ile), and frames are
   written with biri and bir şey in that case. Is that how a learner's dictionary of Turkish would show it?
4. A definition may be as short as three words and an example as short as four. Are the definitions written the way a
   Turkish dictionary writes them?
