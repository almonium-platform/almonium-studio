# Discover resolver trial, 30 December 2026

## After the grammar and phrase changes

I ran the full 12 sentences again and checked all 15 original selections against the
public Discover word endpoint. All 15 returned a matching sense, including the
five-word expression. A separate tap on *salt* also found *with a grain of salt*
before I ran the full text. The existing adverbial entry means believing something
only partly. The full analysis still flags a missing sense of *take* in this use.

| Try it in Discover | What to tap | Result |
|---|---|---|
| [I read yesterday what I usually read on Sundays.](https://almonium.com/discover/en?text=I%20read%20yesterday%20what%20I%20usually%20read%20on%20Sundays.) | first and second *read* | Past simple /ɹɛd/ and present simple /ɹiːd/ in American English. Both select the same dictionary sense. |
| [Never have I seen such a beautiful sunset.](https://almonium.com/discover/en?text=Never%20have%20I%20seen%20such%20a%20beautiful%20sunset.) | *have* | Fronting *never* puts the auxiliary before *I*. *Have seen* is present perfect. |
| [She told me that she had already read the book.](https://almonium.com/discover/en?text=She%20told%20me%20that%20she%20had%20already%20read%20the%20book.) | *read* | Past perfect in reported speech. The reading happened before the telling. The past participle has the same pronunciation as simple past *read*. |
| [She got away with murder.](https://almonium.com/discover/en?text=She%20got%20away%20with%20murder.) | *away* | The punctuated sentence now stays tappable and all four idiom components light up. |

I checked these four examples and the salt example in a phone-sized browser.
Other units in the full trial still need work. *Cannot* in *can't* was marked as a
missing entry and *workforce* was uncertain. In the extra music example *they* was
uncertain. The match count above concerns the selected words only.

## Original trial

I submitted 15 word selections first, then the same 12 sentences for a full breakdown,
through Studio's deployed passage queue. The public Discover cache and dictionary lookups
supplied the answers below. Taps were measured before the full results became available.
A full answer takes precedence on later reads. All 27 jobs completed. These are probes of
specific difficulties, not an estimate of accuracy. This run used Sol before live routing.

| Sentence | Tapped | Result for the tap and the full passage unless noted |
|---|---|---|
| [She turned down the street.](https://almonium.com/discover/en?text=She%20turned%20down%20the%20street.) | down | along a road, correctly separate |
| [He made the entire story up.](https://almonium.com/discover/en?text=He%20made%20the%20entire%20story%20up.) | up | make up, invent |
| [They made up after the argument.](https://almonium.com/discover/en?text=They%20made%20up%20after%20the%20argument.) | up | make up, reconcile |
| [Women make up half the workforce.](https://almonium.com/discover/en?text=Women%20make%20up%20half%20the%20workforce.) | up | make up, constitute |
| [I can't put up with his attitude.](https://almonium.com/discover/en?text=I%20can%27t%20put%20up%20with%20his%20attitude.) | up | put up with, tolerate |
| [She got away with murder.](https://almonium.com/discover/en?text=She%20got%20away%20with%20murder.) | away | get away with murder, escape punishment. A literal reading is also possible. |
| [He took what she said with a grain of salt.](https://almonium.com/discover/en?text=He%20took%20what%20she%20said%20with%20a%20grain%20of%20salt.) | salt | tap uncertain. Full analysis found the idiom and skepticism but no matching dictionary entry |
| [The bank refused to finance a hotel on the river bank.](https://almonium.com/discover/en?text=The%20bank%20refused%20to%20finance%20a%20hotel%20on%20the%20river%20bank.) | both banks | lender and land by water. The tap grouped riverbank. The full pass separated river and bank. |
| [I read yesterday what I usually read on Sundays.](https://almonium.com/discover/en?text=I%20read%20yesterday%20what%20I%20usually%20read%20on%20Sundays.) | both occurrences of read | same correct reading sense. The sheet offered /riːd/ for both and marked neither pronunciation as contextual. The first needs /rɛd/. |
| [The old man kicked the bucket while trying to move it.](https://almonium.com/discover/en?text=The%20old%20man%20kicked%20the%20bucket%20while%20trying%20to%20move%20it.) | bucket | physical container. The full pass also identified the literal kick. |
| [He looked the unfamiliar word up rather than looking up at me.](https://almonium.com/discover/en?text=He%20looked%20the%20unfamiliar%20word%20up%20rather%20than%20looking%20up%20at%20me.) | both occurrences of up | search and raise one's eyes. The full pass separated the second look and up, preserving direction. |
| [She gave the book she had borrowed from me three years ago back.](https://almonium.com/discover/en?text=She%20gave%20the%20book%20she%20had%20borrowed%20from%20me%20three%20years%20ago%20back.) | back | give back, return. The object and its relative clause stay outside the verb. |

### Original browser results

Open a sentence above and tap the word in the second column. In the browser, 14 of
the 15 selections went through the sentence view. The two instances of *bank* gave
different meanings. Tapping *salt* gave “No exact meaning found in this context.”

*She got away with murder* took a shortcut. Discover checks whether the dictionary
recognizes the input before opening a sentence. The dictionary returned *get away with
murder* directly. That gives the idiomatic reading but leaves no individual word to tap.
Use the [Studio playground](https://studio.almonium.com/resolver/) to inspect the full
breakdown. Checking a saved result after the trial shows the full analysis even when
you select a single word.

After the router change, a new tap on *down* in [They turned the music down before dinner.](https://almonium.com/discover/en?text=They%20turned%20the%20music%20down%20before%20dinner.)
matched *turned … down* to reducing sound. Compare [She turned the job down](https://almonium.com/discover/en?text=She%20turned%20the%20job%20down)
for refusing an offer and the street example above for direction.

### Original failure analysis

The published adverbial entry is *with a grain of salt*. A tap initially searches pairs and
contiguous sequences of three or four words. It cannot offer that five-word candidate
in that step. The full pass proposed *take something with a grain of salt* and marked
*took … with a grain of salt*. The dictionary had no entry under that longer name.
This is a boundary and retrieval problem. Adding a duplicate entry by hand would hide it.
The full pass recorded the proposed gap for enrichment. An uncertain tap alone adds none.

The two occurrences of *read* share sense c221ac2b-cbbc-5636-9f3c-c12f3a51e77b.
Selecting a sense cannot encode past versus present here. The contextual pronunciation
rules in the backend consider following sounds, pauses and weak forms, and abstain for
repeated spellings. This example needs occurrence-specific grammatical form information
and a corresponding pronunciation.
