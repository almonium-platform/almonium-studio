# Discover spelling supplements

These spelling lists derive from English Wiktionary contributors via
[Kaikki's Wiktextract data](https://kaikki.org/dictionary/rawdata.html) and are
shared under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/).
The publisher merges them into autocomplete. The generation lists in
`lexicon/headwords/all-*.json` supply writer approval.

The December 22 import adds missing normalized spellings from the prepared
Japanese, Korean, Dutch and Polish pilot lemma tables. It selects spellings
with an independent sense or contraction (L or C) and excludes R and M, using
the flags described in `lexicon/lemma_index.py`.

Norwegian uses two complete filtered source lists, `no.nb.txt.gz` (Bokmål)
and `no.nn.txt.gz` (Nynorsk). These come from glossed records under the
respective exact codes in the English Wiktionary extract identified in
[the Discover coverage audit](../../docs/LEXICON.md#measuring-headword-evidence),
classified with the same flags. The publisher records all attested standards
for a spelling, including spellings already present from frequency data.
Unlabeled sources alone supply no written-standard attribution.

| Language | Additional normalized suggestions |
| --- | ---: |
| Japanese | 18,655 |
| Korean | 3,292 |
| Dutch | 15,753 |
| Polish | 10,115 |
| Norwegian | 7,605 |

The same filter and source attribution apply to Tagalog (`tl`) in Filipino
(`fil`), Northern and Central Kurdish (`kmr`, `ckb`) in general Kurdish (`ku`),
and Central Bikol (`bcl`) in Bikol (`bik`). These are directional autocomplete
imports. Each spelling retains the precise source codes that supported it.
The December 22 additions total 4,365 Filipino, 3,749 Kurdish and 5,738 Bikol
suggestions after deduplication against each destination.
