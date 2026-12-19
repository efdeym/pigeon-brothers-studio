"""The interviewer: fixed bilingual questions and rule-based understanding.
No LLM writes chat text, so nothing can come out as broken Turkish."""

from __future__ import annotations

import difflib
import logging
import filter_parser
import logging
import re
import time
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR

import recommender as rec
from recommender import CERT_ORDER, norm_text

logger = logging.getLogger(__name__)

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
        ("why_any", "🤷 Doesn't matter", "🤷 Fark etmez", "", {}),
        ("why_choose", "🎲 Choose for me", "🎲 Senin yerine seç", "", {}),
    ],
    "refine": [
        ("r_funny", "😂 Funnier", "😂 Daha komik", "funnier and lighter", {}),
        ("r_romance", "💕 More romantic", "💕 Daha romantik", "a romantic love story", {}),
        ("r_cry", "😢 More emotional", "😢 Daha duygusal", "more emotional and moving", {}),
        ("r_dark", "🌑 Darker", "🌑 Daha karanlık", "darker, grittier, more serious", {}),
        ("r_short", "⏱ Under 100 min", "⏱ 100 dk altı", "", {"max_runtime": 99}),
        ("r_new", "🎬 More recent", "🎬 Daha yeni", "", {"min_year": 2010}),
        ("r_rating", "⭐ Rating 7+", "⭐ 7 ve üzeri puan", "", {"min_rating": 7.0}),
    ],
}
MOOD_ARCH = {
    "laugh": "The Gleeful Night Owl", "cry": "The Tender Heart", "thrill": "The Edge-of-Seat Sleuth",
    "romance": "The Hopeless Romantic", "adventure": "The Restless Explorer",
    "mind": "The Puzzle Hunter", "cozy": "The Cozy Dreamer",
}

# Moods that imply a genre; dropped when that genre is explicitly excluded.
MOOD_GENRES = {
    "laugh": "Comedy",
    "romance": "Romance",
    "thrill": "Thriller",
    "adventure": "Adventure",
}

# ---------- rule-based understanding (accent-free words) ----------
NEG = {"olmasin", "olmayan", "olmadan", "olmaz", "bulunmasin", "bulunmayan", "icermesin", "icermeyen",
       "oynamasin", "oynamayan", "degil", "istemiyorum", "istemem", "sevmem",
       "sevmiyorum", "haric", "disinda", "no", "not", "without", "except", "avoid",
       "exclude", "excluding", "dont", "don't", "doesnt", "doesn't", "isnt", "isn't"}
