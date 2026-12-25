"""GET every staff page and public API route against the local database; write status and body per URL.
usage: pages.py <outdir>   (PYTHONPATH=<tree>/src, cwd=<tree>; reads only DATABASE_URL and SECRET_KEY from the studio's .env)"""
import hashlib, json, os, re, sys, time
env = {}
for line in open("/home/ok/Code/mine/almonium/almonium-studio/.env"):
    if "=" in line and not line.startswith("#"):
        k, v = line.rstrip("\n").split("=", 1); env[k] = v.strip().strip('"').strip("'")
for k in ("DATABASE_URL", "SECRET_KEY"):
    os.environ[k] = env[k]
# the address inside the compose network, as the laptop reaches it
os.environ["DATABASE_URL"] = os.environ["DATABASE_URL"].replace("@postgres:5432", "@localhost:5433").replace("@postgres/", "@localhost:5433/")
if "--probe" in sys.argv:
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "almonium_studio.config.settings")
    import django
    django.setup()
    from django.db import connection
    from django.db.migrations.executor import MigrationExecutor
    from almonium_studio.catalog.models import Edition, Work
    from django.contrib.auth import get_user_model
    plan = MigrationExecutor(connection).migration_plan(MigrationExecutor(connection).loader.graph.leaf_nodes())
    print("pending migrations", len(plan), "works", Work.objects.count(), "editions", Edition.objects.count(), "staff", get_user_model().objects.filter(is_staff=True).count())
    sys.exit(0)
os.environ["DEBUG"] = "1"; os.environ["ALLOWED_HOSTS"] = "testserver,localhost"
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "almonium_studio.config.settings")
import django
django.setup()
from django.contrib.auth import get_user_model
from django.test import Client
from django.urls import get_resolver
from almonium_studio.catalog.models import Edition
out = sys.argv[1]; os.makedirs(out, exist_ok=True)
user = get_user_model().objects.filter(is_staff=True, is_active=True).order_by("pk").first()
client = Client(raise_request_exception=False); client.force_login(user)
editions = []
for kind in Edition.objects.values_list("edition_type", flat=True).distinct():
    editions += list(Edition.objects.filter(edition_type=kind).order_by("-status", "slug")[:3])
def patterns(res, prefix=""):
    for p in res.url_patterns:
        if hasattr(p, "url_patterns"):
            if str(p.pattern).startswith("admin"): continue
            yield from patterns(p, prefix + str(p.pattern))
        else:
            yield prefix + str(p.pattern)
urls = set()
for raw in patterns(get_resolver()):
    params = re.findall(r"<(?:(\w+):)?(\w+)>", raw)
    if not params:
        urls.add("/" + raw.replace("^", "").replace("$", "")); continue
    for e in editions:
        url, ok = raw, True
        for conv, name in params:
            if name in ("edition_id", "source_id", "primary_id", "target_id") or (conv == "uuid"):
                value = str(e.id)
            elif name in ("slug", "edition_slug"):
                value = e.slug
            elif name in ("chapter", "sequence", "number", "chapter_number"):
                value = "1"
            elif name == "secondary_id":
                other = Edition.objects.filter(work=e.work).exclude(pk=e.pk).first()
                value = str(other.id) if other else None
            else:
                value = None
            if value is None: ok = False; break
            url = re.sub(r"<(?:\w+:)?%s>" % name, value, url)
        if ok: urls.add("/" + url.replace("^", "").replace("$", ""))
SCRUB = [(re.compile(rb'name="csrfmiddlewaretoken" value="[^"]+"'), b"CSRF"), (re.compile(rb"csrfToken[^,;]*"), b"CSRF")]
result = {}
start = time.time()
for url in sorted(urls):
    if time.time() - start > 1500: break
    try:
        r = client.get(url)
        body = b"".join(r.streaming_content) if getattr(r, "streaming", False) else r.content
        status = r.status_code
    except Exception as exc:  # the same failure on both sides is still the same
        body, status = repr(exc).encode(), "EXC"
    for rx, to in SCRUB: body = rx.sub(to, body)
    name = hashlib.sha1(url.encode()).hexdigest()[:16]
    open(f"{out}/{name}", "wb").write(body)
    result[url] = [status, hashlib.sha1(body).hexdigest(), len(body), name]
json.dump(result, open(f"{out}/index.json", "w"), indent=1, sort_keys=True)
import collections
print(len(result), "urls,", dict(collections.Counter(str(v[0]) for v in result.values())), f"{time.time()-start:.0f}s")
