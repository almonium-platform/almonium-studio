"""Printed page and line numbers identified by the source markup."""

import re

from bs4 import NavigableString, Tag

from almonium_studio.ingest.common import PAGE_MARKERS, is_page_mark

_MARKERS = PAGE_MARKERS | {"tei-pb", "pagebreak", "doc-pagebreak"}
_LABEL = re.compile(
    r"(?:\[\s*)?(?:(?:p(?:g|age)?\.?|seite)\s+)?(?:\d{1,5}(?:-\d{1,3})?|[ivxlcdm]+)(?:\s*\])?",
    re.IGNORECASE,
)
# Short-circuit the catalogue scan before parsing documents with no page markup.
MARKUP_HINT = re.compile(
    rb"pagenum|pageno|page-number|folio|linenum|lineno|tei-pb|pagebreak|page_", re.IGNORECASE
)


def page_markers(root: Tag) -> list[Tag]:
    marks = []
    for tag in root.find_all(True):
        if not is_page_mark(tag, _MARKERS):
            continue
        label = tag.get_text().strip()
        if not label or _LABEL.fullmatch(label):
            marks.append(tag)
    return marks


def remove_page_markers(root: Tag) -> None:
    for tag in reversed(page_markers(root)):
        before, after = tag.previous_sibling, tag.next_sibling
        tag.decompose()
        # a mark on a line of its own in the file: the line ends on either side of it would
        # stand as a blank line, which text set without <p> reads as the end of a paragraph
        if (
            type(before) is NavigableString
            and type(after) is NavigableString
            and re.search(r"\n[ \t\r\f\v]*$", before)
            and re.match(r"[ \t\r\f\v]*\n", after)
        ):
            after.replace_with(NavigableString(re.sub(r"^[ \t\r\f\v]*\n", "", after, count=1)))
