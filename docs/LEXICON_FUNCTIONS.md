# Communicative functions for study decks

Design draft 1 · 30 December 2026 · 56 functions in 8 groups

**What is the speaker doing by saying this?** English *sorry* can apologise or ask for
repetition. Its adjective sense describing regret does neither on its own. A learner
practising a missed conversation needs the repetition sense, even though all three
spellings match.

This proposed axis complements [everyday topics](LEXICON_TOPICS.md). It is independent
of specialist domains, CEFR, region, part of speech and formality. No entry, schema or
writer has changed. The English examples below illustrate uses. Some are sentence frames
whose presence in the dictionary has yet to be established.

## Assignment rules

1. Work on one sense at a time with its neighbours visible. Look for a definition that
   describes a conventional use, a formula, a discourse marker, or a specific lexical
   construction that signals the act. Read the example to resolve ambiguity. A single
   example performing an act is insufficient on its own.
2. Ask whether learning **this particular meaning** helps the learner perform the act.
   The noun *apology*, the verb *to apologise* describing an action and an adjective
   describing regret do not automatically qualify. A conventional apology formula does.
   An ordinary verb in a command or a noun in a question acquires no function from the
   sentence. A modal can qualify when the sense specifically marks permission or a request.
3. Use zero to three distinct IDs, usually zero or one. If the dictionary splits uses, label
   each separately. For one sense explicitly covering several uses, retain each supported
   act. They may be alternatives. Never collapse neighbouring senses or copy across
   translations. If the evidence is insufficient or more than three are needed, flag for
   review. An unambiguous empty decision is complete.
4. Prefer the most specific act. A request to repeat takes `repeat` alone. An urgent call
   for rescue takes `call_help` alone. Add a second ID only for another independently
   supported use. Do not infer agreement from a positive answer, gratitude from politeness,
   or a function from the part of speech alone.
5. Keep the labels attached to the smallest supported unit. If only a particular frame
   performs the act, leave the broad sense unlabelled and record the frame for review.
   If a meaning depends on context such as “after no”, retain that condition in the
   learning example. A dictionary sense is the current unit. This proposal creates no
   synthetic entries or automatic labels for whole example sentences.

## Catalogue

Only the IDs in the first column are assignable. Group headings organise navigation.
An ellipsis marks an open slot. Compare conversational context and local conventions
before treating an example as equivalent across languages.

### Starting and ending contact (`contact`)

| Function ID | Display name | Include | Examples | Boundary |
|---|---|---|---|---|
| `greet` | Greeting | Open an encounter or a message | Hello! / Good morning! | A noun for a greeting only names the act. |
| `introduce` | Introducing people | Present yourself or another person | My name is … / Meet … | A name or title alone belongs to topics. |
| `welcome` | Welcoming | Receive someone on arrival | Welcome back! / Make yourself at home. | A response to thanks has its own function. |
| `check_in` | Asking how someone is | Enquire socially about well-being | How are you? / How’s it going? | A clinical question about pain asks for information. |
| `get_attention` | Getting attention | Call someone or politely secure their attention | Excuse me! / Hey! | Taking the floor in an ongoing discussion uses interrupt. |
| `answer_call` | Answering a call | Respond to the phone or to being called | Hello? / Yes? | Use answer_yes for a positive answer to a question. |
| `farewell` | Saying goodbye | End an encounter or correspondence | See you! / Best wishes | An occasion-specific wish belongs to good_wishes. |

### Courtesy and occasions (`courtesy`)

