### 1. meenemen

**do not use** — The sense list misses doing something additional in passing and being emotionally affected, the first definition confuses taking with having, and the English `why` and placeholder in a collocation violate explicit rules.

The two existing senses deserve separate numbers. Taking a person and taking an object belong together. *Als je toch schoonmaakt, neem dan de trap ook even mee* illustrates the missing additional-task sense. *Het overlijden van zijn vrouw heeft hem erg meegenomen* illustrates the emotional one. The distinction drawn between *meenemen* and *meebrengen* is also too categorical. The strong forms themselves are correct, including *namen mee*.

### 2. uitnodigen

**use with corrections** — The two senses are justified, but the figurative definition excludes undesirable consequences, the invitation frames are incomplete, and the ordinary present forms are redundant.

```json
{
  "language": "nl",
  "headword": "uitnodigen",
  "lexemes": [
    {
      "id": "1ee04482-cc54-5d40-8ba5-1fb0340db073",
      "homograph": 1,
      "lemma": "uitnodigen",
      "pos": "VERB",
      "kind": "word",
      "components": [
        {
          "text": "uit",
          "lemma": "uit",
          "inflection": "fixed"
        },
        {
          "text": "nodigen",
          "lemma": "nodigen",
          "inflection": "fixed"
        }
      ],
      "grammar": {
        "conjugation": "weak",
        "irregular": false,
        "auxiliary": "have",
        "separable": true,
        "separable_prefix": "uit"
      },
      "pronunciations": [
        {
          "variety": "nl-NL",
          "ipa": "/ˈœy̯tˌnoːdəɣə(n)/"
        },
        {
          "variety": "nl-BE",
          "ipa": "/ˈœy̯tˌnoːdəɣə(n)/"
        }
      ],
      "forms": [
        {
          "form": "nodigde uit",
          "features": {
            "Mood": "Ind",
            "Tense": "Past",
            "Number": "Sing",
            "VerbForm": "Fin"
          }
        },
        {
          "form": "uitgenodigd",
          "features": {
            "Tense": "Past",
            "VerbForm": "Part"
          }
        }
      ],
      "senses": [
        {
          "id": "b08d98bc-e1a0-5e55-ad4b-ebbec4796ca4",
          "definition": "iemand vragen ergens te komen of aan iets mee te doen",
          "example": "We nodigen al onze buren uit voor het feest.",
          "cefr": "A2",
          "frames": [
            "iemand uitnodigen",
            "iemand uitnodigen voor iets",
            "iemand uitnodigen op iets",
            "iemand uitnodigen tot iets",
            "iemand uitnodigen om iets te doen"
          ],
          "collocations": [
            "van harte uitnodigen",
            "persoonlijk uitnodigen",
            "te eten uitnodigen",
            "gasten uitnodigen",
            "uitnodigen voor een feestje",
            "uitnodigen voor een gesprek"
          ],
          "grammar": {
            "valency": "Tr",
            "note": "Bij een feest komt in België ook het voorzetsel op veel voor."
          }
        },
        {
          "id": "0c06b362-4d65-5d17-9ad3-77eb6d358741",
          "definition": "mensen ertoe aanzetten om iets te doen",
          "example": "Het rustige park nodigt uit tot een lange wandeling.",
          "cefr": "B2",
          "frames": [
            "uitnodigen tot iets",
            "uitnodigen om iets te doen",
            "iemand uitnodigen tot iets"
          ],
          "collocations": [
            "uitnodigen tot nadenken",
            "uitnodigen tot lezen",
            "uitnodigen tot misbruik"
          ],
          "grammar": {
            "valency": "Intr",
            "mainly": [
              "valency"
            ]
          },
          "labels": {
            "figurative": true
          }
        }
      ]
    }
  ]
}
```

### 3. opbellen

**use with corrections** — One sense is sufficient and the original definition and example are excellent, but the transcription obscures the compound boundary, and the final frame describes an ordinary purpose clause.

