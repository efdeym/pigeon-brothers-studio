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
        ("r_funny", "😂 Funnier", "😂 Daha komik",
         "funnier and lighter", {}),

        ("r_romance", "💕 More romantic", "💕 Daha romantik",
         "a romantic love story", {}),

        ("r_cry", "😢 More emotional", "😢 Daha duygusal",
         "more emotional and moving", {}),

        ("r_dark", "🌑 Darker", "🌑 Daha karanlık",
         "darker, grittier, more serious", {}),

        ("r_short", "⏱ Under 100 min", "⏱ 100 dk altı",
         "", {"max_runtime": 99}),

        ("r_new", "🎬 More recent", "🎬 Daha yeni",
         "", {"min_year": 2010}),

        ("r_rating", "⭐ Rating 7+", "⭐ 7 ve üzeri puan",
         "", {"min_rating": 7.0}),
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
GENRE_WORDS = {
    "comedy": "Comedy", "komedi": "Comedy", "drama": "Drama", "dram": "Drama", "thriller": "Thriller",
    "gerilim": "Thriller", "bilim kurgu": "Science Fiction", "science fiction": "Science Fiction",
    "scifi": "Science Fiction", "action": "Action", "aksiyon": "Action", "romance": "Romance",
"romantic": "Romance", "romantik": "Romance", "horror": "Horror", "korku": "Horror", "crime": "Crime", "suc": "Crime",
    "fantasy": "Fantasy", "fantastik": "Fantasy", "adventure": "Adventure", "macera": "Adventure",
    "animation": "Animation", "animasyon": "Animation", "cizgi film": "Animation",
    "documentary": "Documentary", "belgesel": "Documentary", "war": "War", "savas": "War",
    "mystery": "Mystery", "gizem": "Mystery", "western": "Western", "musical": "Music", "muzikal": "Music",
}
MOODS = {
    "laugh": r"\b(guldur\w*|komik|komedi|comedy|gulmek|funny|laugh\w*|hilarious|eglenceli)\b",
    "cry": r"\b(agla\w*|duygusal|cry\w*|moving|touching|huzun\w*|sad|emotional|dokunakli)\b",
    "thrill": r"\b(heyecan\w*|thrill\w*|tense|suspense\w*)\b",
    "romance": r"\b(romantik|romance|romantic)\b",
    "adventure": r"\b(macera\w*|adventure\w*|epic)\b",
    "mind": r"\b(kafa\s*karist\w*|twist\w*|mind-?bending|puzzle\w*|zekice)\b",
    "cozy": r"\b(rahat\w*|huzur\w*|cozy|feel-?good|comfort\w*|sicak)\b",
}
MOOD_TASTE = {k: next(c[3] for c in CHIPS["mood"] if c[0] == k) for k in MOODS}

NUM_WORDS = {
    "on": 10, "onbir": 11, "oniki": 12, "onuc": 13, "ondort": 14, "onbes": 15, "onalti": 16,
    "onyedi": 17, "onsekiz": 18, "ondokuz": 19, "yirmi": 20, "twelve": 12, "thirteen": 13,
    "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
}
HINT = {"age": ("You can type your age, like 15, or pick an option.",
                "Yaşını yazabilirsin (örneğin 15) ya da bir seçenek seç.")}


def _age_from(n: str):
    m = re.search(r"\b(\d{1,2})\b", n)
    if m:
        return int(m.group(1))
    for tok in re.findall(r"[a-z]+", n):
        for w in sorted(NUM_WORDS, key=len, reverse=True):
            if tok == w or (len(w) > 3 and tok.startswith(w)):
                return NUM_WORDS[w]
    return None


COUNTRY_WORDS = {
    "turkiye": "TR", "turk": "TR", "turkey": "TR", "turkish": "TR",
    "amerika": "US", "amerikan": "US", "american": "US",
    "america": "US", "abd": "US", "usa": "US",
    "united states": "US", "united states of america": "US",
    "hollywood": "US",
    "fransa": "FR", "france": "FR", "fransiz": "FR", "french": "FR",
    "kore": "KR", "korea": "KR", "korean": "KR",
    "japonya": "JP", "japan": "JP", "japanese": "JP",
    "ingiltere": "GB", "england": "GB", "uk": "GB", "british": "GB",
    "almanya": "DE", "germany": "DE", "german": "DE",
    "italya": "IT", "italy": "IT", "italian": "IT",
    "ispanya": "ES", "spain": "ES", "spanish": "ES",
    "hindistan": "IN", "india": "IN", "indian": "IN", "bollywood": "IN",
    "cinli": "CN", "china": "CN", "chinese": "CN",
}