| Function ID | Display name | Include | Examples | Boundary |
|---|---|---|---|---|
| `thank` | Thanking | Express gratitude | Thanks! / Much appreciated. | A feeling of gratitude alone is insufficient. |
| `reply_thanks` | Responding to thanks | Acknowledge gratitude | You’re welcome. / My pleasure. | Use reply_apology after an apology. |
| `apologise` | Apologising | Acknowledge fault or inconvenience | Sorry! / My apologies. | Distinguish sympathy and asking for repetition. |
| `reply_apology` | Accepting an apology | Forgive or downplay an offence | No harm done. / Forget about it. | A general calming expression goes under reassure. |
| `congratulate` | Congratulating | Recognise success or a happy milestone | Congratulations! / Well done on … | Future hopes go under good_wishes. |
| `good_wishes` | Wishing someone well | Wish someone success, recovery or a happy occasion | Good luck! / Happy birthday! | Recognising an accomplished feat uses congratulate. |
| `toast` | Toasting | Mark a shared drink or honour someone with a drink | Cheers! / To your health! | A noun for a toast or a drink is insufficient. |

### Questions and answers (`exchange`)

| Function ID | Display name | Include | Examples | Boundary |
|---|---|---|---|---|
| `ask_information` | Asking for information | Seek a fact, explanation or directions | How much …? / Where is …? | A question word alone needs a defined interrogative use. Requests for action use request. |
| `check_confirmation` | Checking a fact or seeking assent | Invite confirmation of something already suggested | Right? / Isn’t it? | Use check_understanding to check comprehension. |
| `answer_yes` | Answering yes | Give a positive answer or confirm a fact | Yes. / That’s right. | Accepting an offer and endorsing an opinion have separate labels. |
| `answer_no` | Answering no | Give a negative answer or deny a fact | No. / Not at all. | A negative determiner or ordinary grammatical negation does not qualify. |
| `explain` | Giving reasons and examples | Introduce an explanation, illustration or reason | For example … / The thing is … | A noun meaning reason or any causal event is insufficient. |
| `correct` | Correcting something | Replace an error or mistaken impression | Actually … / I mean … | Disagreement with an opinion uses disagree. |

### Keeping a conversation going (`repair`)

| Function ID | Display name | Include | Examples | Boundary |
|---|---|---|---|---|
| `repeat` | Asking for repetition | Ask to hear something again or more slowly | Pardon? / Say that again? | If the words were heard but the sense is unclear, use clarify. |
| `clarify` | Asking what someone means | Ask for meaning, detail or rewording | What do you mean? / In what sense? | A factual follow-up alone uses ask_information. |
| `check_understanding` | Checking understanding | Ask whether the listener has followed | Do you follow? / Is that clear? | Seeking permission or agreement is different. |
| `acknowledge` | Showing that you are listening | Signal receipt or comprehension without endorsing a view | I see. / Uh-huh. | Use agree when endorsing a view. |
| `signal_confusion` | Saying you do not understand | Signal trouble understanding or following | You’ve lost me. / I don’t follow. | An explicit request for an explanation uses clarify. |
| `interrupt` | Taking the floor | Enter a turn, interrupt or reclaim a turn | May I cut in? / Let me finish. | Calling a stranger uses get_attention. |
| `hesitate` | Buying time | Hold the floor or pause to formulate a response | Um … / Let me see … | A lexical verb for waiting is insufficient. |
| `organise` | Changing or organising the subject | Introduce a topic, return to it or sum up | By the way … / In short … | Ending the encounter uses farewell. |

### Requests and decisions (`action`)

