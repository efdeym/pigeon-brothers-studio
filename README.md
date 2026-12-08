# Pigeon Brothers Studio 🕊️🎬

A film recommendation app that runs **on your own computer**. Chat with the Chief Projectionist (English or Turkish), take a vibe test, pick your zodiac sign, or let it learn from the films you've watched.
No account, no cloud AI. The AI model runs locally through [Ollama](https://ollama.com).

**How it works, in plain words**

1. A local database of ~3000 films is turned into numbers ("embeddings") that capture what each film is about.
2. You describe what you want. The app finds the films whose "meaning" is closest, **then applies your filters exactly** (years, country, age rating, actor…).
3. Optionally it also asks TMDB (a film website) for extra candidates, so films missing from the local database can still appear.
4. A local AI model picks the best matches and explains why each fits you. It can only choose films that really exist in the candidate list.

```
Browser (React) → FastAPI backend → local film index (+ optional TMDB) → Ollama AI → cards
```

---

## 1. What you need

| Item | Minimum | Recommended |
|------|---------|-------------|
| Operating system | Windows 10/11 (macOS and Linux also work) | Windows 11 |
| RAM | 8 GB (use the 3B model) | 16 GB (use the 7B model) |
| Free disk space | 10 GB | 15 GB |
| Internet | Only for the one-time setup downloads | Optional afterwards |

You also need two free accounts (both optional but recommended):

- **TMDB** (posters, Turkish films, internet search): https://www.themoviedb.org → Settings → API → request an API key.
- **OMDb** (IMDb ratings, optional): https://www.omdbapi.com/apikey.aspx

## 2. Install the tools (one time)

Open **Command Prompt** (press the Windows key, type `cmd`, press Enter) for the commands below.

1. **Python 3.10 or newer** — https://www.python.org/downloads/ . On the first installer screen tick **"Add python.exe to PATH"**. Check with `python --version`.
2. **Node.js (LTS)** — https://nodejs.org . Check with `node --version`.
3. **Ollama** — https://ollama.com/download . Check with `ollama --version`.
4. **Git** (optional, only to download the project) — https://git-scm.com .

## 3. Download the AI models (one time)

```
ollama pull nomic-embed-text
ollama pull qwen2.5:7b
```

`nomic-embed-text` (small) turns text into numbers. `qwen2.5:7b` (~5 GB) writes the explanations.
Low on RAM? Use `ollama pull qwen2.5:3b` instead. The app picks whichever is installed, and you can switch inside the app (click the "AI" button).

## 4. Get the project

```
git clone <YOUR_REPOSITORY_URL> pigeon-brothers-studio
cd pigeon-brothers-studio
```
No Git? On the GitHub page click **Code → Download ZIP**, unzip it, and open Command Prompt inside that folder.

## 5. Set up Python

```
python -m venv .venv
.venv\Scripts\activate
pip install -r backend\requirements.txt
```
Your prompt should now start with `(.venv)`. Run `.venv\Scripts\activate` again in every new terminal.

## 6. Get the film data

1. On Kaggle, search **"TMDB 5000 Movie Dataset"** and download it. You need two files: `tmdb_5000_movies.csv` and `tmdb_5000_credits.csv`.
2. Put both in `backend/data/`.

**Optional but recommended: Turkish films** (the default database is mostly Hollywood):
```
cd backend
set TMDB_API_KEY=your_tmdb_key
python fetch_country_csv.py --language tr --country TR --country-name Turkey --pages 40 --out tr_movies.csv
```
Then open `backend/ingest.py` and remove the `#` marks in front of the `tr_movies.csv` block inside `SOURCES`.
You can do the same for other countries (for example `--language ko --country KR --country-name "South Korea" --out kr_movies.csv`) by copying that block.

## 7. Build the film index (takes a few minutes, once)

```
cd backend
python ingest.py
set TMDB_API_KEY=your_tmdb_key
python fetch_extras.py
```
`fetch_extras.py` downloads posters, IMDb ids and **age ratings** (needed for the "Family" filter). Without it, posters are placeholders and the age filter becomes very strict.

## 8. Add images and sounds (optional but nice)

Put these files in `frontend/public/assets/` (names must match exactly; missing files fall back gracefully):

| File | Size / length | Used for |
|------|---------------|----------|
| `images/curtain-texture.jpg` | tileable, ~1024 px | Velvet curtains |
| `images/pigeon-emblem.jpg` | 1024×1024, no text | Studio emblem |
| `images/projectionist-avatar.jpg` | 512×512 | Chat header mascot |
| `images/poster-placeholder-1/2/3.jpg` | 600×900 | Fallback posters |
| `images/favicon.jpg` | 64×64 | Browser tab icon |
| `audio/curtain-open.mp3` | 2-3 s | Curtains opening |
| `audio/projector-hum.mp3` | loopable | Background hum |
| `audio/drumroll.mp3` | ~3 s | Emblem reveal |
| `audio/popcorn-pop.mp3` | ~3 s, loops | While searching |
| `audio/pigeon.mp3` | 1-2 s | One coo when results appear |
| `audio/ticket-tear.mp3` | ~1 s | Ticket reveal |

## 9. Install the front end

```
cd frontend
npm install
```

## 10. Run it (every time)

**Easiest way:** double-click **`start_all.bat`** in the project folder. It opens the backend and the front end in two windows and then opens http://localhost:5173 in your browser. Make sure the **Ollama app is running** first.

First time only: copy `keys.bat.example` to `keys.bat` and paste your TMDB key into it (and your OMDb key if you have one). Without keys the app still works offline, but internet search, downloading missing posters and IMDb ratings are switched off.

**Manual way** (two terminals):

```
:: Terminal 1: backend
run_backend.bat

:: Terminal 2: front end
run_frontend.bat
```

Then open http://localhost:5173 and click **Open Curtain**. To stop, close the two windows (or press `Ctrl + C` in each).

After running `ingest.py` or `fetch_extras.py` again, **restart the backend** (close its window and start `run_backend.bat` again).

**Check that everything works:** click the **AI** button at the top of the chat and press **Run system check**. It shows what is working and what is missing (Ollama, models, film index, Turkish films, age ratings, internet search, posters).

## Using the app

- **✨ New chat** starts over. **💬 Chat** asks you a few questions with answer buttons (mood, age limit, genre, director/actor, era, country). Type your own words any time, e.g. "family film, no animation, not too old". Skip anything with "No preference", or press **Just pick for me**.
- **🤷 Can't decide?** asks which film you love and why you love it.
- **🎲 Vibe Test** (4 questions) and **🔮 Zodiac** give you a viewer archetype and a ticket you can share.
- **🎯 From my films** recommends films similar to the ones you marked as watched. Manage them in **🍿 My films** (you can also add watched films by name).
- **Filters (right side)** are exact. Click two years on the film strip for a range. Type a few letters of an actor or director and pick from the suggestions. Filters you set are never loosened silently; if nothing matches, the app says so.
- **Cards:** "Why it fits you", Google / IMDb / Letterboxd links, **💬 What do people say?** (needs internet), 🍿 Watchlist, 👎 Swap, "I've already seen this".
- **Top right:** Watchlist, **Sound** (separate volume and mute for background hum and sound effects), House Lights.
- **AI button** (top of the chat): choose the model and test the connection.

If you type in Turkish, the app answers in Turkish; in English, in English.

## Troubleshooting

| Problem | Fix |
|---------|-----|
| "Can't reach the backend" | Start Terminal 1 (`uvicorn main:app --port 8000`). |
| "No chat model found" | `ollama pull qwen2.5:7b` (or `qwen2.5:3b`). |
| "The film index is empty" | Run `python ingest.py` in `backend`. |
| Country / Language lists are empty | Open http://127.0.0.1:8000/api/facets. If it is empty or errors, run `python ingest.py` again and restart the backend. |
| No Turkish films | Do step 6 "Turkish films", then `ingest.py` again. |
| Posters are placeholders | Run `fetch_extras.py`, or start the backend with `TMDB_API_KEY` so posters download on demand. |
| "Family" filter returns little | Age ratings are missing. Run `fetch_extras.py`. |
| "What do people say?" fails | It needs internet and the `ddgs` package (`pip install -U ddgs`). The message shows the real error; the free search sometimes rate-limits. |
| No sound | Click anywhere first (browser rule) and check **Sound**. |
| Slow answers | Run `ollama ps`. If it says 100% CPU, use `qwen2.5:3b`. The first answer loads the model. |
| Turkish explanations are clumsy | Small local models are weaker in Turkish. Try another model from the AI button. |
| `pip` conflicts with other projects | Use the virtual environment from step 5. |

## Project structure

```
pigeon-brothers-studio/
├── backend/
│   ├── main.py             # API endpoints
│   ├── recommender.py      # search, filters, TMDB, LLM choice
│   ├── chat.py             # the interview (fixed questions, rule-based understanding)
│   ├── vibes.py            # zodiac + quiz → search text
│   ├── ingest.py           # CSV → index
│   ├── fetch_extras.py     # posters, IMDb ids, age ratings (one time)
│   ├── fetch_country_csv.py# films from one country (one time)
│   ├── db.py               # watchlist, watched, swapped
│   ├── config.py
│   └── data/               # CSV files (not committed)
└── frontend/
    ├── public/assets/      # images + sounds
    ├── public/posters/     # downloaded posters (not committed)
    └── src/                # React + TypeScript + Tailwind + Framer Motion
```

## Privacy and limits

- The AI, your chats, watchlist and watched films stay on your computer (`backend/studio.db`).
- The internet is only used when you enable TMDB/OMDb keys, for posters, extra films, IMDb ratings and "What do people say?".
- Ratings: TMDB (always) and IMDb (with an OMDb key). **Letterboxd has no public API**, so there is only a link.
- There is **no profanity data**. "Up to PG-13" is the closest filter.
- The offline database is a snapshot (mostly films up to ~2016). Turn on "Search the internet too" for newer films.
- A small AI model can still write imperfect explanations. It can only pick films that exist in the candidate list, and the synopsis shown is the original TMDB text.

## Credits

[Ollama](https://ollama.com) · [ChromaDB](https://www.trychroma.com) · [FastAPI](https://fastapi.tiangolo.com) · [React](https://react.dev) · [Framer Motion](https://www.framer.com/motion/) · [Tailwind CSS](https://tailwindcss.com) · Qwen2.5 (Alibaba) · nomic-embed-text (Nomic AI).
Film data and posters: [TMDB](https://www.themoviedb.org). *This product uses the TMDB API but is not endorsed or certified by TMDB.*