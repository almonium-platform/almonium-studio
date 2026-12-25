# Embeddings on Modal

The book worker on the OCI host is an ARM machine with no GPU. Offline sentence alignment
spends most of its time in the embedding model's forward pass (LaBSE above all), so that
pass can run on a Modal GPU instead. Everything else stays on the worker: sentence
splitting, chunking a text longer than the encoder window, the vector caches, and the
artifacts.

## What leaves the worker

Only public catalogue text. A call site that has checked its work is public opens
`remote_embeddings.public_text()`; only the offline sentence job does (it runs on public
works alone). The inferred block alignment of a new edition stays on the CPU, and private
uploads are embedded on the worker's own CPU whatever the setting says. Modal keeps nothing
after a call returns.

## What it costs

Nothing, by design: Modal is used only inside the Starter plan's free $30 of monthly
credits. Modal bills GPU seconds (an L4 is $0.000222/s) plus the container's start and its
idle minute after the last call, so a whole book is cents of credit. Before a run starts on
Modal, `spending/budgets.py` adds this month's recorded spend to the run's estimate; a
run that would pass `MODAL_MONTHLY_BUDGET_USD` (25, under the credits because recorded cost
is an estimate) embeds on the worker's CPU instead, free and never held.

The hard cap behind it is Modal's own: set the workspace budget to $30 on the Usage &
Billing settings page. It caps usage before credits are applied, so the account cannot be
charged even if an estimate here is wrong. The alignment buttons show the price
when the backend is `modal` (`catalog/estimates.offline_alignment`) and show "No API cost"
when it is `local`.

Only the OpenAI API costs money. Modal's dollars on the Spending page are credits used,
shown against the $30 a month (`MODAL_MONTHLY_CREDITS_USD`), never charged while the
workspace's spend limit is $0.

The cap and the Spending page read Modal's own bill (`remote_embeddings.billed_by_day`,
the workspace's billing report, cached ten minutes): every environment that holds the token
spends the same credits, so local, staging and prod all hold one figure. When the report
cannot be read they fall back to this environment's run records, which overstate: on
18 November 30 backfill runs recorded $1.57 where Modal billed $0.87 for the day, because a
record charges each run a container's start and idle tail that concurrent runs share.

Each run records its Modal use in `summary.embedding`: `modal_calls`, `modal_texts`,
`gpu_seconds`, `usd`. `./plan-manage spend_guard` and the dashboard's guard line add these
up. A pair's vectors are bought once: a finished pair's artifact is reused, and a retry only
re-embeds the window that the failed run had prefetched but not yet written.

## Measured (18 November 2026)

The Jekyll pairs with LaBSE, every text a run embeds (about 8,000 texts, 0.5 M characters
a pair), from the owner's desktop; nothing was written:

| Pair | Modal L4, warm | GPU seconds | CPU, desktop (16 cores, bf16) |
| --- | --- | --- | --- |
| EN-DE | 20.9 s | 2.0 | 42.9 s |
| EN-UK | 20.6 s | 2.1 | 51.2 s |

The GPU does its part in two seconds; the rest of the wall time is the worker tokenizing
each text locally and the vectors (about 24 MB a pair) coming back over the network. The
first calls waited 13 and 3 minutes, and Modal's log says why: "waiting to be scheduled on
a GPU_L4 worker", a queue for capacity, not a download (the weights are in the image and
load in under a second). Queued time is not billed but it stalls the run, so the app asks
for L4, A10 or L40S, whichever Modal has free, all bf16-capable. Modal billed $0.045 for four passes and the deploy, where the runs
recorded $0.085: the record errs high, as a budget against free credits should. The OCI
worker's ARM cores are slower than the desktop's, so the gain there should be larger;
measure it there before relying on it.

## When the credits run out: the OCI CPU (18 November 2026)

Past the month's cap (or once the workspace's $30 is spent and Modal's $0 spend limit stops
its workloads) an alignment embeds on the worker's own CPU. On the OCI host that is four
Neoverse-N1 cores without bf16, shared with the backend; the aligner runs in fp32. The same
read-only script, one pair, the staging aligner:

| Where | Frankenstein en->uk, 23,890 texts | Throughput |
| --- | --- | --- |
| Modal, called from OCI (A10G, warm) | 48 s (6.7 GPU s) | ~500 texts/s |
| OCI CPU, fp32, the aligner's thread cap | 969 s (16 min) | 25 texts/s |
| Owner's desktop CPU, bf16, 16 cores (Jekyll, earlier) | about 2.5 min by its rate | 160-185 texts/s |

