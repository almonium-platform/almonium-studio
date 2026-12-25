**None of the three is ready to use unchanged.** All three are salvageable. The most consequential problems are the treatment of causative meanings in *yaptırmak* and the grammatical information attached to *beri*.

## 1. rağmen (pilot)

**Verdict — use with corrections.** The pronunciation, case government and sense inventory are sound, but the definition is a complete sentence and describes the meaning too narrowly.

- **Facts.** Keep `/ˈɾaː.men/`. The initial stress is supported by the [TDK pronunciation record](https://sozluk.gov.tr/gts?ara=ra%C4%9Fmen). The dative and B1 are appropriate.
- **Senses.** One is sufficient. The use with a person, as in *bana rağmen*, belongs to the same concessive meaning. There is no important missing sense.
- **Style.** An unexpected outcome need not involve an obstacle. *Genç olmasına rağmen çok deneyimli* illustrates the distinction. The original example is excellent. Remove *olmasına rağmen* from the collocations because it is an incomplete construction already covered by the frames.

```json
{
  "language": "tr",
  "headword": "rağmen",
  "lexemes": [
    {
      "lemma": "rağmen",
      "pos": "ADP",
      "kind": "word",
      "grammar": {
        "object_case": "Dat"
      },
      "pronunciations": [
        {
          "variety": "tr-TR",
          "ipa": "/ˈɾaː.men/"
        }
      ],
      "senses": [
        {
          "definition": "bir durumun beklenenin tersine sonuç verdiğini belirten söz",
          "example": "Çok yorgun olmasına rağmen bize yemek hazırladı.",
          "cefr": "B1",
          "frames": [
            "birine/bir şeye rağmen",
            "bir şey yapmasına rağmen"
          ],
          "collocations": [
            "buna rağmen",
            "her şeye rağmen",
            "bütün bunlara rağmen",
            "tüm çabalara rağmen",
            "tüm zorluklara rağmen"
          ]
        }
      ]
    }
  ]
}
```

## 2. beri (pilot)

**Verdict — use with corrections.** The four-way analysis is defensible, but the temporal definition, possessive note and explanation of *itibaren* would teach misleading generalizations.

- **Facts.** Final stress and ablative government are appropriate. The noun freely occurs without a possessive suffix in *beriye*, *beride* and *beriden*. Remove the unsupported frequency claim.
- **Senses.** [TDK](https://sozluk.gov.tr/?ara=beri) distinguishes the noun, adjective and postposition. I would retain the additional adverb because traditional Turkish grammar explicitly recognizes bare *beri* in *beri gel* as a directional adverb, as illustrated in [this grammatical discussion](https://acikerisim.aku.edu.tr/server/api/core/bitstreams/40afceeb-8175-40b1-9c99-1f5da5f7de47/content#page=31). No further common numbered sense is needed.
- **Style.** The endpoint of temporal *beri* can be a past reference time, as in *Onu çocukluğundan beri tanıyordu.* The original definition and confusable explanation both overlook this. The examples are natural. The noun's two frames repeat the same possessive construction with different case endings.
- **Levels.** A2 for temporal *beri* is reasonable. I would use B2 for the spatial uses, although C1 is within the allowed tolerance.

```json
{
  "language": "tr",
  "headword": "beri",
  "lexemes": [
    {
      "lemma": "beri",
      "pos": "ADP",
      "kind": "word",
      "grammar": {
        "object_case": "Abl"
      },
      "pronunciations": [
        {
          "variety": "tr-TR",
          "ipa": "/be.ˈɾi/"
        }
      ],
      "senses": [
        {
          "definition": "geçmişte bir noktadan söz edilen zamana kadar geçen süreyi belirten söz",
          "example": "Sabahtan beri hiçbir şey yemedim.",
          "cefr": "A2",
          "frames": [
            "bir şeyden beri",
            "bir şey yaptığından beri"
          ],
          "collocations": [
            "o zamandan beri",
            "o günden beri",
            "ne zamandan beri",
            "uzun zamandan beri",
            "eskiden beri",
            "dünden beri",
            "sabahtan beri",
            "yıllardan beri"
          ]
        }
      ],
      "relations": [
        {
          "type": "confusable",
          "lemma": "itibaren",
          "pos": "ADP",
          "why": "“itibaren” gelecekteki bir başlangıcı da gösterebilir, “beri” ise geçmişten söz edilen zamana kadar geçen süreyi anlatır"
        }
      ]
    },
    {
      "lemma": "beri",
      "pos": "NOUN",
      "kind": "word",
      "pronunciations": [
        {
          "variety": "tr-TR",
          "ipa": "/be.ˈɾi/"
        }
      ],
      "senses": [
        {
          "definition": "konuşana daha yakın olan yer veya taraf",
          "example": "Köprünün berisinde küçük bir çay bahçesi var.",
          "cefr": "B2",
          "frames": [
            "bir şeyin berisi"
          ],
          "collocations": [
            "biraz beriye gelmek",
            "az beride"
          ],
          "antonyms": [
            {
              "lemma": "öte",
              "pos": "NOUN"
            }
          ]
        }
      ]
    },
    {
      "lemma": "beri",
      "pos": "ADJ",
      "kind": "word",
      "grammar": {
        "position": "Attr",
        "comparable": false
      },
      "pronunciations": [
        {
          "variety": "tr-TR",
          "ipa": "/be.ˈɾi/"
        }
      ],
      "senses": [
        {
          "definition": "konuşana daha yakın olan",
          "example": "Irmağın beri yakasında çadır kurduk.",
          "cefr": "B2",
          "collocations": [
            "beri taraf",
            "beri yan",
            "beri yaka"
          ],
          "antonyms": [
            {
              "lemma": "öte",
              "pos": "ADJ"
            }
          ]
        }
      ]
    },
    {
      "lemma": "beri",
      "pos": "ADV",
      "kind": "word",
      "pronunciations": [
        {
          "variety": "tr-TR",
          "ipa": "/be.ˈɾi/"
        }
      ],
      "senses": [
        {
          "definition": "konuşanın bulunduğu yere doğru",
          "example": "Biraz beri gel de yüzünü göreyim.",
          "cefr": "B2",
          "collocations": [
            "beri gelmek"
          ],
          "antonyms": [
            {
              "lemma": "öte",
              "pos": "ADV"
            }
          ]
        }
      ]
    }
  ]
}
```

## 3. yaptırmak (pilot)

**Verdict — use with corrections.** The morphology is correct, but the second definition invents a payment and professional-service requirement and consequently groups the collocations incorrectly.

- **Facts.** The infinitive, aorist, both transcriptions, transitivity and `causative_of` relation are correct. No progressive form is required. The person caused to perform the action takes the dative, which should also appear in `object_case` under your Turkish rules.
- **Senses.** [TDK](https://sozluk.gov.tr/kelime/yapt%C4%B1rmak) distinguishes causing or enabling someone to perform an action from having something prepared. Keep that distinction. Payment is incidental. A free vaccination, a school registration or a favour between friends can all involve *yaptırmak*. The missing element is the enabling meaning of the first sense. Paid service is merely a contextual shade.
- **Style.** Both original examples are natural. The maintenance example poorly distinguishes the second sense, so replace it with something commissioned for production. Include frames with and without the expressed performer, and with definite and indefinite objects. Keep the existing IDs.

```json
{
  "language": "tr",
  "headword": "yaptırmak",
  "lexemes": [
    {
      "id": "bd7d04f9-eb1d-592b-8d1d-fde21fb74ea2",
      "homograph": 1,
      "lemma": "yaptırmak",
      "pos": "VERB",
      "kind": "word",
      "grammar": {
        "valency": "Tr",
        "object_case": "Dat"
      },
      "pronunciations": [
        {
          "variety": "tr-TR",
          "ipa": "/jap.tɯɾ.ˈmak/"
        }
      ],
      "forms": [
        {
          "form": "yaptırır",
          "features": {
            "Tense": "Pres",
            "Aspect": "Hab",
            "Person": "3",
            "Number": "Sing"
          },
          "ipa": {
            "tr-TR": "/jap.tɯ.ˈɾɯɾ/"
          }
        }
      ],
      "senses": [
        {
          "id": "0fb2b81a-bbbc-5ebc-b75d-b4480c14e304",
          "definition": "başka birinin bir işi yerine getirmesini sağlamak veya buna imkân vermek",
          "example": "Öğretmen bize her gün yeni bir alıştırma yaptırıyor.",
          "cefr": "B1",
          "frames": [
            "birine bir şey yaptırmak",
            "birine bir şeyi yaptırmak",
            "bir şey yaptırmak",
            "bir şeyi yaptırmak"
          ],
          "collocations": [
            "zorla yaptırmak",
            "iş yaptırmak",
            "ödev yaptırmak",
            "egzersiz yaptırmak",
            "kayıt yaptırmak",
            "rezervasyon yaptırmak",
            "aşı yaptırmak",
            "test yaptırmak",
            "bakım yaptırmak",
            "sigorta yaptırmak"
          ]
        },
        {
          "id": "a0024afe-ca61-5745-83da-611988b76686",
          "definition": "bir şeyin başkası tarafından hazırlanmasını veya üretilmesini sağlamak",
          "example": "Odaya uygun bir kitaplık yaptırmak istiyoruz.",
          "cefr": "B1",
          "frames": [
            "bir şey yaptırmak",
            "bir şeyi yaptırmak",
            "birine bir şey yaptırmak",
            "birine bir şeyi yaptırmak"
          ],
          "collocations": [
            "ev yaptırmak",
            "elbise yaptırmak",
            "dolap yaptırmak",
            "mobilya yaptırmak",
            "dövme yaptırmak"
          ]
        }
      ],
      "relations": [
        {
          "type": "causative_of",
          "lemma": "yapmak",
          "pos": "VERB"
        }
      ]
    }
  ]
}
```

## Which entries I would show

Only three candidates were supplied. I would rank their **corrected versions** as follows.

| Rank | Headword | What it demonstrates |
|---|---|---|
| 1 | **yaptırmak** | Verb morphology, causative relation, frames and sense-specific collocations |
| 2 | **rağmen** | A compact single-sense entry, case government and exceptional stress |
| 3 | **beri** | Multiple parts of speech, adjective restrictions, antonyms and a confusable relation |

The set still needs a **plain noun** and a **genuinely labelled sense**. I would commission *kitap* for the former and *kafa* for the latter, where the physical and figurative meanings provide a useful contrast. Those are suggestions for additional candidates, not reviewed entries.

## Questions about the shape

**1. How should typical subjects of intransitive verbs be cited?**

I would print **yağmur başlamak** as a dictionary-form collocation under your conventions. *Yağmurun başlaması* is perfectly grammatical Turkish, but it is a nominalized phrase and less suitable as the citation form of a verb collocation. Use the bare subject plus infinitive consistently.

**2. Is *fiyatları yüz liradan başlamak* a suitable collocation?**

No. The amount is an arbitrary example value. Use the frame **bir şeyden başlamak** and an example such as *Bilet fiyatları yüz liradan başlıyor.* The typical subject can also be recorded through `said_of`.

**3. Should the possessive preference of noun *kolay* be recorded?**

Yes, for the meaning ‘easy way or solution’, the possessive construction is strongly characteristic, as in *işin kolayı*, *bir kolayını bulmak* and *onun da kolayı var*. [TDK’s noun example](https://sozluk.gov.tr/?ara=kolay) illustrates it. I would say *genellikle iyelik ekiyle kullanılır*. The stronger claim *nearly always* would require corpus evidence.