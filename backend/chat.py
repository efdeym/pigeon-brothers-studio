"""The interviewer: fixed bilingual questions and rule-based understanding.
No LLM writes chat text, so nothing can come out as broken Turkish."""

from __future__ import annotations

import re

import recommender as rec
from recommender import CERT_ORDER, norm_text

FLOWS = {
    "normal": ["mood", "age", "genre", "person", "era", "country", "extra"],
    "undecided": ["loved", "why", "mood", "age"],
}

Q = {  # (English, Turkish)
    "mood": ("What mood are you in tonight?", "Bu akşam nasıl bir ruh halindesin?"),
    "age": ("What age rating is OK?", "Hangi yaş sınırı uygun?"),
    "genre": ('Any genre you love? You can also type what to avoid, like "no animation".',
              'Sevdiğin bir tür var mı? Kaçınmak istediğini de yazabilirsin: "animasyon olmasın".'),
    "person": ("Is there a director or actor you'd like? Type a name, or skip.",
               "Sevdiğin bir yönetmen ya da oyuncu var mı? İsmini yaz ya da geç."),
    "era": ("Which era? Pick one or type a range like 1995-2010.", "Hangi dönem? Seç ya da 1995-2010 gibi yaz."),
    "country": ("Any country in mind?", "Aklında bir ülke var mı?"),
    "extra": ("Anything else I should know? Tell me in your own words, or start the search.",
              "Eklemek istediğin bir şey var mı? Kendi cümlelerinle yaz ya da aramayı başlat."),
    "loved": ("Name a film you love and we'll start from there.", "Çok sevdiğin bir filmin adını yaz, oradan başlayalım."),
    "why": ("What did you love about it?", "Onda en çok neyi sevdin?"),
}
SKIP = {
    "extra": ("🎬 Start searching", "🎬 Aramaya başla"),
    "loved": ("🤷 I can't think of one", "🤷 Aklıma gelmiyor"),
    "_": ("⏭️ No preference", "⏭️ Fark etmez"),
}
READY = ("Perfect, let me dig through the film vault…", "Tamam, film arşivine bir bakayım…")
NOT_UNDERSTOOD = ("Sorry, I didn't catch that.", "Tam anlayamadım.")
CLARIFY = ("Tell me what to change, or pick one:", "Neyin değişmesini istersin? Yaz ya da seç:")
GOT_IT = ("Got it: ", "Anladım: ")

GENRE_TR = {
    "Comedy": "Komedi", "Drama": "Dram", "Thriller": "Gerilim", "Science Fiction": "Bilim kurgu",
    "Action": "Aksiyon", "Romance": "Romantik", "Horror": "Korku", "Crime": "Suç", "Animation": "Animasyon",
    "Adventure": "Macera", "Fantasy": "Fantastik", "Documentary": "Belgesel", "War": "Savaş",
    "Mystery": "Gizem", "Western": "Western", "Music": "Müzik", "Family": "Aile", "History": "Tarih",
}

# (id, English label, Turkish label, taste text, filters)
CHIPS = {
    "mood": [
        ("laugh", "😂 Make me laugh", "😂 Güldür beni", "funny, light-hearted, makes me laugh", {}),
        ("cry", "😢 A little cry", "😢 Biraz ağlat", "emotional, moving, touching, makes me cry a little", {}),
        ("thrill", "😱 Edge of my seat", "😱 Heyecanlandır", "tense, thrilling, suspenseful", {}),
        ("romance", "💕 Romantic", "💕 Romantik olsun", "a romantic love story", {}),
        ("adventure", "🗺️ Big adventure", "🗺️ Macera / kaçış", "an adventurous escape, epic journey", {}),
        ("mind", "🧠 Mind-bending", "🧠 Kafa karıştırsın", "clever, mind-bending, twisty plot", {}),
        ("cozy", "🛋️ Cozy & feel-good", "🛋️ Rahatlatsın", "cozy, warm, comforting, feel-good", {}),
    ],
    "age": [
        ("all", "👨‍👩‍👧 Family: all ages", "👨‍👩‍👧 Aile: her yaş", "family friendly", {"max_cert": "PG"}),
        ("teen", "🧑 13+", "🧑 13+", "", {"max_cert": "PG-13"}),
        ("adult", "🔞 18+, anything goes", "🔞 18+, sınır yok", "", {}),
    ],
    "genre": [
        ("Comedy", "😂 Comedy", "😂 Komedi", "", {"genres": ["Comedy"]}),
        ("Drama", "🎭 Drama", "🎭 Dram", "", {"genres": ["Drama"]}),
        ("Thriller", "😰 Thriller", "😰 Gerilim", "", {"genres": ["Thriller"]}),
        ("Science Fiction", "🚀 Sci-Fi", "🚀 Bilim kurgu", "", {"genres": ["Science Fiction"]}),
        ("Action", "💥 Action", "💥 Aksiyon", "", {"genres": ["Action"]}),
        ("Romance", "💕 Romance", "💕 Romantik", "", {"genres": ["Romance"]}),
        ("Horror", "👻 Horror", "👻 Korku", "", {"genres": ["Horror"]}),
        ("Crime", "🕵️ Crime", "🕵️ Suç", "", {"genres": ["Crime"]}),
    ],
    "era": [
        ("recent", "🆕 2010 and later", "🆕 2010 ve sonrası", "", {"min_year": 2010}),
        ("2000s", "📀 2000s", "📀 2000'ler", "", {"min_year": 2000, "max_year": 2009}),
        ("90s", "📼 1990s", "📼 90'lar", "", {"min_year": 1990, "max_year": 1999}),
        ("classic", "🎞️ Classics (before 1990)", "🎞️ Klasikler (1990 öncesi)", "", {"max_year": 1989}),
    ],
    "country": [
        ("TR", "🇹🇷 Turkey", "🇹🇷 Türkiye", "", {"country": "TR"}),
        ("US", "🇺🇸 USA", "🇺🇸 ABD", "", {"country": "US"}),
        ("FR", "🇫🇷 France", "🇫🇷 Fransa", "", {"country": "FR"}),
        ("KR", "🇰🇷 South Korea", "🇰🇷 Güney Kore", "", {"country": "KR"}),
        ("JP", "🇯🇵 Japan", "🇯🇵 Japonya", "", {"country": "JP"}),
        ("GB", "🇬🇧 UK", "🇬🇧 İngiltere", "", {"country": "GB"}),
    ],
    "why": [
        ("feel", "💗 The emotions", "💗 Duyguları", "it made me feel deeply, emotional", {}),
        ("chars", "🧑‍🤝‍🧑 The characters", "🧑‍🤝‍🧑 Karakterleri", "memorable characters", {}),
        ("atmo", "🌫️ The atmosphere", "🌫️ Atmosferi", "a strong atmosphere and mood", {}),
        ("twist", "🌀 The twists", "🌀 Sürprizleri", "surprising twists and clever storytelling", {}),
        ("humor", "😄 The humour", "😄 Mizahı", "witty humour", {}),
        ("look", "🎨 The visuals", "🎨 Görselliği", "beautiful visuals and cinematography", {}),
    ],
    "refine": [
        ("r_funny", "😂 Funnier", "😂 Daha komik", "funnier and lighter", {}),
        ("r_cry", "😢 More emotional", "😢 Daha duygusal", "more emotional and moving", {}),
        ("r_dark", "🌑 Darker", "🌑 Daha karanlık", "darker, grittier, more serious", {}),
        ("r_short", "⏱️ Shorter", "⏱️ Daha kısa", "", {"max_runtime": 100}),
        ("r_new", "🆕 More recent", "🆕 Daha yeni", "", {"min_year": 2010}),
    ],
}
MOOD_ARCH = {
    "laugh": "The Gleeful Night Owl", "cry": "The Tender Heart", "thrill": "The Edge-of-Seat Sleuth",
    "romance": "The Hopeless Romantic", "adventure": "The Restless Explorer",
    "mind": "The Puzzle Hunter", "cozy": "The Cozy Dreamer",
}

