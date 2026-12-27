from unittest.mock import Mock

import pytest

from almonium_studio.extras import author_profiles as profiles


@pytest.mark.parametrize("status", ["empty", "held", "failed", "completed", "unknown"])
def test_one_profile_per_leased_wikidata_person(monkeypatch, settings, status):
    settings.BOOK_PITCH_CHECKERS = ["codex:astra:medium:search"]
    author = {"wikidataId": "Q1", "name": "A", "dates": "1800–1878"}
    post = Mock(side_effect=[None if status == "empty" else author, None])
    monkeypatch.setattr(profiles, "_signed_post", post)
    mirror = Mock()
    monkeypatch.setattr(profiles, "announce_to_mirrors", mirror)
    ask = Mock(
        return_value={
            "status": "completed" if status == "unknown" else status,
            "text": profiles.Introduction(
                verified=status == "completed", biography="Life.", guide="Tip."
            ).model_dump_json(),
        }
    )
    monkeypatch.setattr(profiles.outside_calls, "ask", ask)
    profiles.introduce()
    assert ask.call_count == int(status != "empty")
    if status in ("completed", "unknown"):
        assert post.call_count == 2
        assert post.call_args == mirror.call_args
        assert post.call_args.args[1] == {
            "wikidataId": "Q1",
            "biography": "Life." if status == "completed" else "",
            "guide": "Tip." if status == "completed" else "",
        }
    else:
        assert post.call_count == 1
        mirror.assert_not_called()
