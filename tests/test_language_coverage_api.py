from django.urls import reverse

from almonium_studio.api import language_coverage


def test_public_language_support_uses_the_running_configuration(client, settings, monkeypatch):
    monkeypatch.setattr(
        language_coverage, "_resources", lambda: ({"hbs", "nb", "hu"}, {"sh", "nb", "ar"})
    )
    settings.NLP_SPACY_MODELS = {
        "hu": "hu_new_model",
        "zh": "zh_model",
        "ja": "ja_model",
        "de": "/private/path",
    }
    response = client.get(reverse("public-languages"))
    assert response.status_code == 200
    assert response["Access-Control-Allow-Origin"] == "*"
    assert "Access-Control-Allow-Credentials" not in response
    assert response["Cache-Control"] == "no-store"
    rows = response.json()
    assert rows["HU"] == {
        "bookLanguage": True,
        "grammar": language_coverage.grammar_guide.topics("hu"),
        "langid": True,
        "lingua": True,
        "translationTarget": False,
        "sentenceSplitter": "model",
        "model": "hu_new_model",
        "headwordSource": "model",
        "simplemmaCode": "hu",
        "frequencyCode": None,
        "writer": None,
        "audioProduction": False,
    }
    assert rows["AR"]["translationTarget"]
    assert not rows["NL"]["translationTarget"]
    assert rows["DE"]["sentenceSplitter"] == "rules"
    assert rows["AR"]["frequencyCode"] == "ar"
    assert not rows["AR"]["bookLanguage"]
    assert rows["NO"]["simplemmaCode"] == rows["NO"]["frequencyCode"] == "nb"
    assert rows["HR"]["simplemmaCode"] == "hbs"
    assert rows["HR"]["frequencyCode"] == "sh"
    assert rows["JA"]["headwordSource"] == "tokenizer"
    assert rows["ZH"]["headwordSource"] == "surface"
    assert rows["ZH"]["writer"] == "trial"
    assert rows["DE"]["writer"] == "live"
    assert rows["DE"]["audioProduction"]
    assert rows["DE"]["model"] is None
    assert rows["TR"]["headwordSource"] is None


def test_only_the_public_read_is_allowed(client):
    url = reverse("public-languages")
    response = client.options(url, HTTP_ORIGIN="https://almonium.com")
    assert response.status_code == 204
    assert response["Access-Control-Allow-Headers"] == "ngsw-bypass"
    assert client.post(url).status_code == 405


def test_slow_index_is_unavailable_instead_of_zero(client, monkeypatch):
    def timed_out(read):
        raise language_coverage.OperationalError("statement timeout")

    monkeypatch.setattr(language_coverage, "_bounded_read", timed_out)
    response = client.get(reverse("public-example-coverage"))
    assert response.status_code == 503
    assert response["Cache-Control"] == "no-store"
    assert response["Access-Control-Allow-Origin"] == "*"
