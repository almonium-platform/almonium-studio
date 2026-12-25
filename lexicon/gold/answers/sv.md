## Overall assessment

**None of the seven is quite ready to use unchanged as a house-style example.** The inflection and transcription are generally good. The more consequential problems are sense boundaries, overly restrictive definitions, and the treatment of constructions as frames or collocations.

I would use five after correction. The most useful discovery is that **ofta** can supply the two-part-of-speech example, although its slang use needs careful treatment.

I have used Swedish dictionary evidence where available, particularly *Svensk ordbok* (SO), *Folkets lexikon* and *Svenska Akademiens grammatik*. The exact division into learner senses and the CEFR levels remain editorial judgments. I have preserved existing identifiers and left identifiers absent where the supplied entry has none.

| Rank | Candidate | Verdict | What it would demonstrate |
|---|---|---|---|
| 1 | bil | **use with corrections** | Plain common-gender noun |
| 2 | liten | **use with corrections** | Irregular adjective, labelled sense |
| 3 | tycka om | **use with corrections** | Particle verb, frames, participle |
| 4 | skriva | **use with corrections** | Strong verb, several constructions |
| 5 | ofta | **use with corrections** | Two parts of speech, slang |
| — | hus | **do not use** | Unreliable sense boundaries |
| — | hos | **do not use** | Overdivision and weak definitions |

---

## 1. bil

**Use with corrections** — Excellent basic noun entry, but the definition makes four wheels obligatory and gives goods transport too much prominence.

### Review