# ---------- rule-based understanding (accent-free words) ----------
NEG = {"olmasin", "degil", "istemiyorum", "istemem", "sevmem", "sevmiyorum", "haric", "no", "not",
       "without", "except", "avoid", "dont"}
VIOLENCE_AVERSION = re.compile(
    r"\b(?:not\s+(?:(?:too|very|overly|that)\s+)?(?:violent|violence|gore|gory|graphic|bloody)|"
    r"not\s+too\s+much\s+violence|less\s+(?:violent|violence|gory|graphic|bloody)|"
    r"siddet(?:li)?(?:\s+(?:istemiyorum|olmasin|olmasin|haric|disinda))|"
    r"(?:ser\w+\s+)?kanli\s+(?:sahne(?:ler)?\w*|film(?:ler)?\w*))\b"
)
GENRE_WORDS = {
    "comedy": "Comedy", "komedi": "Comedy", "drama": "Drama", "dram": "Drama", "thriller": "Thriller",
    "gerilim": "Thriller", "bilim kurgu": "Science Fiction", "science fiction": "Science Fiction",
    "scifi": "Science Fiction", "action": "Action", "aksiyon": "Action", "romance": "Romance",
    "romantik": "Romance", "horror": "Horror", "korku": "Horror", "crime": "Crime", "suc": "Crime",
    "fantasy": "Fantasy", "fantastik": "Fantasy", "adventure": "Adventure", "macera": "Adventure",
    "animation": "Animation", "animasyon": "Animation", "cizgi film": "Animation",
    "documentary": "Documentary", "belgesel": "Documentary", "war": "War", "savas": "War",
    "mystery": "Mystery", "gizem": "Mystery", "western": "Western", "musical": "Music", "muzikal": "Music",
}
# Explicit Turkish noun endings, normalized without accents. These stay
# anchored to the entire token, so a stem inside an unrelated word is ignored.
TURKISH_GENRE_SUFFIXES = {
    "komedi": ("si", "leri", "ler", "sini", "sinde", "sinden", "sine", "nin", "ni", "ye", "de", "den"),
    "korku": ("su", "sunu", "sunda", "sundan", "suna", "lari", "lar", "larin", "larini", "larinda", "larindan", "ya", "da", "dan", "nun", "nu"),
}
MOODS = {
    "laugh": r"\b(guldur\w*|komik|komedi|gulmek|funny|laugh\w*|hilarious|eglenceli)\b",
    "cry": r"\b(agla\w*|duygusal|cry\w*|moving|touching|huzun\w*|sad|emotional|dokunakli)\b",
    "thrill": r"\b(heyecan\w*|thrill\w*|tense|suspense\w*)\b",
    "romance": r"\b(romantik|romance|romantic)\b",
    "adventure": r"\b(macera\w*|adventure\w*|epic)\b",
    "mind": r"\b(kafa\s*karist\w*|twist\w*|mind-?bending|puzzle\w*|zekice)\b",
    "cozy": r"\b(rahat\w*|huzur\w*|cozy|feel-?good|comfort\w*|sicak)\b",
}
MOOD_TASTE = {k: next(c[3] for c in CHIPS["mood"] if c[0] == k) for k in MOODS}

NUM_WORDS = {
    "bir": 1, "iki": 2, "uc": 3, "dort": 4, "bes": 5, "alti": 6, "yedi": 7,
    "sekiz": 8, "dokuz": 9, "on": 10, "onbir": 11, "oniki": 12, "onuc": 13,
    "ondort": 14, "onbes": 15, "onalti": 16, "onyedi": 17, "onsekiz": 18,
    "ondokuz": 19, "yirmi": 20, "ten": 10, "twelve": 12, "thirteen": 13,
    "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
}
HINT = {"age": ("You can type your age, like 15, or pick an option.",
                "Yaşını yazabilirsin (örneğin 15) ya da bir seçenek seç.")}


def _age_from(n: str):
    n = norm_text(n)
    for m in re.finditer(r"\b(\d{1,3})\b", n):
        age = int(m.group(1))
        if 0 <= age <= 120:
            return age
    n = re.sub(r"(?<=\w)['’](?=\w)", "", n)

    def number_words(tokens: list[str]):
        if len(tokens) == 1 and tokens[0] in NUM_WORDS:
            return NUM_WORDS[tokens[0]]
        if len(tokens) == 2 and tokens[0] in ("on", "yirmi") and tokens[1] in NUM_WORDS:
            unit = NUM_WORDS[tokens[1]]
            if 1 <= unit <= 9:
                return NUM_WORDS[tokens[0]] + unit
        return None

    context = re.search(r"\b(?:yas\w*|years?\s+old|yo)\b", n)
    if context:
        return number_words(re.findall(r"[a-z]+", n[:context.start()]))
    tokens = re.findall(r"[a-z]+", n)
    direct = number_words(tokens)
    if direct is not None:
        return direct
    if re.fullmatch(r"(?:i\s+am|im|i\s+m)\s+[a-z]+", n):
        return number_words(tokens[-1:])
    return None


def _age_mentioned(n: str):
    """Extract ages from explicit age phrases or an unambiguous standalone value."""
    n = norm_text(n).strip()
    age_context = re.search(r"\b(?:yas\w*|years?\s+old|yo)\b", n)
    if age_context:
        return _age_from(n[:age_context.start()])

    # A plus sign is a common age-rating shorthand and is safe outside the age slot.
    plus = re.search(r"(?<!\w)(\d{1,2})\s*\+", n)
    if plus:
        age = int(plus.group(1))
        return age if age <= 120 else None

    # A bare number/number word can be an initial message, but bare Turkish "on"
    # is ambiguous with English "on" and is only interpreted inside the age slot.
    if re.fullmatch(r"\d{1,2}", n):
        age = int(n)
        return age if age <= 120 else None
    if n in NUM_WORDS and n != "on":
        return NUM_WORDS[n]
    if re.fullmatch(r"(?:on|yirmi)\s+(?:bir|iki|uc|dort|bes|alti|yedi|sekiz|dokuz)", n):
        return _age_from(n)
    return None


RATING_PATTERNS = (
    r"\b(?:en\s+az|min(?:imum)?|at\s+least)\s+(?:(?:imdb|tmdb)\s+)?(?:puan\w*|ratings?|scores?)\s*(?:of\s*)?(?P<value>[+-]?\d+(?:[.,]\d+)?)\b",
    r"\b(?:en\s+az|min(?:imum)?|at\s+least)\s+(?P<value>[+-]?\d+(?:[.,]\d+)?)\s*(?:puan\w*|ratings?|scores?)\b",
    r"\b(?:(?:imdb|tmdb)\s+)?(?:puan\w*|ratings?|scores?)\s*(?:(?:en\s+az|at\s+least)\s*)?(?P<value>[+-]?\d+(?:[.,]\d+)?)\b",
    r"(?<!\w)(?P<value>[+-]?\d+(?:[.,]\d+)?)\s*\+\s*(?:(?:imdb|tmdb)\s*)?(?:puan\w*|ratings?|scores?)\b",
    r"(?<!\w)(?P<value>[+-]?\d+(?:[.,]\d+)?)\s*(?:(?:ve|and)\s+)?(?:uzeri|ustunde|above|over)\s*(?:(?:imdb|tmdb)\s*)?(?:puan\w*|ratings?|scores?)\b",
)


def _minimum_rating(n: str) -> tuple[float | None, bool]:
    """Return (rating, was_rating_phrase); reject values outside the 0-10 scale."""
    for pattern in RATING_PATTERNS:
        match = re.search(pattern, n)
        if not match:
            continue
        try:
            value = float(match.group("value").replace(",", "."))
        except ValueError:
            return None, True
        if not 0 <= value <= 10:
            return None, True
        return value, True
    return None, False


