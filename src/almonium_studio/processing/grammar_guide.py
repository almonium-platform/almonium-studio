"""The resolver and the public grammar guide share one catalog of published lessons."""

import json
from functools import cache
from pathlib import Path

from almonium_studio.languages import LANGUAGE_CODES


@cache
def articles(language):
    if language not in LANGUAGE_CODES:
        return {}
    data = Path(__file__).with_name("grammar") / f"{language}.json"
    return json.loads(data.read_text(encoding="utf-8"))


def topics(language):
    return {key: article["title"] for key, article in articles(language).items()}
