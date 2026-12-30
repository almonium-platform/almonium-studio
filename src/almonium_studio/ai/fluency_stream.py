"""Only publish complete learner-facing fields, never raw model events or reasoning."""

from pydantic_core import from_json


def ordered_schema(schema):
    # Queued JSON passes through jsonb, which does not preserve field order.
    fields = schema.get("properties", {})
    first = {k: fields[k] for k in ("natural", "fixes", "note") if k in fields}
    return {**schema, "properties": {**first, **fields}}


def draft_feedback(source):
    if len(source) > 64_000:
        return {}
    try:
        data = from_json(source, allow_partial=True)
    except ValueError:
        return {}
    if not isinstance(data, dict):
        return {}

    def text(value):
        return isinstance(value, str) and len(value) <= 1200 and "\0" not in value

    natural = data.get("natural")
    if not text(natural) or not natural.strip():
        return {}
    edits = []
    fixes = data.get("fixes")
    fields = ("kind", "before", "after", "why")
    for fix in fixes[:6] if isinstance(fixes, list) else []:
        if isinstance(fix, dict) and all(text(fix.get(key)) for key in fields):
            edits.append({key: fix[key] for key in fields})
    draft = {"natural": natural, "fixes": edits}
    if text(data.get("note")) and data["note"].strip():
        draft["note"] = data["note"]
    for key in ("casual", "formal", "variety"):
        value = data.get(key)
        pair = ("clue" if key == "variety" else "text", "why")
        if isinstance(value, dict) and all(text(value.get(k)) and value[k].strip() for k in pair):
            draft[key] = {k: value[k] for k in pair}
    return draft