COUNTRY_WORDS = {
    "turkiye": "TR", "turk": "TR", "turkey": "TR", "turkish": "TR", "amerika": "US", "amerikan": "US", "abd": "US", "usa": "US",
    "hollywood": "US", "fransa": "FR", "france": "FR", "fransiz": "FR", "kore": "KR", "korea": "KR",
    "korean": "KR", "japon": "JP", "japonya": "JP", "japan": "JP", "japanese": "JP", "ingiltere": "GB", "england": "GB",
    "uk": "GB", "british": "GB", "izlanda": "IS", "iceland": "IS",
    "almanya": "DE", "germany": "DE", "german": "DE", "italya": "IT",
    "italy": "IT", "italian": "IT", "ispanya": "ES", "spain": "ES", "spanish": "ES", "hindistan": "IN",
    "india": "IN", "bollywood": "IN", "china": "CN", "chinese": "CN",
}


def _genre_pattern(word: str) -> str:
    suffixes = TURKISH_GENRE_SUFFIXES.get(word, ())
    suffix_pattern = f"(?:{'|'.join(re.escape(suffix) for suffix in suffixes)})?" if suffixes else ""
    return rf"\b{re.escape(word)}{suffix_pattern}\b"


def _negative_phrases(n: str, existing: list[str]) -> list[str]:
    phrases = list(existing)
    for match in re.finditer(
        r"\b(?:istemiyorum|istemez|istemem|sevmem|sevmiyorum|haric|disinda|olmayan|olmasin|"
        r"not|no|without|except|avoid)\s+([a-zA-ZçğıöşüÇĞİÖŞÜ]+(?:\s+[a-zA-ZçğıöşüÇĞİÖŞÜ]+){0,2})",
        n,
        re.I,
    ):
        phrases.append(norm_text(match.group(1)).strip())
    return list(dict.fromkeys(phrases))


def _genres_for_negative_phrase(phrase: str, genre_names: list[str]) -> set[str]:
    phrase = norm_text(phrase)
    found = set()
    for alias, genre in GENRE_WORDS.items():
        if genre not in genre_names:
            continue
        if re.fullmatch(_genre_pattern(alias), phrase):
            found.add(genre)
    return found


def parse_text(text: str, genre_names: list[str]) -> dict:
    n = norm_text(text)
    tokens = re.findall(r"[\w+'-]+", n)
    f: dict = {}
    hits: set[str] = set()

    inc, exc = set(), set()
    # Separate clauses to prevent negation leaking into unrelated genre preferences.
    clauses = re.split(r"[,;.!?]+|\b(?:ama|fakat|ancak|lakin|but|however)\b", n)

    for clause in clauses:
        clause_tokens = re.findall(r"[\w+'-]+", clause)
        for word, genre in GENRE_WORDS.items():
            if genre not in genre_names:
                continue
            for m in re.finditer(_genre_pattern(word), clause):
                i = len(re.findall(r"[\w+'-]+", clause[: m.start()]))
                window = clause_tokens[max(0, i - 2): i + len(word.split()) + 3]
                (exc if NEG & set(window) else inc).add(genre)

    # Handle explicit genre replacement in English and Turkish.
    genre_replacement = re.search(r"\b(instead of|yerine)\b", n)
    if genre_replacement:
        left = n[:genre_replacement.start()]
        right = n[genre_replacement.end():]
        if genre_replacement.group(1) == "instead of":
            preferred_text, replaced_text = left, right
        else:
            preferred_text, replaced_text = right, left

        preferred_genres, replaced_genres = set(), set()
        for word, genre in GENRE_WORDS.items():
            if genre not in genre_names:
                continue
            pattern = _genre_pattern(word)
            if re.search(pattern, preferred_text):
                preferred_genres.add(genre)
            if re.search(pattern, replaced_text):
                replaced_genres.add(genre)

        if preferred_genres and replaced_genres:
            inc -= replaced_genres
            inc |= preferred_genres
            exc |= replaced_genres
            exc -= preferred_genres

    for phrase in _negative_phrases(n, []):
        exc.update(_genres_for_negative_phrase(phrase, genre_names))

    if re.search(r"\b(?:rom[\s-]?com|romantik\s+komedi|romantic\s+comedy)\b", n):
        if "Comedy" in genre_names:
            inc.add("Comedy")
        if "Romance" in genre_names:
            inc.add("Romance")

    inc -= exc
    if inc:
        f["genres"] = sorted(inc)
    if exc:
        f["exclude_genres"] = sorted(exc)

    exc_themes = set()
    for key, (urx, _) in rec.THEMES.items():
        for m in re.finditer(urx, n):
            i = len(re.findall(r"[\w+'-]+", n[: m.start()]))
            if NEG & set(tokens[max(0, i - 2): i + 6]):
                exc_themes.add(key)
    if VIOLENCE_AVERSION.search(n):
        exc_themes.add("gore")
    if exc_themes:
        f["exclude_themes"] = sorted(exc_themes)

    if re.search(r"\b(yilbasi\w*|christmas|xmas|new\s*year\w*|noel\w*)\b", n):
        f["required_themes"] = ["yilbasi"]

    clear = set()
    if re.search(r"\b(secmedim|istemedim|onemli degil|fark etmez|yanlis)\b", n):
        if re.search(r"\bulke\w*|\bcountry\b", n):
            clear.add("country")
        if re.search(r"\b(donem\w*|yil\w*|era)\b", n):
            clear |= {"min_year", "max_year"}

    moods = [k for k, rx in MOODS.items() if re.search(rx, n)]

    caps = []
    age = _age_mentioned(n)
    adult = bool(re.search(r"(18\s*\+|\+\s*18|\byetiskin|\badults?\b)", n))
    if age is not None and age < 17:
        caps.append("PG-13" if age >= 12 else "PG")
    if age is not None or adult:
        hits.add("age")
    if re.search(r"(13\s*\+|\+\s*13|pg-?13|\bteens?\b|\bgenc)", n):
        caps.append("PG-13")
    if re.search(r"\b(aile\w*|family|cocuk\w*|kids?|children)\b", n):
        caps.append("PG")
    if caps:
        f["max_cert"] = min(caps, key=CERT_ORDER.index)
    if caps or adult:
        hits.add("age")

    dec = re.search(r"\b(?:(19|20))?(\d)0\s*'?\s*(?:s|lar|ler|larin|lerin|larda|lerde|lardan|lerden)\b", n)
    if dec:
        d = int(dec.group(2))
        start = int(dec.group(1) or (20 if d < 3 else 19)) * 100 + d * 10
        f["min_year"], f["max_year"] = start, start + 9
    else:
        years = sorted({int(y) for y in re.findall(r"\b(19\d\d|20\d\d)\b", n)})
        if len(years) >= 2:
            f["min_year"], f["max_year"] = years[0], years[-1]
        elif len(years) == 1:
            y = years[0]
            inclusive_after = bool(re.search(
                r"\b(?:ve\s+sonrasi|and\s+(?:later|after)|itibaren|since|from|beri|onward|onwards)\b", n
            ))
            exclusive_after = bool(re.search(r"\b(?:sonra|sonrasi|after)\b", n)) and not inclusive_after
            if exclusive_after:
                f["min_year"] = y + 1
            elif inclusive_after:
                f["min_year"] = y
            elif re.search(r"\b(once|before|until|kadar)\b", n):
                f["max_year"] = y
            else:
                f["min_year"] = f["max_year"] = y
    if "min_year" not in f and "max_year" not in f:
        if re.search(r"((?:cok\s+)?eski\s+(?:\w+\s+){0,2}(?:olmasin|degil)|not\s+(?:too\s+|that\s+)?old)", n):
            f["min_year"] = 2000
        elif re.search(r"\b(yeni|guncel|recent|modern|latest)\b", n):
            f["min_year"] = 2010
        elif re.search(r"\b(klasik|classics?|vintage|eski|older|old)\b", n):
            f["max_year"] = 1990

    m = re.search(r"(\d{2,3})\s*(?:dk|dakika|min|mins|minutes)\b", n)
    if m:
        f["max_runtime"] = int(m.group(1))
    else:
        m = re.search(r"(\d(?:[.,]\d)?)\s*(?:saat|hours?|hrs?|h)\b", n)
        if m:
            f["max_runtime"] = int(float(m.group(1).replace(",", ".")) * 60)
        elif re.search(r"\b(kisa|short)\b", n):
            f["max_runtime"] = 100

    min_rating, rating_phrase = _minimum_rating(n)
    invalid = []
    unsupported = []
    rating_source = None
    if rating_phrase:
        if re.search(r"\bimdb\b", n):
            rating_source = "imdb"
            unsupported.append("imdb_rating")
            hits.add("extra")
        elif min_rating is None:
            invalid.append("min_rating")
        else:
            rating_source = "tmdb"
            f["min_rating"] = min_rating

    words = set(tokens)
    if re.search(r"(?<!\w)çin(?!\w)", text.casefold()):
        f["country"] = "CN"
    if "fransizca" in words:
        country_context = bool(re.search(
            r"\bfransizca\s+(?:yapim\w*|ulke\w*|country)\b|\b(?:ulke|country)\s*[:=]\s*fransizca\b",
            n,
        ))
        language_context = bool(re.search(r"\b(?:dil\w*|konus\w*|language|spoken)\b", n))
        if country_context and not language_context:
            f.setdefault("country", "FR")
    for w, code in COUNTRY_WORDS.items():
        if w in words and "country" not in f:
            f["country"] = code
            break

    key_slot = {"max_cert": "age", "genres": "genre", "exclude_genres": "genre", "min_year": "era",
                "max_year": "era", "country": "country", "min_rating": "extra"}
    hits |= {key_slot[k] for k in f if k in key_slot}
    if moods:
        hits.add("mood")
    return {"filters": f, "moods": moods, "hits": hits, "clear": clear, "invalid": invalid,
            "unsupported": unsupported, "rating_source": rating_source}


