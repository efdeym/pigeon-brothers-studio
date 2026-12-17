import importlib
import json
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd


BACKEND_DIR = Path(__file__).resolve().parents[1]


def load_ingest():
    chromadb = types.ModuleType("chromadb")
    ollama = types.ModuleType("ollama")
    config = types.ModuleType("config")
    config.CHROMA_DIR = "unused-test-index"
    config.COLLECTION = "titles"
    config.DATA_DIR = BACKEND_DIR / "data"
    config.EMBED_MODEL = "unused-test-model"
    stubs = {"chromadb": chromadb, "ollama": ollama, "config": config}
    with patch.dict(sys.modules, stubs):
        sys.modules.pop("ingest", None)
        return importlib.import_module("ingest")


ingest = load_ingest()


class IngestCastTests(unittest.TestCase):
    def test_tmdb_json_cast_import_keeps_members_after_eighth(self):
        cast = [{"name": f"Actor {number}"} for number in range(10)]
        raw = pd.DataFrame({
            "movie_id": [123],
            "crew": [json.dumps([])],
            "cast": [json.dumps(cast)],
        })
        with patch.object(ingest.pd, "read_csv", return_value=raw):
            credits = ingest.load_credits("credits.csv")

        self.assertEqual(
            [person["name"] for person in cast],
            credits.iloc[0]["cast"].split("|"),
        )


if __name__ == "__main__":
    unittest.main()
