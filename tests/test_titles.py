from __future__ import annotations

from almonium_studio.titles import calm_title


def test_a_shouting_title_is_calmed_and_the_rest_left_alone():
    assert calm_title("FRANKENSTEIN, OU LE PROMÉTHÉE MODERNE") == (
        "Frankenstein, ou le Prométhée Moderne"
    )
    assert calm_title("THE PICTURE OF DORIAN GRAY") == "The Picture of Dorian Gray"
    assert calm_title("LE TOUR DU MONDE EN QUATRE-VINGTS JOURS") == (
        "Le Tour du Monde en Quatre-Vingts Jours"
    )
    assert calm_title("Bleak House") == "Bleak House"
    assert calm_title("") == ""


def test_an_elision_capitalises_the_word_after_it_but_a_contraction_does_not():
    assert calm_title("L'ÉTRANGER") == "L'Étranger"
    assert calm_title("O’BRIEN") == "O’Brien"
    assert calm_title("DON'T LOOK NOW") == "Don't Look Now"


def test_an_author_keeps_a_lower_case_particle():
    assert calm_title("JULES VERNE") == "Jules Verne"
    assert calm_title("HONORÉ DE BALZAC") == "Honoré de Balzac"


def test_an_address_is_written_in_latin_letters_from_cyrillic_and_greek():
    from almonium_studio.titles import address_of

    assert address_of("Преступление и наказание", "ru") == "prestuplenie-i-nakazanie"
    assert address_of("Мёртвые души", "ru") == "myortvye-dushi"
    # Ukrainian reads г, и and і its own way
    assert (
        address_of("Хіба ревуть воли, як ясла повні?", "uk") == "khiba-revut-voly-yak-yasla-povni"
    )
    assert address_of("Кайдашева сім'я", "uk") == "kaydasheva-simya"
    assert address_of("Η Φόνισσα", "el") == "i-fonissa"
    assert address_of("Die Verwandlung", "de") == "die-verwandlung"