def merge(base: dict, new: dict) -> dict:
    out = dict(base)
    for k, v in new.items():
        out[k] = sorted(set(out.get(k, [])) | set(v)) if k in ("genres", "exclude_genres", "exclude_themes") else v
    if out.get("genres") and out.get("exclude_genres"):
        left = [g for g in out["genres"] if g not in out["exclude_genres"]]
        if left:
            out["genres"] = left
        else:
            del out["genres"]
    return out


def _g(names: list[str], tr: bool) -> str:
    return ", ".join(GENRE_TR.get(x, x) if tr else x for x in names)


def describe(new: dict, old: dict, tr: bool, unsupported=None, rating_source=None) -> str:
    parts = []

    def ch(k):
        return new.get(k) and new.get(k) != old.get(k)

    if ch("max_cert"):
        parts.append(f"yaş sınırı en fazla {new['max_cert']}" if tr else f"age rating up to {new['max_cert']}")
    if ch("genres"):
        names = _g(new["genres"], tr)
        if tr and len(new["genres"]) == 2:
            names = " + ".join(GENRE_TR.get(x, x) for x in new["genres"])
        elif len(new["genres"]) == 2:
            names = " + ".join(new["genres"])
        parts.append(("tür: " if tr else "genre: ") + names)
    if ch("exclude_genres"):
        parts.append(f"{_g(new['exclude_genres'], tr)} olmasın" if tr else f"no {_g(new['exclude_genres'], tr)}")
    if ch("exclude_themes"):
        names = ", ".join(new["exclude_themes"])
        parts.append(f"şunlar olmasın: {names}" if tr else f"no: {names}")
    if ch("min_year") or ch("max_year"):
        a, b = new.get("min_year"), new.get("max_year")
        if a and b:
            parts.append(f"{a}-{b}")
        elif a:
            parts.append(f"{a} ve sonrası" if tr else f"from {a}")
        else:
            parts.append(f"{b} öncesi" if tr else f"until {b}")
    if ch("max_runtime"):
        parts.append(f"en fazla {new['max_runtime']} dk" if tr else f"up to {new['max_runtime']} min")
    if ch("min_rating") and rating_source != "tmdb":
        parts.append(f"minimum puan {new['min_rating']}" if tr else f"minimum rating {new['min_rating']}")
    if rating_source == "tmdb" and new.get("min_rating") is not None:
        value = new["min_rating"]
        parts.append(f"TMDB puan\u0131 en az {value}" if tr else f"minimum TMDB rating {value}")
    if "imdb_rating" in (unsupported or []):
        parts.append(
            "IMDb puan\u0131na g\u00f6re filtreleme desteklenmiyor; mevcut minimum puan filtresi TMDB puan\u0131n\u0131 kullan\u0131yor"
            if tr else "IMDb rating filtering is not supported; the available minimum rating filter uses TMDB ratings"
        )
    if ch("country"):
        parts.append(("ülke: " if tr else "country: ") + rec.country_name(new["country"], tr))
    if ch("person"):
        parts.append(f"{new['person']} ile" if tr else f"with {new['person']}")
    return (GOT_IT[1 if tr else 0] + ", ".join(parts) + ".") if parts else ""


# ---------- conversation state ----------
def new_state(flow: str) -> dict:
    return {"flow": flow, "slot": "", "asked": [], "filters": {}, "moods": [], "said": [],
            "archetype": "", "seen": [], "skipped": [], "loved_matched": False,
            "unsupported": [], "rating_source": None}


def ui_slots(ui: dict) -> set[str]:
    s = set()
    if ui.get("max_cert"):
        s.add("age")
    if ui.get("genres") or ui.get("exclude_genres"):
        s.add("genre")
    if ui.get("min_year") or ui.get("max_year"):
        s.add("era")
    if ui.get("country"):
        s.add("country")
    if ui.get("person"):
        s.add("person")
    if ui.get("min_rating") or ui.get("max_runtime") or ui.get("exclude_themes"):
        s.add("extra")
    return s


def chips_for(slot: str, tr: bool) -> list[dict]:
    out = [{"id": c[0], "label": c[2] if tr else c[1]} for c in CHIPS.get(slot, [])]
    s = SKIP.get(slot, SKIP["_"])
    return out + [{"id": "skip", "label": s[1] if tr else s[0]}]


def _add_mood(st: dict, mood_id: str) -> None:
    if mood_id in MOOD_TASTE and MOOD_TASTE[mood_id] not in st["moods"]:
        st["moods"].append(MOOD_TASTE[mood_id])
    if mood_id in MOOD_ARCH and not st["archetype"]:
        st["archetype"] = MOOD_ARCH[mood_id]


def _match_person(text: str) -> str:
    hits = rec.people_search(text, 1)
    if hits and norm_text(text) in norm_text(hits[0]):
        return hits[0]
    return text.strip()


SKIP_RESPONSES = {
    "bilmiyorum", "yok", "fark etmez", "sen sec", "aklima gelmiyor", "onemli degil",
    "i dont know", "dont know", "none", "doesnt matter", "it doesnt matter", "you choose",
    "no preference",
}


def _is_skip(text: str) -> bool:
    normalized = norm_text(text).casefold()
    normalized = re.sub(r"(?<=\w)['’](?=\w)", "", normalized)
    normalized = re.sub(r"[^a-z0-9]+", " ", normalized).strip()
    return normalized in SKIP_RESPONSES


