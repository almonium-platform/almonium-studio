"""What ingest publishes for a written entry, for the tests of the rules.

Ingest brings a written entry to today's shape in its own file (in_place.shaped runs the rules) and then derives
the clean entry from what the file holds; the step that derives runs no rule. These two do the same for an entry
a test holds in its hands."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import in_place  # noqa: E402
import ingest_v4  # noqa: E402


def published(lang, raw, meta, *rest, **more):
    """The clean entry of a written one once the rules have brought it to today's shape."""
    return ingest_v4.clean_entry(lang, in_place.shaped(lang, raw)[0], meta, *rest, **more)


def ruled(lang, raw):
    """What the rules did to bring the written entry to today's shape, by name."""
    return in_place.shaped(lang, raw)[1]
