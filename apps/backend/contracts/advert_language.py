"""Central advert-language detector (Package B2).

One detector for persist, title-facts, and backfill. Always returns one
allowlisted public language — never null. Prefers a mapped stored
``advert_language``; otherwise reads the title then enough of the job
description (HTML stripped, expanding windows) to decide; residual ambient English for this catalogue.
"""
from __future__ import annotations

import re
from typing import Any, MutableMapping, Optional

# Strip tags before scanning free-text bodies.
_TAG = re.compile(r"<[^>]+>")
_WS = re.compile(r"\s+")

# Wave 1 public allowlist (Africa sector posting + existing cues).
LANGUAGES = (
    "English",
    "French",
    "Spanish",
    "Portuguese",
    "Arabic",
    "Swahili",
    "Amharic",
    "German",
)

_LANG_SET = frozenset(LANGUAGES)

# Canonical ISO-639-1 (and common aliases) → display name.
_CODE_MAP = {
    "en": "English",
    "eng": "English",
    "english": "English",
    "fr": "French",
    "fra": "French",
    "fre": "French",
    "french": "French",
    "es": "Spanish",
    "spa": "Spanish",
    "spanish": "Spanish",
    "pt": "Portuguese",
    "por": "Portuguese",
    "portuguese": "Portuguese",
    "ar": "Arabic",
    "ara": "Arabic",
    "arabic": "Arabic",
    "sw": "Swahili",
    "swa": "Swahili",
    "swahili": "Swahili",
    "kiswahili": "Swahili",
    "am": "Amharic",
    "amh": "Amharic",
    "amharic": "Amharic",
    "de": "German",
    "deu": "German",
    "ger": "German",
    "german": "German",
}

# Display name → preferred stored code.
_NAME_TO_CODE = {
    "English": "en",
    "French": "fr",
    "Spanish": "es",
    "Portuguese": "pt",
    "Arabic": "ar",
    "Swahili": "sw",
    "Amharic": "am",
    "German": "de",
}

# Progressive description windows (chars of stripped text).
_WINDOWS = (500, 2000, 8000, 50_000)

# Scripts that decide language early (Unicode ranges).
_ARABIC_SCRIPT = re.compile(r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF]")
_ETHIOPIC_SCRIPT = re.compile(r"[\u1200-\u137F\u1380-\u139F\u2D80-\u2DDF]")

_PORTUGUESE = re.compile(
    r"\b(estagi[aá]rio|comunica[cç][aã]o|apoio|portugu[eê]s|"
    r"desenvolvimento|projetos?|coordena[cç][aã]o)\b",
    re.I,
)

_SPANISH = re.compile(
    r"\b("
    r"niñez|metodol[oó]gic[ao]|consultor[ií]a|estrategia|fortalecimiento|"
    r"especialista|coordinador(?:/a|a)?|asistente|consultor(?:/a|a)?|"
    r"t[eé]cnico(?:\([aA]\)|/a|a)?|oficial de|investigaci[oó]n|desarrollo|"
    r"finanzas|monitoreo|evaluaci[oó]n|gobernanza|salvaguarda|"
    r"pasant[ií]a|postulaci[oó]n|ayudante|auxiliar(?:es)?|"
    r"para la|para el|para los|para las|del proyecto|"
    r"energ[ií]a|conservaci[oó]n|resguardos|ind[ií]genas|"
    r"seguridad alimentaria|bolsa de talento"
    r")\b",
    re.I,
)

_FRENCH_WORD = re.compile(
    r"\b("
    r"charg[eé](?:\.?e|\(e\))?|officier|sant[eé]|appui|suivi|formateurs?|"
    r"consultance|consultants?(?:\(e\))?|consultante?|enfants|enfance|"
    r"mise en oeuvre|postes|sp[eé]cialiste|repr[eé]sentant(?:\.?e|\(e\))?|"
    r"responsable|associ[eé](?:\.?e|\(e\))?|conformit[eé]|"
    r"bas[eé](?:\.?e|\(e\))?|basée|t[eé]l[eé]travail|d[eé]placement|"
    r"[eé]laboration|droits des|et"
    r")\b",
    re.I,
)
_FRENCH_CONFIRM = re.compile(r"[éèàçêîôûù]|\b(des|du|pour)\b|\([eE]\)")

