"""Package B2: central advert-language detector."""
from __future__ import annotations

from contracts.advert_language import (
    LANGUAGES,
    apply_advert_language,
    detect_advert_language,
    language_to_code,
    map_advert_language,
)


def test_allowlist_wave_one():
    assert "English" in LANGUAGES
    assert "Swahili" in LANGUAGES
    assert "Amharic" in LANGUAGES
    assert "Arabic" in LANGUAGES
    assert "German" in LANGUAGES


def test_map_codes_and_names():
    assert map_advert_language("fr") == "French"
    assert map_advert_language("en-US") == "English"
    assert map_advert_language("ar") == "Arabic"
    assert map_advert_language("sw") == "Swahili"
    assert map_advert_language("am") == "Amharic"
    assert map_advert_language("de") == "German"
    assert map_advert_language("Spanish") == "Spanish"
    assert map_advert_language("de") == "German"
    assert map_advert_language("xx") is None
    assert map_advert_language("") is None


def test_never_null_ambient_english():
    assert detect_advert_language("Education Officer, P-3") == "English"
    assert detect_advert_language("Driver") == "English"
    assert detect_advert_language("") == "English"
    assert detect_advert_language(None, None) == "English"


def test_stored_override_wins():
    assert (
        detect_advert_language(
            "Chargé(e) de suivi et évaluation, NO-B",
            stored="en",
        )
        == "English"
    )
    assert detect_advert_language("Officer", stored="pt") == "Portuguese"


def test_spanish_and_french_title_regressions():
    assert detect_advert_language("Especialista Senior en Energía") == "Spanish"
    assert (
        detect_advert_language("Consultor/a en Finanzas Climáticas y Mecanismos Financieros")
        == "Spanish"
    )
    assert (
        detect_advert_language(
            "Représentant.e Pays pour la République Démocratique de Congo, basé.e à Goma"
        )
        == "French"
    )
    assert (
        detect_advert_language(
            "Un(e) consultant(e) international (e) en Protection de l'Enfance, Conakry"
        )
        == "French"
    )


def test_arabic_and_amharic_script():
    arabic = "موظف برنامج " + ("التنمية " * 2)
    assert detect_advert_language(arabic) == "Arabic"
    amharic = "የፕሮግራም " + ("ባለሙያ " * 2)
    assert detect_advert_language(amharic) == "Amharic"


def test_swahili_and_german_lexical():
    assert detect_advert_language("Nafasi ya kazi: Afisa Maendeleo") == "Swahili"
    assert detect_advert_language("Mitarbeiterin für die Projektleitung") == "German"


def test_description_window_finds_french():
    title = "Consultant"
    description = "x " * 200 + " Chargé(e) de suivi et évaluation pour le Tchad."
    assert detect_advert_language(title, description) == "French"


def test_apply_sets_canonical_code():
    row = {"title": "Education Officer", "description": ""}
    apply_advert_language(row)
    assert row["advert_language"] == "en"
    row2 = {"title": "Especialista en salud", "advert_language": None}
    apply_advert_language(row2)
    assert row2["advert_language"] == "es"
    row3 = {"title": "Officer", "advert_language": "fr"}
    apply_advert_language(row3)
    assert row3["advert_language"] == "fr"
    assert language_to_code("Swahili") == "sw"
