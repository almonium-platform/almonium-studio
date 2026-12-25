# Plan usage: dictionary entries and books

What the owner's Claude and Codex plans buy, measured on the runs of 11 to 16 November
2026, and how to run the writers so an allowance is spent rather than lost. Numbers are
list prices unless they say otherwise; "plan money" is the share of the plan's price a
list dollar uses up. Re-measure when a plan, a model or a prompt changes.

## The plans

| Account | Plan | Week resets | Used for |
|---|---|---|---|
| familsubs Claude (`claude-family`, `.claude`) | Verified Ultra, $200/month ($46.15 per allocated week) | Thursday 04:00 Kyiv | the owner's sessions, book reviews when Claude-2 is full |
| almonium Claude (`claude-almo`, `.claude-2`) | $200/month ($46.15 per allocated week) since 25 December 2026 | Monday 22:00 Kyiv before the upgrade; read it again | entry writers, book reviews first |
| kuzanoleg Codex (`codex-home`, `.codex-2`) | Pro 100, $100/month ($23.08 per allocated week) | Read the weekly reset from the CLI | books |
| familsubs Codex (`codex-family`, `.codex`) | Pro 100, $100/month ($23.08 per allocated week) again since 25 December 2026 | Read the weekly reset from the CLI | spare |
| Google (`antigravity-cli`) | the $20 plan at a student's price, 200 UAH/month (about $4.46) since the end of December 2026 | Read it from the meter | dictionary entries |

Billing history, from the invoices (checked 25 December 2026):

- familsubs Claude: $200 a month since 30 August 2026, except November 2026 ($100);
  Verified Ultra since 1 December.
- almonium Claude: $100 a month since 26 October 2026, lapsed 26 November to
  2 December (Pro $20 from 2 December), back on $100 from 7 December, $200 from 25 December ($159.41 with the unused days taken off).
- kuzanoleg Codex: Pro 100, paid on 10 October, 9 November and 16 December 2026.
- familsubs Codex: Pro 100 from 4 October to 3 December 2026, Plus from 4 December,
  Pro 100 again from 25 December.
- Google: one month of AI Ultra ($200) from 20 November 2026; the next charge was refunded.
- API keys: OpenAI's was given for free, so what Studio lists as spent there was not paid.

Paid in all, 30 August to 25 December 2026: $1,877.24 (Claude $699.64 familsubs, shared with
other people, and $362.27 almonium; Codex $315.33 and $300; Google $200), and 200 UAH a month
for Google since.

The Studio keeps only each account's current price (`pricing.PLAN_WEEK_USD` and
`ACCOUNT_PLAN_MONTH_USD`). Stored call costs are list price times the plan's share and
the meter readings are percentages, so neither changes with the price; only the
dollar figure a page shows for a week's percentage does, and an old week is shown at
today's price.

The studio's dashboard sets which account of a plan is spent first (priority 1).
Since 16 November 2026 translations follow it too (studio `acc1c68`).

Studio estimates a weekly allocation as the monthly subscription price times 12/52.
One estimated dollar of Opus usage therefore represents 2.17% of a familsubs week
and, since both cost $200, of an almonium week (4.33% before 25 December 2026). A price ratio is not an allowance ratio: in October 2026
Max $200 held about 1.7 times the week of Max $100, and Ultra against $100 is unmeasured. Older ledgers use `.claude` and `.claude-2`
for these accounts. Percentages from the provider's meter are direct
readings. The conversion from tokens to plan dollars is a separate calibration.

## Check which limits apply before scheduling work

Checked 17 December 2026. Run `./plan-manage plan_meter` and read Claude’s `/usage` for the reset. Check
the account, percentage **used** and reset time again for every run. Logins
and subscriptions change. Workers on two machines share the same allowance.