VIOLENCE_AVERSION = re.compile(
    r"\b(?:not\s+(?:(?:too|very|overly|that)\s+)?(?:violent|violence|gore|gory|graphic|bloody)|"
    r"not\s+too\s+much\s+violence|less\s+(?:violent|violence|gory|graphic|bloody)|"
    r"siddet(?:li)?(?:\s+(?:istemiyorum|olmasin|haric|disinda))|"
    r"(?:ser\w+\s+)?kanli\s+(?:sahne(?:ler)?\w*|film(?:ler)?\w*))\b"
)
GENRE_WORDS = {
    "comedy": "Comedy", "komedi": "Comedy", "drama": "Drama", "dram": "Drama", "thriller": "Thriller",
    "gerilim": "Thriller", "bilim kurgu": "Science Fiction", "science fiction": "Science Fiction",
    "scifi": "Science Fiction", "action": "Action", "aksiyon": "Action", "romance": "Romance",
    "romantic": "Romance", "romantik": "Romance", "horror": "Horror", "korku": "Horror", "crime": "Crime",
    "suc": "Crime",
    "fantasy": "Fantasy", "fantastik": "Fantasy", "adventure": "Adventure", "macera": "Adventure",
    "animation": "Animation", "animasyon": "Animation", "cizgi film": "Animation",
    "documentary": "Documentary", "belgesel": "Documentary", "war": "War", "savas": "War",
    "mystery": "Mystery", "gizem": "Mystery", "western": "Western", "musical": "Music", "muzikal": "Music",
}
# Explicit Turkish noun endings, normalized without accents. These stay
# anchored to the entire token, so a stem inside an unrelated word is ignored.
TURKISH_GENRE_SUFFIXES = {
    "komedi": ("si", "leri", "ler", "sini", "sinde", "sinden", "sine", "nin", "ni", "ye", "de", "den"),
    "korku": ("su", "sunu", "sunda", "sundan", "suna", "lari", "lar", "larin", "larini", "larinda",
              "larindan", "ya", "da", "dan", "nun", "nu"),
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


class StructuredFilterError(RuntimeError):
    pass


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


STRICT_RATING_PATTERNS = (
    r"\b(?:(?:imdb|tmdb)\s+)?(?:puan\w*|ratings?|scores?)\s*(?:above|over|higher\s+than|greater\s+than|more\s+than)\s*(?P<value>[+-]?\d+(?:[.,]\d+)?)\b",
    r"\b(?:above|over|higher\s+than|greater\s+than|more\s+than)\s*(?P<value>[+-]?\d+(?:[.,]\d+)?)\s*(?:(?:imdb|tmdb)\s*)?(?:puan\w*|ratings?|scores?)\b",
    r"\b(?:(?:imdb|tmdb)\s+)?(?:puan\w*|ratings?|scores?)\s*(?P<value>[+-]?\d+(?:[.,]\d+)?)\s*(?:[\'\u2019]?\s*(?:dan|den|tan|ten)\s+(?:yuksek|fazla|buyuk|ustunde|uzeri|fazlasi)|ustu\b|ustunde\b|yuksek\b|fazla\b)",
)


def _minimum_rating(n: str) -> tuple[float | None, bool]:
    """Return (rating, was_rating_phrase); reject values outside the 0-10 scale."""
    for strict, patterns in ((True, STRICT_RATING_PATTERNS), (False, RATING_PATTERNS)):
        for pattern in patterns:
            match = re.search(pattern, n)
            if not match:
                continue
            try:
                value = float(match.group("value").replace(",", "."))
            except ValueError:
                return None, True
            if not 0 <= value <= 10:
                return None, True
            return (value + 1e-6 if strict and value < 10 else value), True
    return None, False


COUNTRY_WORDS = {
    "turkiye": "TR", "turk": "TR", "turkey": "TR", "turkish": "TR",
    "amerika": "US", "amerikan": "US", "american": "US",
    "america": "US", "abd": "US", "usa": "US",
    "united states": "US", "united states of america": "US",
    "hollywood": "US",
    "fransa": "FR", "france": "FR", "fransiz": "FR", "french": "FR",
    "kore": "KR", "korea": "KR", "korean": "KR",
    "japon": "JP", "japonya": "JP", "japan": "JP", "japanese": "JP",
    "ingiltere": "GB", "england": "GB", "uk": "GB", "british": "GB",
    "izlanda": "IS", "iceland": "IS",
    "almanya": "DE", "germany": "DE", "german": "DE",
    "italya": "IT", "italy": "IT", "italian": "IT",
    "ispanya": "ES", "spain": "ES", "spanish": "ES",
    "hindistan": "IN", "india": "IN", "indian": "IN", "bollywood": "IN",
    "cinli": "CN", "china": "CN", "chinese": "CN",
}


def _genre_pattern(word: str) -> str:
    """Regex for a genre word, with optional anchored Turkish noun endings."""
    suffixes = TURKISH_GENRE_SUFFIXES.get(word, ())
    suffix_pattern = f"(?:{'|'.join(re.escape(s) for s in suffixes)})?" if suffixes else ""
    return rf"\b{re.escape(word)}{suffix_pattern}\b"


_VIEWING_CONTEXT = re.compile(
    r"\bwith\s+(?:(?:my|a|the)\s+)?(?:girlfriend|boyfriend|friends?|family)\b|"
    r"\b(?:my|a)\s+(?:girlfriend|boyfriend|friends?|family)\b|"
    r"\b(?:(?:kız|kiz)\s+)?arkadaş(?:ım|im)(?:(?:la|le|yla|yle)|\s+ile)?\b|"
    r"\barkadaş(?:lar(?:ım|im)?(?:(?:la|le|yla|yle)|\s+ile)?|larla|larıyla|lariyla)\b|"
    r"\b(?:ailemle|aileyle|ailece|aile\s+ile|sevgilimle)\b",
    re.IGNORECASE,
)


def _strip_viewing_context(text: str) -> str:
    return re.sub(r"\s+", " ", _VIEWING_CONTEXT.sub(" ", text)).strip()


_CLAUSE_NEG_FOLLOW = (
    r"(?:do\s+not|don['’]?t|dont|does\s+not|doesn['’]?t|doesnt|"
    r"is\s+not|isn['’]?t|isnt|not|no|without|except|exclude\w*|avoid)"
)
_TR_CLAUSE_NEG_END = (
    r"(?:olmasin|olmayan|olmadan|olmaz|bulunmasin|bulunmayan|"
    r"icermesin|icermeyen|oynamasin|oynamayan|haric|disinda|istemiyorum|istemem)"
)
_NEG_MARKERS = re.compile(
    r"\b("
    r"doesn['’]?t\s+(?:feature|star|include|have)|does\s+not\s+(?:feature|star|include|have)|"
    r"isn['’]?t\s+part\s+of|is\s+not\s+part\s+of|not\s+part\s+of|"
    r"not\s+(?:starring|featuring|directed\s+by|from)|"
    r"do\s+not\s+include|don['’]?t\s+include|"
    r"do\s+not|don['’]?t|dont|does\s+not|doesn['’]?t|doesnt|is\s+not|isn['’]?t|isnt|"
    r"without|except|excluding|exclude|avoid|not|no|"
    r"olmasin|olmayan|olmadan|olmaz|bulunmasin|bulunmayan|"
    r"icermesin|icermeyen|oynamasin|oynamayan|istemiyorum|istemem|haric|disinda"
    r")\b"
)
_PREFIX_NEG_MARKERS = {
    "doesn't feature", "does not feature", "doesn't star", "does not star",
    "doesn't include", "does not include", "do not include", "don't include",
    "doesn't have", "does not have",
    "isn't part of", "is not part of", "not part of",
    "not starring", "not featuring", "not directed by", "not from",
    "do not", "don't", "dont", "does not", "doesn't", "doesnt",
    "is not", "isn't", "isnt",
    "without", "except", "excluding", "exclude", "avoid", "not", "no",
}
_PERSON_EXCLUSION_HINTS = re.compile(
    r"\b(?:feature|featuring|star|starring|include|actor|actress|director|directed|"
    r"cast|oyuncu|yonetmen|oynamasin|oynamayan|bulunmasin|bulunmayan)\b"
)


def _split_clauses(n: str) -> list[str]:
    base = re.split(r"[,;.!?]+|\b(?:ama|fakat|ancak|lakin|but|however)\b", n)
    out = []
    for chunk in base:
        chunk = chunk.strip()
        if not chunk:
            continue
        sub = re.split(
            rf"\s+(?:\b(?:and|ve)\b\s+(?={_CLAUSE_NEG_FOLLOW}\b)|"
            rf"(?=(?:without|except|excluding|not\s+(?:starring|featuring|including|part\s+of))\b))",
            chunk,
        )
        for piece in sub:
            piece = piece.strip()
            if not piece:
                continue
            m_pos_neg = re.search(
                rf"\b(olsun|oynasin|bulunsun|yonetsin|filmleri|filmi|movies?|films?)\s+"
                rf"(?!{_TR_CLAUSE_NEG_END}\b|degil\b)(.+\b{_TR_CLAUSE_NEG_END}\b.*)$",
                piece,
            )
            if m_pos_neg:
                left = piece[: m_pos_neg.end(1)].strip()
                right = m_pos_neg.group(2).strip()
                if left:
                    out.append(left)
                piece = right
            # Also split Turkish/English compound negatives like "X olmasin ve Y haric"
            m = re.search(rf"\b{_TR_CLAUSE_NEG_END}\s+\b(?:and|ve)\b\s+(.+)$", piece)
            if m and re.search(rf"\b{_TR_CLAUSE_NEG_END}\b", m.group(1)):
                idx = m.start(1)
                out.append(piece[:m.start()].strip() + " " + piece[m.start():idx].rsplit(" ", 1)[0].strip())
                out.append(m.group(1).strip())
            else:
                out.append(piece)
    return [c for c in out if c]


def _clause_is_negative(clause: str) -> bool:
    if VIOLENCE_AVERSION.search(clause):
        return False
    return bool(_NEG_MARKERS.search(clause))


def _negative_phrases(text: str, people: list[str] | None = None) -> list[str]:
    clauses = _split_clauses(norm_text(text))
    fillers = {
        "a", "an", "the", "film", "films", "movie", "movies", "filmi", "filmleri", "filmlerinden",
        "seri", "serisi", "serisinden", "serisinin", "series", "saga", "franchise", "collection",
        "trilogy", "universe", "evreni", "want", "like", "please", "one", "that", "which",
        "part", "of", "from", "in", "feature", "featuring", "star", "starring", "include",
        "including", "have", "directed", "by", "actor", "actress", "oyuncu", "yonetmen", "icinde",
        "olsun", "olmasin", "olmayan", "olmadan", "olmaz", "bulunmasin", "bulunmayan",
        "icermesin", "icermeyen", "oynamasin", "oynamayan", "istemiyorum", "istemem",
        "haric", "disinda", "without", "except", "excluding", "exclude", "avoid", "not", "no",
        "anymore", "do", "dont", "does", "doesnt", "is", "isnt", "only", "for", "are",
    }
    phrases = set()

    for clause in clauses:
        for person in (people or []):
            clause = re.sub(
                rf"(?<![a-z0-9]){re.escape(norm_text(person))}(?![a-z0-9])",
                " ",
                clause,
            )
        for marker in _NEG_MARKERS.finditer(clause):
            marker_text = re.sub(r"\s+", " ", marker.group().replace("’", "'")).strip()
            if marker_text == "not" and re.match(
                r"\s+(?:(?:too|very|overly|that)\s+(?:much\s+)?)?"
                r"(?:violent|violence|gore|gory|graphic|bloody|too\s+old|old)\b",
                clause[marker.end():],
            ):
                continue
            if marker_text in _PREFIX_NEG_MARKERS:
                phrase = clause[marker.end():]
            else:
                phrase = clause[:marker.start()]
            for part in re.split(r"\b(?:or|veya)\b", phrase):
                words = [
                    word for word in re.findall(r"[a-z0-9-]+", part)
                    if word not in fillers
                ]
                name = " ".join(words).strip()
                if name:
                    phrases.add(name)

    return sorted(phrases)


def _person_is_excluded(text: str, person: str) -> bool:
    normalized = norm_text(text)
    name = norm_text(person)
    matches = re.finditer(
        rf"(?<![a-z0-9]){re.escape(name)}(?![a-z0-9])", normalized
    )
    for match in matches:
        before = normalized[max(0, match.start() - 100):match.start()]
        before = re.split(
            r"[,;.!?]|\b(?:ama|fakat|ancak|but|however)\b", before
        )[-1]
        excluded_before = re.search(
            r"\b(?:without|except|exclude\w*|avoid\w*|no|not|doesn['’]?t|doesnt|"
            r"does\s+not|do\s+not|don['’]?t|dont|isn['’]?t|isnt|is\s+not|"
            r"istemiyorum|istemem|haric|disinda)\b"
            r"(?:(?!\b(?:ama|but|however)\b).){0,80}$",
            before,
        )
        after = normalized[match.end():match.end() + 40]
        excluded_after = re.match(
            r"\s*(?:(?:da|de)\s+)?"
            r"(?:olmasin|olmayan|bulunmasin|icermesin|haric|disinda|istemiyorum|istemem)\b",
            after,
        )
        if excluded_before or excluded_after:
            return True
    return False


def _person_role_in_text(text: str, person: str) -> str:
    normalized = norm_text(text)
    name = norm_text(person)
    match = re.search(
        rf"(?<![a-z0-9]){re.escape(name)}(?![a-z0-9])", normalized
    )
    if match:
        before = normalized[max(0, match.start() - 45):match.start()]
        after = normalized[match.end():match.end() + 45]
        if re.search(
            r"\b(?:yonetmen\w*|direct\w*|director)\s+(?:by\s+)?$",
            before,
        ) or re.match(
            r"\s*['’]?(?:s|in|nin|nun)?\s*(?:yonet\w*|direct\w*)\b",
            after,
        ):
            return "director"
        if re.search(
            r"\b(?:oyuncu|actor|actress|starring|cast|with|featuring)\s+$",
            before,
        ) or re.match(
            r"\s*['’]?(?:s|in|nin|nun)?\s*(?:oyna\w*|rol\s+ald\w*)\b",
            after,
        ):
            return "cast"
    return rec.person_role(person) or "cast"


def _negative_person_candidates(
    text: str, known_people: list[str], genre_names: list[str]
) -> list[str]:
    clause_pattern = (
        r"[,;.!?]|\b(?:ama|fakat|ancak|lakin|but|however)\b|"
        r"\b(?:and|ve)\s+(?=(?:do\s+not|does\s+not|don't|doesn't|"
        r"don['’]?t|doesn['’]?t|is\s+not|isn['’]?t|without|no|"
        r"not\s+starring|exclude\w*|avoid\w*)\b)"
    )
    prefix_pattern = re.compile(
        r"\b(?P<marker>not\s+starring|does\s+not|doesn['’]?t|do\s+not|"
        r"don['’]?t|without|except|exclud(?:e|ing)|avoid|no)\b"
        r"\s*(?:(?P<role>feature|include|contain|star|starring)\s+)?"
        r"(?P<target>.+)$",
        re.IGNORECASE,
    )
    suffix_pattern = re.compile(
        r"\b(?P<suffix>bulunmas[ıi]n|içermes[ıi]n|icermes[ıi]n|"
        r"istemiyorum|istemem|hariç|haric|dışında|disinda|olmas[ıi]n)\b",
        re.IGNORECASE,
    )
    series_words = {
        "collection", "franchise", "saga", "series", "seri", "serisi",
        "serileri", "dizi", "dizisi", "dizileri",
    }
    known_people_by_key = {norm_text(person): person for person in known_people}
    has_included_person = any(
        not _person_is_excluded(text, person) for person in known_people
    )
    candidates = {}

    def add_target(
        raw_target: str, actor_context: bool, check_local_titles: bool = False
    ) -> None:
        target = re.sub(r"\s+", " ", raw_target).strip(" .,!?:;\"'’")
        target = re.sub(r"^(?:one\s+that|the|a|an)\s+", "", target, flags=re.I)
        if not target:
            return
        key = norm_text(target)
        words = set(key.split())
        if words & series_words:
            return
        if _genres_for_negative_phrase(key, genre_names):
            return
        if key in {norm_text(country) for country in COUNTRY_WORDS}:
            return
        if any(re.fullmatch(pattern, key) for pattern, _ in rec.THEMES.values()):
            return

        known = known_people_by_key.get(key)
        if known:
            candidates[key] = known
            return
        if not actor_context:
            return
        if check_local_titles and rec.titles_search(target, limit=1):
            return
        candidates[key] = target

    for clause in re.split(clause_pattern, text, flags=re.IGNORECASE):
        prefix = prefix_pattern.search(clause)
        if prefix:
            marker = norm_text(prefix.group("marker"))
            role = prefix.group("role")
            targets = re.split(r"\b(?:and|or|ve|veya)\b", prefix.group("target"), flags=re.I)
            for target in targets:
                marker_is_person = bool(role) or marker == "not starring"
                add_target(
                    target,
                    marker_is_person or has_included_person,
                    check_local_titles=not marker_is_person,
                )

        last_boundary = 0
        for suffix in suffix_pattern.finditer(clause):
            boundary = max(
                (match.end() for match in re.finditer(
                    r"\b(?:and|or|ve|veya)\b", clause[:suffix.start()], re.I
                )),
                default=last_boundary,
            )
            start = max(last_boundary, boundary)
            target = clause[start:suffix.start()]
            marker_is_person = norm_text(suffix.group("suffix")) in {
                "bulunmasin", "icermesin",
            }
            suffix_is_ambiguous = norm_text(suffix.group("suffix")) in {
                "olmasin", "istemiyorum", "istemem", "haric", "disinda",
            }
            add_target(
                target,
                marker_is_person or (has_included_person and not suffix_is_ambiguous),
                check_local_titles=not marker_is_person,
            )
            last_boundary = suffix.end()

    return list(candidates.values())


def _genres_for_negative_phrase(phrase: str, genre_names: list[str]) -> set[str]:
    aliases = {
        norm_text(alias): genre
        for alias, genre in GENRE_WORDS.items()
        if genre in genre_names
    }
    if phrase in aliases:
        return {aliases[phrase]}
    inflected = {
        genre
        for alias, genre in GENRE_WORDS.items()
        if genre in genre_names and re.fullmatch(_genre_pattern(alias), phrase)
    }
    if inflected:
        return inflected
    matches = difflib.get_close_matches(phrase, list(aliases), n=1, cutoff=0.82)
    if matches:
        return {aliases[matches[0]]}

    words = phrase.split()
    word_genres = []
    for word in words:
        if word in aliases:
            word_genres.append(aliases[word])
            continue
        word_match = difflib.get_close_matches(word, list(aliases), n=1, cutoff=0.82)
        if not word_match:
            return set()
        word_genres.append(aliases[word_match[0]])
    return set(word_genres)


def _extract_negative_entities(
    text: str, genre_names: list[str]
) -> tuple[list[str], list[str]]:
    """Split negative clauses into (exclude_collections, exclude_people)."""
    known_country_phrases = {norm_text(country) for country in COUNTRY_WORDS}
    age_or_era_noise = {"old", "too old", "eski", "cok eski"}
    series_marker_words = {
        "series", "saga", "franchise", "collection", "trilogy", "universe",
        "serisi", "serisinden", "serisinin", "evreni",
    }

    excluded_collections: set[str] = set()
    excluded_people: list[str] = []
    seen_people: set[str] = set()

    for clause in _split_clauses(norm_text(text)):
        if _is_skip(clause) or not _clause_is_negative(clause):
            continue
        clause_has_series_word = bool(
            series_marker_words & set(re.findall(r"[a-z0-9]+", clause))
        )
        clause_has_person_hint = bool(_PERSON_EXCLUSION_HINTS.search(clause))
        local_hits = rec.people_in_text(clause) if hasattr(rec, "people_in_text") else []
        local_hit_norms = {norm_text(p): p for p in local_hits}

        for name in _negative_phrases(clause):
            if _genres_for_negative_phrase(name, genre_names):
                continue
            if name in known_country_phrases or name in age_or_era_noise:
                continue
            if any(re.fullmatch(pattern, name) for pattern, _ in rec.THEMES.values()):
                continue

            if name in local_hit_norms:
                canon = local_hit_norms[name]
                if norm_text(canon) not in seen_people:
                    seen_people.add(norm_text(canon))
                    excluded_people.append(canon)
                continue

            if not clause_has_series_word:
                # Check if phrase matches a known local person or a plausible person exclusion.
                is_local_collection = False
                if hasattr(rec, "_local_collection_movie_ids"):
                    try:
                        is_local_collection = bool(rec._local_collection_movie_ids(name))
                    except Exception:  # noqa: BLE001
                        is_local_collection = False
                if not is_local_collection:
                    res = (
                        rec.resolve_excluded_person(name)
                        if hasattr(rec, "resolve_excluded_person")
                        else {"status": "unresolved"}
                    )
                    if res["status"] in ("local", "absent_local"):
                        canon = res.get("canonical") or " ".join(w.capitalize() for w in name.split())
                        if norm_text(canon) not in seen_people:
                            seen_people.add(norm_text(canon))
                            excluded_people.append(canon)
                        continue
                    if clause_has_person_hint:
                        canon = " ".join(w.capitalize() for w in name.split())
                        if norm_text(canon) not in seen_people:
                            seen_people.add(norm_text(canon))
                            excluded_people.append(canon)
                        continue

            excluded_collections.add(name)

    return sorted(excluded_collections), excluded_people


def _normalize_excluded_collections(
    names: list[str], excluded_people: list[str]
) -> list[str]:
    result = []
    seen = set()
    for name in names:
        cleaned = name.strip()
        for person in excluded_people:
            cleaned = re.sub(
                rf"(?<![a-z0-9]){re.escape(person)}(?![a-z0-9])",
                " ",
                cleaned,
                flags=re.IGNORECASE,
            )
        cleaned = re.sub(r"\s+", " ", cleaned).strip(" .,!?:;")
        if not cleaned:
            continue
        key = norm_text(rec._collection_core(cleaned))
        if cleaned and key and key not in seen:
            result.append(cleaned)
            seen.add(key)
    return result


def parse_text(text: str, genre_names: list[str]) -> dict:
    n = norm_text(_strip_viewing_context(text))
    tokens = re.findall(r"[\w+'-]+", n)
    f: dict = {}
    hits: set[str] = set()

    inc, exc = set(), set()

    # Separate clauses to prevent negation leaking into unrelated preferences.
    clauses = _split_clauses(n)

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
        if len(inc) >= 2 and not re.search(r"\b(veya|or)\b|ya\s+da", n):
            f["genres_all"] = True
    if exc:
        f["exclude_genres"] = sorted(exc)

    if re.search(
        r"\b(art[\s-]?house|arthouse|letterboxd?|cinephile|sinefil|"
        r"sanat\s+filmi|sanat\s+sinemasi|nis|"
        r"festival\s+(?:filmi|filmleri|odullu)|odullu\s+festival|entelektuel|auteur)\b",
        n,
    ):
        f["arthouse"] = True

    # Temalar CÜMLECİK bazında taranır; negasyon yan cümleciğe sızmaz
    inc_themes, exc_themes = set(), set()
    for clause in clauses:
        clause_tokens = re.findall(r"[\w+'-]+", clause)
        for key, (urx, _) in rec.THEMES.items():
            for m in re.finditer(urx, clause):
                i = len(re.findall(r"[\w+'-]+", clause[: m.start()]))
                window = clause_tokens[max(0, i - 2): i + len(m.group(0).split()) + 3]
                (exc_themes if NEG & set(window) else inc_themes).add(key)
    violence_averse = bool(VIOLENCE_AVERSION.search(n))
    if violence_averse:
        exc_themes.add("gore")
    inc_themes -= exc_themes
    if inc_themes:
        f["required_themes"] = sorted(inc_themes)
    if exc_themes:
        f["exclude_themes"] = sorted(exc_themes)

    if "yilbasi" not in exc_themes and re.search(r"\b(yilbasi\w*|christmas|xmas|new\s*year\w*|noel\w*)\b", n):
        f["required_themes"] = ["yilbasi"]

    clear = set()
    for clause in clauses:
        if re.search(r"\b(secmedim|istemedim|onemli degil|fark etmez|yanlis|no preference|doesnt matter|does not matter)\b", clause):
            if re.search(r"\bulke\w*|\bcountry\b", clause):
                clear.update({"country", "countries", "exclude_countries"})
                hits.add("country")
            if re.search(r"\b(donem\w*|yil\w*|era)\b", clause):
                clear |= {"min_year", "max_year"}
                hits.add("era")
            if re.search(r"\b(yas\w*|age)\b", clause):
                clear.add("max_cert")
                hits.add("age")
            if re.search(r"\b(tur\w*|genre\w*)\b", clause):
                clear |= {"genres", "genres_all"}
                hits.add("genre")
            if re.search(r"\b(oyuncu\w*|yonetmen\w*|actor\w*|actress\w*|director\w*|person)\b", clause):
                clear |= {"person", "person_role"}
                hits.add("person")

    # Detect moods only from the preferred part of a replacement.
    mood_source = n
    mood_replacement = re.search(r"\b(instead of|yerine)\b", n)
    if mood_replacement:
        if mood_replacement.group(1) == "instead of":
            mood_source = n[:mood_replacement.start()]
        else:
            mood_source = n[mood_replacement.end():]

    moods = [k for k, rx in MOODS.items() if re.search(rx, mood_source)]
    moods = [mid for mid in moods if MOOD_GENRES.get(mid) not in exc]

    caps = []
    age = _age_mentioned(n)
    adult = bool(re.search(r"(18\s*\+|\+\s*18|\byetiskin|\badults?\b)", n))
    if violence_averse:
        caps.append("PG-13")
    if age is not None and age < 17:
        caps.append("PG-13" if age >= 12 else "PG")
    if age is not None or adult:
        hits.add("age")
    if re.search(r"(13\s*\+|\+\s*13|pg-?13|\bteens?\b|\bgenc)", n):
        caps.append("PG-13")
    if re.search(
        r"\b(family[-\s]+(friendly|films?|movies?)|aile\s+(filmi|filmleri|turu|temali)|"
        r"cocuk\w*|kids?|children)\b",
        n,
    ):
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
        value = Decimal(runtime_match.group(1).replace(",", "."))
        unit = runtime_match.group(2)
        minutes = value * 60 if unit in ("hour", "hours", "hr", "hrs", "saat", "h") else value

        before = n[:runtime_match.start()]
        after = n[runtime_match.end():]

        strict = bool(
            re.search(r"\b(?:under|less than|shorter than|below)\s*$", before)
            or re.match(r"\s*'?\s*(?:dan|den|tan|ten)\s*(?:daha\s+)?(?:kisa|az)\b", after)
        )

        if strict:
            limit = int(minutes.to_integral_value(rounding=ROUND_CEILING)) - 1
        else:
            limit = int(minutes.to_integral_value(rounding=ROUND_FLOOR))

        if limit > 0:
            f["max_runtime"] = limit

    elif re.search(r"\b(kisa|short|shorter)\b", n):
        f["max_runtime"] = 100

    # Detect minimum movie rating preferences.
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

    # Detect country preferences and explicit replacements.
    words = set(tokens)
    if re.search(r"(?<!\w)çin(?!\w)", text.casefold()):
        f["country"] = "CN"
    country_text = n

    if re.search(r"\byabanci\b(?:\s+(?:film\w*\s+)?)?(?:olsun|olur|istiyorum|tercih\b)", country_text):
        f.setdefault("exclude_countries", []).append("TR")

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
        for match in re.finditer(rf"\b{re.escape(word)}\b", country_text):
            before = country_text[:match.start()]
            after = country_text[match.end():]

            if (re.search(r"\b(?:language|spoken|speaking)\s+(?:in\s+)?$|\b(?:dil\w*|konus\w*)\s*$", before)
                    or re.match(r"\s*[- ]*(?:language|spoken|speaking)\b|\s*(?:dil\w*|konus\w*)\b", after)):
                continue
            if (word in {"turkish", "french", "korean", "japanese", "british", "american",
                         "german", "italian", "spanish", "indian", "chinese"}
                    and re.search(r"\bin\s*$", before)
                    and re.match(r"\s*(?:film|films|movie|movies)\b", after)):
                continue

            rejected_before = re.search(
                r"\b(?:no|not|without|except|avoid|exclude|don'?t\s+want|do\s+not\s+want)\s*$",
                before,
            )
            rejected_after = re.match(
                r"\s*(?:(?:filmler?\w*|movies?|films?)\s*)?"
                r"(?:olmasin|istemiyorum|degil|haric|disinda)\b",
                after,
            )
            if rejected_before or rejected_after:
                f.setdefault("exclude_countries", []).append(code)
                continue

            country_matches.append((match.start(), code))

    if country_matches:
        country_matches.sort(key=lambda item: item[0])
        f["country"] = country_matches[-1][1]
    if "exclude_countries" in f:
        f["exclude_countries"] = sorted(set(f["exclude_countries"]))

    excluded_collections, excluded_people_ent = _extract_negative_entities(text, genre_names)
    mentioned_people = rec.people_in_text(text)
    mentioned_people_by_key = {norm_text(person): person for person in mentioned_people}
    for person in excluded_people_ent:
        mentioned_people_by_key.setdefault(norm_text(person), person)
    for person in _negative_person_candidates(text, list(mentioned_people_by_key.values()), genre_names):
        mentioned_people_by_key.setdefault(norm_text(person), person)
    mentioned_people = list(mentioned_people_by_key.values())
    excluded_by_key = {norm_text(person): person for person in excluded_people_ent}
    for person in mentioned_people:
        if _person_is_excluded(text, person):
            excluded_by_key.setdefault(norm_text(person), person)
    if excluded_collections:
        excl_col_stems = {
            re.sub(r"\s+(?:movies?|films?|filmi|filmleri|series|saga|franchise|collection|seri|serisi|serileri)$", "", norm_text(col)).strip()
            for col in excluded_collections
        }
        excl_col_stems.discard("")
        known_raw_keys = {norm_text(p) for p in rec.people_in_text(text)}
        _col_sfx = r"\s+(?:movies?|films?|filmi|filmleri|series|saga|franchise|collection|seri|serisi|serileri)$"
        excluded_by_key = {
            k: v for k, v in excluded_by_key.items()
            if k in known_raw_keys
            or not (
                re.search(_col_sfx, k)
                and re.sub(_col_sfx, "", k).strip() in excl_col_stems
            )
        }
    excluded_people = list(excluded_by_key.values())
    positive_clauses = [c for c in _split_clauses(n) if not _clause_is_negative(c)]
    positive_text = " ".join(positive_clauses)
    positive_people = rec.people_in_text(positive_text) if positive_text else []
    included_people = [
        person for person in positive_people
        if norm_text(person) not in excluded_by_key
    ]
    if excluded_people:
        f["exclude_people"] = excluded_people
        f["exclude_persons"] = excluded_people
    if excluded_collections:
        f["exclude_collections"] = _normalize_excluded_collections(
            excluded_collections, excluded_people
        )
    cast_people, directors = [], []
    for person in included_people:
        role = _person_role_in_text(text, person)
        if role == "director":
            directors.append(person)
        else:
            cast_people.append(person)
    if len(cast_people) > 1:
        f["persons"] = cast_people
        f["persons_all"] = not bool(re.search(r"\b(veya|or)\b", n))
        f["person_role"] = "cast"
    elif cast_people:
        f["person"] = cast_people[0]
        f["person_role"] = "cast"
    if directors:
        f["directors"] = directors

    key_slot = {"max_cert": "age", "genres": "genre", "exclude_genres": "genre", "arthouse": "extra",
                "max_runtime": "extra", "min_year": "era",
                "max_year": "era", "country": "country", "exclude_countries": "country", "min_rating": "extra",
                "required_themes": "extra", "person": "person", "persons": "person",
                "exclude_persons": "person", "exclude_people": "extra", "exclude_collections": "extra"}
    hits |= {key_slot[k] for k in f if k in key_slot}
    if moods:
        hits.add("mood")
    return {"filters": f, "moods": moods, "hits": hits, "clear": clear, "invalid": invalid,
            "unsupported": unsupported, "rating_source": rating_source}


def _structured_filters(data: dict) -> dict:
    filters = {}
    if data["actors"]:
        filters["persons"] = data["actors"]
        filters["persons_all"] = True
        filters["person_role"] = "cast"
    if data["directors"]:
        filters["directors"] = data["directors"]
    if data.get("exclude_actors"):
        filters["exclude_persons"] = data["exclude_actors"]

    if data["include_genres"]:
        filters["genres"] = data["include_genres"]
        if len(data["include_genres"]) > 1:
            filters["genres_all"] = True
    if data["exclude_genres"]:
        filters["exclude_genres"] = data["exclude_genres"]

    included_countries = [code for code in data["countries"] if not code.startswith("!")]
    excluded_countries = [code[1:] for code in data["countries"] if code.startswith("!")]
    if len(included_countries) == 1:
        filters["country"] = included_countries[0]
    elif included_countries:
        filters["countries"] = included_countries
    if excluded_countries:
        filters["exclude_countries"] = excluded_countries

    if data["years"]["from"] is not None:
        filters["min_year"] = data["years"]["from"]
    if data["years"]["to"] is not None:
        filters["max_year"] = data["years"]["to"]
    if data["max_runtime"] is not None:
        filters["max_runtime"] = data["max_runtime"]
    if data["exclude_titles"]:
        filters["exclude_collections"] = data["exclude_titles"]

    required_themes = []
    excluded_themes = []
    for theme in data["themes"]:
        if theme == "arthouse":
            filters["arthouse"] = True
        elif theme.startswith("!"):
            excluded_themes.append(theme[1:])
        else:
            required_themes.append(theme)
    if required_themes:
        filters["required_themes"] = required_themes
    if excluded_themes:
        filters["exclude_themes"] = excluded_themes
    return filters


_RULE_ONLY_WORDS = {
    "a", "am", "and", "are", "be", "bending", "big", "but", "comedy",
    "comforting", "cry", "clever", "do", "emotional", "epic", "feel",
    "film", "films", "for", "fun", "funny", "good", "hearted", "i", "in",
    "laugh", "light", "like", "love", "makes", "me", "mind", "movie",
    "movies", "mood", "moving", "of", "please", "plot", "romance",
    "romantic", "romcom", "suspenseful", "tense", "the", "think", "thrilling",
    "to", "tonight", "twisty", "want", "warm", "watch", "watching",
    "well", "would", "story", "adventure", "journey", "cozy",
    "bu", "aksam", "nasil", "bir", "ruh", "halindeyim", "gul", "guldur",
    "beni", "komedi", "dram", "gerilim", "romantik", "korku", "macera",
    "rahat", "rahlatsin", "duygusal", "aglat", "heyecanlandir", "kafa",
    "karistirsin", "olsun", "istiyorum", "film", "filmi", "izlemek",
}


def _is_rule_only_message(text: str, parsed: dict) -> bool:
    tokens = set(re.findall(r"[a-z0-9]+", norm_text(text)))
    has_rule_result = bool(
        parsed["filters"] or parsed["moods"] or parsed["hits"] or parsed["unsupported"]
    )
    return bool(tokens and has_rule_result and tokens <= _RULE_ONLY_WORDS)


def parse_user_message(
    text: str,
    genre_names: list[str],
    state: dict,
    model: str | None = None,
    strict: bool = False,
) -> dict:
    """Extract one message with the fixed LLM schema, then map it to chat filters."""
    parse_started = time.perf_counter()
    fallback = parse_text(text, genre_names)
    rec.record_performance("rule_parse", time.perf_counter() - parse_started)
    if _is_rule_only_message(text, fallback):
        fallback["language"] = rec.detect_lang(text) or "unknown"
        fallback["structured"] = {}
        rec.record_performance("structured_parse", 0.0)
        return fallback
    chosen_model = model or rec.pick_model()
    if not chosen_model:
        if strict:
            raise StructuredFilterError("Structured filter extraction requires a chat model")
        logger.warning("Structured filter extraction unavailable; using rule parser")
        fallback["language"] = "unknown"
        return fallback

    try:
        structured_started = time.perf_counter()
        structured = filter_parser.extract(
            text,
            chosen_model,
            {"slot": state.get("slot", ""), "filters": state.get("filters", {})},
        )
    except (ValueError, KeyError, TypeError) as err:
        logger.exception("Structured filter extraction failed; using rule parser")
        if strict:
            raise StructuredFilterError("Structured filter extraction failed") from err
        fallback["language"] = "unknown"
        return fallback
    except Exception as err:
        logger.exception("Structured filter model request failed; using rule parser")
        if strict:
            raise StructuredFilterError("Structured filter model request failed") from err
        fallback["language"] = "unknown"
        return fallback
    finally:
        rec.record_performance(
            "structured_parse", time.perf_counter() - structured_started
        )

    filters = _structured_filters(structured)
    if "persons" in filters:
        filters["persons_all"] = not bool(
            re.search(r"\b(?:or|veya)\b|\bya\s+da\b", norm_text(text))
        )
    rule_filters = fallback["filters"]

    # Preserve the structured parse; rules supplement explicit polarity and known aliases.
    rule_included_genres = set(rule_filters.get("genres", []))
    rule_excluded_genres = set(rule_filters.get("exclude_genres", []))
    llm_excluded_genres = set(filters.get("exclude_genres", [])) - (
        rule_included_genres - rule_excluded_genres
    )
    included_genres = set(filters.get("genres", [])) | rule_included_genres
    excluded_genres = llm_excluded_genres | rule_excluded_genres
    included_genres -= excluded_genres
    if included_genres:
        filters["genres"] = sorted(included_genres)
    else:
        filters.pop("genres", None)
    if excluded_genres:
        filters["exclude_genres"] = sorted(excluded_genres)
    else:
        filters.pop("exclude_genres", None)
    if "genres_all" in rule_filters:
        filters["genres_all"] = rule_filters["genres_all"]
    elif len(filters.get("genres", [])) > 1 and re.search(
        r"\b(?:veya|or)\b|\bya\s+da\b", norm_text(text)
    ):
        filters["genres_all"] = False
    elif len(filters.get("genres", [])) < 2:
        filters.pop("genres_all", None)

    # Supplement fields outside the public extraction schema using their established parsers.
    for key in (
        "max_cert", "min_rating", "arthouse", "exclude_themes",
        "min_year", "max_year", "max_runtime",
    ):
        if key in rule_filters and key not in filters:
            filters[key] = rule_filters[key]
    if "exclude_collections" in rule_filters:
        filters["exclude_collections"] = sorted(set(
            filters.get("exclude_collections", [])
        ) | set(rule_filters["exclude_collections"]))
    if "exclude_persons" in rule_filters:
        filters["exclude_persons"] = sorted(set(
            filters.get("exclude_persons", [])
        ) | set(rule_filters["exclude_persons"]))
    if (
        filters.get("exclude_persons")
        and not rule_filters.get("exclude_persons")
        and not any(_clause_is_negative(c) for c in _split_clauses(norm_text(text)))
    ):
        promoted = filters.pop("exclude_persons")
        filters["persons"] = list(dict.fromkeys(filters.get("persons", []) + promoted))
        filters.setdefault("persons_all", True)
        filters.setdefault("person_role", "cast")

    # Explicit lexical country detection wins over a model's uncertain guess.
    if any(key in rule_filters for key in ("country", "countries", "exclude_countries")):
        for key in ("country", "countries", "exclude_countries"):
            filters.pop(key, None)
            if key in rule_filters:
                filters[key] = rule_filters[key]

    for key in ("required_themes", "exclude_themes"):
        if key in rule_filters:
            filters[key] = sorted(set(filters.get(key, [])) | set(rule_filters[key]))

    if filters.get("exclude_collections"):
        filters["exclude_collections"] = _normalize_excluded_collections(
            filters["exclude_collections"],
            filters.get("exclude_persons", []),
        )

    if fallback["moods"]:
        moods = fallback["moods"]
    else:
        moods = []
    hits = set(fallback["hits"])
    for key, slot in (
        ("max_cert", "age"), ("genres", "genre"), ("exclude_genres", "genre"),
        ("persons", "person"), ("directors", "person"), ("person", "person"),
        ("exclude_persons", "person"),
        ("country", "country"), ("countries", "country"),
        ("exclude_countries", "country"), ("required_themes", "extra"),
        ("exclude_themes", "extra"), ("exclude_collections", "extra"),
        ("arthouse", "extra"), ("max_runtime", "extra"), ("min_year", "era"),
        ("max_year", "era"),
    ):
        if key in filters:
            hits.add(slot)
    return {
        **fallback,
        "filters": filters,
        "moods": moods,
        "hits": hits,
        "language": structured["language"],
        "structured": structured,
    }


def merge(base: dict, new: dict) -> dict:
    out = dict(base)
    new = dict(new)
    if "movie_query" in new:
        out["movie_query"] = new.pop("movie_query")
        out["include_movie_ids"] = new.pop("include_movie_ids", [])
    if "persons" in new and out.get("person_role") == "cast" and out.get("person"):
        out["persons"] = list(dict.fromkeys(
            out.get("persons", []) + [out.pop("person")]
        ))
        out.pop("person_role", None)
    if "directors" in new and out.get("person_role") == "director" and out.get("person"):
        out["directors"] = list(dict.fromkeys(
            out.get("directors", []) + [out.pop("person")]
        ))
        out.pop("person_role", None)
    if new.get("person") and new.get("person_role") == "cast" and out.get("persons"):
        new["persons"] = list(dict.fromkeys(new.get("persons", []) + [new.pop("person")]))
        new.pop("person_role", None)
    if new.get("person") and new.get("person_role") == "director" and out.get("directors"):
        new["directors"] = list(dict.fromkeys(new.get("directors", []) + [new.pop("person")]))
        new.pop("person_role", None)
    if "country" in new:
        out.pop("countries", None)
    elif "countries" in new:
        out.pop("country", None)

    for k, v in new.items():
        if k == "required_themes":
            out[k] = sorted(set(v))
        elif k in (
            "mood_genres", "genres", "exclude_genres", "exclude_themes", "exclude_collections",
            "exclude_countries", "exclude_persons", "exclude_people", "persons", "directors",
            "include_movie_ids",
        ):
            out[k] = sorted(set(out.get(k, [])) | set(v))
        elif k == "persons_all" and out.get("persons"):
            out[k] = out.get(k, True)
        elif k == "movie_query":
            out[k] = v
        else:
            out[k] = v

    if out.get("person") and out.get("exclude_people"):
        excl_norm = {norm_text(p) for p in out["exclude_people"]}
        new_excl_norm = {norm_text(p) for p in new.get("exclude_people", [])}
        if norm_text(out["person"]) in new_excl_norm:
            out.pop("person", None)
            out.pop("person_role", None)
        elif new.get("person") and norm_text(new["person"]) in excl_norm:
            out["exclude_people"] = [
                p for p in out["exclude_people"] if norm_text(p) != norm_text(new["person"])
            ]
            if not out["exclude_people"]:
                out.pop("exclude_people", None)

    required_themes = set(out.get("required_themes", []))
    excluded_themes = set(out.get("exclude_themes", []))
    required_themes -= set(new.get("exclude_themes", []))
    excluded_themes -= set(new.get("required_themes", []))
    if required_themes:
        out["required_themes"] = sorted(required_themes)
    else:
        out.pop("required_themes", None)
    if excluded_themes:
        out["exclude_themes"] = sorted(excluded_themes)
    else:
        out.pop("exclude_themes", None)

    excluded_countries = set(out.get("exclude_countries", []))
    if "country" in new:
        excluded_countries.discard(new["country"])
    if "exclude_countries" in new and out.get("country") in new["exclude_countries"]:
        out.pop("country", None)
    if excluded_countries:
        out["exclude_countries"] = sorted(excluded_countries)
    else:
        out.pop("exclude_countries", None)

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
    mood_genres = set(out.get("mood_genres", [])) - excluded
    if mood_genres:
        out["mood_genres"] = sorted(mood_genres)
    else:
        out.pop("mood_genres", None)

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


def describe(new: dict, old: dict, tr: bool, unsupported=None, rating_source=None) -> str:
    parts = []

    def ch(k):
        return new.get(k) and new.get(k) != old.get(k)

    if ch("max_cert"):
        parts.append(f"yaş sınırı en fazla {new['max_cert']}" if tr else f"age rating up to {new['max_cert']}")
    if ch("mood_genres"):
        names = ", ".join(
            GENRE_TR.get(x, x) if tr else x for x in new["mood_genres"]
        )
        parts.append(("ruh hâli türü: " if tr else "mood genre: ") + names)
    if ch("genres"):
        sep = " + " if new.get("genres_all") else ", "
        names = sep.join((GENRE_TR.get(x, x) if tr else x) for x in new["genres"])
        parts.append(("seçilen tür: " if tr else "selected genre: ") + names)
    if ch("exclude_genres"):
        parts.append(f"{_g(new['exclude_genres'], tr)} olmasın" if tr else f"no {_g(new['exclude_genres'], tr)}")
    if ch("exclude_themes"):
        labels = {
            "gore": "şiddet/kanlı sahneler" if tr else "violence/gore",
        }
        names = ", ".join(
            labels.get(theme, theme) for theme in new["exclude_themes"]
        )
        parts.append(f"şunlar olmasın: {names}" if tr else f"no: {names}")
    if ch("exclude_collections"):
        names = ", ".join(new["exclude_collections"])
        parts.append(f"şu seriler olmasın: {names}" if tr else f"exclude the {names} series")
    if ch("movie_query"):
        parts.append(f"film/seri: {new['movie_query']}" if tr else f"title/series: {new['movie_query']}")
    elif ch("include_movie_ids"):
        ids = ", ".join(str(movie_id) for movie_id in new["include_movie_ids"])
        parts.append(f"film kimlikleri: {ids}" if tr else f"movie IDs: {ids}")
    if ch("exclude_people"):
        names = ", ".join(new["exclude_people"])
        parts.append(f"{names} olmasın" if tr else f"without {names}")
    if ch("arthouse"):
        relaxed = set(new.get("arthouse_relaxed", []))
        relaxed_text = []
        if "rating" in relaxed:
            relaxed_text.append("puan sınırı gevşetildi" if tr else "rating threshold relaxed")
        if "votes" in relaxed:
            relaxed_text.append("oy aralığı genişletildi" if tr else "vote range widened")
        if "popularity" in relaxed:
            relaxed_text.append("popülerlik sınırı gevşetildi" if tr else "popularity threshold relaxed")
        if "family" in relaxed:
            relaxed_text.append("aile/animasyon filmleri dahil" if tr else "family/animation films included")
        suffix = f" ({', '.join(relaxed_text)})" if relaxed_text else ""
        parts.append(
            "niş sanat sineması (puanı en az 7, 50–5000 oy, popülerlik en fazla 50; aile/animasyon hariç)"
            if tr else
            "arthouse (rating ≥7, 50–5000 votes, popularity ≤50; no family or animation)"
        )
        if suffix:
            parts[-1] += suffix
    if ch("required_themes"):
        names = {
            "yilbasi": "yılbaşı / Noel",
            "halloween": "Cadılar Bayramı",
            "gore": "şiddet/kanlı sahneler",
            "superkahraman": "süperkahraman",
        } if tr else {
            "yilbasi": "Christmas / New Year's",
            "halloween": "Halloween",
            "gore": "violence/gore",
            "superkahraman": "superhero",
        }
        themes = ", ".join(names.get(theme, theme) for theme in new["required_themes"])
        parts.append(f"{themes} teması olsun" if tr else f"theme: {themes}")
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
        val = float(new["min_rating"])
        base = round(val - 1e-6, 4)
        is_strict = abs(val - (base + 1e-6)) < 1e-9 and abs(base - round(base, 2)) < 1e-9
        num = f"{base:g}" if is_strict else f"{val:g}"
        if is_strict:
            parts.append(f"puanı {num} üstü" if tr else f"rating above {num}")
        else:
            parts.append(f"puanı en az {num}" if tr else f"rating at least {num}")
    if rating_source == "tmdb" and new.get("min_rating") is not None:
        value = new["min_rating"]
        parts.append(f"TMDB puanı en az {value}" if tr else f"minimum TMDB rating {value}")
    if "imdb_rating" in (unsupported or []):
        parts.append(
            "IMDb puanına göre filtreleme desteklenmiyor; mevcut minimum puan filtresi TMDB puanını kullanıyor"
            if tr else "IMDb rating filtering is not supported; the available minimum rating filter uses TMDB ratings"
        )
    if ch("country") or ch("countries"):
        selected = new.get("countries") or [new["country"]]
        names = ", ".join(rec.country_name(country, tr) for country in selected)
        parts.append(("ülke: " if tr else "country: ") + names)
    if ch("exclude_countries"):
        names = ", ".join(rec.country_name(country, tr) for country in new["exclude_countries"])
        parts.append(f"{names} filmleri olmasın" if tr else f"exclude films from {names}")
    if ch("persons"):
        names = (" ve " if tr and new.get("persons_all", True) else
                 " veya " if tr else " and " if new.get("persons_all", True) else " or ")
        parts.append(("oyuncular: " if tr else "actors: ") + names.join(new["persons"]))
    elif ch("person"):
        parts.append(f"{new['person']} ile" if tr else f"with {new['person']}")
    if ch("exclude_persons") and (not ch("exclude_people") or new.get("exclude_persons") != new.get("exclude_people")):
        names = ", ".join(new["exclude_persons"])
        parts.append(f"{names} olmasın" if tr else f"without {names}")
    if ch("directors"):
        names = ", ".join(new["directors"])
        parts.append(("yönetmenler: " if tr else "directors: ") + names)
    if ch("watch_providers"):
        ids = ", ".join(str(provider_id) for provider_id in new["watch_providers"])
        parts.append(("platform kimlikleri: " if tr else "platform IDs: ") + ids)
    if ch("companies"):
        ids = ", ".join(str(company_id) for company_id in new["companies"])
        parts.append(("stüdyo kimlikleri: " if tr else "studio IDs: ") + ids)
    return (GOT_IT[1 if tr else 0] + ", ".join(parts) + ".") if parts else ""


def conflict_note(filters: dict, tr: bool) -> str:
    genres = {genre.lower() for genre in filters.get("genres", [])}
    expected = {
        rec.THEME_GENRE[theme]
        for theme in filters.get("required_themes", [])
        if theme in rec.THEME_GENRE
    }
    conflicts = sorted(genre for genre in expected if genre.lower() not in genres)
    if not genres or not conflicts:
        return ""
    names = _g(conflicts, tr)
    return (
        f"Bu temayla genellikle {names} türü ilişkilidir."
        if tr else f"This theme is commonly associated with {names}."
    )


# ---------- conversation state ----------
def new_state(flow: str) -> dict:
    return {"flow": flow, "slot": "", "asked": [], "filters": {}, "moods": [], "said": [],
            "archetype": "", "seen": [], "skipped": [], "loved_matched": False,
            "unsupported": [], "rating_source": None, "intent_checked": False,
            "loved_title": "", "loved_genres": [], "loved_keywords": [],
            "why_chips": [], "why_primary": None, "why_selected": ""}


def _ensure_state(state: dict, flow: str) -> dict:
    if not isinstance(state, dict):
        return new_state(flow)
    for key, default in new_state(flow).items():
        if key not in state or not isinstance(state[key], type(default)):
            state[key] = default.copy() if isinstance(default, (dict, list)) else default
    return state


def ui_slots(ui: dict) -> set[str]:
    s = set()
    if ui.get("max_cert"):
        s.add("age")
    if ui.get("genres") or ui.get("exclude_genres"):
        s.add("genre")
    if ui.get("min_year") or ui.get("max_year"):
        s.add("era")
    if ui.get("country") or ui.get("countries") or ui.get("exclude_countries"):
        s.add("country")
    if ui.get("person") or ui.get("persons") or ui.get("directors"):
        s.add("person")
    if ui.get("exclude_persons"):
        s.add("person")
    if (ui.get("min_rating") or ui.get("max_runtime")
            or ui.get("exclude_themes") or ui.get("required_themes")
            or ui.get("exclude_collections") or ui.get("exclude_people")):
        s.add("extra")
    return s


def chips_for(slot: str, tr: bool) -> list[dict]:
    out = [{"id": c[0], "label": c[2] if tr else c[1]} for c in CHIPS.get(slot, [])]
    s = SKIP.get(slot, SKIP["_"])
    return out + [{"id": "skip", "label": s[1] if tr else s[0]}]


def _why_options(profile: dict, tr: bool) -> tuple[list[dict], dict | None]:
    tokens = norm_text(" ".join(
        [*profile.get("genres", []), *profile.get("keywords", [])]
    ))
    if "action" in tokens or any(term in tokens for term in ("superhero", "martial arts", "fight")):
        rows = [
            ("action-scenes", "💥 Action scenes", "💥 Aksiyon sahneleri", "action scenes, stunts, and fight choreography"),
            ("hero-charisma", "🦸 The hero's charisma", "🦸 Kahramanın karizması", "a charismatic hero and memorable lead performance"),
            ("humor", "😄 The humour", "😄 Mizah", "witty humour"),
            ("visual-effects", "✨ Visual effects", "✨ Görsel efektler", "visual effects and cinematography"),
            ("technology", "🤖 Technology", "🤖 Teknoloji", "technology and futuristic ideas"),
        ]
    elif "drama" in tokens or "romance" in tokens:
        rows = [
            ("feel", "💗 The emotions", "💗 Duygular", "emotional, moving performances"),
            ("chars", "🧑‍🤝‍🧑 The characters", "🧑‍🤝‍🧑 Karakterler", "memorable characters"),
            ("relationships", "💕 The relationships", "💕 İlişkiler", "relationships and emotional connection"),
            ("atmo", "🌫️ The atmosphere", "🌫️ Atmosfer", "a strong atmosphere and mood"),
        ]
    elif "science fiction" in tokens or "fantasy" in tokens:
        rows = [
            ("world", "🌌 The imagined world", "🌌 Hayalî dünya", "an imaginative world and world-building"),
            ("visual-effects", "✨ Visuals", "✨ Görsellik", "visual effects and cinematography"),
            ("technology", "🤖 Technology", "🤖 Teknoloji", "technology and big ideas"),
            ("chars", "🧑‍🤝‍🧑 The characters", "🧑‍🤝‍🧑 Karakterler", "memorable characters"),
        ]
    elif "comedy" in tokens:
        rows = [
            ("humor", "😄 The humour", "😄 Mizah", "witty humour and comic timing"),
            ("chars", "🧑‍🤝‍🧑 The characters", "🧑‍🤝‍🧑 Karakterler", "memorable characters"),
            ("atmo", "🌤️ The tone", "🌤️ Tonu", "a light, warm atmosphere"),
            ("twist", "🌀 The story", "🌀 Hikâyesi", "clever storytelling"),
        ]
    else:
        rows = [
            (item[0], item[1], item[2], item[3])
            for item in CHIPS["why"] if item[0] not in {"why_any", "why_choose"}
        ]

    options = [
        {"id": f"why:{key}", "label": tr_label if tr else en_label, "taste": taste}
        for key, en_label, tr_label, taste in rows
    ]
    primary = options[0] if options else None
    special = [
        chip for chip in chips_for("why", tr)
        if chip["id"] in {"why_any", "why_choose", "skip"}
    ]
    return options + special, primary


def _chips_for_state(st: dict, slot: str, tr: bool) -> list[dict]:
    if slot == "why" and st.get("why_chips"):
        return st["why_chips"]
    return chips_for(slot, tr)


def _person_request(text: str, genre_names: list[str] | None = None) -> tuple[str, str | None] | None:
    positive = ", ".join(
        c for c in _split_clauses(norm_text(_strip_viewing_context(text)))
        if not _clause_is_negative(c)
    ).strip()
    if not positive:
        return None
    n = positive
    patterns = [
        (r"(?:icinde\s+)?(?P<name>.+?)\s+(?:oldugu|olan)\b", "cast"),
        (r"(?P<name>.+?)(?:'?(?:li|lu|la|le))\s+(?:film\w*|movie\w*|oner\w*)", "cast"),
        (r"(?P<name>.+?)\s+(?:oyna\w*|oynad\w*|rol\s+ald\w*)(?:\s+filmler\w*)?", "cast"),
        (r"(?P<name>.+?)\s+(?:yonettigi|directed)(?:\s+filmler\w*)?", "director"),
        (r"(?:icinde\s+)?(?P<name>.+?)\s+(?:olsun(?:\s+icinde)?|oynasin|bulunsun|yer\s+alsin)\b", "cast"),
        (r"(?P<name>.+?)\s+(?:yonetsin)\b", "director"),
        (r"(?:movies?|films?)\s+(?:starring|with|featuring)\s+(?P<name>.+)$", "cast"),
        (r"\b(?:starring|featuring)\s+(?P<name>[a-z][a-z'’.-]+(?:\s+[a-z][a-z'’.-]+){1,3})\b", "cast"),
        (r"\b(?:directed\s+by)\s+(?P<name>[a-z][a-z'’.-]+(?:\s+[a-z][a-z'’.-]+){1,3})\b", "director"),
        (r"(?P<name>.+?)['’](?:s|in|nin|nun)\s+filmleri?\b", None),
        (r"(?P<name>.+?)\s+filmleri?\s*[.!?]*$", None),
        (r"(?P<name>.+?)(?:['’]s)?\s+(?:movies?|films?)\s*$", None),
    ]
    match = next(
        ((found, role) for pattern, role in patterns
         if (found := re.search(pattern, n))),
        None,
    )
    if not match:
        return None

    name, role = match[0].group("name"), match[1]
    name = name.rsplit(",", 1)[-1]
    name = re.sub(r"['’](?:s|in|nin|nun)$", "", name)
    if re.search(r"\b(?:oldugu|olan)\b", n):
        name = re.sub(r"(?<=[a-z])(?:in|un)$", "", name)
    name = re.sub(
        r"^(?:(?:bana|ben|i\s+want(?:\s+to\s+(?:see|watch))?|"
        r"(?:can\s+you\s+)?(?:recommend|suggest|find)(?:\s+me)?|"
        r"im\s+looking\s+for|looking\s+for|show\s+me|find|please|"
        r"icinde|actor|actress|oyuncu)\s+)+",
        "",
        name,
    ).strip(" \t\r\n'’.,!?")
    for word in sorted(GENRE_WORDS, key=len, reverse=True):
        name = re.sub(_genre_pattern(word), " ", name)
    for word in COUNTRY_WORDS:
        name = re.sub(rf"\b{re.escape(word)}\b", " ", name)
    name = re.sub(r"^(?:(?:and|ve|with|ile|starring|featuring)\s+)+", "", name)
    name = re.sub(r"\s+", " ", name).strip()
    if not name or _is_skip(name):
        return None
    if any(re.search(rx, name) for rx in MOODS.values()):
        return None
    if any(re.search(urx, name) for urx, _ in rec.THEMES.values()):
        return None
    if genre_names and name in {norm_text(g) for g in genre_names}:
        return None
    if role is None or "olsun" in n or "bulunsun" in n or "oynasin" in n or "yer alsin" in n:
        words = name.split()
        if (
            len(words) < 2
            or len(words) > 4
            or any(word.isdigit() or word in {
                "after", "before", "cikan", "from", "sonra", "once",
                "yil", "yildan", "yilindan", "funny", "komik", "guzel",
                "kisa", "yeni", "eski", "film", "films", "movie", "movies",
                "temali", "yas", "aile", "family", "short", "dark",
                "bir", "sey", "bisey", "havada", "modda", "tarzda", "tatta",
                "turde", "yapim", "gerilimli", "korkunc", "eglenceli",
                "surukleyici", "duygusal", "huzunlu", "neseli",
                "something", "anything", "nothing", "thing", "vibe",
                "mood", "feel", "feeling", "kind", "type", "sort", "story",
            } for word in words)
        ):
            return None
    return (name, role) if name else None


def _movie_request(text: str, people: list[str]) -> str:
    normalized = norm_text(_strip_viewing_context(text))
    if not re.search(r"\b(?:oner\w*|tavsiye|recommend\w*|suggest\w*)\b", normalized):
        return ""
    query = normalized
    for person in sorted(set(people), key=len, reverse=True):
        query = re.sub(
            rf"(?<![a-z0-9]){re.escape(norm_text(person))}"
            rf"(?:['’]?(?:nin|nun|in|un|yi|yu|ya|ye|da|de|ta|te|dan|den|tan|ten|la|le|yla|yle))?"
            rf"(?![a-z0-9])",
            " ",
            query,
        )
    for genre in sorted(GENRE_WORDS, key=len, reverse=True):
        query = re.sub(_genre_pattern(genre), " ", query)
    for mood_pattern in MOODS.values():
        query = re.sub(mood_pattern, " ", query)
    for theme_pattern, _ in rec.THEMES.values():
        query = re.sub(theme_pattern, " ", query)
    removable = {
        "a", "an", "the", "some", "any", "bana", "ben", "icinde", "olan", "oldugu", "bir", "film", "filmi", "filmler",
        "filmleri", "movie", "movies", "dizi", "dizisi", "series", "seri", "serisi",
        "oner", "onerin", "onerir", "onerir misin", "tavsiye", "recommend", "suggest",
        "please", "me", "i", "want", "to", "watch", "with", "featuring", "starring",
        "oyunculu", "oynayan", "oynadigi", "olan", "olsun", "bulunsun",
        "arthouse", "sanat", "sinemasi", "nis", "festival", "odullu",
        "letterbox", "letterboxd", "da", "cinephile", "sinefil",
        "superkahraman", "superhero", "super", "kahraman", "yilbasi", "christmas", "halloween",
        "entelektuel", "gosterecek", "gostersin", "beni", "havali",
        "yabanci", "turk", "turkiye", "olmasin", "misin", "filmlerini",
        "komik", "romantik", "gerilimli",
        "korkunc", "duygusal", "nostaljik", "rahatlatan", "sacma", "eglenceli",
        "funny", "scary", "thrilling", "emotional", "cozy", "feelgood", "light",
        "aksam", "izleyecegiz", "izleyecegim", "izlemek", "izleyeceksin",
        "arkadasimla", "arkadasim", "ailece", "ailemle",
    }
    words = re.findall(r"[a-z0-9-]+", query)
    words = [word for word in words if word not in removable]
    if not words or len(words) > 5 or all(
        word in GENRE_WORDS
        or word in {"romantik", "romantic", "komik", "funny", "korkunc", "gerilimli", "duygusal"}
        for word in words
    ):
        return ""
    return " ".join(words).strip()


def _resolve_person(query: str) -> tuple[str | None, str | None]:
    candidates = rec.search_person(query, 8)
    if not candidates:
        try:
            local_match = rec.local_person_match(query)
        except Exception:  # noqa: BLE001
            local_match = None
        if local_match:
            return local_match, None
    normalized_query = norm_text(query).strip()
    exact = next((name for name in candidates if norm_text(name) == normalized_query), None)
    if exact:
        return exact, None

    partial = [name for name in candidates if normalized_query in norm_text(name)]
    if len(partial) == 1:
        return partial[0], None

    candidate_keys = {norm_text(name): name for name in candidates}
    close = difflib.get_close_matches(
        normalized_query, list(candidate_keys), n=1, cutoff=0.76
    )
    return (None, candidate_keys[close[0]]) if close else (None, None)


def _add_mood(
    st: dict,
    mood_id: str,
    set_archetype: bool = True,
    add_genre: bool = False,
) -> None:
    if mood_id in MOOD_TASTE and MOOD_TASTE[mood_id] not in st["moods"]:
        st["moods"].append(MOOD_TASTE[mood_id])

    genre = MOOD_GENRES.get(mood_id)
    if add_genre and genre and genre not in st["filters"].get("exclude_genres", []):
        st["filters"] = merge(st["filters"], {"mood_genres": [genre]})

    if set_archetype and mood_id in MOOD_ARCH:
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


SKIP_RESPONSES = {
    "bilmiyorum", "yok", "fark etmez", "sen sec", "aklima gelmiyor", "onemli degil",
    "tercihim yok", "tercih yok", "herhangi biri", "kim olursa",
    "i dont know", "dont know", "none", "doesnt matter", "it doesnt matter", "does not matter",
    "you choose", "no preference", "no specific", "no particular", "anyone", "any actor",
    "any director", "skip",
}


def _is_skip(text: str) -> bool:
    normalized = norm_text(text).casefold()
    normalized = re.sub(r"(?<=\w)['’](?=\w)", "", normalized)
    normalized = re.sub(r"[^a-z0-9]+", " ", normalized).strip()
    if normalized in SKIP_RESPONSES:
        return True
    return bool(re.search(
        r"\b(?:oyuncu\w*|yonetmen\w*|actor\w*|actress\w*|director\w*|tur\w*|genre\w*|yas\w*|age|ulke\w*|country|donem\w*|yil\w*|era)\b.*"
        r"\b(?:tercihim yok|tercih yok|fark etmez|onemli degil|no preference|doesnt matter|does not matter)\b",
        normalized,
    ))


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


def absorb(
    st: dict,
    text: str,
    chip_id: str,
    genres: list[str],
    refine: bool,
    parsed_message: dict | None = None,
    tr: bool = False,
) -> bool:
    """Apply a chip or typed text to the state. Returns True if something was understood."""
    slot = st["slot"]
    found = False
    mood_given = False
    slot_satisfied = False
    st.setdefault("skipped", [])
    st.setdefault("loved_matched", False)
    st["unsupported"] = []
    st["rating_source"] = None

    if chip_id == "skip":
        if slot == "person":
            st["filters"].pop("person", None)
            st["filters"].pop("persons", None)
            st["filters"].pop("persons_all", None)
            st["filters"].pop("person_role", None)
        _mark_skipped(st, slot)
        return True

    parsed = parsed_message or (parse_text(text, genres) if (text and not chip_id) else None)
    if (
        parsed is not None
        and _is_skip(text)
        and not parsed["filters"]
        and not parsed["clear"]
        and not parsed["moods"]
    ):
        if slot == "person":
            st["filters"].pop("person", None)
            st["filters"].pop("person_role", None)
        _mark_skipped(st, slot)
        return True

    slot_answered = False
    if chip_id:
        chip = next((c for c in CHIPS.get(slot, []) + CHIPS["refine"] if c[0] == chip_id), None)
        dynamic_option = next(
            (option for option in st.get("why_chips", []) if option["id"] == chip_id),
            None,
        )
        if chip is None and dynamic_option:
            chip = (chip_id, dynamic_option["label"], dynamic_option["label"], dynamic_option.get("taste", ""), {})
        if chip:
            slot_satisfied = True
            if chip_id in MOOD_TASTE:
                _add_mood(st, chip_id, set_archetype=False, add_genre=True)
            elif chip_id == "why_any":
                st["why_selected"] = "any"
            elif chip_id == "why_choose":
                primary = st.get("why_primary")
                if primary and primary.get("taste"):
                    st["moods"].append(primary["taste"])
                    st["why_selected"] = primary.get("label", "")
                    if primary.get("label"):
                        st["said"].append(primary["label"])
                else:
                    fallback = next(
                        (option for option in CHIPS["why"] if option[3]),
                        None,
                    )
                    if fallback:
                        st["moods"].append(fallback[3])
                        st["why_selected"] = fallback[2] if tr else fallback[1]
            elif chip[3]:
                st["moods"].append(chip[3])
                st["why_selected"] = (
                    dynamic_option["label"] if dynamic_option
                    else (chip[2] if tr else chip[1])
                )
            st["filters"] = merge(st["filters"], chip[4])
            if chip_id in MOOD_ARCH and not st["archetype"]:
                st["archetype"] = MOOD_ARCH[chip_id]
            found = True
            slot_answered = True
            if text:
                st["said"].append(re.sub(r"^[^\w]+", "", text))
    elif text:
        n = norm_text(text)
        parsed = parsed or parse_text(text, genres)
        slot_satisfied = slot in parsed["hits"]
        slot_answered = slot_satisfied
        st["unsupported"] = parsed["unsupported"]
        st["rating_source"] = parsed["rating_source"]
        person_requests = [
            (name, "cast")
            for name in parsed["filters"].get("persons", [])
        ] + [
            (name, "director")
            for name in parsed["filters"].get("directors", [])
        ]
        if parsed["filters"].get("person"):
            person_requests.append((
                parsed["filters"]["person"],
                parsed["filters"].get("person_role"),
            ))
        if not person_requests:
            request = _person_request(text, genres)
            person_requests = [request] if request else []
        mentioned_people = [
            name for name, _ in person_requests
        ] + parsed["filters"].get("persons", []) + parsed["filters"].get("directors", [])
        movie_query = _movie_request(text, mentioned_people)
        if movie_query and not parsed["filters"].get("movie_query"):
            lookup_failed = False
            try:
                movie_ids = rec.resolve_movie_request(movie_query)
            except rec.CollectionLookupError as err:
                logger.warning("Could not resolve requested movie or series %r: %s", movie_query, err)
                movie_ids = ()
                lookup_failed = True
            if movie_ids:
                parsed["filters"]["movie_query"] = movie_query
                parsed["filters"]["include_movie_ids"] = list(movie_ids)
            elif lookup_failed or rec.web_status() != "ok":
                parsed["unverified_movie_title"] = movie_query
                parsed["hits"].add("extra")
            else:
                parsed["ignored_movie_title"] = movie_query
                parsed["hits"].add("extra")
        if not person_requests and slot == "person" and not refine and len(text) >= 3 and not _clause_is_negative(n):
            person_requests = [(text, None)]
        if slot == "loved" and not refine:
            hit = next((
                title for title in rec.titles_search(text, 3)
                if norm_text(title["title"]) == n
                or norm_text(title["title"]).startswith(n)
            ), None)
            profile = rec.favorite_movie_profile(
                text, str(hit["id"]) if hit else ""
            )
            if not profile and not hit:
                return False
            if not profile:
                profile = {
                    **hit,
                    "genres": [],
                    "keywords": [],
                    "overview": rec.film_blurb(hit["id"]),
                }
            slot_satisfied = slot == "loved"
            st["loved_matched"] = True
            slot_answered = True
            if profile["id"] not in st["seen"]:
                st["seen"].append(profile["id"])
            st["loved_title"] = profile.get("title") or text
            st["loved_genres"] = profile.get("genres", [])
            st["loved_keywords"] = profile.get("keywords", [])
            st["why_chips"], st["why_primary"] = _why_options(profile, tr)
            details = []
            if profile.get("year"):
                details.append(str(profile["year"]))
            if profile.get("genres"):
                details.append("genres: " + ", ".join(profile["genres"]))
            if profile.get("keywords"):
                details.append("keywords: " + ", ".join(profile["keywords"][:8]))
            overview = profile.get("overview")
            if overview:
                details.append(rec.first_sentences(overview, 1))
            taste = f"films like {st['loved_title']}"
            if details:
                taste += " (" + "; ".join(details) + ")"
            if taste not in st["moods"]:
                st["moods"].append(taste)
            found = True
        else:
            previous_themes = set(st["filters"].get("required_themes", []))
            requested_themes = set(parsed["filters"].get("required_themes", []))
            if requested_themes:
                replaced_themes = previous_themes - requested_themes
            else:
                replaced_themes = previous_themes & set(parsed["filters"].get("exclude_themes", []))
            if replaced_themes:
                replaced_patterns = [
                    rec.THEMES[theme][0] for theme in replaced_themes if theme in rec.THEMES
                ]
                for key in ("moods", "said"):
                    st[key] = [
                        item for item in st[key]
                        if not any(re.search(pattern, norm_text(item)) for pattern in replaced_patterns)
                    ]
            for k in parsed["clear"]:
                st["filters"].pop(k, None)
            constrained = bool(parsed["filters"] or parsed["clear"] or parsed["invalid"] or parsed["unsupported"])
            person_pending = False
            if person_requests:
                requested_people = [
                    {"query": query, "role": role or "cast"}
                    for query, role in person_requests
                ]
                persons_all = parsed["filters"].get("persons_all", True)
                parsed["filters"].pop("person", None)
                parsed["filters"].pop("persons", None)
                parsed["filters"].pop("directors", None)
                parsed["filters"].pop("persons_all", None)
                parsed["filters"].pop("person_role", None)
                if len(person_requests) == 1:
                    query, role = person_requests[0]
                    person, suggestion = _resolve_person(query)
                    if person:
                        resolved_role = role or rec.person_role(person) or "cast"
                        if parsed.get("structured"):
                            if resolved_role == "director":
                                parsed["filters"]["directors"] = [person]
                            else:
                                parsed["filters"]["persons"] = [person]
                                parsed["filters"]["persons_all"] = persons_all
                                parsed["filters"]["person_role"] = "cast"
                        else:
                            parsed["filters"]["person"] = person
                            parsed["filters"]["person_role"] = resolved_role
                    else:
                        st["pending_person"] = {
                            "kind": "confirm" if suggestion else "not_found",
                            "query": query,
                            "suggestion": suggestion,
                            "role": role or "cast",
                            "refine": refine,
                        }
                        person_pending = True
                else:
                    resolved = {}
                    unresolved = []
                    suggestions = {}
                    for query, role in person_requests:
                        role = role or "cast"
                        key = f"{role}:{norm_text(query)}"
                        person, suggestion = _resolve_person(query)
                        if person:
                            resolved[key] = person
                            continue
                        unresolved.append({"query": query, "role": role})
                        suggestions[key] = suggestion
                    if unresolved:
                        current = unresolved.pop(0)
                        current_key = f"{current['role']}:{norm_text(current['query'])}"
                        st["pending_person"] = {
                            "multi": True,
                            "kind": "confirm" if suggestions[current_key] else "not_found",
                            "query": current["query"],
                            "suggestion": suggestions[current_key],
                            "role": current["role"],
                            "refine": refine,
                            "requested": requested_people,
                            "resolved": resolved,
                            "remaining": unresolved,
                            "suggestions": suggestions,
                            "persons_all": persons_all,
                        }
                        person_pending = True
                    else:
                        actors = [
                            resolved[f"cast:{norm_text(item['query'])}"]
                            for item in requested_people if item["role"] == "cast"
                        ]
                        directors = [
                            resolved[f"director:{norm_text(item['query'])}"]
                            for item in requested_people if item["role"] == "director"
                        ]
                        if actors:
                            parsed["filters"]["persons"] = actors
                            parsed["filters"]["persons_all"] = persons_all
                            parsed["filters"]["person_role"] = "cast"
                        if directors:
                            parsed["filters"]["directors"] = directors
            age_answered = False
            if slot == "age" and not refine and "min_rating" not in parsed["filters"]:
                a = _age_from(n)
                if a is not None:
                    if a < 17:
                        st["filters"] = merge(st["filters"], {"max_cert": "PG-13" if a >= 12 else "PG"})
                    found = True
                    age_answered = True
                    parsed["hits"].add("age")
            st["filters"] = merge(st["filters"], parsed["filters"])

            # Remove mood preferences that conflict with excluded genres.
            excluded_genres = set(st["filters"].get("exclude_genres", []))
            for mid, genre in MOOD_GENRES.items():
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
                mood_genre = MOOD_GENRES.get(mid)
                _add_mood(
                    st,
                    mid,
                    add_genre=slot == "mood"
                    and mood_genre not in parsed["filters"].get("genres", []),
                )
                mood_given = True
            if parsed["hits"] or parsed["filters"] or parsed["clear"] or parsed["unsupported"]:
                found = True

            for key in parsed["filters"].get("required_themes", []):
                taste = rec.THEME_TASTE.get(key)
                if taste and taste not in st["moods"]:
                    st["moods"].append(taste)
            if parsed["filters"].get("arthouse"):
                taste = "high-rated niche arthouse, festival and auteur cinema"
                if taste not in st["moods"]:
                    st["moods"].append(taste)

            mood_text = "" if person_pending or parsed.get("defer_mood") else _strip_viewing_context(text)
            if (
                parsed["filters"].get("exclude_genres")
                or parsed["filters"].get("exclude_countries")
                or parsed["filters"].get("exclude_people")
                or parsed["filters"].get("exclude_persons")
                or parsed["filters"].get("exclude_collections")
            ):
                if parsed["filters"].get("exclude_genres") or parsed["filters"].get("exclude_countries"):
                    mood_text = ""
                else:
                    pos_parts = [c for c in _split_clauses(text) if not _clause_is_negative(norm_text(c))]
                    mood_text = " ".join(pos_parts).strip()
            elif parsed["filters"].get("exclude_themes"):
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
                if slot in ("mood", "extra", "why") or not slot:
                    slot_satisfied = True
                    slot_answered = True
                if not slot:
                    mood_given = True
            if parsed.get("defer_mood"):
                found = True
            for h in parsed["hits"]:
                if h not in st["asked"]:
                    st["asked"].append(h)
            if age_answered or (slot and slot in parsed["hits"]):
                slot_answered = True
        if found:
            cleaned = re.sub(r"^[^\w]+", "", text)
            if cleaned and not parsed["clear"]:
                st["said"].append(cleaned)
    if found and slot and (slot_satisfied or slot_answered) and slot not in st["asked"]:
        st["asked"].append(slot)
    if mood_given and "mood" not in st["asked"]:
        st["asked"].append("mood")
    return found


def respond(st: dict, tr: bool, ready: bool, ack: str, ui: dict, chips: list | None = None, reply: str | None = None) -> dict:
    i = 1 if tr else 0
    covered = ui_slots({**st.get("filters", {}), **ui})
    nxt = None
    if not ready and chips is None:
        slots = FLOWS[st["flow"]]
        if st["flow"] == "undecided" and not st.get("loved_matched"):
            slots = [s for s in slots if s != "why"]
        nxt = next((s for s in slots if s not in st["asked"] and s not in covered), None)
        ready = nxt is None
    prefix = (ack + "\n\n") if ack else ""
    if ready:
        st["slot"] = ""
        chips = chips_for("refine", tr)[:-1]
        text = prefix + READY[i]
    elif nxt:
        st["slot"] = nxt
        if nxt == "why" and (st.get("loved_genres") or st.get("loved_keywords")):
            st["why_chips"], st["why_primary"] = _why_options({
                "genres": st.get("loved_genres", []),
                "keywords": st.get("loved_keywords", []),
            }, tr)
        chips = _chips_for_state(st, nxt, tr)
        text = prefix + Q[nxt][i]
    else:  # clarify or retry
        text = reply or ""
    return {
        "reply": text, "chips": chips or [], "ready": ready, "state": st,
        "taste": " ".join(st["moods"]).strip() or "a well-loved, crowd-pleasing film",
        "said": " ; ".join(st["said"])[-300:], "filters": st["filters"],
        "archetype": st["archetype"], "exclude_ids": st["seen"],
    }


def _person_prompt(st: dict, tr: bool, ui: dict, retry: bool = False) -> dict:
    pending = st["pending_person"]
    if tr:
        role = "yönetmen" if pending["role"] == "director" else "oyuncu"
    else:
        role = "director" if pending["role"] == "director" else "actor"
    if pending["kind"] == "confirm":
        name = pending["suggestion"]
        reply = f"{name} mı demek istedin?" if tr else f"Did you mean {name}?"
        chips = [
            {"id": "person:confirm", "label": "Evet" if tr else "Yes"},
            {"id": "person:retry", "label": "Başka isim" if tr else "Another name"},
        ]
    elif retry:
        reply = (
            f"Başka bir {role} adı yaz." if tr
            else f"Type another {role} name."
        )
        chips = [{"id": "person:skip", "label": "Geç" if tr else "Skip"}]
    else:
        query = pending["query"]
        reply = (
            f"Bu isimde bir {role} bulamadım: '{query}'. Yeni bir isim yaz."
            if tr else
            f"I couldn't find a {role} named '{query}'. Could you check the spelling and try another name?"
        )
        chips = [{"id": "person:skip", "label": "Geç" if tr else "Skip"}]
    return respond(st, tr, False, "", ui, chips=chips, reply=reply)


def _advance_multi_person(
    st: dict, pending: dict, person: str, tr: bool, ui: dict
) -> dict:
    current_key = f"{pending['role']}:{norm_text(pending['query'])}"
    pending["resolved"][current_key] = person
    if pending["remaining"]:
        next_person = pending["remaining"].pop(0)
        next_query = next_person["query"]
        next_role = next_person.get("role", "cast")
        next_key = f"{next_role}:{norm_text(next_query)}"
        pending.update({
            "kind": "confirm" if pending["suggestions"].get(next_key) else "not_found",
            "query": next_query,
            "suggestion": pending["suggestions"].get(next_key),
            "role": next_role,
        })
        return _person_prompt(st, tr, ui)

    requested = [
        item if isinstance(item, dict) else {"query": item, "role": "cast"}
        for item in pending["requested"]
    ]
    actors = [
        pending["resolved"].get(
            f"cast:{norm_text(item['query'])}",
            pending["resolved"].get(norm_text(item["query"])),
        )
        for item in requested if item.get("role", "cast") == "cast"
    ]
    directors = [
        pending["resolved"].get(
            f"director:{norm_text(item['query'])}",
            pending["resolved"].get(norm_text(item["query"])),
        )
        for item in requested if item.get("role") == "director"
    ]
    st["filters"].pop("person", None)
    if actors:
        st["filters"]["persons"] = sorted(set(st["filters"].get("persons", []) + actors))
        st["filters"]["persons_all"] = pending["persons_all"]
        st["filters"]["person_role"] = "cast"
    if directors:
        st["filters"]["directors"] = sorted(set(st["filters"].get("directors", []) + directors))
    st.pop("pending_person", None)
    st["said"].extend(actors + directors)
    if "person" not in st["asked"]:
        st["asked"].append("person")
    return respond(st, tr, pending["refine"], "", ui)


def _handle_pending_person(
    st: dict, text: str, chip_id: str, tr: bool, ui: dict
) -> dict | None:
    pending = st.get("pending_person")
    if not pending or not (text or chip_id):
        return None

    normalized = norm_text(text).strip()
    yes = normalized in {"evet", "dogru", "aynen", "yes", "yeah", "correct"}
    no = normalized in {"hayir", "degil", "no", "nope"}
    if chip_id in {"person:skip", "skip"} or (
        pending["kind"] != "confirm" and text and not chip_id and _is_skip(text)
    ):
        st.pop("pending_person", None)
        _mark_skipped(st, "person")
        return respond(st, tr, False, "", ui)
    if pending.get("multi"):
        if pending["kind"] == "confirm" and (chip_id == "person:confirm" or yes):
            return _advance_multi_person(st, pending, pending["suggestion"], tr, ui)
        if pending["kind"] == "confirm" and (chip_id == "person:retry" or no):
            pending.update({"kind": "not_found", "query": "", "suggestion": None})
            return _person_prompt(st, tr, ui, retry=True)
        query = text.strip()
        person, suggestion = _resolve_person(query)
        if person:
            return _advance_multi_person(st, pending, person, tr, ui)
        pending.update({
            "kind": "confirm" if suggestion else "not_found",
            "query": query,
            "suggestion": suggestion,
        })
        return _person_prompt(st, tr, ui)
    if pending["kind"] == "confirm" and (chip_id == "person:confirm" or yes):
        person = pending["suggestion"]
        st["filters"]["person"] = person
        st["filters"]["person_role"] = pending["role"]
        st.pop("pending_person", None)
        st["said"].append(person)
        if "person" not in st["asked"]:
            st["asked"].append("person")
        return respond(st, tr, pending["refine"], "", ui)
    if pending["kind"] == "confirm" and (chip_id == "person:retry" or no):
        pending.update({"kind": "not_found", "query": "", "suggestion": None})
        return _person_prompt(st, tr, ui, retry=True)

    request = _person_request(text) if text else None
    query, role = request if request else (text, pending["role"])
    person, suggestion = _resolve_person(query)
    if person:
        st["filters"]["person"] = person
        st["filters"]["person_role"] = role or pending["role"]
        st.pop("pending_person", None)
        st["said"].append(person)
        if "person" not in st["asked"]:
            st["asked"].append("person")
        return respond(st, tr, pending["refine"], "", ui)

    pending.update({
        "kind": "confirm" if suggestion else "not_found",
        "query": query,
        "suggestion": suggestion,
        "role": role or pending["role"],
    })
    return _person_prompt(st, tr, ui)


def _is_greeting(text: str) -> bool:
    normalized = norm_text(text).strip()
    normalized = re.sub(r"[,.!?]+", " ", normalized)
    normalized = re.sub(r"\s+", " ", normalized).strip()
    return bool(re.fullmatch(
        r"(?:selam(?:un aleykum)?|merhaba|hey|hi|hello|naber|ne haber|"
        r"nasilsin|nasil gidiyor|naptin|ne yapiyorsun|what'?s up|"
        r"how are you|how'?s it going|good morning|good evening)"
        r"(?:\s+[\w]+){0,3}",
        normalized,
    ))


def _first_message_intent(
    text: str,
    genres: list[str],
    slot: str,
    has_ui_filters: bool,
    parsed: dict | None = None,
) -> str:
    normalized = norm_text(text)
    if _is_greeting(text):
        return "greeting"
    if re.search(
        r"\b(films?|movies?|diziler?|series|tv\s+shows?|watch|watching|"
        r"izle\w*|oner\w*|tavsiye|recommend\w*)\b",
        normalized,
    ) or _person_request(text) or _bare_person_name(text):
        return "film"
    if _is_skip(text) or slot in {"loved", "why"}:
        return "film"

    parsed = parsed or parse_text(text, genres)
    is_question = "?" in text or bool(re.search(
        r"\b(what|who|why|where|when|how|ne|kim|neden|niye|neresi|nerede|nasil)\b",
        normalized,
    ))
    movie_filters = {
        "genres", "exclude_genres", "required_themes", "exclude_themes",
        "genres", "exclude_genres", "required_themes", "exclude_themes",
        "exclude_collections", "exclude_people", "exclude_persons", "arthouse",
        "person", "persons", "directors", "max_cert", "min_year",
        "max_year", "min_rating", "max_runtime", "countries", "exclude_countries",
    }
    if (
        movie_filters.intersection(parsed["filters"])
        or parsed["moods"]
        or parsed["unsupported"]
        or {"age", "era", "extra", "genre", "mood", "person"}.intersection(parsed["hits"])
        or (
            parsed["filters"].get("country")
            and (slot == "country" or has_ui_filters)
            and not is_question
        )
    ):
        return "film"
    return "off_topic"


def _bare_person_name(text: str) -> bool:
    if re.search(r"\d", text):
        return False
    words = re.findall(r"[a-z]+", norm_text(text))
    if not 2 <= len(words) <= 4:
        return False
    non_name_words = {
        "i", "want", "to", "watch", "film", "films", "movie", "movies", "dizi",
        "series", "please", "recommend", "suggest", "funny", "romantic", "komik",
        "romantik", "film", "oner", "tavsiye", "actor", "actress", "oyuncu",
        "director", "yonetmen", "drama", "dram", "comedy", "komedi", "action",
        "aksiyon", "thriller", "gerilim", "horror", "korku",
        "naptin", "naber", "merhaba", "selam", "haciii", "turkiye", "nin",
        "baskenti", "neresi", "nerede", "ne", "kim", "neden", "nasilsin",
        "filmleri", "filmi", "oynayan", "oynadigi", "oldugu", "olan",
    }
    return not any(word in non_name_words for word in words)


def _intent_reply(intent: str, tr: bool, text: str) -> str:
    if intent == "greeting":
        if tr:
            if re.search(r"\b(naptin|naber|ne haber|nasilsin)\b", norm_text(text)):
                return "İyiyim, teşekkürler! Sen ne izlemek istersin?"
            return "Selam! Ne izlemek istersin?"
        if re.search(r"\b(what'?s up|how are you|how'?s it going)\b", norm_text(text)):
            return "I'm good, thanks! What would you like to watch?"
        return "Hi! What would you like to watch?"
    return (
        "Ben yalnızca film ve dizi konusunda yardımcı olabiliyorum. Ne izlemek istersin?"
        if tr else
        "I can only help with movie and TV recommendations. What would you like to watch?"
    )


def run(
    action: str,
    text: str,
    chip_id: str,
    state: dict,
    lang: str,
    ui: dict,
    flow: str,
    strict_structured: bool = False,
) -> dict:
    tr = lang == "Turkish"
    i = 1 if tr else 0
    genres = rec.facets()["genres"]
    st = new_state(flow) if (action == "start" or not state) else _ensure_state(state, flow)

    # Keep a single source of truth when UI and chat specify country filters.
    if "countries" in ui:
        st.get("filters", {}).pop("country", None)
    elif "country" in ui:
        st.get("filters", {}).pop("countries", None)

    # Keep chat-derived filters across turns while letting active UI values win,
    # and drop filters that were previously supplied by the UI and then removed.
    chat_filters = dict(st.get("filters", {}))
    previous_ui_keys = set(st.get("ui_filter_keys", []))
    active_ui_keys = {k for k, v in ui.items() if v not in (None, "", False, [], {})}
    for key in previous_ui_keys - active_ui_keys:
        chat_filters.pop(key, None)
    for k, v in ui.items():
        if k == "genres":
            if v:
                chat_filters["genres"] = sorted(set(v))
            else:
                chat_filters.pop("genres", None)
        elif v not in (None, "", False, [], {}):
            chat_filters[k] = v
    st["filters"] = chat_filters
    st["ui_filter_keys"] = sorted(active_ui_keys)

    text = (text or "").strip()
    parsed_message = None
    if text and not chip_id:
        parsed_message = parse_user_message(
            text, genres, st, strict=strict_structured
        )
        detected_language = parsed_message.get("language")
        if detected_language in {"English", "Turkish"}:
            lang = detected_language
            tr = lang == "Turkish"
            i = 1 if tr else 0
    if action == "pick":
        return respond(st, tr, True, "", ui)
    pending_result = _handle_pending_person(st, text, chip_id, tr, ui)
    if pending_result:
        return pending_result
    first_message = (
        not st.get("intent_checked")
        and not st.get("asked")
        and not st.get("said")
        and not st.get("moods")
    )
    if first_message and text and not chip_id:
        if action != "refine" and _bare_person_name(text) and not any(
            key in parsed_message["filters"]
            for key in ("person", "persons", "directors", "movie_query")
        ):
            parsed_message["filters"]["person"] = text
            parsed_message["filters"]["person_role"] = "cast"
            parsed_message["hits"].add("person")
        intent = _first_message_intent(
            text, genres, st.get("slot", ""), bool(ui), parsed_message
        )
        if intent != "film":
            st["slot"] = ""
            return respond(
                st,
                tr,
                False,
                "",
                ui,
                chips=[],
                reply=_intent_reply(intent, tr, text),
            )
        st["intent_checked"] = True
        if action != "refine" and not parsed_message.get("moods"):
            parsed_message["defer_mood"] = True
    elif first_message and chip_id:
        st["intent_checked"] = True

    slot_before = st["slot"]
    found = absorb(
        st,
        text,
        chip_id,
        genres,
        refine=(action == "refine"),
        parsed_message=parsed_message,
        tr=tr,
    ) if (text or chip_id) else True
    if st.get("pending_person"):
        return _person_prompt(st, tr, ui)
    ack = describe(st["filters"], {}, tr, st.get("unsupported"), st.get("rating_source")) if (text and not chip_id) else ""
    ignored_title = parsed_message.get("ignored_movie_title") if parsed_message else None
    if ignored_title:
        note = (
            f"“{ignored_title}” bir film adı olarak bulunamadı, yok saydım."
            if tr else
            f"“{ignored_title}” was not found as a movie title, so I ignored it."
        )
        ack = f"{ack} {note}".strip()
    unverified_title = parsed_message.get("unverified_movie_title") if parsed_message else None
    if unverified_title:
        note = (
            f"TMDB’de “{unverified_title}” başlığını doğrulayamadım; filtreye eklemedim."
            if tr else
            f"I couldn't verify “{unverified_title}” on TMDB, so I didn't add it as a filter."
        )
        ack = f"{ack} {note}".strip()

    note = conflict_note(st["filters"], tr)
    if note:
        ack = (ack + " " + note).strip()

    if action == "refine":
        if not found:  # nothing understood: ask instead of searching blindly
            return respond(st, tr, False, "", ui, chips=chips_for("refine", tr)[:-1], reply=CLARIFY[i])
        return respond(st, tr, True, ack, ui)
    if text and not chip_id and not found and slot_before:  # re-ask the same question
        st["slot"] = slot_before
        hint = HINT.get(slot_before, ("", ""))[i]
        return respond(st, tr, False, "", ui, chips=_chips_for_state(st, slot_before, tr),
                       reply=f"{NOT_UNDERSTOOD[i]} {hint or Q[slot_before][i]}")
    return respond(st, tr, False, ack, ui)