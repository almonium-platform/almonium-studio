import pytest

from almonium_studio.ai.output_language import (
    OutputLanguageError,
    _identifier,
    reads_as,
    validate_output_language,
    validate_rewritten_language,
)
from almonium_studio.languages import LANGUAGE_CODES

UK = "Молодий науковець створює живу істоту й покидає її. Він боїться наслідків свого вчинку."
EN = "A young scientist creates a living being and abandons it. He fears the consequences."
RU = "Молодой учёный создаёт живое существо и покидает его. Он боится последствий своего поступка."


def test_detector_covers_every_catalogue_language():
    assert set(_identifier().nb_classes) >= LANGUAGE_CODES


@pytest.mark.parametrize("text,language", [(UK, "uk"), (EN, "en"), (RU, "ru")])
def test_accepts_actual_language_deterministically(text, language):
    for _ in range(3):
        validate_output_language([text], language)


@pytest.mark.parametrize("texts", [[EN], [RU], [UK * 10, EN]])
def test_rejects_english_russian_and_mixed_ukrainian_output(texts):
    with pytest.raises(OutputLanguageError, match="uk"):
        validate_output_language(texts, "uk")


@pytest.mark.parametrize(
    "text,language",
    [
        ("Зневажливе слово для бездомних або неслухняних людей.", "uk"),
        ("Це її рішення.", "uk"),
        ("Это её решение.", "ru"),
    ],
)
def test_short_ukrainian_russian_and_retained_rejected_gloss(text, language):
    validate_output_language([text], language)


def test_one_ukrainian_letter_cannot_disguise_english():
    with pytest.raises(OutputLanguageError):
        validate_output_language([EN + " і"], "uk")


def test_mixed_ukrainian_and_russian_markers_are_rejected():
    with pytest.raises(OutputLanguageError):
        validate_output_language([UK + " Это её решение."], "uk")


def test_rewritten_prose_is_judged_together_once_there_is_enough_of_it():
    validate_rewritten_language(["Before dawn, he left."], "uk")  # too short to judge
    validate_rewritten_language([], "uk")
    validate_rewritten_language([UK], "uk")
    validate_rewritten_language(["He was afraid.", "Before dawn, he left, and it was cold."], "en")
    with pytest.raises(OutputLanguageError, match="uk"):
        validate_rewritten_language([EN], "uk")
    with pytest.raises(OutputLanguageError, match="uk"):
        validate_rewritten_language(["Він вийшов.", EN], "uk")


def test_a_short_field_in_a_latin_script_language_is_judged_with_the_rest_not_alone():
    # the detector takes each of these plain English glosses for another language
    glosses = [
        "Financial protection against specified losses or damage.",
        "An explicit cause-and-effect construction supports comprehension.",
    ]

    validate_output_language([EN, *glosses], "en")


def test_a_long_field_in_the_wrong_language_is_still_rejected():
    german = (
        "Der Reisende schreibt seiner Schwester von seinen Hoffnungen und Vorbereitungen vor "
        "einer ehrgeizigen Fahrt in den Norden und erklärt, warum er sie unternimmt."
    )

    with pytest.raises(OutputLanguageError):
        validate_output_language([EN, EN, german], "en")


def test_a_title_page_set_in_capitals_is_not_judged():
    # Candide's title page, translated: names, an address and roman numerals, read as French
    # (and once as Lao) by the detector however it is reworded.
    page = [
        "WORKS\nOF\nVOLTAIRE.",
        "VOLUME XXXIII",
        "PREFACES, NOTICES, NOTES, ETC.\nBY M. BEUCHOT.",
        "PARIS,\nLEFÈVRE, BOOKSELLER,\nRUE DE L'ÉPERON, No 6.",
        "MDCCCXXIX.",
    ]
    validate_output_language(page, "en")
    # the same words as prose are still held to the gate
    with pytest.raises(OutputLanguageError):
        validate_output_language(
            [
                "Les œuvres de Voltaire furent imprimées à Paris chez Lefèvre, "
                "libraire rue de l'Éperon."
            ],
            "en",
        )