```json
{
  "language": "nl",
  "headword": "opbellen",
  "lexemes": [
    {
      "id": "59e75c2e-c29b-54e5-a6da-7706fe4be40a",
      "homograph": 1,
      "lemma": "opbellen",
      "pos": "VERB",
      "kind": "word",
      "components": [
        {
          "text": "op",
          "lemma": "op",
          "inflection": "fixed"
        },
        {
          "text": "bellen",
          "lemma": "bellen",
          "inflection": "fixed"
        }
      ],
      "grammar": {
        "valency": "Tr",
        "conjugation": "weak",
        "irregular": false,
        "auxiliary": "have",
        "separable": true,
        "separable_prefix": "op",
        "respelling": [
          {
            "change": "ll",
            "to": "l",
            "examples": [
              "bel op",
              "opgebeld"
            ]
          }
        ]
      },
      "pronunciations": [
        {
          "variety": "nl-NL",
          "ipa": "/ˈɔbˌbɛlə(n)/"
        },
        {
          "variety": "nl-BE",
          "ipa": "/ˈɔbˌbɛlə(n)/"
        }
      ],
      "forms": [
        {
          "form": "belde op",
          "features": {
            "Mood": "Ind",
            "Tense": "Past",
            "Number": "Sing",
            "VerbForm": "Fin"
          }
        },
        {
          "form": "opgebeld",
          "features": {
            "Tense": "Past",
            "VerbForm": "Part"
          }
        }
      ],
      "senses": [
        {
          "id": "b02b3243-f841-59fc-b0e3-b1b4785989f9",
          "definition": "via de telefoon contact zoeken met iemand",
          "example": "Ik bel je vanavond op als ik thuis ben.",
          "cefr": "A1",
          "frames": [
            "iemand opbellen",
            "iemand opbellen over iets"
          ],
          "collocations": [
            "even opbellen",
            "meteen opbellen",
            "de dokter opbellen",
            "de politie opbellen"
          ]
        }
      ],
      "relations": [
        {
          "type": "derived_from",
          "lemma": "bellen",
          "pos": "VERB"
        }
      ]
    }
  ]
}
```

The original pronunciation can reflect ordinary connected speech. The revised transcription makes the assimilation of *p* before *b* explicit while retaining the two parts. Calling without naming the recipient does not require another sense or, in my judgment, a `mainly` qualification.

### 4. bijdragen

**use with corrections** — The two senses are well chosen, but the causal definition is too narrow, the financial construction with *in* is missing, and the irregular paradigm needs consistent marking.

```json
{
  "language": "nl",
  "headword": "bijdragen",
  "lexemes": [
    {
      "id": "67567dd0-ff5a-56b0-a080-c7331819ddb6",
      "homograph": 1,
      "lemma": "bijdragen",
      "pos": "VERB",
      "kind": "word",
      "components": [
        {
          "text": "bij",
          "lemma": "bij",
          "inflection": "fixed"
        },
        {
          "text": "dragen",
          "lemma": "dragen",
          "inflection": "fixed"
        }
      ],
      "grammar": {
        "conjugation": "strong",
        "irregular": true,
        "auxiliary": "have",
        "separable": true,
        "separable_prefix": "bij",
        "valency": "Both",
        "respelling": [
          {
            "change": "a",
            "to": "aa",
            "examples": [
              "draag bij",
              "draagt bij"
            ]
          }
        ]
      },
      "pronunciations": [
        {
          "variety": "nl-NL",
          "ipa": "/ˈbɛi̯ˌdraːɣə(n)/"
        },
        {
          "variety": "nl-BE",
          "ipa": "/ˈbɛi̯ˌdraːɣə(n)/"
        }
      ],
      "forms": [
        {
          "form": "droeg bij",
          "features": {
            "Mood": "Ind",
            "Tense": "Past",
            "Number": "Sing",
            "VerbForm": "Fin"
          }
        },
        {
          "form": "bijgedragen",
          "features": {
            "Tense": "Past",
            "VerbForm": "Part"
          }
        }
      ],
      "senses": [
        {
          "id": "51d0544d-e3bd-5369-a8d1-aeaedf759733",
          "definition": "een van de oorzaken van iets zijn",
          "example": "Voldoende slaap draagt bij aan een goede gezondheid.",
          "cefr": "B1",
          "grammar": {
            "valency": "Intr"
          },
          "frames": [
            "bijdragen aan iets",
            "bijdragen tot iets"
          ],
          "collocations": [
            "in belangrijke mate bijdragen",
            "aanzienlijk bijdragen",
            "wezenlijk bijdragen",
            "positief bijdragen",
            "bijdragen aan het succes",
            "bijdragen aan de ontwikkeling"
          ]
        },
        {
          "id": "719d9d44-0a3b-556d-a64a-27d23b8655a9",
          "definition": "samen met anderen iets geven of doen voor een gemeenschappelijk doel",
          "example": "Elke buur heeft tien euro bijgedragen aan het straatfeest.",
          "cefr": "B1",
          "grammar": {
            "valency": "Both"
          },
          "frames": [
            "bijdragen aan iets",
            "iets bijdragen aan iets",
            "iets bijdragen",
            "bijdragen in iets",
            "iets bijdragen in iets"
          ],
          "collocations": [
            "zijn steentje bijdragen",
            "bijdragen in de kosten",
            "financieel bijdragen",
            "actief bijdragen",
            "geld bijdragen",
            "ideeën bijdragen"
          ]
        }
      ],
      "relations": [
        {
          "type": "derived_from",
          "lemma": "dragen",
          "pos": "VERB"
        },
        {
          "type": "inflects_like",
          "lemma": "dragen",
          "pos": "VERB"
        }
      ]
    }
  ]
}
```

