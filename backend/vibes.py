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


TIME = {"short": 100, "medium": 130}  # "long" = no limit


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