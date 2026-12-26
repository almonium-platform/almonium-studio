"""Commit the written entries to the almonium-lexicon-data repository and push them.

The entries live only under out/, which this repository ignores, so a lost disk would lose every
paid entry, and a cloud session cannot read them. The data repository tracks out/ itself: its git
directory is ../almonium-lexicon-data/.git and its work tree is out/, so nothing is copied (the disk
is nearly full and the entries are some 160,000 small files). out/.gitignore, rewritten on every
run, lets in only what holds entries: every writer directory, the mender's
directories and repair/ (what repair_v4.py found broken and how it was mended). Logs, caches, failed
answers, the status page's file and audio stay out. So do the clean entries (lexicon-s4/): from 3 to
25 December 2026 they were shared for the sense ids they carried, which are in the written files now
(ingest_v4.identified), and each machine derives its own.

A host timer runs it every five minutes (three hours until 3 December 2026; a run is some 13 seconds and 5 of CPU) (almonium-lexicon-data-sync.timer); a run with nothing new
commits nothing.

This machine is not the only one that writes. A cloud session writes entries in its own container,
and another machine or account may run the writers too. So every run first takes in what is on the
data repository: its own branch as it stands there, and every branch claude/* a cloud session
pushed. The entries land in out/, where the writers find them and do not buy the words again. A
word written on both sides keeps this machine's entry; a merge that fails is aborted and reported,
and what is here is pushed all the same. A merge that git would refuse, because a file changed here
after the commit is changed there too, is left to the next run: git mends a failed merge by putting
every tracked file back, and what another job wrote meanwhile would be lost. A push refused because someone pushed in between is tried
once more after taking that in.

Usage: lexicon_data_sync.py [--no-push]   (run from the studio repository root)
"""
import argparse, json, os, subprocess, sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from prompting import SPOKEN_FOR  # noqa: E402

OUT = Path("lexicon/out").resolve()
# The clean entries ingest_v4.py derives: each machine's own. Until 25 December 2026 they were shared, because
# only they carried the ids of senses; the written files carry them now, so a clean entry is derived again
# anywhere and a lost disk loses no id. Shared, they were every entry stored and sent a second time, and a new
# version of each on every change of a rule.
CLEAN = "lexicon-s4"
DATA = (Path(__file__).resolve().parents[2] / "almonium-lexicon-data" / ".git")
README = """# Almonium lexicon data

The dictionary entries Almonium's writers have written, one JSON file per headword, and beside
each its `.meta.json` (model, effort, prompt version and hash, schema version, tokens, cost).
The code that writes and checks them is `lexicon/` in `almonium-studio`.

- `<writer>-v4/<lang>/<headword>.json`: entries in schema 4 (prompt v4 and later; metas written before 18 November 2026 call it schema 3); `<writer>` names
  the runner and model (`cc-` the Claude Code CLI, `codex-` the Codex CLI).
- `mend-claude-opus-5-5-v4/`: older entries once mended into schema 4. The older entries themselves
  (schema 2, prompt v3 and before) and the mender were removed on 17 December 2026; the history has them.
- `repair/<writer>/<lang>/<headword>.json`: a written entry the dictionary's schema does not allow and that
  is not mended yet (`repair_v4.py`): waiting for a paid call, or given up. A mended entry is in its own file,
  whose meta says how it was mended; `repair/_mended.<machine>.json` counts them.

The ids of lexemes and senses are in the written files (`id`, `homograph`, `retired`), set by
`ingest_v4.py`. The clean entries it derives from them (`lexicon-s4/`) are not here any more (they
were until 25 December 2026): every machine derives its own.

A review folder marked `written-for-the-dictionary` also contributes entries.
`lexicon_data_sync.py` commits changes every five minutes. Do not edit by hand.
"""


# what each machine keeps for itself: which files it has read already, by their time on this disk. Shared, one
# machine's marks would make the other read everything again, and both writing them is a merge that cannot be made.
# The repair step's summary is each machine's too: both write it every ten minutes with the time in it, so it was
# always "changed here since the commit and there too", and on 24 December 2026 the host, slow under load, took
# nothing in from the laptop for that reason. Each machine counts the same records and tallies and makes its own.
OWN = ("ingest-state", "repair-state", "repair/_summary.json", CLEAN)


# The decisions of settle_v4.py: a second look at a fact the sources contradict. The machine that asks is the
# laptop and the one that writes a decided fact into the entry's file is the host (its ingest), so the folder is
# shared: until 26 December 2026 it was not, and a decision made after the dictionary moved to the host changed nothing.
DECIDED = "review-settle"