def _mark_skipped(st: dict, slot: str) -> None:
    st.setdefault("skipped", [])
    st.setdefault("loved_matched", False)
    if slot and slot not in st["asked"]:
        st["asked"].append(slot)
    if slot and slot not in st["skipped"]:
        st["skipped"].append(slot)
    if slot == "loved":
        if "why" not in st["asked"]:
            st["asked"].append("why")
        if "why" not in st["skipped"]:
            st["skipped"].append("why")


def absorb(st: dict, text: str, chip_id: str, genres: list[str], refine: bool) -> bool:
    """Apply a chip or typed text to the state. Returns True if something was understood."""
    slot = st["slot"]
    found = False
    mood_given = False
    st.setdefault("skipped", [])
    st.setdefault("loved_matched", False)
    st["unsupported"] = []
    st["rating_source"] = None

    if chip_id == "skip" or (text and not chip_id and _is_skip(text)):
        _mark_skipped(st, slot)
        return True

    if chip_id:
        chip = next((c for c in CHIPS.get(slot, []) + CHIPS["refine"] if c[0] == chip_id), None)
        if chip:
            if chip[3]:
                st["moods"].append(chip[3])
            st["filters"] = merge(st["filters"], chip[4])
            if chip_id in MOOD_ARCH and not st["archetype"]:
                st["archetype"] = MOOD_ARCH[chip_id]
            found = True
            if text:
                st["said"].append(re.sub(r"^[^\w]+", "", text))
    elif text:
        n = norm_text(text)
        parsed = parse_text(text, genres)
        st["unsupported"] = parsed["unsupported"]
        st["rating_source"] = parsed["rating_source"]
        if slot == "loved" and not refine:
            hit = next((t for t in rec.titles_search(text, 3)
                        if norm_text(t["title"]) == n or norm_text(t["title"]).startswith(n)), None)
            if not hit:
                return False
            st["loved_matched"] = True
            if hit["id"] not in st["seen"]:
                st["seen"].append(hit["id"])
            taste = f"films like {rec.film_blurb(hit['id'])}"
            if taste not in st["moods"]:
                st["moods"].append(taste)
            found = True
        else:
            for k in parsed["clear"]:
                st["filters"].pop(k, None)
            constrained = bool(parsed["filters"] or parsed["clear"] or parsed["invalid"] or parsed["unsupported"])
            if slot == "person" and not refine and len(text) >= 3 and not constrained:
                st["filters"]["person"] = _match_person(text)
                found = True
            elif slot == "age" and not refine and "min_rating" not in parsed["filters"]:
                a = _age_from(n)
                if a is not None:
                    if a < 17:
                        st["filters"] = merge(st["filters"], {"max_cert": "PG-13" if a >= 12 else "PG"})
                    found = True
            st["filters"] = merge(st["filters"], parsed["filters"])
            for mid in parsed["moods"]:
                _add_mood(st, mid)
                mood_given = True
            if parsed["hits"] or parsed["filters"] or parsed["clear"] or parsed["unsupported"]:
                found = True
            mood_text = text
            if parsed["filters"].get("exclude_themes"):
                # Do not embed the negative theme phrase as a positive taste.
                mood_text = re.split(r"\b(?:ama|fakat|ancak|but|however)\b", text, maxsplit=1, flags=re.I)[0].strip()
                if mood_text == text.strip():
                    mood_text = ""
            descriptive = (not constrained) or bool(parsed["moods"])
            rating_only = ("min_rating" in parsed["filters"] or "min_rating" in parsed["invalid"]
                           or "imdb_rating" in parsed["unsupported"])
            if (len(mood_text) >= 3 and not parsed["clear"] and not parsed["invalid"] and not rating_only
                    and (refine or slot in ("mood", "extra", "why") or (not slot and descriptive))):
                if mood_text not in st["moods"]:
                    st["moods"].append(mood_text)
                found = True
                if not slot:
                    mood_given = True
            for h in parsed["hits"]:
                if h not in st["asked"]:
                    st["asked"].append(h)
        if found:
            cleaned = re.sub(r"^[^\w]+", "", text)
            if cleaned and not parsed["clear"]:
                st["said"].append(cleaned)
    if found and slot and slot not in st["asked"]:
        st["asked"].append(slot)
    if mood_given and "mood" not in st["asked"]:
        st["asked"].append("mood")
    return found


def respond(st: dict, tr: bool, ready: bool, ack: str, ui: dict, chips: list | None = None, reply: str | None = None) -> dict:
    i = 1 if tr else 0
    covered = ui_slots(ui)
    nxt = None
    if not ready and chips is None:
        slots = FLOWS[st["flow"]]
        if st["flow"] == "undecided" and not st.get("loved_matched"):
            slots = [s for s in slots if s != "why"]
        nxt = next((s for s in slots if s not in st["asked"] and s not in covered), None)
        ready = nxt is None
    prefix = (ack + "\n\n") if ack else ""
    if ready:
        st["slot"], chips, text = "", [], prefix + READY[i]
    elif nxt:
        st["slot"], chips, text = nxt, chips_for(nxt, tr), prefix + Q[nxt][i]
    else:  # clarify or retry
        text = reply or ""
    return {
        "reply": text, "chips": chips or [], "ready": ready, "state": st,
        "taste": " ".join(st["moods"]).strip() or "a well-loved, crowd-pleasing film",
        "said": " ; ".join(st["said"])[-300:], "filters": st["filters"],
        "archetype": st["archetype"], "exclude_ids": st["seen"],
    }


def run(action: str, text: str, chip_id: str, state: dict, lang: str, ui: dict, flow: str) -> dict:
    tr = lang == "Turkish"
    i = 1 if tr else 0
    genres = rec.facets()["genres"]
    st = new_state(flow) if (action == "start" or not state) else state
    # Keep chat-derived filters across turns while letting active UI values win.
    # Track the UI snapshot that produced this state.  Filters present in that
    # snapshot but absent in the next one were removed in the panel, so remove
    # them instead of silently restoring them from chat state.
    chat_filters = dict(st.get("filters", {}))
    previous_ui_keys = set(st.get("ui_filter_keys", []))
    active_ui_keys = {k for k, v in ui.items() if v not in (None, "", False, [], {})}
    removed_ui_keys = previous_ui_keys - active_ui_keys
    for key in removed_ui_keys:
        chat_filters.pop(key, None)
    if "genres" in ui:
        selected_genres = ui.get("genres")
        if selected_genres:
            chat_filters["genres"] = sorted(set(selected_genres))
        else:
            chat_filters.pop("genres", None)
    st["filters"] = chat_filters
    st["ui_filter_keys"] = sorted(active_ui_keys)

    text = (text or "").strip()
    if action == "pick":
        return respond(st, tr, True, "", ui)

    before = {k: (list(v) if isinstance(v, list) else v) for k, v in st["filters"].items()}
    slot_before = st["slot"]
    found = absorb(st, text, chip_id, genres, refine=(action == "refine")) if (text or chip_id) else True
    ack = describe(st["filters"], before, tr, st.get("unsupported"), st.get("rating_source")) if (text and not chip_id) else ""

    if action == "refine":
        if not found:  # nothing understood: ask instead of searching blindly
            return respond(st, tr, False, "", ui, chips=chips_for("refine", tr)[:-1], reply=CLARIFY[i])
        return respond(st, tr, True, ack, ui)
    if text and not chip_id and not found and slot_before:  # re-ask the same question
        st["slot"] = slot_before
        hint = HINT.get(slot_before, ("", ""))[i]
        return respond(st, tr, False, "", ui, chips=chips_for(slot_before, tr),
                       reply=f"{NOT_UNDERSTOOD[i]} {hint or Q[slot_before][i]}")
    return respond(st, tr, False, ack, ui)

# """The interviewer: fixed bilingual questions and rule-based understanding.
# No LLM writes chat text, so nothing can come out as broken Turkish."""

# from __future__ import annotations

# import re

# import recommender as rec
# from recommender import CERT_ORDER, norm_text

