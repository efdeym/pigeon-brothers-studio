"""Central settings for Pigeon Brothers Studio."""

import os
from pathlib import Path

BASE = Path(__file__).parent

from dotenv import load_dotenv
load_dotenv(BASE / ".env")

DATA_DIR = BASE / "data"
CHROMA_DIR = str(BASE / "chroma_db")
COLLECTION = "titles"
POSTER_DIR = BASE.parent / "frontend" / "public" / "posters"
EXTRAS_PATH = DATA_DIR / "extras.json"
IMDB_CACHE_PATH = DATA_DIR / "imdb_ratings.json"

EMBED_MODEL = "nomic-embed-text"
CHAT_MODELS = (
    "qwen2.5:1.5b",
    "qwen2.5:3b",
    "qwen2.5:7b",
    "llama3.2",
)
KEEP_ALIVE = "30m"
TMDB_API_KEY = os.environ.get("TMDB_API_KEY", "").strip()
OMDB_API_KEY = os.environ.get("OMDB_API_KEY", "").strip()