| Function ID | Display name | Include | Examples | Boundary |
|---|---|---|---|---|
| `request` | Asking for something | Ask for goods, help or action, including polite request markers | Please … / Could you …? | Questions seeking permission for the speaker use ask_permission. |
| `ask_permission` | Asking permission | Seek approval for the speaker to act | May I …? / Do you mind if …? | Asking the listener to act uses request. |
| `allow` | Giving permission | Authorise someone else to act | Go ahead. / Be my guest. | Use accept to take up an offer. |
| `prohibit` | Forbidding or denying permission | Disallow an action or mark a prohibition | No entry. / You may not … | A negative answer alone uses answer_no. |
| `instruct` | Giving directions or commands | Direct action through a conventional instruction or command | Stop! / This way! | An imperative in a single example cannot label every action verb. |
| `offer` | Offering or handing something over | Make something available or volunteer help | Here you are. / Shall I …? | Proposing a joint activity uses suggest. |
| `invite` | Inviting someone | Ask someone to join an activity or attend | Join us! / Would you like to come …? | An invitation as a document is insufficient. |
| `accept` | Accepting | Take up an offer, invitation or proposal | Yes please. / Count me in. | Confirming a fact uses answer_yes. |
| `decline` | Declining | Refuse an offer, request or invitation | No thanks. / I’ll pass. | Forbidding an action uses prohibit. |
| `suggest` | Making suggestions | Propose a possibility or joint plan | How about …? / Let’s … | Advice aimed at the listener’s benefit uses advise. |
| `advise` | Advising or recommending | Recommend a course of action for someone | You’d better … / If I were you … | A danger signal uses warn. |
| `promise` | Making a commitment | Give an undertaking or guarantee | I promise. / You have my word. | Ordinary future reference is insufficient. |

### Views and certainty (`stance`)

| Function ID | Display name | Include | Examples | Boundary |
|---|---|---|---|---|
| `give_opinion` | Giving an opinion | Frame a personal assessment or express a preference | In my view … / I’d rather … | A quality adjective alone can be a topic without this function. |
| `ask_opinion` | Asking for a view | Solicit a judgement or preference | What do you think of …? / How about you? | A factual question uses ask_information. |
| `agree` | Agreeing | Endorse a view or position | Exactly! / I agree. | Following the argument without endorsement uses acknowledge. |
| `disagree` | Disagreeing | Challenge or reject a view | I don’t think so. / On the contrary … | Turning down an offer uses decline. |
| `certainty` | Expressing certainty | Mark a claim as certain | Definitely. / Without a doubt … | An unqualified statement alone is insufficient. |
| `uncertainty` | Expressing uncertainty | Hedge a claim or signal doubt | Maybe … / I’m not sure. | Incredulous reactions use surprise. |

### Support and reactions (`support`)

| Function ID | Display name | Include | Examples | Boundary |
|---|---|---|---|---|
| `praise` | Complimenting or praising | Direct approval or admiration at someone or their work | Bravo! / Nice work! | Congratulating a milestone uses congratulate. |
| `encourage` | Encouraging | Urge someone to try or persist | You can do it! / Keep going! | A bare order uses instruct. |
| `reassure` | Reassuring | Ease worry or distress | Don’t worry. / It’ll be OK. | Accepting an apology uses reply_apology. |
| `sympathy` | Showing sympathy | Respond to another person’s trouble or loss | My condolences. / Sorry to hear that. | The speaker accepting blame uses apologise. |
| `surprise` | Reacting with surprise or disbelief | Signal an unexpected or hard-to-believe development | Really? / No way! | Routine confirmation checks use check_confirmation. |
| `delight` | Expressing delight or relief | React with happiness, excitement or relief | Hooray! / Thank goodness! | A description of happiness alone takes feelings. |
| `distress` | Reacting to pain or disappointment | Express immediate pain, dismay or disappointment | Ouch! / Oh no! | Protesting how someone treated you uses complain. |

### Problems and safety (`problems`)

| Function ID | Display name | Include | Examples | Boundary |
|---|---|---|---|---|
| `complain` | Complaining or protesting | Voice dissatisfaction or object to treatment | That’s not fair! / Enough! | Reasoned opposition to an opinion uses disagree. |
| `warn` | Warning | Alert someone to a risk | Watch out! / Mind the gap. | A word naming danger alone belongs to a topic. |
| `call_help` | Calling for urgent help | Raise an alarm or summon rescue | Help! / Mayday! | Everyday assistance uses request. |

## Real senses that test the boundaries

The local studio snapshot supplies these distinctions. The labels are proposals. Separate
rows of meaning within one headword need separate learning cards. A plus below means that
one sense covers several alternatives.