# FLOWS = {
#     "normal": ["mood", "age", "genre", "person", "era", "country", "extra"],
#     "undecided": ["loved", "why", "mood", "age"],
# }

# Q = {  # (English, Turkish)
#     "mood": ("What mood are you in tonight?", "Bu akşam nasıl bir ruh halindesin?"),
#     "age": ("What age rating is OK?", "Hangi yaş sınırı uygun?"),
#     "genre": ('Any genre you love? You can also type what to avoid, like "no animation".',
#               'Sevdiğin bir tür var mı? Kaçınmak istediğini de yazabilirsin: "animasyon olmasın".'),
#     "person": ("Is there a director or actor you'd like? Type a name, or skip.",
#                "Sevdiğin bir yönetmen ya da oyuncu var mı? İsmini yaz ya da geç."),
#     "era": ("Which era? Pick one or type a range like 1995-2010.", "Hangi dönem? Seç ya da 1995-2010 gibi yaz."),
#     "country": ("Any country in mind?", "Aklında bir ülke var mı?"),
#     "extra": ("Anything else I should know? Tell me in your own words, or start the search.",
#               "Eklemek istediğin bir şey var mı? Kendi cümlelerinle yaz ya da aramayı başlat."),
#     "loved": ("Name a film you love and we'll start from there.", "Çok sevdiğin bir filmin adını yaz, oradan başlayalım."),
#     "why": ("What did you love about it?", "Onda en çok neyi sevdin?"),
# }
# SKIP = {
#     "extra": ("🎬 Start searching", "🎬 Aramaya başla"),
#     "loved": ("🤷 I can't think of one", "🤷 Aklıma gelmiyor"),
#     "_": ("⏭️ No preference", "⏭️ Fark etmez"),
# }
# READY = ("Perfect, let me dig through the film vault…", "Tamam, film arşivine bir bakayım…")
# NOT_UNDERSTOOD = ("Sorry, I didn't catch that.", "Tam anlayamadım.")
# CLARIFY = ("Tell me what to change, or pick one:", "Neyin değişmesini istersin? Yaz ya da seç:")
# GOT_IT = ("Got it: ", "Anladım: ")

# GENRE_TR = {
#     "Comedy": "Komedi", "Drama": "Dram", "Thriller": "Gerilim", "Science Fiction": "Bilim kurgu",
#     "Action": "Aksiyon", "Romance": "Romantik", "Horror": "Korku", "Crime": "Suç", "Animation": "Animasyon",
#     "Adventure": "Macera", "Fantasy": "Fantastik", "Documentary": "Belgesel", "War": "Savaş",
#     "Mystery": "Gizem", "Western": "Western", "Music": "Müzik", "Family": "Aile", "History": "Tarih",
# }

# # (id, English label, Turkish label, taste text, filters)
# CHIPS = {
#     "mood": [
#         ("laugh", "😂 Make me laugh", "😂 Güldür beni", "funny, light-hearted, makes me laugh", {}),
#         ("cry", "😢 A little cry", "😢 Biraz ağlat", "emotional, moving, touching, makes me cry a little", {}),
#         ("thrill", "😱 Edge of my seat", "😱 Heyecanlandır", "tense, thrilling, suspenseful", {}),
#         ("romance", "💕 Romantic", "💕 Romantik olsun", "a romantic love story", {}),
#         ("adventure", "🗺️ Big adventure", "🗺️ Macera / kaçış", "an adventurous escape, epic journey", {}),
#         ("mind", "🧠 Mind-bending", "🧠 Kafa karıştırsın", "clever, mind-bending, twisty plot", {}),
#         ("cozy", "🛋️ Cozy & feel-good", "🛋️ Rahatlatsın", "cozy, warm, comforting, feel-good", {}),
#     ],
#     "age": [
#         ("all", "👨‍👩‍👧 Family: all ages", "👨‍👩‍👧 Aile: her yaş", "family friendly", {"max_cert": "PG"}),
#         ("teen", "🧑 13+", "🧑 13+", "", {"max_cert": "PG-13"}),
#         ("adult", "🔞 18+, anything goes", "🔞 18+, sınır yok", "", {}),
#     ],
#     "genre": [
#         ("Comedy", "😂 Comedy", "😂 Komedi", "", {"genres": ["Comedy"]}),
#         ("Drama", "🎭 Drama", "🎭 Dram", "", {"genres": ["Drama"]}),
#         ("Thriller", "😰 Thriller", "😰 Gerilim", "", {"genres": ["Thriller"]}),
#         ("Science Fiction", "🚀 Sci-Fi", "🚀 Bilim kurgu", "", {"genres": ["Science Fiction"]}),
#         ("Action", "💥 Action", "💥 Aksiyon", "", {"genres": ["Action"]}),
#         ("Romance", "💕 Romance", "💕 Romantik", "", {"genres": ["Romance"]}),
#         ("Horror", "👻 Horror", "👻 Korku", "", {"genres": ["Horror"]}),
#         ("Crime", "🕵️ Crime", "🕵️ Suç", "", {"genres": ["Crime"]}),
#     ],
#     "era": [
#         ("recent", "🆕 2010 and later", "🆕 2010 ve sonrası", "", {"min_year": 2010}),
#         ("2000s", "📀 2000s", "📀 2000'ler", "", {"min_year": 2000, "max_year": 2009}),
#         ("90s", "📼 1990s", "📼 90'lar", "", {"min_year": 1990, "max_year": 1999}),
#         ("classic", "🎞️ Classics (before 1990)", "🎞️ Klasikler (1990 öncesi)", "", {"max_year": 1989}),
#     ],
#     "country": [
#         ("TR", "🇹🇷 Turkey", "🇹🇷 Türkiye", "", {"country": "TR"}),
#         ("US", "🇺🇸 USA", "🇺🇸 ABD", "", {"country": "US"}),
#         ("FR", "🇫🇷 France", "🇫🇷 Fransa", "", {"country": "FR"}),
#         ("KR", "🇰🇷 South Korea", "🇰🇷 Güney Kore", "", {"country": "KR"}),
#         ("JP", "🇯🇵 Japan", "🇯🇵 Japonya", "", {"country": "JP"}),
#         ("GB", "🇬🇧 UK", "🇬🇧 İngiltere", "", {"country": "GB"}),
#     ],
#     "why": [
#         ("feel", "💗 The emotions", "💗 Duyguları", "it made me feel deeply, emotional", {}),
#         ("chars", "🧑‍🤝‍🧑 The characters", "🧑‍🤝‍🧑 Karakterleri", "memorable characters", {}),
#         ("atmo", "🌫️ The atmosphere", "🌫️ Atmosferi", "a strong atmosphere and mood", {}),
#         ("twist", "🌀 The twists", "🌀 Sürprizleri", "surprising twists and clever storytelling", {}),
#         ("humor", "😄 The humour", "😄 Mizahı", "witty humour", {}),
#         ("look", "🎨 The visuals", "🎨 Görselliği", "beautiful visuals and cinematography", {}),
#     ],
#     "refine": [
#         ("r_funny", "😂 Funnier", "😂 Daha komik", "funnier and lighter", {}),
#         ("r_cry", "😢 More emotional", "😢 Daha duygusal", "more emotional and moving", {}),
#         ("r_dark", "🌑 Darker", "🌑 Daha karanlık", "darker, grittier, more serious", {}),
#         ("r_short", "⏱️ Shorter", "⏱️ Daha kısa", "", {"max_runtime": 100}),
#         ("r_new", "🆕 More recent", "🆕 Daha yeni", "", {"min_year": 2010}),
#     ],
# }
# MOOD_ARCH = {
#     "laugh": "The Gleeful Night Owl", "cry": "The Tender Heart", "thrill": "The Edge-of-Seat Sleuth",
#     "romance": "The Hopeless Romantic", "adventure": "The Restless Explorer",
#     "mind": "The Puzzle Hunter", "cozy": "The Cozy Dreamer",
# }

