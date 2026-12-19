"""Structured extraction of recommendation filters from one user message."""

from __future__ import annotations

import json
import re
from functools import lru_cache
from typing import Any

import recommender as rec

FILTER_SCHEMA = {
    "type": "object",
    "properties": {
        "actors": {"type": "array", "items": {"type": "string"}},
        "exclude_actors": {"type": "array", "items": {"type": "string"}},
        "directors": {"type": "array", "items": {"type": "string"}},
        "include_genres": {"type": "array", "items": {"type": "string"}},
        "exclude_genres": {"type": "array", "items": {"type": "string"}},
        "exclude_titles": {"type": "array", "items": {"type": "string"}},
        "countries": {"type": "array", "items": {"type": "string"}},
        "years": {
            "type": "object",
            "properties": {
                "from": {"type": ["integer", "null"]},
                "to": {"type": ["integer", "null"]},
            },
            "required": ["from", "to"],
            "additionalProperties": False,
        },
        "max_runtime": {"type": ["integer", "null"]},
        "themes": {"type": "array", "items": {"type": "string"}},
        "language": {"type": "string", "enum": ["English", "Turkish", "unknown"]},
    },
    "required": [
        "actors", "exclude_actors", "directors", "include_genres", "exclude_genres",
        "exclude_titles", "countries", "years", "max_runtime", "themes",
        "language",
    ],
    "additionalProperties": False,
}

_FIELDS = (
    "actors", "exclude_actors", "directors", "include_genres", "exclude_genres",
    "exclude_titles", "countries", "themes",
)
_GENITIVE_SUFFIX = re.compile(
    r"(?:['’]\s*|\s+)(?:nın|nin|nun|nün|ın|in|un|ün)$",
    re.IGNORECASE,
)
_COUNTRIES = {
    "turkey": "TR", "turkiye": "TR", "turkish": "TR",
    "united states": "US", "usa": "US", "america": "US", "american": "US",
    "united kingdom": "GB", "uk": "GB", "britain": "GB", "british": "GB",
    "france": "FR", "french": "FR", "germany": "DE", "german": "DE",
    "japan": "JP", "japanese": "JP", "south korea": "KR", "korea": "KR",
    "india": "IN", "indian": "IN", "china": "CN", "chinese": "CN",
    "italy": "IT", "italian": "IT", "spain": "ES", "spanish": "ES",
    "canada": "CA", "canadian": "CA", "australia": "AU", "australian": "AU",
}
_GENRES = set(rec.GENRE_ALIASES)
_NON_PERSON_WORDS = {
    "aksam", "aile", "ailem", "ailemle", "arkadas", "arkadasim",
    "arkadasimla", "friend", "friends", "girlfriend", "boyfriend", "family",
    "kiz", "izlemek", "izleyecegiz", "watch", "watching",
}
_THEMES = {
    "christmas": "yilbasi", "new year": "yilbasi", "new_year": "yilbasi",
    "noel": "yilbasi", "yilbasi": "yilbasi", "xmas": "yilbasi",
    "halloween": "halloween", "cadilar bayrami": "halloween",
    "superhero": "superkahraman", "superhero story": "superkahraman",
    "friendship": "arkadaslik", "space": "uzay", "arthouse": "arthouse",
    "art house": "arthouse", "niche cinema": "arthouse",
    "letterbox": "arthouse", "letterboxd": "arthouse",
    "cinephile": "arthouse", "sinefil": "arthouse", "sinephile": "arthouse",
    "violence averse": "!gore", "avoid violence": "!gore",
    "not violent": "!gore", "gore": "gore", "violent": "gore",
}