def parse_text(text: str, genre_names: list[str]) -> dict:
    n = norm_text(text)
    tokens = re.findall(r"[\w+'-]+", n)
    f: dict = {}
    hits: set[str] = set()

    inc, exc = set(), set()

    # Separate clauses to prevent negation leaking
    # into unrelated genre preferences.
    clauses = re.split(
        r"[,;.!?]+|\b(?:ama|fakat|ancak|lakin|but|however)\b",
        n
    )

    for clause in clauses:
        clause_tokens = re.findall(r"[\w+'-]+", clause)

        for word, genre in GENRE_WORDS.items():
            if genre not in genre_names:
                continue

            for m in re.finditer(
                rf"\b{re.escape(word)}\b", clause
            ):
                i = len(
                    re.findall(r"[\w+'-]+", clause[:m.start()])
                )

                window = clause_tokens[
                    max(0, i - 2):i + len(word.split()) + 3
                ]

                if NEG & set(window):
                    exc.add(genre)
                else:
                    inc.add(genre)
        # Handle explicit genre replacement in English and Turkish.
        replacement = re.search(r"\b(instead of|yerine)\b", n)

    if replacement:
        left = n[:replacement.start()]
        right = n[replacement.end():]

        if replacement.group(1) == "instead of":
            preferred_text = left
            replaced_text = right
        else:
            preferred_text = right
            replaced_text = left

        preferred_genres = set()
        replaced_genres = set()

        for word, genre in GENRE_WORDS.items():
            if genre not in genre_names:
                continue

            pattern = rf"\b{re.escape(word)}\b"

            if re.search(pattern, preferred_text):
                preferred_genres.add(genre)

            if re.search(pattern, replaced_text):
                replaced_genres.add(genre)

        if preferred_genres and replaced_genres:
            inc -= replaced_genres
            inc |= preferred_genres
            exc |= replaced_genres
            exc -= preferred_genres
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
    if exc_themes:
        f["exclude_themes"] = sorted(exc_themes)

    clear = set()
    if re.search(r"\b(secmedim|istemedim|onemli degil|fark etmez|yanlis)\b", n):
        if re.search(r"\bulke\w*|\bcountry\b", n):
            clear.add("country")
        if re.search(r"\b(donem\w*|yil\w*|era)\b", n):
            clear |= {"min_year", "max_year"}

        # Detect moods only from the preferred part of a replacement.
    mood_source = n

    mood_replacement = re.search(r"\b(instead of|yerine)\b", n)

    if mood_replacement:
        if mood_replacement.group(1) == "instead of":
            mood_source = n[:mood_replacement.start()]
        else:
            mood_source = n[mood_replacement.end():]

    moods = [
        k for k, rx in MOODS.items()
        if re.search(rx, mood_source)
    ]

    mood_genres = {
        "laugh": "Comedy",
        "romance": "Romance",
        "thrill": "Thriller",
        "adventure": "Adventure",
    }

    moods = [
        mid for mid in moods
        if mood_genres.get(mid) not in exc
    ]

    caps = []
    adult = bool(re.search(r"(18\s*\+|\+\s*18|\byetiskin|\badults?\b)", n))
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

            if re.search(r"\b(sonra|after)\b", n):
                f["min_year"] = y + 1

            elif re.search(r"\b(since|from|beri)\b", n):
                f["min_year"] = y

            elif re.search(r"\b(once|before)\b", n):
                f["max_year"] = y - 1

            elif re.search(r"\b(until|kadar)\b", n):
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


    # Detect maximum movie runtime preferences.
    runtime_match = re.search(
        r"\b(\d+(?:[.,]\d+)?)\s*"
        r"(minutes?|mins?|min|dakika|dk|hours?|hrs?|saat|h)"
        r"(?=\b|dan|den|tan|ten)",
        n
    )

    if runtime_match:
        from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR

        value = Decimal(
            runtime_match.group(1).replace(",", ".")
        )
        unit = runtime_match.group(2)

        if unit in ("hour", "hours", "hr", "hrs", "saat", "h"):
            minutes = value * 60
        else:
            minutes = value

        before = n[:runtime_match.start()]
        after = n[runtime_match.end():]

        strict = bool(
            re.search(
                r"\b(?:under|less than|shorter than|below)\s*$",
                before
            )
            or re.match(
                r"\s*'?\s*(?:dan|den|tan|ten)\s*"
                r"(?:daha\s+)?(?:kisa|az)\b",
                after
            )
        )

        if strict:
            limit = int(
                minutes.to_integral_value(rounding=ROUND_CEILING)
            ) - 1
        else:
            limit = int(
                minutes.to_integral_value(rounding=ROUND_FLOOR)
            )

        if limit > 0:
            f["max_runtime"] = limit

    elif re.search(r"\b(kisa|short|shorter)\b", n):
        f["max_runtime"] = 100



   
    # Detect minimum movie rating preferences.
    rating_patterns = [
        (r"\b(?:rating|score|rated|tmdb|imdb)\s*(?:of\s+)?"
         r"(?:above|over|greater than|higher than)\s*"
         r"(\d+(?:[.,]\d+)?)", True),

        (r"\b(?:rating|score|rated|tmdb|imdb)\s*(?:of\s+)?"
         r"(?:at least|minimum|not below)\s*"
         r"(\d+(?:[.,]\d+)?)", False),

        (r"\b(?:at least|minimum)\s*(\d+(?:[.,]\d+)?)"
         r"\s*(?:rating|score|stars?)\b", False),

        (r"\b(?:puani?|imdb|tmdb)\s*(\d+(?:[.,]\d+)?)"
         r"\s*'?\s*(?:dan|den|tan|ten)\s*"
         r"(?:yuksek|fazla|buyuk|ustun)\b", True),

        (r"\b(?:puani?|imdb|tmdb)\s*(\d+(?:[.,]\d+)?)"
         r"\s*(?:ve uzeri|ve ustu|\+)", False),

        (r"\b(?:en az|minumum|minimum)\s*"
         r"(\d+(?:[.,]\d+)?)\s*puan\b", False),
    ]

    for pattern, strict in rating_patterns:
        match = re.search(pattern, n)

        if match:
            rating = float(match.group(1).replace(",", "."))

            if 0 <= rating <= 10:
                f["min_rating"] = (
                    round(rating + 0.000001, 6)
                    if strict else rating
                )

            break


    # Detect country preferences and explicit replacements.
    country_text = n

    # English: American movies instead of Turkish movies.
    replacement = re.search(r"\binstead of\b", country_text)
    if replacement:
        country_text = country_text[:replacement.start()].strip()

    # Turkish: Türk filmleri yerine Amerikan filmleri.
    replacement = re.search(r"\byerine\b", country_text)
    if replacement:
        country_text = country_text[replacement.end():].strip()

    country_matches = []

    for word, code in COUNTRY_WORDS.items():
        for match in re.finditer(
            rf"\b{re.escape(word)}\b", country_text
        ):
            before = country_text[:match.start()]
            after = country_text[match.end():]

            # Ignore explicitly rejected countries.
            if re.search(
                r"\b(?:no|not|without|except|avoid)\s*$",
                before
            ):
                continue

            if re.match(
                r"\s*(?:filmleri?|movies?|films?)?\s*"
                r"(?:olmasin|istemiyorum|degil)\b",
                after
            ):
                continue

            country_matches.append((match.start(), code))

    if country_matches:
        country_matches.sort(key=lambda item: item[0])
        f["country"] = country_matches[-1][1]


    key_slot = {"max_cert": "age", "genres": "genre", "exclude_genres": "genre", "min_year": "era",
                "max_year": "era", "country": "country"}
    hits |= {key_slot[k] for k in f if k in key_slot}
    if moods:
        hits.add("mood")
    return {"filters": f, "moods": moods, "hits": hits, "clear": clear}