def test_a_quotation_in_a_third_language_is_kept_when_the_source_is_named():
    english = [
        "The old man looked up from the book he had been reading by the window all afternoon.",
        "He read the verse aloud, slowly, as he had learned it as a boy at the seminary school.",
        "Beati pauperes spiritu, quoniam ipsorum est regnum caelorum; beati mites, quoniam "
        "ipsi possidebunt terram; beati qui lugent, quoniam ipsi consolabuntur.",
        "Then he closed the book and sat for a while without speaking to anyone in the house.",
    ]
    # the Latin verse alone reads as Italian or Latin, and without a source named it fails
    with pytest.raises(OutputLanguageError, match="sample 1"):
        validate_output_language(english, "en")
    validate_output_language(english, "en", source_language="es")
    # a field left in the source language is still refused
    untranslated = english[:2] + [
        "El anciano cerró el libro y se quedó un rato sin hablar con nadie de la casa, "
        "mirando por la ventana la plaza vacía del pueblo."
    ]
    with pytest.raises(OutputLanguageError, match="es"):
        validate_output_language(untranslated, "en", source_language="es")


def test_a_translation_full_of_the_source_language_s_names_is_not_taken_for_the_source():
    # Quincas Borba's Spanish translation was refused whole on its second paragraph here, which
    # the detector read as Portuguese at 1.000 for the names in it
    spanish = [
        "Quince días después, estando Rubião en casa, se le apareció el marido de Sophia. Venía "
        "a preguntarle qué había sido de él, pues hacía mucho tiempo que nadie lo veía.",
        "—¿Disculpar qué? Es un amigo, como usted. Doctor, aquí está mi amigo Christiano de "
        "Almeida e Palha. Creo que ya le he hablado de él. Este es mi amigo el Dr. Camacho, "
        "João de Souza Camacho.",
    ]
    validate_output_language(spanish, "es", source_language="pt")
    # the same paragraph left as the author wrote it is still refused
    untranslated = spanish[:1] + [
        "—Desculpar o que? é um amigo, como o senhor. Doutor, aqui está o meu amigo Christiano "
        "de Almeida e Palha. Creio que já lhe fallei delle. Este é o meu amigo Dr. Camacho,—"
        "João de Souza Camacho."
    ]
    with pytest.raises(OutputLanguageError, match="detected pt"):
        validate_output_language(untranslated, "es", source_language="pt")


def test_one_short_correction_in_a_romance_language_is_not_judged_alone():
    # the fidelity audit of Candide B1 failed on this one correction, read as Catalan at 0.39
    validate_rewritten_language(["Madame a des moyadors (des pièces d’or) et des diamants"], "fr")
    # the same length in Cyrillic is enough to tell Ukrainian from anything else
    with pytest.raises(OutputLanguageError):
        validate_rewritten_language(
            ["Мадам имеет золотые монеты и бриллианты, спрятанные в платье."], "uk"
        )
    # and a longer correction in the wrong language is still refused
    with pytest.raises(OutputLanguageError):
        validate_rewritten_language(
            [
                "La señora tiene monedas de oro y diamantes escondidos en el vestido, y espera "
                "la noche para marcharse con el viejo soldado sin que nadie la vea."
            ],
            "fr",
        )


def test_riksmaal_read_as_danish_passes_for_a_norwegian_book(monkeypatch):
    # Undset's Jenny (1911) was refused at "detected da, confidence 0.907": the detectors read
    # Riksmål as Danish, which for a Norwegian book of that day is the same written language.
    from almonium_studio.ai import output_language

    monkeypatch.setattr(output_language, "_classify", lambda text, expected: ("da", 0.907))
    validate_output_language(
        ["Hun gik langsomt opover Via Condotti i den stille søndagsformiddag."], "no"
    )
    with pytest.raises(OutputLanguageError):
        validate_output_language(
            ["Hun gik langsomt opover Via Condotti i den stille søndagsformiddag."], "sv"
        )


