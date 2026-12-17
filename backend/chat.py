import ast
import re
import sys
from pathlib import Path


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
