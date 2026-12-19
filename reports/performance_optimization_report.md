# Performance Optimization Report

## Same-filter API benchmark

Each query requested three films with the same genre/year/country constraints used for the baseline. Baseline values are the earlier single-run measurements; optimized values are sequential requests against a warmed backend. These are observed times, not statistical averages.

| Query | Baseline | Optimized | Returned |
|---|---:|---:|---:|
| Comedy, US, 2010+ | 5.65 s | 0.21 s | 3 |
| Drama, 1990-1999 | 2.92 s | 0.17 s | 3 |
| Action, US | 3.97 s | 0.23 s | 3 |
| **Total** | **12.54 s** | **0.61 s** | **9** |

Combined observed request time fell by about 95%. A cold-start profile separately measured index loading at 0.61 s; index warm-up now runs during backend startup and is not included in the warmed request timings. No query relaxed its filters.

## Profile evidence

Before optimization, profiling identified these costs:

- `people_in_text` dynamically compiled regular expressions against over 26,000 names during parsing.
- TMDB/web search took about 0.7-2.0 s in the profiled path.
- LLM film selection took about 1.0-1.15 s.
- Cold index loading took about 0.62 s.

After optimization, the isolated backend logged the following per-request timings. Translation, explanation generation, final filter validation, TMDB discovery, and web search each rounded to 0.00 s for these requests; remote discovery was skipped because local results were already sufficient.

| Query | Slowest 3 stages | Logged total |
|---|---|---:|
| Comedy, US, 2010+ | model selection 0.11 s; embedding 0.05 s; local index search 0.03 s | 0.20 s |
| Drama, 1990-1999 | model selection 0.10 s; embedding 0.05 s; local index search 0.02 s | 0.17 s |
| Action, US | model selection 0.13 s; embedding 0.05 s; local index search 0.04 s | 0.23 s |

The backend logs each request's model selection, translation, embedding, exclusion/filter validation, local index search, TMDB discovery, web search, explanation generation, final filter validation, serialization, slowest three stages, and total. Chat parsing and deferred card localization are timed separately.

## Changes

- Show the fixed mood question immediately; continue parsing the user's opening message in the background and skip only questions already answered.
- Avoid structured LLM parsing when deterministic rules fully capture the message; cache structured-filter results and index person names without repeatedly compiling per-name regular expressions.
- Use deterministic local ranking instead of an LLM selection call; skip external discovery when enough local candidates pass the filters.
- Cache repeated TMDB lookups and parallelize independent discovery/localization requests.
- Return recommendation cards before Turkish overview localization completes.
- Preserve strict filters and the three-film response behavior.
- Warm the index and Ollama models at startup.

## Ollama runtime

- Chat model: `qwen2.5:7b`, 4.7 GB model size (`ollama list`); 5.2 GB loaded (`ollama ps`), running at 18% CPU / 82% GPU.
- Embedding model: `nomic-embed-text:latest`, 100% GPU.

## Validation

- Frontend production build passed.
- 39 targeted backend regression tests passed.
- All three benchmark responses returned exactly three films with `relaxed=false`; final filter checks remain enforced by `passes()`.
- Browser verification confirmed the mood question appears immediately in chat mode.