# # ---------- rule-based understanding (accent-free words) ----------
# NEG = {"olmasin", "degil", "istemiyorum", "istemem", "sevmem", "sevmiyorum", "haric", "no", "not",
#        "without", "except", "avoid", "dont"}
# GENRE_WORDS = {
#     "comedy": "Comedy", "komedi": "Comedy", "drama": "Drama", "dram": "Drama", "thriller": "Thriller",
#     "gerilim": "Thriller", "bilim kurgu": "Science Fiction", "science fiction": "Science Fiction",
#     "scifi": "Science Fiction", "action": "Action", "aksiyon": "Action", "romance": "Romance",
#     "romantik": "Romance", "horror": "Horror", "korku": "Horror", "crime": "Crime", "suc": "Crime",
#     "fantasy": "Fantasy", "fantastik": "Fantasy", "adventure": "Adventure", "macera": "Adventure",
#     "animation": "Animation", "animasyon": "Animation", "cizgi film": "Animation",
#     "documentary": "Documentary", "belgesel": "Documentary", "war": "War", "savas": "War",
#     "mystery": "Mystery", "gizem": "Mystery", "western": "Western", "musical": "Music", "muzikal": "Music",
# }
# MOODS = {
#     "laugh": r"\b(guldur\w*|komik|komedi|gulmek|funny|laugh\w*|hilarious|eglenceli)\b",
#     "cry": r"\b(agla\w*|duygusal|cry\w*|moving|touching|huzun\w*|sad|emotional|dokunakli)\b",
#     "thrill": r"\b(heyecan\w*|thrill\w*|tense|suspense\w*)\b",
#     "romance": r"\b(romantik|romance|romantic)\b",
#     "adventure": r"\b(macera\w*|adventure\w*|epic)\b",
#     "mind": r"\b(kafa\s*karist\w*|twist\w*|mind-?bending|puzzle\w*|zekice)\b",
#     "cozy": r"\b(rahat\w*|huzur\w*|cozy|feel-?good|comfort\w*|sicak)\b",
# }
# MOOD_TASTE = {k: next(c[3] for c in CHIPS["mood"] if c[0] == k) for k in MOODS}
# COUNTRY_WORDS = {
#     "turkiye": "TR", "turk": "TR", "turkey": "TR", "turkish": "TR", "amerika": "US", "abd": "US", "usa": "US",
#     "hollywood": "US", "fransa": "FR", "france": "FR", "fransiz": "FR", "kore": "KR", "korea": "KR",
#     "korean": "KR", "japonya": "JP", "japan": "JP", "japanese": "JP", "ingiltere": "GB", "england": "GB",
#     "uk": "GB", "british": "GB", "almanya": "DE", "germany": "DE", "german": "DE", "italya": "IT",
#     "italy": "IT", "italian": "IT", "ispanya": "ES", "spain": "ES", "spanish": "ES", "hindistan": "IN",
#     "india": "IN", "bollywood": "IN", "cin": "CN", "china": "CN", "chinese": "CN",
# }


# def parse_text(text: str, genre_names: list[str]) -> dict:
#     n = norm_text(text)
#     tokens = re.findall(r"[\w+'-]+", n)
#     f: dict = {}
#     hits: set[str] = set()

#     inc, exc = set(), set()
#     for word, genre in GENRE_WORDS.items():
#         if genre not in genre_names:
#             continue
#         for m in re.finditer(rf"\b{re.escape(word)}\b", n):
#             i = len(re.findall(r"[\w+'-]+", n[: m.start()]))
#             window = tokens[max(0, i - 2): i + len(word.split()) + 3]
#             (exc if NEG & set(window) else inc).add(genre)
#     inc -= exc
#     if inc:
#         f["genres"] = sorted(inc)
#     if exc:
#         f["exclude_genres"] = sorted(exc)

#     moods = [k for k, rx in MOODS.items() if re.search(rx, n)]

#     caps = []
#     adult = bool(re.search(r"(18\s*\+|\+\s*18|\byetiskin|\badults?\b)", n))
#     if re.search(r"(13\s*\+|\+\s*13|pg-?13|\bteens?\b|\bgenc)", n):
#         caps.append("PG-13")
#     if re.search(r"\b(aile\w*|family|cocuk\w*|kids?|children)\b", n):
#         caps.append("PG")
#     if caps:
#         f["max_cert"] = min(caps, key=CERT_ORDER.index)
#     if caps or adult:
#         hits.add("age")

#     dec = re.search(r"\b(?:(19|20))?(\d)0\s*'?\s*(?:s|lar|ler|larin|lerin|larda|lerde|lardan|lerden)\b", n)
#     if dec:
#         d = int(dec.group(2))
#         start = int(dec.group(1) or (20 if d < 3 else 19)) * 100 + d * 10
#         f["min_year"], f["max_year"] = start, start + 9
#     else:
#         years = sorted({int(y) for y in re.findall(r"\b(19\d\d|20\d\d)\b", n)})
#         if len(years) >= 2:
#             f["min_year"], f["max_year"] = years[0], years[-1]
#         elif len(years) == 1:
#             y = years[0]
#             if re.search(r"\b(sonra|after|since|from|beri)\b", n):
#                 f["min_year"] = y
#             elif re.search(r"\b(once|before|until|kadar)\b", n):
#                 f["max_year"] = y
#             else:
#                 f["min_year"] = f["max_year"] = y
#     if "min_year" not in f and "max_year" not in f:
#         if re.search(r"((?:cok\s+)?eski\s+(?:\w+\s+){0,2}(?:olmasin|degil)|not\s+(?:too\s+|that\s+)?old)", n):
#             f["min_year"] = 2000
#         elif re.search(r"\b(yeni|guncel|recent|modern|latest)\b", n):
#             f["min_year"] = 2010
#         elif re.search(r"\b(klasik|classics?|vintage|eski|older|old)\b", n):
#             f["max_year"] = 1990

#     m = re.search(r"(\d{2,3})\s*(?:dk|dakika|min|mins|minutes)\b", n)
#     if m:
#         f["max_runtime"] = int(m.group(1))
#     else:
#         m = re.search(r"(\d(?:[.,]\d)?)\s*(?:saat|hours?|hrs?|h)\b", n)
#         if m:
#             f["max_runtime"] = int(float(m.group(1).replace(",", ".")) * 60)
#         elif re.search(r"\b(kisa|short)\b", n):
#             f["max_runtime"] = 100

#     words = set(tokens)
#     for w, code in COUNTRY_WORDS.items():
#         if w in words:
#             f["country"] = code
#             break

#     key_slot = {"max_cert": "age", "genres": "genre", "exclude_genres": "genre", "min_year": "era",
#                 "max_year": "era", "country": "country"}
#     hits |= {key_slot[k] for k in f if k in key_slot}
#     if moods:
#         hits.add("mood")
#     return {"filters": f, "moods": moods, "hits": hits}


# def merge(base: dict, new: dict) -> dict:
#     out = dict(base)
#     for k, v in new.items():
#         out[k] = sorted(set(out.get(k, [])) | set(v)) if k in ("genres", "exclude_genres") else v
#     if out.get("genres") and out.get("exclude_genres"):
#         left = [g for g in out["genres"] if g not in out["exclude_genres"]]
#         if left:
#             out["genres"] = left
#         else:
#             del out["genres"]
#     return out


# def _g(names: list[str], tr: bool) -> str:
#     return ", ".join(GENRE_TR.get(x, x) if tr else x for x in names)


# def describe(new: dict, old: dict, tr: bool) -> str:
#     parts = []

#     def ch(k):
#         return new.get(k) and new.get(k) != old.get(k)