| Language | Headword | How the meanings divide |
|---|---|---|
| English | sorry | Regret as a feeling has no function. The interjection has separate `apologise` and `repeat` senses. |
| English | hello | Meeting someone takes `greet`, picking up the phone takes `answer_call`, calling out takes `get_attention`. The noun names the greeting. |
| French | salut | The familiar interjection takes `greet` + `farewell`. Salvation has neither. |
| German | bitte | Separate particle senses take `request`, `reply_thanks`, `offer` and `repeat`. A request as a noun has none. |
| Italian | prego | One reply takes `reply_thanks` + `reply_apology`. Another sense covers `repeat` + `surprise`. |
| Dutch | alstublieft | A polite request takes `request`. Offering or handing over something takes `offer`. |
| Polish | proszę | Permission to enter takes `allow`. A polite reply to thanks takes `reply_thanks`. A request to hear again takes `repeat`. |
| Portuguese | obrigado | The interjection takes `thank`. The adjectives meaning obliged or grateful have no function. |
| Russian | пожалуйста | Separate uses include `request` and `reply_thanks`. One sense explicitly covers `agree` + `allow` + `offer`. |
| Spanish | por favor | One sense takes `request` + `accept`. Protest or disbelief takes `complain` + `surprise`. |
| Ukrainian | обережно | The warning takes `warn`. Describing how carefully someone acts has no function. |

## Combining topics and functions

| Meaning | Topic | Function |
|---|---|---|
| *hello* when answering a phone | `conversation` | `answer_call` |
| *Mayday!* on the radio | `emergencies` | `call_help` |
| *cheers!* before a shared drink | `drinks` | `toast` |
| *cheers!* to thank someone | — | `thank` |
| *well done* describing cooked meat | `cooking`, `meat_fish` | — |
| *well done!* praising a performance | — | `praise` |
| *borrow* in the ordinary object sense | `handling` | — |
| *maybe* marking uncertainty | — | `uncertainty` |

Use a union within a selection of functions and intersect with selected topics on the
same sense. For **When you missed something**, combine `repeat`, `clarify` and
`signal_confusion`. For **Responding to offers**, combine `accept` and `decline`.
A generic *please* will not appear in the intersection of dining and requests unless
the sense itself establishes both. A restaurant dialogue assembled from separate words
is a different teaching unit.

Show the matching meaning and enough context to perform the act. For a sense with several
uses, choose an example that supports the selected function. If none does, keep it visible
for browsing but omit it from production practice for that function. Deduplicate by sense
ID in a combined deck. Keep the learner’s progress when the same sense appears elsewhere.

## Joint classifier prompt

[Version 2](../src/almonium_studio/dictionary/classifier/v2.md) replaces the short instruction
used for the first Sol and Opus comparison. Both pilots can build their instructions with
`lexicon.sense_classification.instructions(topics, functions)`, passing the two decoded
catalogue exports. Send numbered senses separately. Keep the same response schema and
fingerprint the rendered instructions together with that schema. The topic and function
catalogue versions are independent of this prompt revision.

For a repeat evaluation, keep the old inputs and measure extra labels as well as missed
ones. Check descriptions of feelings against expressions of thanks or apology, estimates
against uncertainty, and a reply to a proposal against assent to an opinion. The first
pilot informed these rules. Use fresh examples for a separate check of generalisation.

## Pilot and revision

Use the [topic pilot and revision policy](LEXICON_TOPICS.md#how-to-evaluate-the-design)
for both axes. Try joint classification against a held-out sample before committing to one
pass. Score functions separately. Include interjections, particles, modals, adverbs, fixed
expressions and closely related negative examples in every language. Include ordinary senses
to measure over-tagging, and mark sparse functions with insufficient evidence.

Check both directions of confusion for `repeat` and `clarify`, `agree` and `acknowledge`,
`request` and `ask_permission`, and `thank` and `reply_thanks`. Have reviewers check which
example actually demonstrates each act. Track empty decisions and uncertain cases separately
for each axis. Compare the number of usable cards per language with the number of labelled
senses before promoting a group to a public deck.