That is the embedding alone; the matching that follows is CPU work either way. So expect a
pair to take about twenty times longer on OCI's CPU than on Modal, a whole book of four or
five companions an hour or more, while the host serves the backend at the same time. Nothing
fails and nothing is held: runs only slow down until the month turns. Books are normally
aligned on the owner's machine and promoted, which keeps OCI's share small either way.

## Is LaBSE the model to keep? (18 November 2026)

Measured on Modal against BAAI/bge-m3 and Qwen/Qwen3-Embedding-0.6B, without the pipeline's
thresholds (tuned on LaBSE): in paragraph pairs whose sides have as many sentences, the
sentence in the same position is the partner, and each model is scored on how often that
partner beats every other sentence of the paragraph in both directions (top-1, %):

| Pair | Sentences | LaBSE | bge-m3 | Qwen3-0.6B |
| --- | --- | --- | --- | --- |
| A Study in Scarlet en->de | 1685 | **99.58** | 99.53 | 99.23 |
| The Sign of Four en->uk | 2206 | **99.18** | 98.96 | 96.78 |
| Peter Schlemihl de->en | 238 | 95.80 | 95.80 | **96.22** |
| Iracema pt->en | 935 | **99.68** | 99.14 | 99.14 |
| Black Beauty en->en B1 | 186 | 100 | 100 | 100 |
| Le Grand Meaulnes fr->fr B1 | 1029 | **96.40** | 96.02 | 95.34 |

LaBSE also had the widest median margin over the best wrong sentence on every pair and the
fewest partners winning by under 0.05 on five of six, same-language adaptations included.
LaBSE stays, with its thresholds; the three passes cost $0.013. This does not measure the
paragraphs whose sentence counts differ, where splits and merges happen; a model that wins
there would have to be shown on those.



| Variable | Meaning |
| --- | --- |
| `NLP_EMBEDDING_BACKEND` | `local` (default) or `modal` |
| `MODAL_TOKEN_ID`, `MODAL_TOKEN_SECRET` | The workspace token (Modal dashboard → Settings → API Tokens). A secret, kept in the infra vault. |
| `MODAL_ENVIRONMENT` | Optional Modal environment; Modal's default when empty |
| `MODAL_EMBEDDING_APP` | Deployed app name, `almonium-books-embeddings` |
| `MODAL_EMBEDDING_GPUS` | The GPUs the app was deployed with, in order of preference (`L4,A10,L40S`); each call is priced at the card that ran it, estimates at the dearest |
| `MODAL_MONTHLY_BUDGET_USD` | Recorded Modal spend per calendar month past which runs embed on the CPU (25) |
| `NLP_EMBEDDING_PRECISION` | `auto` picks bf16 on the GPU (fp16 on a T4) |

Modal's client reads the token from the environment, so the worker needs no
`~/.modal.toml` and no `modal setup`. There is no `MODAL_TOKEN_PROFILE`;
`MODAL_PROFILE` only picks a section of `~/.modal.toml`, which a container does not have.

## Deploying the app

Deploy from a machine with the token, whenever `modal_apps/embeddings.py` changes and
before any environment switches to `modal`:

```bash
uvx --from 'modal>=1.6,<2' modal deploy modal_apps/embeddings.py
# a different GPU list must be named in both places, the deploy and the worker:
MODAL_EMBEDDING_GPUS=A10,L40S uvx --from 'modal>=1.6,<2' modal deploy modal_apps/embeddings.py
```

The image bakes in the weights of every model `offline_sentence_alignment.available_models()`
offers, and pins torch, sentence-transformers and transformers to the versions the CPU worker
runs. Add a model there before offering it in the admin.

## Switching an environment

1. Put the token in the infra vault and set `NLP_EMBEDDING_BACKEND=modal` for the
   environment (`../almonium-infra`).
2. Deploy, then queue one offline alignment and read its run summary's `embedding`.
3. Check the guard: `./plan-manage spend_guard`.

To go back to the CPU, set `NLP_EMBEDDING_BACKEND=local`. Vectors from the two backends
differ only by precision, which is part of every cache key and is recorded beside each
artifact.