_GERMAN = re.compile(
    r"\b("
    r"mitarbeiter(?:in)?|stellenausschreibung|bewerbung|vollzeit|teilzeit|"
    r"projektleiter(?:in)?|sachbearbeiter(?:in)?|entwicklungshilfe|"
    r"humanit[aä]re|f[uü]r\s+die|und\s+der|gesch[aä]ftsf[uü]hrer"
    r")\b|"
    r"[äöüß]",
    re.I,
)

_SWAHILI = re.compile(
    r"\b("
    r"nafasi\s+ya\s+kazi|maombi|mwajiriwa|kazi\s+ya|"
    r"afisa|mratibu|meneja|mkurugenzi|maendeleo|"
    r"jamii|afya\s+ya\s+umma|elimu|ulinzi|"
    r"kwa\s+ajili\s+ya|katika\s+nchi|waombaji"
    r")\b",
    re.I,
)


def plain_text(value: Optional[str]) -> str:
    """HTML-ish to plain text for language scanning."""
    if not value:
        return ""
    text = _TAG.sub(" ", str(value))
    return _WS.sub(" ", text).strip()


def map_advert_language(stored: Optional[str]) -> Optional[str]:
    """Map stored advert_language (name or code) to an allowlisted label, or None."""
    if not stored or not str(stored).strip():
        return None
    key = str(stored).strip().lower().replace("_", "-")
    if "-" in key:
        key = key.split("-", 1)[0]
    mapped = _CODE_MAP.get(key)
    if mapped is not None:
        return mapped
    # Exact display-name match (any case).
    titled = str(stored).strip()
    for name in LANGUAGES:
        if titled.casefold() == name.casefold():
            return name
    return None


def language_to_code(language: str) -> str:
    """Preferred ISO-ish code for storing on the job row."""
    return _NAME_TO_CODE.get(language, "en")


def _script_language(text: str) -> Optional[str]:
    if not text:
        return None
    # Count distinctive script chars; require a few to avoid noise.
    ar = len(_ARABIC_SCRIPT.findall(text))
    eth = len(_ETHIOPIC_SCRIPT.findall(text))
    if ar >= 3 and ar >= eth:
        return "Arabic"
    if eth >= 3:
        return "Amharic"
    return None


def _lexical_language(text: str) -> Optional[str]:
    if not text:
        return None
    if _PORTUGUESE.search(text):
        return "Portuguese"
    if _SPANISH.search(text):
        return "Spanish"
    if _FRENCH_WORD.search(text) and _FRENCH_CONFIRM.search(text):
        return "French"
    if _GERMAN.search(text):
        return "German"
    if _SWAHILI.search(text):
        return "Swahili"
    return None


def _detect_from_text(text: str) -> Optional[str]:
    script = _script_language(text)
    if script is not None:
        return script
    return _lexical_language(text)


def detect_advert_language(
    title: Optional[str] = None,
    description: Optional[str] = None,
    *,
    stored: Optional[str] = None,
) -> str:
    """Return one allowlisted language. Never null."""
    mapped = map_advert_language(stored)
    if mapped is not None:
        return mapped

    title_text = plain_text(title)
    hit = _detect_from_text(title_text)
    if hit is not None:
        return hit

    body = plain_text(description)
    if body:
        for limit in _WINDOWS:
            window = body[:limit]
            hit = _detect_from_text(window)
            if hit is not None:
                return hit
            if len(body) <= limit:
                break

    return "English"


def apply_advert_language(candidate: MutableMapping[str, Any]) -> MutableMapping[str, Any]:
    """Set ``advert_language`` to a canonical code from stored-or-detector."""
    language = detect_advert_language(
        candidate.get("title"),
        candidate.get("description") or candidate.get("description_snippet"),
        stored=candidate.get("advert_language"),
    )
    candidate["advert_language"] = language_to_code(language)
    return candidate

# ci-retrigger