- **Facts.** Gender, countability, forms, IPA, level and the relation to *automobil* are correct. SO explicitly qualifies the number of wheels and identifies passenger transport as the primary ordinary meaning. [SO, bil](https://svenska.se/?activeTab=so&q=bilarna)
- **Senses.** One is right. No common independent sense is missing. There is no reason to separate passenger cars, commercial vehicles and the use of a car as transport.
- **Style.** The original definition has 13 words and the example eight. Both meet the length rules. The example is particularly good. I would trim the collocations slightly to demonstrate selection.

### Corrected entry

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
          "definition": "fordon med motor och oftast fyra hjul, främst för att köra personer på väg",
          "example": "Vi tar bilen till stugan på fredag kväll.",
          "cefr": "A1",
          "collocations": [
            "köra bil",
            "åka bil",
            "ta bilen",
            "parkera bilen",
            "starta bilen",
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

---

## 2. hus

**Do not use** — The individual interpretations are largely recognizable, but their grouping would teach the model an unreliable method of dividing senses.

### Review

**Facts.** The neuter gender, unchanged indefinite plural, definite forms, pronunciations and proposed levels are sound.

The difficulty is semantic. [SO, hus](https://svenska.se/?activeTab=so&exactMatch=true&id=185690&q=hus) organizes the word around a building, a naturally enclosed space and a distinguished family. Its description of the first meaning is considerably broader than the candidate's. [Folkets lexikon](https://folkets-lexikon.csc.kth.se/folkets/service?word=hus) also includes storage.

| Sense | Assessment |
|---|---|
| 1. Building | Too narrow. A building used for storage or gatherings is still a *hus*. |
| 2. Restaurant or hotel | Genuine usage, especially *husets vin* and *huset bjuder*. Overpromoted as an independent meaning, and the definition is unnecessarily elaborate. |
| 3. Protective casing | Combines a natural shell and a manufactured casing without explaining their common meaning adequately. The latter is particularly common in compounds. |
| 4. Dynasty | Legitimate literary and historical vocabulary. The family need not be royal or formally ennobled in every use. |

- **Missing coverage.** Buildings where people gather or store things. This belongs within the first sense. The collective use referring to occupants, as in *hela huset vaknade*, is also worth considering as an extension.
- **Shade promoted to a sense.** The restaurant acting as host is a particularly clear candidate for treatment as a conventional extension.
- **Style.** All four definitions and examples satisfy the numerical limits. The second definition is strained. *Snäckan drog sig in i sitt hus* would make a better teaching example for the natural shell than *snigeln*, given the ordinary distinction between *snäcka* and *snigel*.
- **Grammar.** The definite singular restriction on sense 2 is too categorical. Moreover, the proposed sense-specific `used_in` representation should be standardized before it becomes a training example.

The dynasty example is understandable but somewhat literary and constructed. The entry would require a fresh editorial decision about its entire sense structure.

---

## 3. skriva

**Use with corrections** — Strong morphology and useful semantic distinctions, with missing basic frames and an insufficiently distinguished examination use.

### Review

- **Facts.** The strong conjugation, five forms, vowel changes, accent 2 and overall valency are correct. The first three levels are reasonable.
- **Senses.** Making written marks, composing a work and communicating in writing deserve separate treatment. The registration use is genuine. I would also distinguish taking a written examination, familiar in *skriva prov*, *skriva tenta* and *skriva högskoleprovet*. A pupil taking a test and a teacher composing one are doing different things.
- **Missing coverage.** *Skriva kontrakt* is useful conventional vocabulary. [Folkets lexikon, skriva](https://folkets-lexikon.csc.kth.se/folkets/service?word=skriva) records it alongside the ordinary writing constructions.
- **Shade.** Composing music belongs with composing a text. The candidate gets this right. Writing a letter and communicating with somebody by letter do overlap, but the latter has enough independent grammatical behavior to retain.
- **Frames.** The most conspicuous omission is plain `skriva ngt`. The example in sense 1 actually illustrates that missing frame. The communicative sense needs `skriva till ngn att ...`.
- **Style.** All supplied definitions and examples meet the length rules. *I stället för i tal* is unnecessary and the restriction to handwriting and keys is overly specific. The registration example makes an unnecessary categorical claim about what the reader must do.

I retain the reflexive registration use under *skriva* because your explicit rule calls for reflexive uses with independent meanings to be represented as senses. Swedish dictionaries also sometimes give *skriva sig* separate lookup treatment.

### Corrected entry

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
          "definition": "forma bokstäver, siffror eller andra tecken som går att läsa",
          "example": "Kan du skriva ditt namn och din adress här?",
          "cefr": "A1",
          "frames": [
            "skriva ngt",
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
            "skriva med stora bokstäver"
          ]
        },
        {
          "id": "96046f82-5711-539c-a770-2d34449ce58f",
          "definition": "skapa en text eller sätta samman ett stycke musik",
          "example": "Min dröm är att skriva en roman om havet.",
          "cefr": "A2",
          "frames": [
            "skriva ngt",
            "skriva ngt om ngn/ngt",
            "skriva om ngn/ngt",
            "skriva för ngn/ngt"
          ],
          "collocations": [
            "skriva en bok",
            "skriva en artikel",
            "skriva en uppsats",
            "skriva dikter",
            "skriva dagbok",
            "skriva musik",
            "skriva en låt"
          ]
        },
        {
          "id": "a2564364-9bc2-5b87-a46e-af3b582e56c6",
          "definition": "meddela eller berätta något för någon genom en text",
          "example": "Hon skrev till mig att tåget var försenat.",
          "cefr": "A2",
          "frames": [
            "skriva till ngn",
            "skriva ngt till ngn",
            "skriva att ...",
            "skriva till ngn att ..."
          ],
          "collocations": [
            "skriva brev",
            "skriva ett mejl",
            "skriva ett meddelande",
            "skriva till varandra"
          ]
        },
        {
          "definition": "göra ett prov genom att lämna svar i text",
          "example": "I morgon ska vi skriva prov i matematik.",
          "cefr": "B1",
          "grammar": {
            "valency": "Tr"
          },
          "frames": [
            "skriva ngt"
          ],
          "collocations": [
            "skriva prov",
            "skriva en tenta",
            "skriva högskoleprovet"
          ]
        },
        {
          "id": "2b7029b2-0125-52bd-afda-6317a476621a",
          "definition": "anmäla en adress som den plats där man bor",
          "example": "Jag skrev mig på den nya adressen i juni.",
          "cefr": "B2",
          "frames": [
            "skriva sig på ngt",
            "skriva sig hos ngn",
            "skriva sig i ngt",
            "vara skriven på ngt",
            "vara skriven i ngt"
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

I have left *skriva kontrakt* out of the corrected collocations because its conventional meaning of entering into an agreement is not adequately explained by any of those five definitions. It deserves separate consideration under your rule for fixed expressions.

---

## 4. liten

**Use with corrections** — A particularly valuable adjective example, provided the definitions and the distinction between size, amount and significance are tightened.

### Review

- **Facts.** The irregular paradigm is correct, including *små*, *lilla*, *mindre* and *minst*. The IPA and accent are also correct under the specified conventions. [Folkets lexikon, liten](https://folkets-lexikon.csc.kth.se/folkets/service?word=liten)
- **Senses.** The four-way division is defensible. The first needs clearer coverage of amounts and duration. The third needs to capture low degree or importance.
- **Missing coverage.** A small quantity or short duration, as in *en liten summa* and *en liten stund*, deserves explicit coverage. These can be included in the early senses without multiplying them.
- **Shade.** Separate senses for low probability, slight differences and minor mistakes would be excessive. The candidate correctly groups them.
- **Style.** All four definitions and examples meet the word limits. The first definition is awkward Swedish. The third relies on *större*, which is a comparative of the antonym and makes for a weak explanation. The fourth is too prescriptive about the speaker's feelings.
- **Grammar.** *Stackars liten* does not demonstrate attributive use. *Lilla gumman* and *lille gubben* can also be patronizing. They are poor unqualified examples for a purely affectionate label.
- **Collocations.** *Liten bokstav* means a lowercase letter, which is a separate conventional distinction from physical size. I would leave it out here.
- **Relation.** The distinction from *lite* is worth retaining, with a more accurate explanation of the adjective's range.

### Corrected entry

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
        "irregular": true,
        "comparable": true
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
          "definition": "begränsad i storlek, mängd eller längd jämfört med det vanliga",
          "example": "Jackan är redan för liten för mig.",
          "cefr": "A1",
          "frames": [
            "för liten för ngn/ngt"
          ],
          "collocations": [
            "liten lägenhet",
            "litet hus",
            "liten grupp",
            "en liten bit",
            "en liten summa",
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
          "definition": "ung och ännu inte fullt vuxen",
          "example": "Hon är för liten för att gå hem ensam.",
          "cefr": "A1",
          "frames": [
            "för liten för att + inf"
          ],
          "collocations": [
            "små barn",
            "en liten flicka",
            "en liten pojke",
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
          "definition": "begränsad i fråga om betydelse, styrka eller grad",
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
          "definition": "kär och nära den som talar",
          "example": "Kom hit, lilla vän, så ska jag trösta dig.",
          "cefr": "B1",
          "collocations": [
            "lilla vän",
            "min lilla älskling"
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
          "why": "lite anger mängd eller grad (lite vatten, lite trött), medan liten böjs efter substantivet (en liten bil, ett litet hus)"
        }
      ]
    }
  ]
}
```

The affectionate use is the least straightforward sense to define under a rule that requires adjective phrases. Its function is partly pragmatic. The label and example do important explanatory work here.

---

## 5. hos

**Do not use** — The entry teaches overdivision of a grammatical word and confuses explanations of a preposition with descriptions of particular situations.

### Review

**Facts.** `/ˈhʊs/` is correct. The word class is right. There is no reason for a regional label. The basic distinctions are recognizable, and none of the levels is wildly implausible.

**Senses.** Five is excessive for this learner entry. I would start with three.

| Proposed grouping | Candidate senses | Typical uses |
|---|---|---|
| At somebody's place or in somebody's company | 1 and 4 | *bo hos någon*, *stanna hos någon* |
| In dealings with or associated with somebody or an institution | 3 | *vara anställd hos någon*, *ansöka hos en myndighet* |
| In a person, group, thing or somebody's work | 2 and 5 | *ett drag hos någon*, *vanligt hos barn*, *ett tema hos en författare* |

The location and company uses could reasonably be distinguished in a more expansive learner dictionary. The author-and-works use is the least convincing independent sense. The locative behavior of *hos* is discussed in [Svenska Akademiens grammatik, volume 3](https://svenska.se/SAG_Volym_3.pdf).

- **Missing coverage.** Distribution or occurrence within a group, species or population. *Det är vanligt hos barn* is a central learner use, currently relegated to a collocation under an inadequate definition.
- **Shade.** Sense 5 is an extension of the association or occurrence meaning. Sense 4 also overlaps substantially with sense 1.
- **Style.** The numerical limits are met throughout. *Som en egenskap, en känsla eller ett drag som någon har* does not define the contribution of the preposition. The third definition is a list of possible relationships. The fifth unnecessarily restricts the construction to certain creative professions.
- **Examples.** Generally natural. *Hon har arbetat hos samma företag i tjugo år* is possible, although *på samma företag* would often be the more immediate choice.
- **Frames.** `ngt hos ngn/ngt` is useful but misses the most basic `hos ngn` and `hos ngt`. Several frames primarily describe the governing verb.
- **Collocations.** *Hos doktorn*, *hos tandläkaren*, *hos frisören* and *hos polisen* are close to the generic prepositional combinations the house rules exclude.
- **Relations.** The distinction from *till* is valuable. The distinction from *vid* is too approximate to serve as a general rule.

I would commission a replacement specifically designed to demonstrate the treatment of prepositions.

---

## 6. tycka om

**Use with corrections** — An excellent particle-verb example once the pronunciation convention and incomplete collocations are resolved.

### Review

- **Facts.** Conjugation 2, transitivity, components, separability, inflected spellings and *omtyckt* are correct. The distinction between stressed *om* and the preposition in *Vad tycker du om filmen?* is especially valuable.
- **Pronunciation.** The supplied `/ˌtʏ.ka ˈɔm/` represents the prominence of the particle sensibly, but it conflicts with the literal requirement for a primary stress mark on every word. It also gives no accent for the multiword reading. I recommend an explicit exception for particle verbs, discussed below. For the corrected JSON I preserve the sensible phrase-level stress notation and represent the accent of the verbal component in the available accent field.
- **Senses.** One general liking sense is sufficient. Affection for a person and enjoyment of an activity need no separate numbering. No common independent sense is missing. The opinion construction belongs to *tycka*.
- **Style.** The definition and example satisfy the limits and are natural. All three frames are worthwhile.
- **Collocations.** *Tycka mycket om*, *tycka bättre om* and *tycka mest om* are useful constructions, but the supplied strings end with an unfilled complement. Give complete conventional combinations or represent the construction in a frame.
- **Antonym.** *Ogilla* is sound.

### Corrected entry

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
          "ipa": "/ˌtʏ.ka ˈɔm/",
          "accent": 2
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
            "VerbForm": "Part",
            "Tense": "Past"
          },
          "ipa": {
            "sv-SE": "/ˈɔm.ˌtʏkt/"
          }
        }
      ],
      "senses": [
        {
          "id": "ac1096c4-76a5-5dca-8f0c-71b25e909c8e",
          "definition": "känna att någon eller något är trevligt eller behagligt",
          "example": "Jag tycker om att läsa i sängen på kvällarna.",
          "cefr": "A1",
          "frames": [
            "tycka om ngn/ngt",
            "tycka om att + inf",
            "tycka om att ...",
            "tycka bättre om ngn/ngt än ngn/ngt"
          ],
          "collocations": [
            "tycka om varandra",
            "tycka om sig själv",
            "tycka om att läsa",
            "tycka om att laga mat"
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
          "why": "i tycka om är om betonat, medan om är obetonat när man frågar efter en åsikt (Vad tycker du om filmen?)"
        }
      ]
    }
  ]
}
```

**Before using this example**, settle the multiword accent convention. A single `accent` value is an imperfect fit for a phrase. If you keep the field strictly for the word accent of the entire orthographic lemma, omit it here instead.

---

## 7. ofta

**Use with corrections** — A good ordinary adverb entry that misses a documented slang interjection and includes a defective fixed expression.

### Review

- **Facts.** `/ˈɔf.ta/`, accent 2, comparability, A1 and the antonym *sällan* are correct. [Folkets lexikon, ofta](https://folkets-lexikon.csc.kth.se/folkets/service?word=ofta)
- **Missing part of speech.** *Ofta!* is used as an incredulous or surprised reaction in youth slang. The distinction between interjection and sentence adverbial is documented in a [University of Gothenburg study of Swedish youth language](https://gupea.ub.gu.se/server/api/core/bitstreams/8efec4d8-3f82-47eb-8ecf-77a9d275bb9e/content#page=19), and [Swedish Wiktionary](https://sv.wiktionary.org/wiki/ofta) separately heads the interjection.
- **Missing sense.** Sentence-initial ironic rejection, as in *Ofta jag skulle göra det!*, is also attested. Its exact grammatical analysis is less settled. I include it as a marked adverbial sense because it modifies a whole proposition and has a distinctive construction.
- **Shade.** Repeated occasions and frequency across cases belong together in the ordinary adverbial sense.
- **Style.** The original definition has nine words and the example nine. The definition is acceptable. The example combines two frequency indications somewhat unnecessarily.
- **Collocations.** Replace *titt och ofta* with the established *allt som oftast*. The other familiar expression is *titt som tätt*, which cannot be listed here because it lacks the headword.
- **Forms.** *Oftare* and *oftast* are regular. I omit them under your general generation rule, assuming that the generator handles comparable adverbs.

### Corrected entry

```json
{
  "language": "sv",
  "headword": "ofta",
  "lexemes": [
    {
      "homograph": 1,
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
          "definition": "många gånger eller vid en stor del av alla tillfällen",
          "example": "Vi äter ofta middag hos mina föräldrar.",
          "cefr": "A1",
          "collocations": [
            "hur ofta",
            "ganska ofta",
            "alltför ofta",
            "inte så ofta",
            "så ofta som möjligt",
            "allt oftare",
            "allt som oftast",
            "ofta förekommande"
          ],
          "antonyms": [
            {
              "lemma": "sällan",
              "pos": "ADV"
            }
          ]
        },
        {
          "definition": "används för att visa att man tycker att något är väldigt osannolikt",
          "example": "Ofta jag skulle betala så mycket för en tröja!",
          "cefr": "B2",
          "grammar": {
            "sentence_place": [
              "Start"
            ],
            "beside": [
              {
                "side": "Before",
                "kinds": [
                  "Clause"
                ]
              }
            ]
          },
          "labels": {
            "formality": "slang",
            "attitude": [
              "ironic"
            ]
          }
        }
      ]
    },
    {
      "homograph": 2,
      "lemma": "ofta",
      "pos": "INTJ",
      "kind": "word",
      "pronunciations": [
        {
          "variety": "sv-SE",
          "ipa": "/ˈɔf.ta/",
          "accent": 2
        }
      ],
      "senses": [
        {
          "definition": "används för att uttrycka förvåning eller tvivel på något man hört",
          "example": "Ofta, fick du verkligen jobbet direkt?",
          "cefr": "B2",
          "grammar": {
            "stands_alone": true
          },
          "labels": {
            "formality": "slang"
          }
        }
      ]
    }
  ]
}
```

This is the most editorially uncertain of the five proposed examples. In particular, I would seek a contemporary native editorial check on the slang examples before using them for large-scale generation. The evidence establishes the uses, but does not establish that all modern learner dictionaries would give them this exact division.

---

# Questions about the shape

## 1. Pronunciation and word accent

**Keep the separate `accent` field.** It is useful information for Swedish learners, particularly because stress and vowel length alone cannot distinguish pairs such as *anden* and *tomten*. A separate field keeps broad IPA readable and makes word accent available for teaching and filtering.

The single-word transcriptions supplied here are good under your conventions.

| Form | Transcription | Assessment |
|---|---|---|
| bilen | `/ˈbiː.lɛn/` | Correct |
| bilarna | `/ˈbiː.la.ɳa/` | Correct retroflexion |
| huset | `/ˈhʉː.sɛt/` | Correct |
| skriver | `/ˈskriː.vɛr/` | Correct |
| skrivit | `/ˈskriː.vɪt/` | Correct |
| liten | `/ˈliː.tɛn/` | Correct |
| mindre | `/ˈmɪn.drɛ/` | Correct |
| ofta | `/ˈɔf.ta/` | Correct |
| hos | `/ˈhʊs/` | Correct |

Unstressed `/ɛ/` is a defensible broad transcription convention. Actual speech often has a more reduced vowel or loses it altogether. There is no need to introduce those details here.

I would make three changes to the specification.

1. **Make an explicit exception for particle verbs.** Permit secondary stress on the verb and primary stress on the particle, as in `/ˌtʏ.ka ˈɔm/`.
2. **Clarify how multiword accent is stored.** Ideally attach accent to the relevant component. A single field for an entire phrase will eventually become ambiguous.
3. **Allow exceptional accent information on forms.** The current absolute prohibition loses useful distinctions where inflection changes the word accent unpredictably.

There is also an error in the general pronunciation instructions themselves. Swedish *vatten* has **accent 2**, so it should be removed from the examples of accent 1. This is worth correcting before using the prompt at scale. [Swedish pronunciation of vatten](https://en.wiktionary.org/wiki/vatten#Swedish)

The rule that every word stressed after its first syllable has accent 1 is also too sweeping. Treat it as a tendency and prefer dictionary evidence.

## 2. Forms and paradigms

**The core inventory is well chosen.** I would keep all the noun cells and the duplication of adjective forms with distinct grammatical features.

| Category | Recommendation |
|---|---|
| Nouns | Keep all three forms, including an unchanged plural. |
| Verbs | Keep present, preterite, supine, imperative and past participle where available. |
| Adjectives | Keep neuter, plural and definite separately, including identical spellings. |
| Comparison | Keep irregular comparative and superlative forms. Extend the rule explicitly to adverbs. |
| Pronouns and determiners | Keep full paradigms as proposed. |

Four refinements are particularly important.

- **Past participles need exceptions.** An *en* form does not invariably predict every other form without lexical and morphological knowledge. Permit explicitly listed irregular neuter and plural forms where needed.
- **Present participles need a generation rule.** Ordinary *skrivande* can be generated, but the specification should say how.
- **Separate comparison from inflection.** Some adjectives are comparable through *mer* and *mest*. A Boolean `comparable` alone does not say which formation to generate.
- **Clarify s-verbs and defective verbs.** Require imperatives and participles only where they actually exist in the relevant use.

There is no need to remove the two records for *stora*. They represent different grammatical cells, which is useful for production and morphological analysis.

## 3. Particle verbs and verbs in -s

**Yes, with a distinction between lexical treatment and printed placement.**

Swedish dictionaries commonly provide dedicated lookup treatment for particle verbs, sometimes within the main verb's article and sometimes as separate searchable expressions. Representing *tycka om* independently is a good decision for a digital learner dictionary.

The separability flag needs a Swedish-specific explanation.

- *Jag tycker mycket om henne.*
- *Jag tycker inte om kaffe.*
- *Tycker du om musik?*

These show that material can intervene between verb and particle. They also illustrate why a generator should learn Swedish constituent order separately from the flag. An ordinary direct object cannot simply be inserted between them.

For *-s* verbs, the distinction in the proposed rules is sound. [Svenska Akademiens grammatik, volume 2](https://svenska.se/SAG_Volym_2.pdf#page=560) discusses the grammatical distinction between deponent and passive uses.

| Word | Recommended treatment |
|---|---|
| hoppas | Independent lemma |
| andas | Independent lemma |
| trivas | Independent lemma |
| träffas | Independent reciprocal lemma |
| ses | Independent lemma for its conventional reciprocal uses |
| skrivas | Regular passive form where it simply means being written |
| byggas | Regular passive form where it simply means being built |

One caution concerns `passive_of` for *finnas*. Its ordinary existential meaning is lexicalized. Any relation to *finna* should not lead the generator to interpret existential *finnas* as an ordinary productive passive.

## 4. Frames

**Yes.** `ngn`, `ngt` and `ngns` are recognizable Swedish dictionary conventions. `att + inf` and `att ...` are useful, consistent representations of infinitival and finite complements. Individual Swedish dictionaries use somewhat different typography and abbreviations.

The more important issue is selecting the frames.

| Good frame | What it teaches |
|---|---|
| `skriva ngt` | Direct object |
| `skriva till ngn` | Recipient |
| `skriva ngt till ngn` | Object and recipient |
| `skriva till ngn att ...` | Recipient and finite clause |
| `tycka om ngn/ngt` | Particle verb with object |
| `tycka om att + inf` | Infinitival complement |
| `tycka om att ...` | Finite complement |
| `skriva sig på ngt` | Reflexive construction |
| `för liten för att + inf` | Adjective with infinitival complement |

I would add three explicit instructions to the prompt.

- Give the uncomplicated direct-object frame whenever it is a central construction of the sense.
- Include a freely chosen instrument, place or manner only when the construction teaches something useful about this particular word.
- Distinguish stressed particles from unstressed prepositions in the underlying representation. *Skriva om en bok* can mean writing about a book or rewriting one, depending on stress. The present frame strings alone cannot reliably distinguish these.

---

## Final selection

I would show **bil, liten, tycka om, skriva, ofta**, in that order, using the corrected versions.

| Required coverage | Example |
|---|---|
| Plain noun | **bil** |
| Verb with frames | **skriva** |
| Adjective | **liten** |
| Two parts of speech | **ofta** |
| Labelled sense | **liten**, **ofta** |
| Multiword particle verb | **tycka om** |
| Irregular inflection | **liten**, **skriva** |
| Reflexive sense | **skriva** |

There is no convincing regional sense among the seven. The labelled senses satisfy your stated alternative.

For a production prompt, I would also obtain a less debatable two-part-of-speech candidate, preferably **rätt** or **svar** with another suitable multi-POS candidate if needed. Of those, **rätt** is the stronger choice because its ordinary noun, adjective and adverb uses are independently established. That would let *ofta* be evaluated on its merits without making the house style depend on the finer grammatical analysis of youth slang.