def test_danish_prose_split_between_danish_and_norwegian_passes_for_a_danish_book(monkeypatch):
    # Ved Vejen's B2 was refused at "detected da, confidence 0.547": the detectors split Danish
    # between da and no, so for either language of that pair the split is not a doubt.
    from almonium_studio.ai import output_language

    monkeypatch.setattr(output_language, "_classify", lambda text, expected: ("da", 0.547))
    validate_output_language(["Hun gik langsomt op ad vejen i den stille formiddag."], "da")
    monkeypatch.setattr(output_language, "_classify", lambda text, expected: ("no", 0.5))
    validate_output_language(["Hun gik langsomt op ad vejen i den stille formiddag."], "da")
    monkeypatch.setattr(output_language, "_classify", lambda text, expected: ("sv", 0.5))
    with pytest.raises(OutputLanguageError):
        validate_output_language(["Hun gik langsomt op ad vejen i den stille formiddag."], "da")


MISREAD_AS_GALICIAN = (
    "O sentido de «padrinhos» depende do costume dos duelos. A segunda frase retoma a ideia "
    "de os enviar sem repetir o complemento, e a identidade de «elle» só se esclarece mais "
    "adiante."
)
PORTUGUESE = (
    "Carlos regressa a Lisboa depois de muitos anos e procura os amigos de outrora. A cidade "
    "parece-lhe a mesma, e ele percebe que a vida que planeou ficou toda por fazer."
)
SPANISH = (
    "El sentido de la palabra depende de la costumbre de los duelos. La segunda frase retoma "
    "la idea de enviarlos sin repetir el complemento, y la identidad se aclara más adelante."
)


def test_portuguese_read_as_galician_is_portuguese():
    # A judge's explanation of a word in Os Maias, 143 letters, read as Galician at 0.667 on
    # 24 December 2026: the reading of the whole book failed at window 29 of 102.
    assert _identifier().classify(MISREAD_AS_GALICIAN)[0] == "gl"
    validate_output_language([PORTUGUESE, MISREAD_AS_GALICIAN], "pt")
    assert reads_as(MISREAD_AS_GALICIAN, "pt")


def test_a_reading_as_galician_does_not_pass_the_other_neighbour(monkeypatch):
    from almonium_studio.ai import output_language

    # Spanish where Portuguese is expected is refused however the first detector names it
    monkeypatch.setattr(output_language, "_classify", lambda text, expected: ("gl", 0.9))
    with pytest.raises(OutputLanguageError, match="detected gl"):
        validate_output_language([SPANISH], "pt")
    assert not reads_as(SPANISH, "pt")
    validate_output_language([SPANISH], "es")
    # and Galician is no one's neighbour but theirs
    with pytest.raises(OutputLanguageError, match="detected gl"):
        validate_output_language([PORTUGUESE], "fr")


def test_a_russian_sentence_without_the_letters_only_russian_has_is_russian():
    """Eleven readings of Russian books were refused on one such sentence, on 26 December 2026."""

    from almonium_studio.ai.output_language import _classify, reads_as

    for text in (
        "Короткое предложение прямо обозначает переход во времени.",
        "Рассказ генерала состоит из коротких фраз в настоящем времени.",
        "Здесь речь героя проста и понятна, а порядок слов обычен.",
    ):
        assert _classify(text, "ru")[0] == "ru" and reads_as(text, "ru")
        validate_output_language([RU, text], "ru")
        # for a Ukrainian text the same sentence is still the wrong language
        with pytest.raises(OutputLanguageError):
            validate_output_language([UK, text], "uk")


def test_a_russian_note_may_name_a_letter_of_the_old_spelling_but_not_hold_ukrainian():
    note = "Дореформенная орфография (ѣ, і, конечный ъ) замедляет чтение, хотя это объяснимо. "
    validate_output_language([note + RU], "ru")
    with pytest.raises(OutputLanguageError, match="mixed"):
        validate_output_language([RU + " " + UK], "ru")
