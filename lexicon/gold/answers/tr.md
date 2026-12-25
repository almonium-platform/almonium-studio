## Overall verdict

I would use **four candidates, all after correction**. None is quite safe to show unchanged as a model for thousands of entries.

| # | Headword | Verdict | Main reason |
|---|---|---|---|
| 1 | kitap | **use with corrections** | Missing the written-work sense, and the physical definition is too restrictive. |
| 2 | başlamak | **use with corrections** | Good grammatical foundation, but the senses, frames and collocations need refinement. |
| 3 | kolay | **use with corrections** | Correctly identifies three parts of speech, but mishandles the noun's grammar and some frames. |
| 4 | göre | **do not use** | The treatment of constructions and overlapping meanings is too inconsistent for a model entry. |
| 5 | ben | **do not use** | The pronoun is mostly sound, but the noun's grammar, definition and labelling are unreliable. |
| 6 | korkmak | **do not use** | The case marking and division between fear, apprehension and reluctance need substantial reconsideration. |
| 7 | hâlâ | **use with corrections** | A good concise entry apart from its formulaic definition. |

I have used the TDK's *Güncel Türkçe Sözlük* as a reference for established meanings and parts of speech, while applying your narrower learner's-dictionary criteria to sense selection. CEFR levels are editorial estimates.

---

## 1. kitap — **use with corrections**

The entry needs a separate sense for the work someone writes or reads, and the physical object need not be bound or printed.

**Facts.** The pronunciation, countability and accusative are correct under the supplied conventions. The religious sense is genuine. The definition of the physical object incorrectly excludes unbound and handwritten books.

