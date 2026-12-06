"""Check a trial writer's inputs locally. Does not load a writer, queue work, or call a provider.

Run from the Studio checkout after building its pilot spelling index with lemma_index.py.
"""
import argparse
import json

import lemma_gate
from prompting import HERE, PILOT_LANGUAGES, PROMPT_VERSION, prompt_sha, user_prompt


def prepare(language):
    rows = json.loads((HERE / "headwords" / f"pilot-{language}.json").read_text())
    if not rows or any(row.get("set") != "pilot" for row in rows):
        raise ValueError(f"{language}: missing pilot headwords")
    for row in rows:
        decision = lemma_gate.verdict(language, row["headword"])
        if decision.reason not in {"lemma", "contraction"}:
            raise ValueError(f"{language} {row['headword']}: {decision.reason}")
        user_prompt(language, row)
    return {"language": language, "headwords": len(rows), "prompt": PROMPT_VERSION,
            "prompt_sha": prompt_sha(language), "index": str(lemma_gate.index_path(language))}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("languages", nargs="*", help="defaults to every pilot language")
    args = parser.parse_args()
    for language in args.languages or PILOT_LANGUAGES:
        if language not in PILOT_LANGUAGES:
            parser.error(f"{language} is not a pilot language")
        print(json.dumps(prepare(language)), flush=True)
        lemma_gate.load.cache_clear()