SYSTEM_PROMPT = """Extract only the constraints explicitly present in the latest user message.
Return the required JSON object using the supplied schema and no other keys.

Rules:
- Keep every included and excluded actor separately, and every director separately,
  including names joined by "and", "or", "ve",
  or "veya". Preserve the person's spelling and remove Turkish possessive/genitive endings
  such as "Zendaya'nın", "zendaya nın", and "Tom Holland'ın".
- Put an actor mentioned after "without", "doesn't feature", "do not include",
  "exclude", "not starring", "no", "olmasın", "bulunmasın", "içermesin",
  "hariç", or "istemiyorum" in exclude_actors, never actors.
- A standalone likely person's name is an actor unless the message clearly identifies a
  director. Do not treat a viewing companion (girlfriend, family, friends) as a person filter.
  Do not invent actors from ordinary words, greetings, or companion phrases.
- Genres are only canonical English TMDB genre names (Action, Adventure, Animation,
  Comedy, Crime, Documentary, Drama, Family, Fantasy, History, Horror, Music, Mystery,
  Romance, Science Fiction, Thriller, War, Western). Do not put titles, moods, violence,
  arthouse, or themes in genre arrays. Correct obvious typos such as "romaantik" to Romance.
  Put requested and rejected genres in their respective arrays.
- Put excluded movie or series names in exclude_titles.
- countries contains ISO 3166-1 alpha-2 codes. Prefix a rejected country with "!"; never
  infer a country from the message language, locale, a film's spoken language, or a person's name.
- years.from and years.to are inclusive bounds; use null for an unbounded side. Convert
  "after 2010" to from=2011 and "before 2000" to to=1999.
- max_runtime is minutes. "Short"/"kısa" without a number means 100.
- themes contains normalized keys such as "yilbasi", "halloween", "superkahraman",
  "arkadaslik", "uzay", or "arthouse". Prefix a rejected theme with "!" (for example
  "!gore" for "not too violent"). A Halloween request does not imply Horror.
- language describes only the language of the latest message. Names, titles, and
  diacritics inside proper names do not determine it. Use "unknown" for names or
  language-neutral fragments.
- Do not copy constraints from conversation context into this message's extracted fields.
  Context is only for interpreting a short answer such as a standalone actor name.

Examples:
Message: "romantik komedi olup hem de yılbaşı teması olsun"
JSON: {"actors":[],"exclude_actors":[],"directors":[],"include_genres":["Romance","Comedy"],"exclude_genres":[],"exclude_titles":[],"countries":[],"years":{"from":null,"to":null},"max_runtime":null,"themes":["yilbasi"],"language":"Turkish"}
Message: "emma watson olsun ama harry potter olmasın"
JSON: {"actors":["Emma Watson"],"exclude_actors":[],"directors":[],"include_genres":[],"exclude_genres":[],"exclude_titles":["Harry Potter"],"countries":[],"years":{"from":null,"to":null},"max_runtime":null,"themes":[],"language":"Turkish"}
Message: "Recommend a film starring Robert Pattinson without Zendaya or the Twilight series"
JSON: {"actors":["Robert Pattinson"],"exclude_actors":["Zendaya"],"directors":[],"include_genres":[],"exclude_genres":[],"exclude_titles":["Twilight"],"countries":[],"years":{"from":null,"to":null},"max_runtime":null,"themes":[],"language":"English"}
Message: "romaantik olmasın, komedi olsun"
JSON: {"actors":[],"exclude_actors":[],"directors":[],"include_genres":["Comedy"],"exclude_genres":["Romance"],"exclude_titles":[],"countries":[],"years":{"from":null,"to":null},"max_runtime":null,"themes":[],"language":"Turkish"}
Message: "akşam kız arkadaşımla film izleyeceğiz, beni entelektüel gösterecek niş sanat filmleri öner"
JSON: {"actors":[],"exclude_actors":[],"directors":[],"include_genres":[],"exclude_genres":[],"exclude_titles":[],"countries":[],"years":{"from":null,"to":null},"max_runtime":null,"themes":["arthouse"],"language":"Turkish"}
Message: "Letterboxd'da havalı gösterecek sanat filmleri öner, yabancı olsun"
JSON: {"actors":[],"exclude_actors":[],"directors":[],"include_genres":[],"exclude_genres":[],"exclude_titles":[],"countries":["!TR"],"years":{"from":null,"to":null},"max_runtime":null,"themes":["arthouse"],"language":"Turkish"}
Message: "a short thriller, not too violent"
JSON: {"actors":[],"exclude_actors":[],"directors":[],"include_genres":["Thriller"],"exclude_genres":[],"exclude_titles":[],"countries":[],"years":{"from":null,"to":null},"max_runtime":100,"themes":["!gore"],"language":"English"}
Message: "bana sadece türk film öner Cem Yılmaz ve Yılmaz Erdoğan oynasın"
JSON: {"actors":["Cem Yılmaz","Yılmaz Erdoğan"],"directors":[],"include_genres":[],"exclude_genres":[],"exclude_titles":[],"countries":["TR"],"years":{"from":null,"to":null},"max_runtime":null,"themes":[],"language":"Turkish"}
Message: "tom holland'ın"
Context: {"current_slot":"mood"}
JSON: {"actors":["Tom Holland"],"directors":[],"include_genres":[],"exclude_genres":[],"exclude_titles":[],"countries":[],"years":{"from":null,"to":null},"max_runtime":null,"themes":[],"language":"unknown"}
"""


def _dedupe(values: list[str]) -> list[str]:
    result = []
    seen = set()
    for value in values:
        item = value.strip()
        key = rec.norm_text(item)
        if item and key not in seen:
            result.append(item)
            seen.add(key)
    return result