def entry_dirs():
    """Every folder that holds the dictionary's entries, and the decisions about them. A review- folder a writer
    on another plan wrote for the dictionary (marked written-for-the-dictionary) is one: until 3 December 2026 it
    was left out, and the Gemini entries were neither backed up nor shared."""
    names = {d.name for d in OUT.iterdir() if d.is_dir() and (d.name.endswith("-v4") or d.name in ("repair", "enrichment", DECIDED)
                                                               or (d / SPOKEN_FOR).is_file())}
    # A folder with no file in it is none: git carries no empty folder, so the other machine never has it. The
    # laptop's empty out/cc-opus-v4 put its line into .gitignore on every sync and the host took it out again,
    # 140 commits on 25 December 2026, each of which had the host's publish pass read every language.
    names = {name for name in names if any(path.is_file() for path in (OUT / name).rglob("*"))}
    return sorted(names - set(OWN))


# A large push spends minutes packing before it sends, and the other end closes a connection that says nothing
# that long (andromeda, 24 December 2026: "Connection to github.com closed by remote host" on 170,000 files).
KEEP_ALIVE = "ssh -o ServerAliveInterval=15 -o ServerAliveCountMax=40"


def git(*args, check=True, env=None):
    """Git on the data repository. Its clean-up (every version of a changed file is a file of its own until git
    packs them) runs before the command returns: by default it goes on in the background, and systemd ends
    whatever a finished job leaves running. On the server no clean-up had finished since 3 December 2026, and
    the repository was 11 GB there against 1 GB on the laptop. The way of cleaning up is named because git
    2.56 has another by default, which does not go by gc.auto; so every machine does the same."""
    return subprocess.run(["git", "-c", "gc.autoDetach=false", "-c", "maintenance.strategy=gc", f"--git-dir={DATA}", f"--work-tree={OUT}", *args],
                          check=check, capture_output=True, text=True, env=env)


def ahead(branch):
    """Whether commits made here have not reached the data repository. A push that failed is tried again by the
    next run, though that run has nothing new of its own: until 24 December 2026 it said "nothing new" and left
    them here until a writer wrote the next entry."""
    r = git("rev-list", "--count", f"origin/{branch}..HEAD", check=False)
    return r.returncode == 0 and r.stdout.strip() not in ("", "0")


def take_in(ref):
    """Merge what the data repository holds under ref into what is here; True when something came in."""
    if git("fetch", "-q", "origin", ref, check=False).returncode != 0:
        print(f"could not fetch {ref}")
        return False
    if git("merge-base", "--is-ancestor", "FETCH_HEAD", "HEAD", check=False).returncode == 0:
        return False  # already taken in
    if clash := written_since_the_commit() & changed_there():
        # Git refuses such a merge, and a merge that fails puts the work tree back itself: every tracked file as
        # it was committed, then the changes it noted when it started. A file another job wrote in between is
        # lost (22 December 2026: the clean entry of yézidi, written by an ingest that ran beside this). So the
        # merge is not tried; the next run commits these files first, and then "ours" settles them.
        print(f"did not merge {ref}: {len(clash)} file(s) changed here since the commit and there too ({sorted(clash)[0]}); the next run does")
        return False
    r = git("merge", "--no-edit", "-X", "ours", "-m", f"Entries written elsewhere ({ref})", "FETCH_HEAD", check=False)
    if r.returncode != 0 and (unmerged := names("diff", "--name-only", "--diff-filter=U")) and all(own(name) for name in unmerged):
        # The other side changed what this side no longer shares (its clean entries, while it still shared them):
        # that is no conflict. They stay out of the index, and the merge is made.
        git("rm", "-r", "-q", "--cached", "--ignore-unmatch", "--", *OWN, check=False)
        r = git("commit", "-q", "--no-edit", check=False)
    if r.returncode != 0:
        git("merge", "--abort", check=False)
        print(f"could not merge {ref}: {(r.stderr or r.stdout).strip()[:200]}")
        return False
    print(f"merged {ref}")
    return True


def own(name):
    """Whether the path is one each machine keeps for itself (OWN)."""
    return any(name == kept or name.startswith(kept + "/") for kept in OWN)


def names(*args):
    return {name for name in git("-c", "core.quotepath=off", *args, "-z", check=False).stdout.split("\0") if name}


