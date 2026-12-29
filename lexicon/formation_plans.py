"""Content-addressed plan calls for formation analysis, review and audit."""

import hashlib
import json
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

import formation_catalogue
import jsonschema
from affix_pass import STUDIO, Held, pinned, save
from current_models import seat
from formation_review import RULES, SCHEMA, STAGES, compact, validate_ids

SEATS = {"astra": seat("codex:astra:high"), "opus": seat("claude-code:opus:high")}


def ask_plan():
    from almonium_studio.ai import gateway
    from almonium_studio.catalog.models import PipelineRun
    from almonium_studio.spending import outside_calls

    request = json.load(sys.stdin)
    account = request.pop("account")
    if (
        request["seat"] not in SEATS.values()
        or request["purpose"] != "lexicon_entry"
        or request["schema"] not in (SCHEMA, formation_catalogue.SCHEMA)
    ):
        raise ValueError("Unexpected formation request")
    if PipelineRun.objects.filter(status__in=["running", "queued"]).exists():
        print(compact(dict(status="held", reason="Production active")))
        return
    route = gateway.route(request["seat"])
    if request["seat"] == SEATS["opus"]:
        adapter = gateway.provider(route, job="lexicon_entry", claude_plans={account})
    else:
        adapter = gateway.provider(route, job="lexicon_entry")
        accounts = adapter.accounts
        adapter.accounts = lambda: pinned(accounts(), account)
    if not adapter.accounts():
        print(compact(dict(status="held", reason="Selected subscription unavailable")))
        return
    print(compact(outside_calls.ask(request, provider=adapter)))


def request_for(model, stage, payload):
    catalogue = stage == "catalogue"
    return dict(
        seat=SEATS[model],
        caller="formation_pass",
        purpose="lexicon_entry",
        instructions=formation_catalogue.INSTRUCTIONS if catalogue else RULES + STAGES[stage],
        schema=formation_catalogue.SCHEMA if catalogue else SCHEMA,
        input=compact(payload),
    )


def digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def call(directory, account, model, stage, payload):
    request = request_for(model, stage, payload)
    path = directory / "receipts" / (digest(request) + ".json")
    if path.exists():
        record = json.loads(path.read_text())
        if record["request"] != request:
            raise ValueError("Receipt mismatch")
        response = record["response"]
    else:
        cmd = (
            "import sys;sys.path.insert(0,'lexicon');"
            "from formation_plans import ask_plan;ask_plan()"
        )
        process = subprocess.run(
            ["./plan-manage", "shell", "--no-imports", "-c", cmd],
            cwd=STUDIO,
            text=True,
            capture_output=True,
            input=compact(dict(request, account=account)),
            check=True,
            timeout=2400,
        )
        response = json.loads(process.stdout.splitlines()[-1])
        if response["status"] != "completed":
            raise Held(response.get("reason") or response.get("error") or response["status"])
        save(path, dict(request=request, response=response))
    provider, version, _ = request["seat"].split(":")
    if (
        response["status"] != "completed"
        or response["model"] != version
        or response["provider"] != provider
        or response["plan_account"] != account
    ):
        raise ValueError("Check provider or subscription in receipt")
    result = json.loads(response["text"])
    jsonschema.validate(result, request["schema"])
    validate_ids(result["items"], payload["entries"])
    return dict(receipt=path.stem, items=result["items"])


def run_batches(directory, model, stage, batches, account, workers):
    stop = threading.Event()

    def run(batch):
        if stop.is_set():
            return
        try:
            result = call(directory, account, model, stage, batch["payload"])
            save(directory / stage / model / (batch["name"] + ".json"), result)
            print(stage, model, batch["name"], len(result["items"]), flush=True)
            return result
        except Exception:
            stop.set()
            raise

    with ThreadPoolExecutor(workers) as pool:
        results = list(pool.map(run, batches))
    return {x["id"]: x for result in results for x in result["items"]}