def merge(base: dict, new: dict) -> dict:
    out = dict(base)

    for k, v in new.items():
        out[k] = (
            sorted(set(out.get(k, [])) | set(v))
            if k in ("genres", "exclude_genres", "exclude_themes")
            else v
        )

    # Resolve conflicting year filters.
    min_year = out.get("min_year")
    max_year = out.get("max_year")

    if min_year is not None and max_year is not None and min_year > max_year:
        if "min_year" in new and "max_year" not in new:
            out.pop("max_year", None)
        elif "max_year" in new and "min_year" not in new:
            out.pop("min_year", None)

    # Resolve genre conflicts using the latest preference.
    included = set(out.get("genres", []))
    excluded = set(out.get("exclude_genres", []))

    new_included = set(new.get("genres", []))
    new_excluded = set(new.get("exclude_genres", []))

    excluded -= new_included
    excluded |= new_excluded
    included -= excluded

    if included:
        out["genres"] = sorted(included)
    else:
        out.pop("genres", None)

    if excluded:
        out["exclude_genres"] = sorted(excluded)
    else:
        out.pop("exclude_genres", None)

    return out



def _g(names: list[str], tr: bool) -> str:
    return ", ".join(GENRE_TR.get(x, x) if tr else x for x in names)


def describe(new: dict, old: dict, tr: bool) -> str:
    parts = []

    def ch(k):
        return new.get(k) and new.get(k) != old.get(k)

    if ch("max_cert"):
        parts.append(f"yaş sınırı en fazla {new['max_cert']}" if tr else f"age rating up to {new['max_cert']}")
    if ch("genres"):
        parts.append(("tür: " if tr else "genre: ") + _g(new["genres"], tr))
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
    
    if ch("min_rating"):
        rating = new["min_rating"]
        rounded = round(rating, 5)
        strict = 0 < rating - rounded < 0.000002

        if strict:
            parts.append(
                f"puanı {rounded:g} üzerinde"
                if tr else
                f"rating above {rounded:g}"
            )
        else:
            parts.append(
                f"puanı en az {rating:g}"
                if tr else
                f"rating at least {rating:g}"
            )

    if ch("country"):
        parts.append(("ülke: " if tr else "country: ") + rec.country_name(new["country"], tr))
    if ch("person"):
        parts.append(f"{new['person']} ile" if tr else f"with {new['person']}")
    return (GOT_IT[1 if tr else 0] + ", ".join(parts) + ".") if parts else ""


