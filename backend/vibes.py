"""Turn zodiac signs and quiz answers into search text. Pure code, no LLM."""

DEFAULT_ARCHETYPE = "The Open-Minded Guest"

ZODIAC = {
    "aries": "fast-paced, bold, competitive, adrenaline, action",
    "taurus": "cozy, sensual, beautiful cinematography, comfort, nature and food",
    "gemini": "witty dialogue, clever twists, fast banter, curious minds",
    "cancer": "emotional, family bonds, nostalgic, heartwarming",
    "leo": "glamorous, dramatic, big performances, spectacle",
    "virgo": "meticulous, intricate plot, detective, precise and clever",
    "libra": "romantic, elegant, stylish, moral dilemmas",
    "scorpio": "dark, intense, mystery, psychological thriller",
    "sagittarius": "adventure, travel, road trip, philosophical",
    "capricorn": "ambitious, power struggles, slow-burn, prestige drama",
    "aquarius": "quirky, science fiction, unconventional, big ideas",
    "pisces": "dreamy, melancholic, poetic, artistic, fantasy",
}
ZODIAC_NAMES = {
    "aries": ("Aries", "Koç"),
    "taurus": ("Taurus", "Boğa"),
    "gemini": ("Gemini", "İkizler"),
    "cancer": ("Cancer", "Yengeç"),
    "leo": ("Leo", "Aslan"),
    "virgo": ("Virgo", "Başak"),
    "libra": ("Libra", "Terazi"),
    "scorpio": ("Scorpio", "Akrep"),
    "sagittarius": ("Sagittarius", "Yay"),
    "capricorn": ("Capricorn", "Oğlak"),
    "aquarius": ("Aquarius", "Kova"),
    "pisces": ("Pisces", "Balık"),
}
ZODIAC_VIBES = {
    "aries": ("bold, high-energy", "cesur ve yüksek tempolu"),
    "taurus": ("cozy and sensual", "rahat ve duyusal"),
    "gemini": ("witty and twisty", "zeki diyaloglu ve sürprizli"),
    "cancer": ("emotional and heartwarming", "duygusal ve iç ısıtan"),
    "leo": ("glamorous and dramatic", "gösterişli ve dramatik"),
    "virgo": ("meticulous and clever", "titiz ve zeki"),
    "libra": ("romantic and elegant", "romantik ve zarif"),
    "scorpio": ("dark and intense", "karanlık ve yoğun"),
    "sagittarius": ("adventurous and philosophical", "maceracı ve felsefi"),
    "capricorn": ("ambitious and slow-burn", "iddialı ve ağır tempolu"),
    "aquarius": ("quirky and unconventional", "sıra dışı ve alışılmadık"),
    "pisces": ("dreamy and poetic", "düşsel ve şiirsel"),
}

ATMOSPHERE = {
    "A": "rainy neon city at night, neo-noir, moody",
    "B": "cozy fireside mystery, old secrets, slow-burn",
    "C": "a journey by train or road, scenic, suspense on the move",
    "D": "chaotic crowded party, ensemble cast, high energy",
}
BRAIN = {
    "light": "easy to watch, feel-good, popcorn fun",
    "medium": "engaging story with a few twists",
    "deep": "complex, mind-bending, layered plot, rewards close attention",
}
CHARACTER = {
    "wit": "brilliant, clever protagonist",
    "tragic": "tragic backstory, emotional depth, melancholic",
    "humor": "funny, witty, comedic characters",
    "chaos": "chaotic, unpredictable anti-hero",
}
ARCHETYPES = {
    ("A", "wit"): "The Neon Mastermind",
    ("A", "tragic"): "The Melancholic Detective",
    ("A", "humor"): "The Deadpan Night Owl",
    ("A", "chaos"): "The Midnight Wildcard",
    ("B", "wit"): "The Armchair Sleuth",
    ("B", "tragic"): "The Fireside Elegist",
    ("B", "humor"): "The Cozy Trickster",
    ("B", "chaos"): "The Mischievous Archivist",
    ("C", "wit"): "The Window-Seat Strategist",
    ("C", "tragic"): "The Wandering Poet",
    ("C", "humor"): "The Carefree Passenger",
    ("C", "chaos"): "The Runaway Express",
    ("D", "wit"): "The Charming Schemer",
    ("D", "tragic"): "The Laughing Heartbreaker",
    ("D", "humor"): "The Life of the Premiere",
    ("D", "chaos"): "The Glorious Mess",
}


def from_zodiac(sign: str) -> str:
    return ZODIAC.get(sign.strip().lower(), "")


def recommendation_context(mode: str, zodiac: str, answers: dict, lang: str) -> dict:
    if mode == "zodiac":
        sign = zodiac.strip().lower()
        names = ZODIAC_NAMES.get(sign)
        vibe = ZODIAC_VIBES.get(sign)
        if names and vibe:
            return {
                "zodiac_label": names[1] if lang == "Turkish" else names[0],
                "zodiac_taste": vibe[1] if lang == "Turkish" else vibe[0],
            }
    if mode == "test":
        atmosphere = {
            "A": ("a rainy neon-city atmosphere", "yağmurlu neon şehir atmosferi"),
            "B": ("a cozy fireside mystery", "şömine başı rahatlığında bir gizem"),
            "C": ("a scenic journey with suspense", "manzaralı ve gerilimli bir yolculuk"),
            "D": ("a lively ensemble and crowded party", "kalabalık kadrolu, hareketli bir parti"),
        }
        brain = {
            "light": ("an easy, feel-good watch", "hafif ve iyi hissettiren bir hikâye"),
            "medium": ("an engaging story with a few twists", "birkaç sürprizli, sürükleyici bir hikâye"),
            "deep": ("a complex, layered plot", "katmanlı ve karmaşık bir kurgu"),
        }
        character = {
            "wit": ("a clever protagonist", "zeki bir başkahraman"),
            "tragic": ("an emotionally deep character", "duygusal derinliği olan bir karakter"),
            "humor": ("funny, witty characters", "komik ve nüktedan karakterler"),
            "chaos": ("a chaotic, unpredictable anti-hero", "kaotik ve öngörülemez bir anti-kahraman"),
        }
        selected = [
            values.get(answers.get(key, default), values[default])[1 if lang == "Turkish" else 0]
            for key, values, default in (
                ("atmosphere", atmosphere, "A"),
                ("brain", brain, "medium"),
                ("character", character, "wit"),
            )
        ]
        return {"vibe_description": ", ".join(selected)}
    return {}


TIME = {"short": 99, "medium": 130}  # "long" = no limit


def from_test(answers: dict[str, str]) -> tuple[str, dict, str]:
    """answers: atmosphere A-D, brain light|medium|deep, character wit|tragic|humor|chaos,
    time short|medium|long. Returns (query, filters, archetype)."""
    atm = answers.get("atmosphere", "A")
    chara = answers.get("character", "wit")
    query = ". ".join(
        [ATMOSPHERE.get(atm, ""), BRAIN.get(answers.get("brain", "medium"), ""), CHARACTER.get(chara, "")]
    )
    limit = TIME.get(answers.get("time", ""))
    return query, ({"max_runtime": limit} if limit else {}), ARCHETYPES.get((atm, chara), DEFAULT_ARCHETYPE)