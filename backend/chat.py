import ast
import re
import sys
from pathlib import Path

NEG_BLOCK = r'''NEG = {"olmasin", "olmayan", "olmadan", "olmaz", "degil", "istemiyorum", "istemem", "istemez",
       "sevmem", "sevmiyorum", "haric", "disinda", "no", "not", "without", "except", "avoid",
       "dont", "don't", "doesnt", "doesn't", "isnt", "isn't"}
VIOLENCE_AVERSION = re.compile(
    r"\b(?:not\s+(?:(?:too|very|overly|that)\s+)?(?:violent|violence|gore|gory|graphic|bloody)|"
    r"not\s+too\s+much\s+violence|less\s+(?:violent|violence|gory|graphic|bloody)|"
    r"siddet(?:li)?\s+(?:istemiyorum|olmasin|haric|disinda)|"
    r"(?:ser\w+\s+)?kanli\s+(?:sahne|film)\w*\s+(?:istemiyorum|istemem|olmasin))\b"
)
'''

RUN_BLOCK = r'''    st = new_state(flow) if (action == "start" or not state) else _ensure_state(state, flow)
    # Chat-derived filters persist across turns; active UI values win. Filters that
    # came from the UI earlier but are gone now were removed in the panel.
    chat_filters = dict(st.get("filters", {}))
    active_ui = {k: v for k, v in ui.items() if v not in (None, "", False, [], {})}
    for key in set(st.get("ui_filter_keys", [])) - set(active_ui):
        chat_filters.pop(key, None)
    if "genres" in ui and not ui["genres"]:
        chat_filters.pop("genres", None)
    # Keep a single source of truth when UI and chat specify country filters.
    if "countries" in active_ui:
        chat_filters.pop("country", None)
    elif "country" in active_ui:
        chat_filters.pop("countries", None)
    st["filters"] = {**chat_filters, **active_ui}
    st["ui_filter_keys"] = sorted(active_ui)
'''

# Dosyadaki sirayla 7 cakisma
CHOICES = [NEG_BLOCK, "main", "main", "head", "main", "main", RUN_BLOCK]

CONFLICT = re.compile(r"^<<<<<<< [^\n]*\n(.*?)^=======\n(.*?)^>>>>>>> [^\n]*\n", re.M | re.S)

path = Path(sys.argv[1])
source = path.read_text(encoding="utf-8")
found = len(CONFLICT.findall(source))
if found != len(CHOICES):
    sys.exit(f"{len(CHOICES)} cakisma bekleniyordu, {found} bulundu. Dosya degistirilmedi.")

choices = iter(CHOICES)


def pick(match):
    choice = next(choices)
    return {"head": match.group(1), "main": match.group(2)}.get(choice, choice)


result = CONFLICT.sub(pick, source)
result = result.replace("import logging\nimport filter_parser\nimport logging\n",
                        "import logging\nimport filter_parser\n")
ast.parse(result)
path.write_text(result, encoding="utf-8")
print("Tamam: cakismalar cozuldu.")