# ---------- conversation state ----------
def new_state(flow: str) -> dict:
    return {"flow": flow, "slot": "", "asked": [], "filters": {}, "moods": [], "said": [],
            "archetype": "", "seen": []}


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
    return s


def chips_for(slot: str, tr: bool) -> list[dict]:
    out = [{"id": c[0], "label": c[2] if tr else c[1]} for c in CHIPS.get(slot, [])]
    s = SKIP.get(slot, SKIP["_"])
    return out + [{"id": "skip", "label": s[1] if tr else s[0]}]


def _add_mood(st: dict, mood_id: str) -> None:
    if mood_id in MOOD_TASTE and MOOD_TASTE[mood_id] not in st["moods"]:
        st["moods"].append(MOOD_TASTE[mood_id])

    if mood_id in MOOD_ARCH:
        st["archetype"] = MOOD_ARCH[mood_id]


def _match_person(text: str) -> str | None:
    hits = rec.people_search(text.strip(), 5)
    query = norm_text(text.strip())

    for person in hits:
        if query == norm_text(person):
            return person

    matches = [
        person for person in hits
        if query in norm_text(person)
    ]

    if len(matches) == 1:
        return matches[0]

    return None


def absorb(st: dict, text: str, chip_id: str, genres: list[str], refine: bool) -> bool:
    """Apply a chip or typed text to the state. Returns True if something was understood."""
    slot = st["slot"]
    found = False
    mood_given = False
    if text:
        st["said"].append(re.sub(r"^[^\w]+", "", text))
    if chip_id == "skip":
        found = True
    elif chip_id:
        chip = next((c for c in CHIPS.get(slot, []) + CHIPS["refine"] if c[0] == chip_id), None)
        if chip:
            if chip[3]:
                st["moods"].append(chip[3])
            st["filters"] = merge(st["filters"], chip[4])
            if chip_id in MOOD_ARCH and not st["archetype"]:
                st["archetype"] = MOOD_ARCH[chip_id]
            found = True
    elif text:
        n = norm_text(text)
        parsed = parse_text(text, genres)
        for k in parsed["clear"]:
            st["filters"].pop(k, None)
        if parsed["clear"]:
            found = True
        constrained = bool(parsed["filters"])
        if slot == "person" and not refine and not constrained:
            no_preference = re.search(
                r"\b(?:"
                r"tercihim yok|tercih yok|"
                r"fark etmez|onemli degil|"
                r"herhangi biri|kim olursa|"
                r"no preference|no specific|"
                r"no particular|anyone|any actor|"
                r"any director|does not matter|"
                r"doesn't matter|skip"
                r")\b",
                n
            )

            if no_preference:
                st["filters"].pop("person", None)
                found = True

            elif len(text.strip()) >= 3:
                person = _match_person(text)

                if person:
                    st["filters"]["person"] = person
                    found = True
        elif slot == "age" and not refine:
            a = _age_from(n)
            if a is not None:
                if a < 17:
                    st["filters"] = merge(st["filters"], {"max_cert": "PG-13" if a >= 12 else "PG"})
                found = True
        elif slot == "loved" and not refine:
            hit = next((t for t in rec.titles_search(text, 3)
                        if norm_text(t["title"]) == n or norm_text(t["title"]).startswith(n)), None)
            if hit:
                st["seen"].append(hit["id"])
                st["moods"].append(f"films like {rec.film_blurb(hit['id'])}")
            else:
                st["moods"].append(f"films similar to {text}")
            found = True

        st["filters"] = merge(st["filters"], parsed["filters"])

        # Remove mood preferences that conflict with excluded genres.
        mood_genres = {
            "laugh": "Comedy",
            "romance": "Romance",
            "thrill": "Thriller",
            "adventure": "Adventure",
        }

        excluded_genres = set(
            st["filters"].get("exclude_genres", [])
        )

        for mid, genre in mood_genres.items():
            if genre not in excluded_genres:
                continue

            st["moods"] = [
                value for value in st["moods"]
                if value != MOOD_TASTE.get(mid)
                and not re.search(MOODS[mid], norm_text(value))
            ]

            if st["archetype"] == MOOD_ARCH.get(mid):
                st["archetype"] = ""

        for mid in parsed["moods"]:
            _add_mood(st, mid)
            mood_given = True

        if parsed["hits"] or constrained:
            found = True
        mood_text = text

        # Do not embed rejected genres as positive preferences.
        if parsed["filters"].get("exclude_genres"):
            mood_text = ""
        if mood_text and parsed["filters"].get("exclude_themes"):            # "korku istiyorum ama cin olmasın": olumsuz kısmı embedding'e verme
            mood_text = re.split(r"\b(?:ama|fakat|ancak|but|however)\b", text, maxsplit=1, flags=re.I)[0].strip()
            if mood_text == text.strip():
                mood_text = ""
        descriptive = (not constrained) or bool(parsed["moods"])
        if (len(mood_text) >= 3 and not parsed["clear"]
                and (refine or slot in ("mood", "extra", "why") or (not slot and descriptive))):
            st["moods"].append(mood_text)
            found = True
            if not slot:
                mood_given = True
        for h in parsed["hits"]:
            if h not in st["asked"]:
                st["asked"].append(h)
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
        nxt = next((s for s in FLOWS[st["flow"]] if s not in st["asked"] and s not in covered), None)
        ready = nxt is None
    prefix = (ack + "\n\n") if ack else ""
    if ready:
        st["slot"] = ""
        chips = chips_for("refine", tr)[:-1]
        text = prefix + READY[i]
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

    # Synchronize active UI filters with the chat state.
    st["filters"] = dict(ui)
    
    text = (text or "").strip()
    if action == "pick":
        return respond(st, tr, True, "", ui)

    before = {k: (list(v) if isinstance(v, list) else v) for k, v in st["filters"].items()}
    slot_before = st["slot"]
    found = absorb(st, text, chip_id, genres, refine=(action == "refine")) if (text or chip_id) else True
    ack = describe(st["filters"], before, tr) if (text and not chip_id) else ""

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