#     if ch("max_cert"):
#         parts.append(f"yaş sınırı en fazla {new['max_cert']}" if tr else f"age rating up to {new['max_cert']}")
#     if ch("genres"):
#         parts.append(("tür: " if tr else "genre: ") + _g(new["genres"], tr))
#     if ch("exclude_genres"):
#         parts.append(f"{_g(new['exclude_genres'], tr)} olmasın" if tr else f"no {_g(new['exclude_genres'], tr)}")
#     if ch("min_year") or ch("max_year"):
#         a, b = new.get("min_year"), new.get("max_year")
#         if a and b:
#             parts.append(f"{a}-{b}")
#         elif a:
#             parts.append(f"{a} ve sonrası" if tr else f"from {a}")
#         else:
#             parts.append(f"{b} öncesi" if tr else f"until {b}")
#     if ch("max_runtime"):
#         parts.append(f"en fazla {new['max_runtime']} dk" if tr else f"up to {new['max_runtime']} min")
#     if ch("country"):
#         parts.append(("ülke: " if tr else "country: ") + rec.country_name(new["country"], tr))
#     if ch("person"):
#         parts.append(f"{new['person']} ile" if tr else f"with {new['person']}")
#     return (GOT_IT[1 if tr else 0] + ", ".join(parts) + ".") if parts else ""


# # ---------- conversation state ----------
# def new_state(flow: str) -> dict:
#     return {"flow": flow, "slot": "", "asked": [], "filters": {}, "moods": [], "said": [],
#             "archetype": "", "seen": []}


# def ui_slots(ui: dict) -> set[str]:
#     s = set()
#     if ui.get("max_cert"):
#         s.add("age")
#     if ui.get("genres") or ui.get("exclude_genres"):
#         s.add("genre")
#     if ui.get("min_year") or ui.get("max_year"):
#         s.add("era")
#     if ui.get("country"):
#         s.add("country")
#     if ui.get("person"):
#         s.add("person")
#     return s


# def chips_for(slot: str, tr: bool) -> list[dict]:
#     out = [{"id": c[0], "label": c[2] if tr else c[1]} for c in CHIPS.get(slot, [])]
#     s = SKIP.get(slot, SKIP["_"])
#     return out + [{"id": "skip", "label": s[1] if tr else s[0]}]


# def _add_mood(st: dict, mood_id: str) -> None:
#     if mood_id in MOOD_TASTE and MOOD_TASTE[mood_id] not in st["moods"]:
#         st["moods"].append(MOOD_TASTE[mood_id])
#     if mood_id in MOOD_ARCH and not st["archetype"]:
#         st["archetype"] = MOOD_ARCH[mood_id]


# def _match_person(text: str) -> str:
#     hits = rec.people_search(text, 1)
#     if hits and norm_text(text) in norm_text(hits[0]):
#         return hits[0]
#     return text.strip()


# def absorb(st: dict, text: str, chip_id: str, genres: list[str], refine: bool) -> bool:
#     """Apply a chip or typed text to the state. Returns True if something was understood."""
#     slot = st["slot"]
#     found = False
#     mood_given = False
#     if text:
#         st["said"].append(re.sub(r"^[^\w]+", "", text))
#     if chip_id == "skip":
#         found = True
#     elif chip_id:
#         chip = next((c for c in CHIPS.get(slot, []) + CHIPS["refine"] if c[0] == chip_id), None)
#         if chip:
#             if chip[3]:
#                 st["moods"].append(chip[3])
#             st["filters"] = merge(st["filters"], chip[4])
#             if chip_id in MOOD_ARCH and not st["archetype"]:
#                 st["archetype"] = MOOD_ARCH[chip_id]
#             found = True
#     elif text:
#         n = norm_text(text)
#         parsed = parse_text(text, genres)
#         constrained = bool(parsed["filters"])
#         if slot == "person" and not refine and len(text) >= 3 and not constrained:
#             st["filters"]["person"] = _match_person(text)
#             found = True
#         elif slot == "age" and not refine:
#             mm = re.fullmatch(r"\s*\+?\s*(\d{1,2})\s*\+?\s*(?:yas\w*|age|years?)?\s*", n)
#             if mm:
#                 a = int(mm.group(1))
#                 if a < 17:
#                     st["filters"] = merge(st["filters"], {"max_cert": "PG-13" if a >= 12 else "PG"})
#                 found = True
#         elif slot == "loved" and not refine:
#             hit = next((t for t in rec.titles_search(text, 3)
#                         if norm_text(t["title"]) == n or norm_text(t["title"]).startswith(n)), None)
#             if hit:
#                 st["seen"].append(hit["id"])
#                 st["moods"].append(f"films like {rec.film_blurb(hit['id'])}")
#             else:
#                 st["moods"].append(f"films similar to {text}")
#             found = True
#         st["filters"] = merge(st["filters"], parsed["filters"])
#         for mid in parsed["moods"]:
#             _add_mood(st, mid)
#             mood_given = True
#         if parsed["hits"] or constrained:
#             found = True
#         descriptive = (not constrained) or bool(parsed["moods"])
#         if len(text) >= 3 and (refine or slot in ("mood", "extra", "why") or (not slot and descriptive)):
#             st["moods"].append(text)
#             found = True
#             if not slot:
#                 mood_given = True
#         for h in parsed["hits"]:
#             if h not in st["asked"]:
#                 st["asked"].append(h)
#     if found and slot and slot not in st["asked"]:
#         st["asked"].append(slot)
#     if mood_given and "mood" not in st["asked"]:
#         st["asked"].append("mood")
#     return found


# def respond(st: dict, tr: bool, ready: bool, ack: str, ui: dict, chips: list | None = None, reply: str | None = None) -> dict:
#     i = 1 if tr else 0
#     covered = ui_slots(ui)
#     nxt = None
#     if not ready and chips is None:
#         nxt = next((s for s in FLOWS[st["flow"]] if s not in st["asked"] and s not in covered), None)
#         ready = nxt is None
#     prefix = (ack + "\n\n") if ack else ""
#     if ready:
#         st["slot"], chips, text = "", [], prefix + READY[i]
#     elif nxt:
#         st["slot"], chips, text = nxt, chips_for(nxt, tr), prefix + Q[nxt][i]
#     else:  # clarify or retry
#         text = reply or ""
#     return {
#         "reply": text, "chips": chips or [], "ready": ready, "state": st,
#         "taste": " ".join(st["moods"]).strip() or "a well-loved, crowd-pleasing film",
#         "said": " ; ".join(st["said"])[-300:], "filters": st["filters"],
#         "archetype": st["archetype"], "exclude_ids": st["seen"],
#     }


# def run(action: str, text: str, chip_id: str, state: dict, lang: str, ui: dict, flow: str) -> dict:
#     tr = lang == "Turkish"
#     i = 1 if tr else 0
#     genres = rec.facets()["genres"]
#     st = new_state(flow) if (action == "start" or not state) else state
#     text = (text or "").strip()
#     if action == "pick":
#         return respond(st, tr, True, "", ui)

#     before = {k: (list(v) if isinstance(v, list) else v) for k, v in st["filters"].items()}
#     slot_before = st["slot"]
#     found = absorb(st, text, chip_id, genres, refine=(action == "refine")) if (text or chip_id) else True
#     ack = describe(st["filters"], before, tr) if (text and not chip_id) else ""

#     if action == "refine":
#         if not found:  # nothing understood: ask instead of searching blindly
#             return respond(st, tr, False, "", ui, chips=chips_for("refine", tr)[:-1], reply=CLARIFY[i])
#         return respond(st, tr, True, ack, ui)
#     if text and not chip_id and not found and slot_before:  # re-ask the same question
#         st["slot"] = slot_before
#         return respond(st, tr, False, "", ui, chips=chips_for(slot_before, tr),
#                        reply=f"{NOT_UNDERSTOOD[i]} {Q[slot_before][i]}")
#     return respond(st, tr, False, ack, ui)