def _normalize_excluded_titles(
    titles: list[str], excluded_actors: list[str]
) -> list[str]:
    result = []
    seen = set()
    for title in titles:
        cleaned = title.strip()
        for actor in excluded_actors:
            cleaned = re.sub(
                rf"(?<![a-z0-9]){re.escape(actor)}(?![a-z0-9])",
                " ",
                cleaned,
                flags=re.IGNORECASE,
            )
        cleaned = re.sub(r"\s+", " ", cleaned).strip(" .,!?:;")
        if not cleaned:
            cleaned = title.strip()
        key = rec.norm_text(rec._collection_core(cleaned))
        if cleaned and key and key not in seen:
            result.append(cleaned)
            seen.add(key)
    return result


def _clean_person_name(value: str) -> str:
    name = value.strip().strip("\"'“”‘’.,!? ")
    name = _GENITIVE_SUFFIX.sub("", name).strip()
    name = re.sub(r"\s+", " ", name)
    return name.title() if name.islower() or name.isupper() else name


def _country_code(value: str) -> str:
    item = value.strip()
    rejected = item.startswith("!")
    phrase = item[1:].strip() if rejected else item
    normalized = rec.norm_text(phrase).upper()
    if len(normalized) == 2 and normalized.isalpha():
        code = normalized
    else:
        code = _COUNTRIES.get(rec.norm_text(phrase), "")
    return f"!{code}" if rejected and code else code


def _theme_key(value: str) -> str:
    item = value.strip()
    rejected = item.startswith("!")
    phrase = item[1:].strip() if rejected else item
    normalized = rec.norm_text(phrase).replace("-", " ").replace("/", " ")
    normalized = re.sub(r"\s+", " ", normalized)
    key = _THEMES.get(normalized, normalized.replace(" ", "_"))
    if key in {"avoid_violence", "violence_averse", "not_violent"}:
        key = "gore"
        rejected = True
    return f"!{key}" if rejected and not key.startswith("!") else key


def _person_is_mentioned(name: str, text: str) -> bool:
    normalized_name = rec.norm_text(name)
    normalized_text = rec.norm_text(text)
    return bool(re.search(
        rf"(?<![a-z0-9]){re.escape(normalized_name)}(?![a-z0-9])",
        normalized_text,
    ))


def _is_standalone_person_message(text: str, people: list[str]) -> bool:
    cleaned = rec.norm_text(text).strip(" .,!?'’\"")
    cleaned = _GENITIVE_SUFFIX.sub("", cleaned).strip()
    return any(cleaned == rec.norm_text(person) for person in people)


def _combine_adjacent_names(names: list[str], text: str) -> list[str]:
    normalized_text = rec.norm_text(text)
    ordered = []
    for name in names:
        normalized_name = rec.norm_text(name)
        match = re.search(
            rf"(?<![a-z0-9]){re.escape(normalized_name)}(?![a-z0-9])",
            normalized_text,
        )
        if match:
            ordered.append((match.start(), match.end(), name))
    ordered.sort()
    combined = []
    i = 0
    while i < len(ordered):
        start, end, name = ordered[i]
        parts = [name]
        i += 1
        while i < len(ordered):
            next_start, next_end, next_name = ordered[i]
            gap = normalized_text[end:next_start]
            if gap and not gap.isspace():
                break
            parts.append(next_name)
            end = next_end
            i += 1
        combined.append(" ".join(parts))
    return combined


