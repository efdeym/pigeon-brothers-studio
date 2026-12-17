# Pigeon Brothers Studio 🕊️🎬

A film recommendation app that runs **on your own computer**. Chat with the Chief Projectionist (English or Turkish), take a vibe test, pick your zodiac sign, or let it learn from the films you have watched.
The AI model runs locally through [Ollama](https://ollama.com). No paid AI service is needed.

**How it works, in plain words**

1. A local database of ~3000 films is turned into numbers ("embeddings") that capture what each film is about.
2. The Chief Projectionist asks a few fixed questions (mood, age rating, genre, actor/director, era, country) or understands what you type.
3. The app finds the films closest to your taste, then applies your filters **exactly** (years, country, age rating, actor…).
4. Optionally it also asks TMDB (a film website) for extra candidates, so films missing from the local database can still appear.
5. A local AI model picks the best matches and writes why each one fits you. It can only choose films that really exist in the candidate list.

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
| Internet | Only for the one-time downloads | Optional afterwards |

---

## 2. First-time setup (do this once)

Open **Command Prompt**: press the Windows key, type `cmd`, press Enter. Use it for every command below.

### Step 1: Install the programs

| Program | Download | Check it worked |
|---------|----------|-----------------|
| Python 3.10 or newer | https://www.python.org/downloads/ (on the first installer screen tick **"Add python.exe to PATH"**) | `python --version` |
| Node.js (LTS) | https://nodejs.org | `node --version` |
| Ollama | https://ollama.com/download | `ollama --version` |
| Git (optional) | https://git-scm.com | `git --version` |

### Step 2: Download the AI models

```
ollama pull nomic-embed-text
ollama pull qwen2.5:7b
```

`nomic-embed-text` (small) turns text into numbers. `qwen2.5:7b` (about 5 GB) writes the explanations.
Low on RAM? Use `ollama pull qwen2.5:3b` instead. The app uses whichever is installed, and you can switch inside the app.

### Step 3: Get the project and the Python environment

```
git clone <YOUR_REPOSITORY_URL> pigeon-brothers-studio
cd pigeon-brothers-studio
python -m venv .venv
.venv\Scripts\activate
pip install -r backend\requirements.txt
```

No Git? On the GitHub page click **Code → Download ZIP**, unzip it, and open Command Prompt inside that folder.
After `activate` your prompt starts with `(.venv)`. This keeps the project's Python packages separate from the rest of your computer. **Run `.venv\Scripts\activate` again in every new Command Prompt window** before using Python commands.

### Step 4: Download the film data

1. On Kaggle, search **"TMDB 5000 Movie Dataset"** and download it (a free Kaggle account may be needed).
2. Put these two files in the folder `backend\data\`:
   - `tmdb_5000_movies.csv`
   - `tmdb_5000_credits.csv`

### Step 5: Get a TMDB API key and paste it (recommended)

An API key is a personal password that lets the app talk to TMDB. **It is free.** With it you get: film posters, Turkish and other countries' films, newer films, internet search, actor/director suggestions. Without it the app still works, but only with the local database and placeholder posters.

**A. Get the key**

1. Create a free account at https://www.themoviedb.org and confirm your e-mail.
2. Open your profile **Settings → API** and request an API key (choose the personal / educational option and fill in the short form).
3. Copy the **API Key** (a string of about 32 letters and numbers). TMDB sometimes changes its menus; search "TMDB API key" if you cannot find the page.

**B. Paste it into the app (once)**

```
copy backend\.env.example backend\.env
notepad backend\.env
```

Notepad opens. Paste the key right after `TMDB_API_KEY=` like this (no spaces, no quotes):

```
TMDB_API_KEY=0123456789abcdef0123456789abcdef(this is a example)
OMDB_API_KEY=
```

Save and close. That is all: the app reads this file by itself every time it starts.
`.env` is private and is **never uploaded to Git**. Do not share it or paste it in public.

*Optional:* for IMDb ratings get a free key at https://www.omdbapi.com/apikey.aspx and paste it after `OMDB_API_KEY=`.

*Instead of a file you can also set the key for one session:* `set TMDB_API_KEY=your_key` in the same window before starting the backend.

### Step 6 (optional): Add Turkish films

The default database is mostly Hollywood. To add Turkish films (needs the TMDB key from Step 5):

```
cd backend
python fetch_country_csv.py --language tr --country TR --country-name Turkey --pages 40 --out tr_movies.csv
```

Then open `backend\ingest.py` in Notepad, find the block for `tr_movies.csv` inside `SOURCES`, and delete the `#` characters at the start of its lines. The script prints how many films it could use (only films with an English synopsis).
Other countries work the same way, for example `--language ko --country KR --country-name "South Korea" --out kr_movies.csv` (copy the block in `ingest.py` and change the file name).

### Step 7: Build the film index (takes a few minutes, once)

Inside the `backend` folder with `(.venv)` active:

```
python ingest.py
python fetch_extras.py
```

- `ingest.py` builds the searchable index.
- Re-run `python ingest.py` after updating the index metadata/schema; theme matching uses indexed keywords as well as overviews, and arthouse recommendations require indexed vote-count/popularity metadata.
- `fetch_extras.py` downloads posters, IMDb ids and **age ratings** (needs the TMDB key). Without age ratings the "Family" filter is very strict.

### Step 8: Install the front end

```
cd ..\frontend
npm install
```

### Step 9: Add images and sounds

Put these files in `frontend\public\assets\`. File names must match exactly. Missing files do not break the app; a labelled placeholder is shown instead.

| File | Size / length | Used for |
|------|---------------|----------|
| `images\curtain-texture.jpg` | tileable, ~1024 px | Velvet curtains |
| `images\pigeon-emblem.jpg` | 1024×1024, no text | Studio emblem |
| `images\projectionist-avatar.jpg` | 512×512 | Chat header mascot |
| `images\poster-placeholder-1.jpg` (also 2 and 3) | 600×900 | Fallback posters |
| `images\favicon.jpg` | 64×64 | Browser tab icon |
| `audio\curtain-open.mp3` | 2-3 s | Curtains opening |
| `audio\projector-hum.mp3` | loopable | Background hum |
| `audio\drumroll.mp3` | ~3 s | Emblem reveal |
| `audio\popcorn-pop.mp3` | ~3 s, loops | While searching |
| `audio\pigeon.mp3` | 1-2 s | One coo when results appear |
| `audio\ticket-tear.mp3` | ~1 s | Ticket reveal |

File names are configured in `frontend\src\config\assets.ts`.

---

## 3. Running the app (every time)

1. Make sure the **Ollama app is running** (its icon is near the clock).
2. Open **two** Command Prompt windows.

**Window 1: backend**
```
cd C:\path\to\pigeon-brothers-studio
.venv\Scripts\activate
cd backend
uvicorn main:app --reload --port 8000
```
Leave it open. You should see `Application startup complete.`

**Window 2: front end**
```
cd C:\path\to\pigeon-brothers-studio\frontend
npm run dev
```
Leave it open too.

3. Open **http://localhost:5173** in your browser and click **Open Curtain**.

To stop the app, press `Ctrl + C` in each window (or close them).

> After you change `backend\.env`, or run `ingest.py` or `fetch_extras.py` again, **restart the backend**: press `Ctrl + C` in Window 1 and run the `uvicorn` line again.

**Check everything works:** click the **AI** button at the top of the chat and press **Run system check**. Green ✅ lines are fine; the red ❌ line tells you what is missing (for example "No TMDB key found").

---

## 4. Using the app

- **Left panel:**
  - ✨ **New chat** starts over.
  - 💬 **Chat**: the Projectionist asks questions with answer buttons. You can also type in your own words, for example "a family film, no animation, not too old". Skip anything with "No preference", or press **Just pick for me**.
  - 🤷 **Can't decide?** asks which film you love and why.
  - 🎲 **Vibe Test** (4 questions) gives you a viewer archetype and a ticket you can save.
  - 🔮 **Zodiac** recommends by star sign.
  - 🎯 **From my films** recommends films similar to the ones you marked as watched.
  - 🍿 **My films** shows your watchlist and watched films.
- **Right panel (filters):** year range (click two years on the film strip), genre, genre to avoid, theme to avoid, country, age rating, length, minimum rating, actor or director (suggestions appear as you type), number of suggestions, **Search the internet too**, and **Recommend me a film**. Filters set here are strict: they are never loosened silently. If nothing matches, the app tells you why.
- **Cards:** "Why it fits you", ratings, Google / IMDb / Letterboxd links, **What do people say?** (needs internet), Watchlist, Swap Title, "I've already seen this".
- **Top right:** Watchlist, **Sound** (separate volume and mute for the background hum and the sound effects), House Lights.
- After results, type things like "darker", "shorter" or "a Turkish film" to adjust the search.
- The interface is in English. The Projectionist answers in Turkish when you write Turkish.

---

## 5. Troubleshooting

| Problem | Fix |
|---------|-----|
| "Can't reach the backend" | Window 1 is not running or has stopped. Start it again (Section 3). If it keeps stopping, read the last red lines in Window 1. |
| "No chat model found" | `ollama pull qwen2.5:7b` (or `qwen2.5:3b`). |
| "The film index is empty" | Run `python ingest.py` in `backend`, then restart the backend. |
| No film found even though "Search the internet too" is on | Click **AI → Run system check**. If TMDB is red, your key is missing or wrong: check `backend\.env`, save it, restart the backend. The chat message also lists your active filters and the exact reason. |
| No Turkish films | Do Step 6, then run `ingest.py` again, or use the TMDB key with internet search. |
| Posters are placeholders | Run `python fetch_extras.py`, or just start the backend with a key (posters are downloaded when needed). |
| "Family" filter returns almost nothing | Age ratings are missing. Run `python fetch_extras.py`. |
| Modes on the left find nothing | The filters on the right also apply to the tests. Press **Clear all filters**, or use "Clear filters and retry" in the chat. |
| "What do people say?" fails | It needs internet and the `ddgs` package (`pip install -U ddgs`). The free search sometimes rate-limits. |
| No sound | Click anywhere on the page first (browser rule), check the **Sound** menu and the file names. |
| Very slow answers | Run `ollama ps`. If it says `100% CPU`, use `qwen2.5:3b`. The first answer is slower because the model is loading. |
| Errors like "No module named ..." | You forgot `.venv\Scripts\activate`, or run `pip install -r backend\requirements.txt` again. |
| Turkish explanations look clumsy | Small local models are weaker in Turkish. Try another model with the **AI** button. |

---

## 6. Project structure

```
pigeon-brothers-studio/
├── README.md
├── .gitignore
├── .venv/                    # Python environment (you create it)
├── backend/
│   ├── .env                  # YOUR API keys (you create it, never shared)
│   ├── .env.example          # template for .env
│   ├── main.py               # API endpoints
│   ├── recommender.py        # search, filters, TMDB, AI choice
│   ├── chat.py               # fixed questions + understanding typed answers
│   ├── vibes.py              # zodiac, quiz answers, viewer archetypes
│   ├── ingest.py             # CSV → film index
│   ├── fetch_extras.py       # posters, IMDb ids, age ratings (one time)
│   ├── fetch_country_csv.py  # films of one country (one time)
│   ├── db.py                 # watchlist, watched, swapped films
│   ├── config.py
│   ├── requirements.txt
│   └── data/                 # CSV files (not shared)
└── frontend/
    ├── public/assets/        # images and sounds
    ├── public/posters/       # downloaded posters (not shared)
    └── src/                  # React + TypeScript + Tailwind + Framer Motion
```

### What to share with a new person (and what not to)

- **In Git:** all code, `README.md`, `backend\.env.example`.
- **Not in Git** (already in `.gitignore`): `backend\.env`, `backend\data\*.csv`, `backend\chroma_db\`, `backend\studio.db`, `frontend\public\posters\`, `.venv\`, `frontend\node_modules\`.
- **Share separately:** the two CSV files (or the Kaggle link) and the images/sounds. Every person gets **their own** TMDB key; never share keys.

---

## 7. Privacy and limits

- The AI, your chats, watchlist and watched films stay on your computer (`backend\studio.db`).
- The internet is used only when a TMDB/OMDb key is present, for posters, extra films, IMDb ratings and "What do people say?".
- Ratings: TMDB (always) and IMDb (with an OMDb key). **Letterboxd has no public API**, so there is only a link.
- There is **no profanity data**. "Up to PG-13" is the closest filter. "Avoid theme" checks the film's synopsis only, so it can miss a film whose synopsis does not mention the theme.
- The local database is a snapshot (mostly films up to about 2016). Turn on "Search the internet too" for newer films.
- Films only, no series.
- A small local AI model can write imperfect sentences. It can only pick films that exist in the candidate list, the synopsis is TMDB's original text, and if a sentence mixes languages the app shows a simple template sentence instead.

## 8. Credits

[Ollama](https://ollama.com) · [ChromaDB](https://www.trychroma.com) · [FastAPI](https://fastapi.tiangolo.com) · [React](https://react.dev) · [Framer Motion](https://www.framer.com/motion/) · [Tailwind CSS](https://tailwindcss.com) · Qwen2.5 (Alibaba) · nomic-embed-text (Nomic AI).
Film data and posters: [TMDB](https://www.themoviedb.org). *This product uses the TMDB API but is not endorsed or certified by TMDB.*