import importlib
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch


BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))


def load_chat():
    chromadb = types.ModuleType("chromadb")
    chromadb.PersistentClient = lambda **kwargs: object()
    ollama = types.ModuleType("ollama")
    ollama.Client = lambda: types.SimpleNamespace(close=lambda: None)
    config = types.ModuleType("config")
    config.CHAT_MODELS = ()
    config.CHROMA_DIR = "unused-test-index"
    config.COLLECTION = "titles"
    config.EMBED_MODEL = "unused-test-model"
    config.EXTRAS_PATH = BACKEND_DIR / "unused-extras.json"
    config.IMDB_CACHE_PATH = BACKEND_DIR / "unused-imdb.json"
    config.KEEP_ALIVE = ""
    config.OMDB_API_KEY = ""
    config.POSTER_DIR = BACKEND_DIR / "unused-posters"
    config.TMDB_API_KEY = ""

    stubs = {"chromadb": chromadb, "ollama": ollama, "config": config}
    with patch.dict(sys.modules, stubs):
        sys.modules.pop("recommender", None)
        sys.modules.pop("chat", None)
        importlib.import_module("recommender")
        return importlib.import_module("chat")