- [Verified Claude Ultra](https://support.claude.com/en/articles/17728952-what-is-the-ultra-plan)
  has no five-hour limit. The familsubs account has a weekly meter and a
  separate Fable meter. Its successful `/usage` reading has no Current session
  bar. The CLI may still label the subscription `max`. Other Claude accounts
  can have a session limit. A failed meter request leaves the limit unknown.
- [Codex Pro 100, 200 and 500](https://help.openai.com/en/articles/9793128-about-chatgpt-pro-tiers)
  share a weekly allowance with ChatGPT and have no five-hour limit.
  `prolite` is Pro 100. The CLI reports a 10,080-minute week. A Plus login
  can also report a 300-minute session. Check both window durations.
- For weekly-only accounts divide the remaining percentage points by the
  hours to reset. Compare that pace with live meter changes and usable
  entries per hour. Use different words on each host and stop submitting
  before the reset. Prefer Opus for coverage. Use the dashboard's open
  accounts and budget checks, and restrict the gateway for a single-account
  run. A writer's account label and priority still allow fallback.
- The November figures of 12–15% of a week per five-hour window and 70
  minutes to fill one with fourteen writers describe the old session limits.
  Use them only as historical measurements.
- The laptop must not sleep. On 12 November it suspended at 00:25 while the writers waited
  for the window, and the 01:00–04:00 window was lost. Start every long run under
  `systemd-inhibit --what=sleep:idle --mode=block …`.
- Run long jobs on the account whose week expires soonest, and keep interactive sessions
  on the other one, so the owner is never locked out by their own writers.

## Entries (prompt v4, schema 4)

Measured with a warm prompt cache (the first call of a run writes the cache and costs two
to three times as much):

| Writer | List $ per entry | Output tokens | Entries per 1% of a $100 week |
|---|---|---|---|
| Opus 5.5, effort high | 0.032–0.036 | ~1,100–1,340 | ~280–340 (about 28k–34k per week) |
| Fable 5.2, effort high | 0.083–0.086 | ~1,650 | ~85 (2.3× Opus at list price, up to ~4× on the meter) |
| Astra (gpt-6-astra) on Codex, effort high | – | ~800 | not measured; 14% of its entries break the schema (the Codex CLI does not enforce it) |

**Decision (16 November 2026): Opus for mass production.** Fable's entries are not clearly
better: the free checks find the same faults at the same rates, and in the v3 blind test
the judges of the other model family scored Fable and Opus level (7.1 against 7.2); only
Claude judges preferred Fable. Fable is worth writing only in a week whose Fable reset is
going to be redeemed (below). Astra stays off writing.

About 1,000 Opus entries cost roughly $1 of plan money.

### Mending v3 entries instead of rewriting them

History: the mender, the skip and the older entries were removed on 17 December 2026.

The v4 lists began with the most frequent words, which v3 already covered: the first
5,200 v4 entries rewrote words that had v3 entries. Since 16 November the writers skip
any word with an older entry (`v3_entries.py`, `--rewrite-older` to override) and
`mend_v4.py` mends those instead. On 210 words written both ways (Opus 5.5):

| | List $ per word | Frames | Faults (check_v4) |
|---|---|---|---|
| Fresh v4 entry | 0.044 | 777 | 30 |
| Mend v1, medium | 0.023 | 546 | 6 |
| Mend v2, high | 0.040 | – | – |
| **Mend v2, medium (default)** | **0.037** | 902 | 6 |
| Mend v2, low | 0.032 | 697 | 7 |

Thinking is billed as output, so the effort sets most of the price; the patch itself is
about a tenth of an entry. Mending is 15–20% cheaper per call, has a fifth of the faults,
and keeps v3's glosses and review cues (`out/carry/`), which the gloss pass would otherwise
buy again: about 30–40% cheaper than rewriting overall. About 49,000 words wait to be
mended.

### The Fable reset in November 2026 (historical)

A Fable reset refills the five-hour window and the Fable allowance and gives back what
Fable used of the week; it does not reset the whole week. Redeemed on a night the week
resets anyway, it is worth one window (~13% of a week). Redeemed after a week of Fable-only
writing has filled the Fable meter (one window is about +17% on it, so about six windows),
it gives back about 80% of the week. Claude-2 holds one (until 9 March 2027), the main
account probably another. Use one only in a week planned for it, early, with interactive
sessions on the other account.

## Books: how much Claude a week of Codex needs

From the studio's ledger for 16 November 2026, about 90% of a Codex week spent on
translations into EN, FR, ES and DE (plus some level adaptations):

| Model, role | Calls | List $ |
|---|---|---|
| gpt-6.1-sol, translating | 327 | ~250 |
| gpt-6-astra, second reviewer | 2,604 | ~370 |
| Opus 5.5, first reviewer | 5,176 | ~250 |

So $1 of Codex book work needs about $0.40 of Opus, and **one Codex week needs about a
third of a $100 Claude week**: one Claude account can carry the reviews of about three
Codex weeks. Level adaptations use Claude differently (difficulty judges, auditors);
measure them separately.

## What made books and entries fail when nothing was wrong with them

Fixed on 16 November 2026; listed so it is not reintroduced.

- A job refused for a plan's limit recorded only its type (`AllowanceUsedUp`), so the
  production did not recognise it, started the step again and held the book after two
  tries; a refusal it did recognise held the book for a person anyway. Now a refusal makes
  the book wait 30 minutes and try again, uncounted (studio `d764501`, `48d6204`).
- With thirty books under way, a step whose job waited for a worker was held after three
  hours as "Nothing finished"; it now gets twelve.
- Restarting a plan worker while productions run kills their jobs: never do it (RUNBOOK).
- The entry writers saved a give-up or an unreadable answer as the word's entry, so later
  runs skipped the word; the Codex writer stopped the whole run at the first limit; a hung
  call ended a language's run. All three now wait or retry (`f44ca8ea`).

## How deep English goes

English is the deepest language. Counted on 16 November 2026 from Wiktionary's English
lemmas (plain lower-case words, not hyphenated compounds, whose wordfreq score is inflated
by their parts) against wordfreq's Zipf scale:

| Zipf at least | Lemma spellings | Of them with an entry then |
|---|---|---|
| 4 (once per 100k words) | 5,551 | 3,404 |
| 3 | 18,912 | 10,578 |
| 2.5 | 30,411 | 12,841 |
| 2 | 45,101 | 14,940 |
| 1.5 | 64,554 | 15,827 |
| 1 | 90,932 | 15,902 |

The target is everything down to Zipf 1.5: about 65,000 single words, the depth of a
large advanced learner's dictionary, and enough for the rare words of nineteenth-century
novels that a reader actually taps. Below 1.5 the list turns into scientific names and
one-off coinages, so 100,000 single words would buy mostly noise; the next depth is
multiword lexemes (phrasal verbs, idioms), which need a frequency source of their own, and
capitalised lemmas (Monday, English, Christmas), left out of the first list because most
capitalised spellings are names.

The first v4 lists kept only words spaCy tagged as nouns, verbs, adjectives and adverbs out
of context, which left out every function word (the, to, of, I) and some common ones
(time, first, two). `headwords/en-deep-en.json` (48,727 words, most frequent first) holds
every lemma down to Zipf 1.5 that had no entry, function words first. At about 28,000 Opus
entries per $100 week it is under two weeks of one Claude account.

## Where to look

- The studio's Operations page, Entries tab: entries per language and writer,
  prompt and schema versions, faults, queues left and words to mend, refreshed every quarter
  of an hour by `almonium-lexicon-status.timer` (`lexicon/lexicon_status.py`).
- `lexicon/check_v4.py` for the faults with examples.
- The private repository `almonium-platform/almonium-lexicon-data`: every written entry, committed
  every five minutes from the owner's machine by `lexicon/lexicon_data_sync.py`
  (`almonium-lexicon-data-sync.timer`). Its git directory sits beside the backend checkout and its
  work tree is `out/`, so nothing is copied. It is the only copy of the entries off the laptop and
  the way a cloud session reads them.