**Sense list.** The distinction between a physical copy and a written work is important. A book can be translated, written or published electronically without being a particular collection of physical pages. TDK distinguishes these meanings and also records the religious meaning. [TDK, kitap](https://sozluk.gov.tr/gts?ara=kitap)

**Style.** The original first example illustrates reading the work more clearly than handling the object. The second is contrived and depends on interpreting *kitapta yeri olmak*. The collocations should be distributed between the physical and intellectual senses. I would retain the religious label because the independent use of *kitap* to mean scripture is specifically religious.

### Corrected entry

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
          "definition": "bir araya getirilmiş yazılı veya basılı sayfaların bütünü",
          "example": "Raftan bir kitap alıp sayfalarını çevirdim.",
          "cefr": "A1",
          "collocations": [
            "kitap açmak",
            "kitap kapatmak",
            "kitap satın almak",
            "kitap ödünç almak",
            "kitap kapağı",
            "kitap ayracı",
            "kitap rafı"
          ]
        },
        {
          "id": "13780d2a-52c3-458e-9c9f-e3de7cd7a0d2",
          "definition": "bir bütün olarak yayımlanan veya yayımlanmak üzere yazılan eser",
          "example": "Bu yazarın son kitabı beş dile çevrildi.",
          "cefr": "A1",
          "collocations": [
            "kitap okumak",
            "kitap yazmak",
            "kitap çıkarmak",
            "kitap yayımlamak",
            "kitap bastırmak",
            "kitap çevirmek",
            "ders kitabı",
            "elektronik kitap",
            "kitap kurdu"
          ]
        },
        {
          "id": "ab120084-e798-5b23-83f0-2c91ab626328",
          "definition": "bir dinin kutsal saydığı yazılı eser",
          "example": "İnançlarına göre bu kitap Tanrı'nın sözlerini içeriyor.",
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

The added sense has a new UUID. I have preserved all existing IDs in the corrected entries.

---

## 2. başlamak — **use with corrections**

The inflection is exemplary, but the entry needs more precise definitions and a clearer distinction between governed complements and starting points.

**Facts.** Both forms and all three IPA transcriptions are correct. *Başlamak* is intransitive, including when it takes a dative complement. The derivation from *baş* is sound. The explanation of *başlatmak* oversimplifies the case distinction and implies that every use of *başlamak* requires a dative.

**Sense list.** The original three-way division is broadly defensible. The second sense should explicitly accommodate events, processes and conditions coming into effect. TDK distinguishes several such applications, including seasons and pain, but these can reasonably share a learner sense. A starting price or lower limit is a useful extension of the third meaning. [TDK, başlamak](https://sozluk.gov.tr/gts?ara=ba%C5%9Flamak)

**Style.** *Bir durumu yaşamaya geçmek* and *ortaya çıkıp ilk aşamasına girmek* are unnecessarily abstract. Bare combinations such as *ders başlamak* are poor models for collocations involving a grammatical subject. *Yeni başlamak* is also too general to teach much. The original examples themselves are natural.

### Corrected entry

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
          "definition": "bir işe girişmek veya bir şeyi yapar duruma gelmek",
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
          "definition": "ortaya çıkmak veya etkisini göstermeye koyulmak",
          "example": "Film saat sekizde başlayacak, geç kalmayalım.",
          "cefr": "A1",
          "frames": [
            "bir şeyle başlamak"
          ],
          "collocations": [
            "yağmurun başlaması",
            "savaşın başlaması",
            "derslerin başlaması",
            "ağrıların başlaması"
          ],
          "antonyms": [
            {
              "lemma": "bitmek",
              "pos": "VERB"
            }
          ]
        },
        {
          "id": "a1431f72-21fb-55d7-8c56-6d2b9c9c426d",
          "definition": "ilk noktası veya alt sınırı belli bir yerde olmak",
          "example": "Orman köyün hemen dışında başlıyor.",
          "cefr": "B1",
          "frames": [
            "bir yerden başlamak",
            "bir yerde başlamak",
            "bir şeyden başlamak"
          ],
          "collocations": [
            "fiyatları yüz liradan başlamak"
          ],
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
          "why": "Bir işe başlanır, bir iş başlatılır."
        }
      ]
    }
  ]
}
```

There is one house-style issue worth resolving separately here. Turkish subject–verb collocations are difficult to express naturally in infinitive citation form. *Yağmurun başlaması* is idiomatic, whereas *yağmur başlamak* sounds like a mechanically assembled dictionary pair. I would explicitly permit nominalized citation forms for these combinations. For the price sense, I would also replace the numerical collocation with a dedicated example if the schema eventually allows a second example.

---

## 3. kolay — **use with corrections**

This is the strongest candidate for demonstrating multiple parts of speech, once the grammatical metadata and collocation boundaries are cleaned up.

**Facts.** All three parts of speech are established. The noun is particularly valuable because it is easy for a model to overlook. The IPA is correct. TDK records the adjective, noun and adverb independently. [TDK, kolay](https://sozluk.gov.tr/gts?ara=kolay)

**Sense list.** One sense per part of speech is sufficient. *Kolay hedef* and *kolay para* are contextual applications of the adjective. The adverb's use with an inanimate subject, as in *kolay kırılır*, is also worth accommodating in the definition.

**Style and grammar.**

- *Birine kolay gelmek* contains a separate lexical verb. It is better handled as a collocation.
- The adverb definition appends a second equivalent expression after a comma.
- The noun's possessive-use note violates the explicit prohibition on writing information that `beside` can encode.
- An absolute singular restriction is unnecessarily strong.
- *Bir şeyin kolayını bulmak* teaches the verb *bulmak* as well as the noun. The simpler nominal frame is preferable.
- The original adjective and noun examples are natural. The adverb example makes an unnecessary generalization about children.

### Corrected entry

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
          "definition": "yapılması veya anlaşılması fazla çaba gerektirmeyen",
          "example": "Sınavdaki ilk soru çok kolaydı.",
          "cefr": "A1",
          "frames": [
            "bir şey yapmak kolay",
            "biri için kolay"
          ],
          "collocations": [
            "kolay gelsin",
            "kolay gelmek",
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
          "definition": "fazla güçlük olmadan",
          "example": "Bu kumaş çok kolay yırtılıyor.",
          "cefr": "A2",
          "collocations": [
            "kolay öğrenmek",
            "kolay anlaşılmak",
            "kolay bulunmak",
            "kolay unutulmak",
            "kolay kırılmak",
            "kolay yırtılmak"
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
        "beside": [
          {
            "side": "With",
            "kinds": [
              "Poss"
            ],
            "level": "mainly"
          }
        ]
      },
      "pronunciations": [
        {
          "variety": "tr-TR",
          "ipa": "/ko.ˈɫaj/"
        }
      ],
      "senses": [
        {
          "definition": "bir işi az çabayla yapmanın yolu",
          "example": "Uzun uğraşlardan sonra bu işin kolayını buldum.",
          "cefr": "B2",
          "frames": [
            "bir şeyin kolayı"
          ],
          "collocations": [
            "kolayını bulmak",
            "kolayına kaçmak",
            "işin kolayı",
            "bir kolayı var"
          ]
        }
      ]
    }
  ]
}
```

I have interpreted `With` plus `Poss` as permitting a possessive suffix. That interpretation should be made explicit in the Turkish grammar instructions, since the possessive is ordinarily part of the word itself.

---

## 4. göre — **do not use**

