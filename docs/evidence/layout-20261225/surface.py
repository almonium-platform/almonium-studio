"""Dump what the outside sees: tasks, routes, commands, models, OpenAPI. Run with PYTHONPATH=<tree>/src from the tree."""
import json, os, sys, pkgutil, importlib
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "almonium_studio.config.settings")
import django
django.setup()
from django.conf import settings
out = {}
from almonium_studio.config.celery import app
app.loader.import_default_modules()
app.autodiscover_tasks(force=True)
import almonium_studio.catalog.tasks  # noqa
tasks = {}
for name, t in sorted(app.tasks.items()):
    if name.startswith("celery."):
        continue
    tasks[name] = {"fn": t.run.__name__, "acks_late": bool(t.acks_late), "bind": bool(getattr(t, "__bound__", False)),
                   "queue": (app.amqp.router.route({}, name) or {}).get("queue").name if (app.amqp.router.route({}, name) or {}).get("queue") is not None else None,
                   "max_retries": t.max_retries, "soft": t.soft_time_limit, "hard": t.time_limit, "rate": t.rate_limit}
out["tasks"] = tasks
from django.urls import get_resolver
def walk(res, prefix=""):
    for p in res.url_patterns:
        if hasattr(p, "url_patterns"):
            yield from walk(p, prefix + str(p.pattern))
        else:
            cb = p.callback
            cls = getattr(cb, "view_class", None) or getattr(cb, "cls", None)
            yield [prefix + str(p.pattern), p.name, (cls.__name__ if cls else getattr(cb, "__name__", repr(cb)))]
out["urls"] = sorted(walk(get_resolver()), key=str)
from django.core.management import get_commands
out["commands"] = sorted(k for k, v in get_commands().items() if v.startswith("almonium"))
from django.apps import apps
models = {}
for m in apps.get_models():
    if not m.__module__.startswith("almonium"):
        continue
    models[m._meta.label] = {"table": m._meta.db_table, "fields": sorted(f"{f.name}:{type(f).__name__}" for f in m._meta.get_fields()),
                             "methods": sorted(k for k in dir(m) if not k.startswith("__"))}
out["models"] = models
out["settings_strings"] = sorted(str(v) for k, v in vars(settings._wrapped).items() if isinstance(v, str) and "almonium_studio" in v)
out["task_routes"] = {k: str(v) for k, v in sorted(getattr(settings, "CELERY_TASK_ROUTES", {}).items())}
try:
    from drf_spectacular.generators import SchemaGenerator
    out["openapi"] = SchemaGenerator().get_schema(request=None, public=True)
except Exception as e:
    out["openapi"] = f"ERR {e!r}"
from django.contrib import admin
out["admin"] = sorted(f"{m._meta.label}:{type(a).__name__}" for m, a in admin.site._registry.items())
# every module imports
bad = []
import almonium_studio
mods = []
for mi in pkgutil.walk_packages(almonium_studio.__path__, "almonium_studio."):
    if ".migrations." in mi.name: continue
    mods.append(mi.name)
    try: importlib.import_module(mi.name)
    except Exception as e: bad.append(f"{mi.name}: {e!r}")
out["import_errors"] = bad
out["module_count"] = len(mods)
json.dump(out, open(sys.argv[1], "w"), indent=1, sort_keys=True, default=str)
print("tasks", len(tasks), "urls", len(out["urls"]), "commands", len(out["commands"]), "models", len(models), "modules", len(mods), "import_errors", len(bad))
