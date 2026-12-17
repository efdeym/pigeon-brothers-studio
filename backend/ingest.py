"""Build the local vector index from CSV files. Run: python ingest.py"""

import json
import re

import chromadb
import ollama
import pandas as pd

from config import CHROMA_DIR, COLLECTION, DATA_DIR, EMBED_MODEL

# One entry per CSV. "map": our column -> your column (None = not available).
SOURCES = [
    {
        "file": "tmdb_5000_movies.csv",
        "credits": "tmdb_5000_credits.csv",  # optional: adds director + cast
        "type": "movie",
        "limit": 3000,
        "query": None,  # optional pandas filter on the raw CSV
        "map": {
            "tmdb_id": "id",
            "title": "title",
            "year": "release_date",
            "genres": "genres",
            "keywords": "keywords",
            "overview": "overview",
            "rating": "vote_average",
            "votes": "vote_count",
            "popularity": "popularity",
            "runtime": "runtime",
            "language": "original_language",
            "countries": "production_countries",
            "country_names": "production_countries",
        },
    },
    {