The entry identifies useful distinctions, but it is an unsafe model for deciding when a construction deserves its own sense.

**Facts.** The postposition, dative government and citation-form IPA are correct. The relationship with *görmek* is historically defensible, although unnecessary for a basic learner entry.

**Sense list.** TDK groups the uses into three broad meanings. A learner dictionary can reasonably make finer distinctions, especially between comparison and personal suitability. [TDK, göre](https://sozluk.gov.tr/gts?ara=g%C3%B6re)

I would distinguish the following teaching needs:

- A person's opinion or a source of information, as in *bana göre* and *rapora göre*.
- A criterion or rule, as in *boyuna göre sıralamak*.
- Comparison, as in *geçen yıla göre*.
- Suitability, as in *tam bana göre*.

The fifth meaning, *-dığına göre*, is a productive construction expressing an inference from an accepted fact. It needs explicit treatment, but its presence alone does not establish a fifth independent lexical meaning. It can be taught under the evidential or inferential use, or as a separately defined construction under a consistent policy.

The entry also misses the useful distributive interpretation of *kişiye göre değişir*. That can fit the criterion sense without creating another numbered meaning.

**Style.**

- The fifth definition is a complete explanatory sentence.
- The first definition is a conditional clause where a shorter phrase would work, for example *birinin düşüncesi veya verdiği bilgi doğrultusunda*.
- The fourth definition ends with an appended synonym.
- *Ayağını yorganına göre uzatmak* is a proverb whose overall meaning deserves separate treatment.
- *Bana göre değil* and *tam bana göre* are useful expressions, but the treatment of comparable frames and collocations is inconsistent.
- The examples themselves are natural, and the levels are reasonable.

I would commission a fresh version once the policy on grammatical constructions is settled.

---

## 5. ben — **do not use**

The pronoun is a useful starting point, but the combined entry would teach several questionable practices concerning noun senses and grammatical metadata.

**Facts.**

- The six pronoun forms are appropriate. *Benimle* is particularly useful because a learner cannot safely construct it by simply adding *-le* to *ben*. The genitive-based construction is standard. [Turkish grammar, Greg Key](https://faculty.sbs.arizona.edu/okal/CMES_Turkish-Global-Simulation/GREG_gramer_all.htm)
- The pronunciation of *benimle* appropriately keeps the stress before the instrumental ending.
- The noun meaning a mole need not be dark, and a mole need not be a raised mark.
- `countability: Count` belongs on the skin-mark sense. Applying it to the entire noun also applies it to the abstract self.
- The two noun meanings belong together under your explicit lexeme rules, since their pronunciation, part of speech and inflection coincide.
- The identical `homograph: 1` values need clarification if this field identifies lexemes across the headword. Your rules do not define its scope, so I would not declare that a linguistic error.

**Sense list.** The independent noun meaning a person's self or ego is genuine. The candidate restricts it too closely to philosophical self-consciousness. Ordinary literary and psychological uses of *ben* extend beyond that definition. I would give the broader abstract meaning first and add a specialist sense only if its distinction could be demonstrated clearly.

A better broad definition would be:

> kişinin kendisini başkalarından ayıran öz varlığı

There is no need to manufacture a separate meaning for emphatic *ben*. The existing pronoun sense covers it.

**Style.** The pronoun definition is acceptable, although *konuşan veya yazan kişinin kendisi* is shorter and more direct. The grammar note is long and makes an overly strong generalization about when an overt subject appears. The mole example is natural. The example about the poet is literary and insufficiently transparent for distinguishing the abstract meaning from the ordinary pronoun.

This is a more complicated test of the schema than it initially appears.

---

## 6. korkmak — **do not use**

The entry recognizes important meanings but does not consistently connect them to the constructions in which learners encounter them.

**Facts.** The headword IPA, aorist, intransitive classification and basic ablative government are correct. The treatment of the ablative as merely the predominant government across the entire lexeme obscures the distinction between a governed noun, an infinitival complement and a clause.

Both of these are acceptable Turkish:

- *Konuşmaktan korkuyor.*
- *Konuşmaya korkuyor.*

The second particularly suggests hesitation or lack of courage. A model entry should account explicitly for the dative pattern.

**Sense list.** TDK distinguishes fear, apprehension and a meaning encompassing avoidance or respectful restraint. [TDK, korkmak](https://sozluk.gov.tr/kelime/korkmak)

The candidate's third definition is too narrow. Someone who fears making a mistake may nevertheless undertake the activity. *Hata yapmaktan korkmak* therefore does not necessarily express an inability to undertake it.

The common extended use meaning to be wary of someone or hold someone in fearful respect is inadequately represented. A sentence such as *Çocuklar öğretmenden korktukları için seslerini çıkarmadı* illustrates the boundary between fear and restraint.

The conversational *korkarım (ki)* also deserves attention. It can introduce an unwelcome conclusion without describing an actual emotional experience:

> Korkarım bu iş bugün bitmeyecek.

That use needs a clear decision about whether it is a conventional construction or a separately numbered pragmatic meaning.

**Style.**

- All three original examples are natural.
- *Çok korkmak* is too general under the collocation rules.
- *Köpeklerden korkmak* is a better default citation than *köpekten korkmak* for the general fear of dogs.
- *Ürküntü duymak* is less accessible than the ideally plain vocabulary of an A2 definition.
- The third sense's example is good, but its definition is stronger than the example warrants.
- The levels are broadly plausible.

The entry is salvageable, but I would keep it out of the initial demonstration set. *Başlamak* provides a cleaner model of non-accusative government.

---

## 7. hâlâ — **use with corrections**

The spelling distinction, single sense, pronunciation and example are all useful models. The definition needs to be a direct adverbial phrase.

**Facts.** Initial stress and two long vowels are defensible for the standard citation form. The TDK distinguishes *hâlâ* from *hala*, and the independent Turkish pronunciation reference records initial stress. [TDK, hâlâ](https://sozluk.gov.tr/kelime/h%C3%A2l%C3%A2) and [Vikisözlük, hâlâ](https://tr.wiktionary.org/wiki/h%C3%A2l%C3%A2)

Excluding *hala* from `spellings` is exactly right under your rules. It is another word, even though writers frequently omit circumflexes.

**Sense list.** One sense is sufficient. The continuation of an action, the persistence of a condition and the failure of an expected change to occur are applications of that meaning. Negative examples such as *hâlâ gelmedi* do not require a separate sense.

**Style.** *Belirtmek için kullanılır* unnecessarily turns a readily paraphrasable adverb into a usage explanation. The example is natural and illustrates the sense clearly. The confusable relation is valuable.

### Corrected entry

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
          "definition": "şimdiye veya söz konusu zamana kadar",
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
          "why": "Hala babanın kız kardeşidir. Hâlâ ise bir durumun sürdüğünü anlatır."
        }
      ]
    }
  ]
}
```

---

# Recommended demonstration set

I would show the writing model these **four corrected entries**, in this order.

| Rank | Headword | What it teaches |
|---|---|---|
| 1 | **kolay** | An ordinary adjective, comparison, antonyms and three distinct parts of speech. |
| 2 | **kitap** | A plain noun, consonant softening, meaningful polysemy and a labelled religious sense. |
| 3 | **hâlâ** | Exceptional stress, vowel length, circumflex spelling and a useful confusable relation. |
| 4 | **başlamak** | Verb inflection, vowel narrowing, dative government, frames and sense-specific grammar. |

These cover all five requested categories. The labelled sense is the religious meaning of *kitap*. None of the seven candidates supplies a convincing regional sense, so I would not introduce a regional label merely to demonstrate the field.

I would also use *göre*, *ben* and *korkmak* as evaluation cases for the next writing-model iteration. They expose weaknesses that the demonstration set does not fully exercise.

---

# Questions about the shape

## 1. Is the transcription at the right depth?

**Yes, with a qualification about what the IPA represents.**

The proposed broad transcription is useful for learners. Stress, vowel length, palatal and velar stops, and the two realizations of *l* convey information worth teaching. There is no need to introduce narrow transcription of aspiration, vowel opening, final *r* or other predictable phonetic detail.

I found no compelling reason to change the candidates' citation-form IPA under your conventions.

| Form | IPA | Assessment |
|---|---|---|
| kitap | /ci.ˈtap/ | Correct |
| kitabı | /ci.ta.ˈbɯ/ | Correct under the supplied convention |
| başlamak | /baʃ.ɫa.ˈmak/ | Correct |
| başlar | /baʃ.ˈɫaɾ/ | Correct |
| başlıyor | /baʃ.ˈɫɯ.joɾ/ | Correct |
| kolay | /ko.ˈɫaj/ | Correct |
| göre | /ɟø.ˈɾe/ | Appropriate citation form |
| benimle | /be.ˈnim.le/ | Correct |
| korkar | /koɾ.ˈkaɾ/ | Correct |
| hâlâ | /ˈhaː.laː/ | Appropriate standard reading |

The main qualification concerns **ğ**. The proposed *ağaç* /a.ˈatʃ/ is a defensible broad representation that preserves the underlying syllables. Actual speech frequently realizes adjacent identical vowels as one prolonged vowel. The treatment of *ğ* varies with its phonetic environment, as described in [Ketrez, *A Student Grammar of Turkish*](https://assets.cambridge.org/97805217/63462/excerpt/9780521763462_excerpt.pdf).

I would explicitly describe your IPA as a broad, pedagogical transcription with conventional syllabification. This prevents future reviewers from treating every difference in connected speech as a transcription error.

## 2. Are the forms sufficient?

**Mostly. The selection is economical and well suited to Turkish.**

- **Nouns.** Keep the exceptional accusatives and the specified monosyllabic examples that demonstrate retention of consonants. Include *su → suyu* and forms revealing otherwise invisible vowel length.
- **Verbs.** Always give the aorist. Keep the progressive whenever the stem changes, including ordinary vowel narrowing as in *başlamak → başlıyor*. There is no need for *korkuyor*.
- **Pronouns.** Keep all six forms listed for *ben*, including *benimle*. The phrase “every case form not built by rule” is slightly misleading when the instructions explicitly require *beni*, *bende* and *benden* as well.

I would revise the pronoun instruction to say that personal and demonstrative pronouns receive the complete set of prescribed oblique case forms, including the instrumental where its formation is exceptional. That removes the apparent contradiction.

There is no reason to add ordinary plurals or full conjugation tables.

## 3. Is `object_case` plus frames the right approach?

**Yes.** Turkish dictionaries commonly identify case government through endings such as *-e*, *-den* and *-le*. Your combination of a machine-readable case and a fully written frame is particularly helpful to learners. TDK itself records government information on entries such as [korkmak](https://sozluk.gov.tr/kelime/korkmak).

| Construction | `object_case` | Frame |
|---|---|---|
| korkmak | Abl | birinden/bir şeyden korkmak |
| başlamak | Dat | bir şeye başlamak |
| başlamak | Dat | bir şey yapmaya başlamak |
| göre | Dat | birine/bir şeye göre |
| evlenmek | Ins | biriyle evlenmek |
| ısrar etmek | Loc | bir şeyde ısrar etmek |

Three refinements would improve the schema:

1. **Allow alternative governed cases within a sense.** A single string cannot adequately encode verbs with two genuinely governed alternatives. An array or case information attached to individual frames would solve this.
2. **Distinguish case government from other complements.** In *işe başlamak*, the dative is governed. In *ikinci bölümden başlamak*, the ablative identifies the starting point. The latter belongs in the frames without automatically changing the lexeme's government.
3. **Permit inflected nominalized clauses explicitly.** Patterns such as *bir şey yaptığına göre*, *bir şey yapmaktan korkmak* and *bir şey yapacağından korkmak* are indispensable in Turkish.

I would retain `Ins` as a practical schema convention, even though Turkish grammatical descriptions vary in their classification of *ile* and *-(y)le*.

## 4. Are the definitions written like Turkish dictionary definitions?

**The length limits are good. The choice of grammatical form needs firmer enforcement.**

Three-word definitions are perfectly natural in Turkish. Four-word examples can also be complete and informative. The candidates generally meet the numerical limits, but several definitions sound like explanations generated for a language lesson.

| Less successful | Preferable |
|---|---|
| bir durumun o ana kadar değişmeden sürdüğünü belirtmek için kullanılır | şimdiye veya söz konusu zamana kadar |
| yapılması fazla emek ve çaba istemeyen | fazla çaba gerektirmeyen |
| zorluk çekmeden, az çabayla | fazla güçlük olmadan |
| ortaya çıkıp ilk aşamasına girmek | ortaya çıkmak veya etkisini göstermeye koyulmak |
| birine veya bir şeye uygun, elverişli | birinin ihtiyaçlarına veya isteklerine uygun |

The most useful additional instruction would be:

> **Tanımı, mümkün olduğunda madde başının cümledeki görevine uygun bir söz öbeğiyle yaz. Fiilleri mastarla, adları ad öbeğiyle, sıfatları sıfat görevindeki bir ifadeyle, zarfları zarf görevindeki bir ifadeyle tanımla.**

Turkish participial constructions ending in *-an/-en* or *-dığı* are entirely natural in adjective and noun definitions. The prohibition on sentences should preserve those constructions.

The greatest risk across these candidates is **a formally valid definition that quietly narrows the meaning**. Bound books, dark moles and fear that necessarily prevents action all illustrate it. I would make testing definitions against ordinary counterexamples a mandatory final step in the writing model's instructions.