def normalize(payload: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(payload, dict) or set(payload) != set(FILTER_SCHEMA["properties"]):
        raise ValueError("Structured filter response does not match the fixed schema")

    normalized: dict[str, Any] = {}
    for field in _FIELDS:
        values = payload[field]
        if not isinstance(values, list) or any(not isinstance(value, str) for value in values):
            raise ValueError(f"Structured filter field '{field}' must be an array of strings")
        normalized[field] = _dedupe(values)

    normalized["actors"] = _dedupe([
        _clean_person_name(value) for value in normalized["actors"]
        if _clean_person_name(value)
    ])
    normalized["exclude_actors"] = _dedupe([
        _clean_person_name(value) for value in normalized["exclude_actors"]
        if _clean_person_name(value)
    ])
    normalized["directors"] = _dedupe([
        _clean_person_name(value) for value in normalized["directors"]
        if _clean_person_name(value)
    ])
    included = []
    themes = list(normalized["themes"])
    for value in normalized["include_genres"]:
        canonical = rec._canonical_genre(value)
        if canonical in _GENRES:
            included.append(canonical)
        elif rec.norm_text(value) in {"arthouse", "art house", "sanat sinemasi"}:
            themes.append("arthouse")
    normalized["include_genres"] = _dedupe(included)
    normalized["exclude_genres"] = _dedupe([
        canonical for value in normalized["exclude_genres"]
        if (canonical := rec._canonical_genre(value)) in _GENRES
    ])
    normalized["exclude_titles"] = _normalize_excluded_titles(
        normalized["exclude_titles"], normalized["exclude_actors"]
    )
    normalized["countries"] = _dedupe([
        code for code in (_country_code(value) for value in normalized["countries"])
        if code
    ])
    known_themes = set(rec.THEMES) | {"arthouse"}
    normalized["themes"] = _dedupe([
        key for value in themes
        if (key := _theme_key(value)).lstrip("!") in known_themes
    ])

    years = payload["years"]
    if (
        not isinstance(years, dict)
        or set(years) != {"from", "to"}
        or any(value is not None and (not isinstance(value, int) or value < 1800 or value > 2200)
               for value in years.values())
    ):
        raise ValueError("Structured filter field 'years' must contain valid inclusive bounds")
    if (
        years["from"] is not None and years["to"] is not None
        and years["from"] > years["to"]
    ):
        raise ValueError("Structured filter year range is inverted")
    normalized["years"] = {"from": years["from"], "to": years["to"]}

    runtime = payload["max_runtime"]
    if runtime is not None and (not isinstance(runtime, int) or not 1 <= runtime <= 600):
        raise ValueError("Structured filter max_runtime must be null or minutes from 1 to 600")
    normalized["max_runtime"] = runtime
    language = payload["language"]
    if language not in {"English", "Turkish", "unknown"}:
        raise ValueError("Structured filter language is not supported")
    normalized["language"] = language
    return normalized


def extract(text: str, model: str, context: dict[str, Any] | None = None) -> dict[str, Any]:
    context_json = json.dumps(context or {}, ensure_ascii=False, sort_keys=True)
    return _extract_cached(text, model, context_json)


@lru_cache(maxsize=256)
def _extract_cached(text: str, model: str, context_json: str) -> dict[str, Any]:
    context = json.loads(context_json)
    user_payload = {
        "latest_message": text,
        "current_slot": (context or {}).get("slot", ""),
        "existing_filters": (context or {}).get("filters", {}),
    }
    response = rec._ollama_client.chat(
        model=model,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": json.dumps(user_payload, ensure_ascii=False),
            },
        ],
        format=FILTER_SCHEMA,
        options={"temperature": 0, "num_predict": 350},
        keep_alive=rec.KEEP_ALIVE,
    )
    content = response.get("message", {}).get("content", "")
    if not content:
        raise ValueError("Ollama returned an empty structured filter response")
    parsed = normalize(json.loads(content))
    parsed["actors"] = [
        person for person in parsed["actors"]
        if _person_is_mentioned(person, text)
        and not (
            set(rec.norm_text(person).split()) & _NON_PERSON_WORDS
            and not _is_standalone_person_message(text, [person])
        )
    ]
    parsed["actors"] = _combine_adjacent_names(parsed["actors"], text)
    parsed["exclude_actors"] = [
        person for person in parsed["exclude_actors"]
        if _person_is_mentioned(person, text)
        and not (
            set(rec.norm_text(person).split()) & _NON_PERSON_WORDS
            and not _is_standalone_person_message(text, [person])
        )
    ]
    parsed["exclude_actors"] = _combine_adjacent_names(
        parsed["exclude_actors"], text
    )
    if _is_standalone_person_message(text, parsed["exclude_actors"]):
        parsed["actors"] = _dedupe(parsed["actors"] + parsed["exclude_actors"])
        parsed["exclude_actors"] = []
    parsed["directors"] = [
        person for person in parsed["directors"]
        if _person_is_mentioned(person, text)
        and not (
            set(rec.norm_text(person).split()) & _NON_PERSON_WORDS
            and not _is_standalone_person_message(text, [person])
        )
    ]
    if re.search(
        r"\b(with|watch(?:ing)? with|girlfriend|boyfriend|friends?|family|"
        r"kiz arkadas|arkadasimla|ailemle)\b",
        rec.norm_text(text),
    ) and not re.search(
        r"\b(oyna\w*|oynad\w*|oyuncu|rol\s+ald\w*|actor|actress|starring|cast|"
        r"friendship|arkadaslik)\b",
        rec.norm_text(text),
    ):
        parsed["themes"] = [theme for theme in parsed["themes"] if theme != "arkadaslik"]

    normalized_text = rec.norm_text(text)
    if re.search(
        r"\b(?:turkish|turk|turkey|turkiye|turkce)\s*[- ]language\b|"
        r"\b(?:language|spoken|speaking|dil\w*|konus\w*)\s+"
        r"(?:in\s+)?(?:turkish|turk|turkce)\b",
        normalized_text,
    ):
        parsed["countries"] = [
            country for country in parsed["countries"] if country != "TR" and country != "!TR"
        ]

    detected_language = rec.detect_lang(text)
    if detected_language:
        parsed["language"] = detected_language
    elif _is_standalone_person_message(
        text, parsed["actors"] + parsed["directors"]
    ):
        parsed["language"] = "unknown"
    return parsed