Contributing money, ideas or written material belongs to the second sense. Separate numbers for those objects would teach the model to split senses too readily. The revised example also removes the ambiguity about whether ten euros was the collective or individual contribution.

### 5. afwachten

**use with corrections** — The definition wrongly implies complete inactivity, and the frames omit the very common construction with an indirect question.

```json
{
  "language": "nl",
  "headword": "afwachten",
  "lexemes": [
    {
      "id": "8a59094b-1593-5870-93fb-d869646ccf62",
      "homograph": 1,
      "lemma": "afwachten",
      "pos": "VERB",
      "kind": "word",
      "components": [
        {
          "text": "af",
          "lemma": "af",
          "inflection": "fixed"
        },
        {
          "text": "wachten",
          "lemma": "wachten",
          "inflection": "fixed"
        }
      ],
      "grammar": {
        "valency": "Both",
        "conjugation": "weak",
        "irregular": false,
        "auxiliary": "have",
        "separable": true,
        "separable_prefix": "af"
      },
      "pronunciations": [
        {
          "variety": "nl-NL",
          "ipa": "/ˈɑfˌʋɑxtə(n)/"
        },
        {
          "variety": "nl-BE",
          "ipa": "/ˈɑfˌwɑxtə(n)/"
        }
      ],
      "forms": [
        {
          "form": "wachtte af",
          "features": {
            "Mood": "Ind",
            "Tense": "Past",
            "Number": "Sing",
            "VerbForm": "Fin"
          }
        },
        {
          "form": "afgewacht",
          "features": {
            "Tense": "Past",
            "VerbForm": "Part"
          }
        }
      ],
      "senses": [
        {
          "id": "5b4b0e6e-e0b2-5354-85d2-409aff0c2db9",
          "definition": "nog geen actie ondernemen tot iets gebeurt of duidelijk wordt",
          "example": "Ik wacht nog even af of de pijn vanzelf verdwijnt.",
          "cefr": "B1",
          "frames": [
            "iets afwachten",
            "afwachten of iets gebeurt",
            "afwachten hoe iets afloopt"
          ],
          "collocations": [
            "zijn beurt afwachten",
            "de uitslag afwachten",
            "het juiste moment afwachten",
            "de ontwikkelingen afwachten",
            "een antwoord afwachten",
            "rustig afwachten",
            "geduldig afwachten",
            "in spanning afwachten"
          ]
        }
      ],
      "relations": [
        {
          "type": "derived_from",
          "lemma": "wachten",
          "pos": "VERB"
        },
        {
          "type": "confusable",
          "lemma": "verwachten",
          "pos": "VERB",
          "why": "Wie iets verwacht, denkt dat het zal gebeuren. Wie iets afwacht, wil eerst zien wat er gebeurt."
        }
      ]
    }
  ]
}
```

I would keep one sense. Waiting for a particular event and waiting to see how things develop are close enough here. *Het is nog maar afwachten* likewise does not warrant an independent sense under the house rules. The original present-tense person values are correct, although the form is predictable.

### 6. aanvragen

**use with corrections** — The entry misses the ordinary music-request sense, unnecessarily mentions a form in its definition, and needs the mixed inflection and consistent pronunciation notation.