def written_since_the_commit():
    """What is on this disk and not in the commit just made: the writers, ingest and the repair step run beside
    this, and an entry kept back is here too."""
    return names("diff", "--name-only", "HEAD") | names("ls-files", "--others", "--exclude-standard")


def changed_there():
    """What FETCH_HEAD changed since the two sides were last one."""
    return names("diff", "--name-only", "HEAD...FETCH_HEAD")


def name_the_machine():
    """Every record of an entry that is new here and does not say where it was written gets this machine's
    name: a writer started before 3 December 2026 does not write it, and what is new here was written here.
    (What came from elsewhere is in the repository already, so it is not new.)"""
    import socket

    here, named = socket.gethostname(), 0
    new = git("-c", "core.quotepath=off", "ls-files", "--others", "--exclude-standard", "-z", "--", "*.meta.json").stdout
    for name in filter(None, new.split("\0")):
        path = OUT / name
        try:
            meta = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(meta, dict) and "written_on" not in meta:
            path.write_text(json.dumps({**meta, "written_on": here}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            named += 1
    return named


def hold_back():
    """Nothing half made leaves this machine. The written entries that changed are looked at (repair_v4.scan:
    free, and a rule mends what a rule can), and an entry written here that still waits for a paid mend is
    taken out of what is about to be committed, with its record. It is shared once it is mended or given up,
    and then with the record that says so. An entry shared before this rule stays shared."""
    import repair_v4

    held = []
    for lang in repair_v4.LANGS:
        repair_v4.scan(lang, OUT)
        for record in repair_v4.records(lang, OUT):
            written = OUT / record["of"]["path"]
            if record["state"] != repair_v4.WAITING or not repair_v4.mine(written):
                continue
            names = [record["of"]["path"], str(written.with_name(written.stem + ".meta.json").relative_to(OUT)),
                     str(repair_v4.record_path(OUT, record["writer"], lang, record["headword"]).relative_to(OUT))]
            if git("cat-file", "-e", f"HEAD:{names[0]}", check=False).returncode != 0:  # not shared yet
                held.append(names)
    for names in held:
        git("reset", "-q", "--", *names, check=False)
    return len(held)


def merge_cloud():
    """Take in every branch claude/* of the data repository; says how many brought something."""
    heads = git("ls-remote", "--heads", "origin", "claude/*", check=False).stdout.splitlines()
    return sum(take_in(line.partition("\t")[2].removeprefix("refs/heads/")) for line in heads if "\t" in line)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-push", action="store_true")
    a = ap.parse_args()
    if not DATA.is_dir():
        sys.exit(f"no data repository at {DATA}: git clone git@github.com:almonium-platform/almonium-lexicon-data.git next to almonium-studio")
    (OUT / ".gitignore").write_text(
        "/*\n!/.gitignore\n!/README.md\n" + "".join(f"!/{name}/\n" for name in entry_dirs())
        + "".join(f"/{name}\n" for name in OWN if "/" in name)  # a machine's own file inside a shared folder
    )
    (OUT / "README.md").write_text(README)
    name_the_machine()
    # they were shared once (the clean entries until 25 December 2026): out of the index, and left on this disk
    git("rm", "-r", "-q", "--cached", "--ignore-unmatch", *OWN, check=False)
    git("add", "-A")
    held = hold_back()
    if held:
        print(f"{held} broken entr{'y' if held == 1 else 'ies'} written here kept back until mended")
    committed = git("diff", "--cached", "--quiet", check=False).returncode != 0  # what is kept back is not a change
    if committed:
        counted = git("diff", "--cached", "--shortstat").stdout.strip()
        git("commit", "-q", "-m", f"Entries as of {datetime.now():%Y-%m-%d %H:%M} ({counted})")
        print(git("log", "--oneline", "-1").stdout.strip())
    branch = git("branch", "--show-current").stdout.strip() or "main"
    came = take_in(branch) + merge_cloud()  # after the commit: a merge needs a clean tree, and what is here goes first
    if not came and not committed and not ahead(branch):
        print("nothing new")
        return
    if a.no_push:
        return
    for attempt in (1, 2):
        r = git("push", "-q", "origin", f"HEAD:{branch}", check=False, env={"GIT_SSH_COMMAND": KEEP_ALIVE, **os.environ})
        if r.returncode == 0:
            print("pushed")
            return
        if attempt == 1:
            take_in(branch)  # someone pushed between the fetch and the push
    sys.exit(f"could not push: {(r.stderr or r.stdout).strip()[:300]}")


if __name__ == "__main__":
    main()