```json
{
  "language": "nl",
  "headword": "aanvragen",
  "lexemes": [
    {
      "id": "55058ca2-63a1-516f-89fe-4323e10ee7c0",
      "homograph": 1,
      "lemma": "aanvragen",
      "pos": "VERB",
      "kind": "word",
      "components": [
        {
          "text": "aan",
          "lemma": "aan",
          "inflection": "fixed"
        },
        {
          "text": "vragen",
          "lemma": "vragen",
          "inflection": "fixed"
        }
      ],
      "grammar": {
        "irregular": true,
        "conjugation": "mixed",
        "valency": "Tr",
        "auxiliary": "have",
        "separable": true,
        "separable_prefix": "aan",
        "respelling": [
          {
            "change": "a",
            "to": "aa",
            "examples": [
              "vraag aan",
              "aangevraagd"
            ]
          }
        ]
      },
      "pronunciations": [
        {
          "variety": "nl-NL",
          "ipa": "/ˈaːnˌvraːɣə(n)/"
        },
        {
          "variety": "nl-BE",
          "ipa": "/ˈaːnˌvraːɣə(n)/"
        }
      ],
      "forms": [
        {
          "form": "vroeg aan",
          "features": {
            "Mood": "Ind",
            "Tense": "Past",
            "Number": "Sing",
            "VerbForm": "Fin"
          }
        },
        {
          "form": "aangevraagd",
          "features": {
            "Tense": "Past",
            "VerbForm": "Part"
          }
        }
      ],
      "senses": [
        {
          "id": "7561de87-1165-50d0-aed4-d23cd5c874f9",
          "definition": "officieel verzoeken om iets te krijgen of te laten gebeuren",
          "example": "Je moet een nieuw paspoort bij de gemeente aanvragen.",
          "cefr": "A2",
          "frames": [
            "iets aanvragen",
            "iets aanvragen bij iemand",
            "iets aanvragen bij iets",
            "iets aanvragen voor iemand",
            "iets aanvragen voor iets"
          ],
          "collocations": [
            "een vergunning aanvragen",
            "subsidie aanvragen",
            "een uitkering aanvragen",
            "een paspoort aanvragen",
            "een visum aanvragen",
            "een offerte aanvragen",
            "asiel aanvragen",
            "het faillissement aanvragen",
            "online aanvragen"
          ]
        },
        {
          "id": "14a9074c-11d6-4d3e-8def-47a41c73d069",
          "definition": "verzoeken om een bepaald lied of muziekstuk te laten horen",
          "example": "Ik heb voor mijn zus een liedje aangevraagd op de radio.",
          "cefr": "B1",
          "frames": [
            "iets aanvragen",
            "iets aanvragen voor iemand",
            "iets aanvragen bij iemand"
          ],
          "collocations": [
            "een plaatje aanvragen",
            "een nummer aanvragen",
            "een liedje aanvragen"
          ]
        }
      ],
      "relations": [
        {
          "type": "derived_from",
          "lemma": "vragen",
          "pos": "VERB"
        },
        {
          "type": "inflects_like",
          "lemma": "vragen",
          "pos": "VERB"
        }
      ]
    }
  ]
}
```

Applications for documents, benefits, permission and legal proceedings are applications of the first sense. Requesting a song has a sufficiently distinct conventional meaning to merit its own number.

### Recommendation

| Choice | Candidate | Reason |
|---|---|---|
| **First choice** | **3. opbellen** | A single clear sense, an excellent elementary definition and a natural example with the object between the verb and its particle. |
| **Reserve** | **4. bijdragen** | Demonstrates strong inflection, genuine polysemy, sense-specific valency and an important distinction between frames and collocations. |

I would use the corrected versions of both.

**General editorial findings.** All six candidates satisfy the numerical definition and example length limits. None of their existing CEFR estimates appears more than one step out. The principal risks are incomplete sense inventories, overly restrictive definitions and inconsistent grammatical encoding.

I have treated Dutch separable compounds as single-word lexemes with fixed morphological components, using `inflection` for the component field because the supplied examples do not establish its JSON key. I have retained the candidates’ strong/weak classification convention, extended it to mixed verbs, and consistently shown the separated past and joined participle.

This is a knowledge-based review, as requested. The precise regional distribution of *uitnodigen op* and the choice of broad IPA conventions are the points I would verify before freezing the house examples.
