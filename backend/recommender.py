import ast
import re
import sys
from pathlib import Path

GLOBALS_BLOCK = """_catalog_keywords: dict[str, str] | None = None
_translations: dict | None = None
"""

PASSES_BLOCK = r'''    wanted = {g.lower() for g in f.get("genres", [])}
    if wanted:
        if f.get("genres_all"):
            if not wanted <= genres:      # "hem korku hem komedi": hepsi şart
                return False
        elif not genres & wanted:         # varsayılan: biri yeter
            return False
    excluded_genres = {g.lower() for g in f.get("exclude_genres", [])}
    tags = content_tags(m)
    if "horror" in excluded_genres and "horror" in tags:
        return False
    if excluded_genres & genres:
        return False
    if f.get("arthouse") and not _is_arthouse_eligible(m):
        return False

    txt = norm_text(" ".join(filter(None, (
        str(m.get("keywords") or ""),
        str(m.get("_k") or ""),
        str(m.get("_o") or ""),
        str(m.get("overview") or ""),
    ))))

    required_themes = f.get("required_themes", [])
    matched_themes = set(m.get("_matched_themes", []))
    if required_themes and not all(
        theme in matched_themes
        or (theme in THEMES and re.search(THEMES[theme][1], txt))
        for theme in required_themes
    ):
        return False

    for theme in f.get("exclude_themes", []):
        if theme == "gore" and "gore" in tags:
            return False
        if theme in THEMES and re.search(THEMES[theme][1], txt):
            return False

    if f.get("persons"):
        wanted_people = {norm_text(person) for person in f["persons"]}
        cast_people = {norm_text(person) for person in split(m.get("cast"))}
        if f.get("persons_all", True):
            if not wanted_people <= cast_people:
                return False
        elif not wanted_people & cast_people:
            return False
    if f.get("exclude_persons"):
        excluded_people = {norm_text(person) for person in f["exclude_persons"]}
        cast_people = {norm_text(person) for person in split(m.get("cast"))}
        if excluded_people & cast_people:
            return False
    if f.get("directors"):
        wanted_directors = {norm_text(person) for person in f["directors"]}
        movie_directors = {norm_text(person) for person in split(m.get("director"))}
        if not wanted_directors <= movie_directors:
            return False
    if f.get("person") and (not web or f.get("person_role")):
        wanted_person = norm_text(f["person"])
        role = f.get("person_role")
        people = split(m.get("cast")) if role == "cast" else (
            split(m.get("director")) if role == "director"
            else split(m.get("cast")) + split(m.get("director"))
        )
        if wanted_person not in {norm_text(person) for person in people}:
            return False

    selected_countries = set(_selected_countries(f))
    if selected_countries and not selected_countries.intersection(split(m.get("countries"))):
'''

# Dosyadaki sirayla 3 cakisma: THEMES, global degiskenler, passes()
CHOICES = ["main", GLOBALS_BLOCK, PASSES_BLOCK]

CONFLICT = re.compile(r"^<<<<<<< [^\n]*\n(.*?)^=======\n(.*?)^>>>>>>> [^\n]*\n", re.M | re.S)

path = Path(sys.argv[1])
source = path.read_text(encoding="utf-8")
found = len(CONFLICT.findall(source))
if found != len(CHOICES):
    sys.exit(f"{len(CHOICES)} cakisma bekleniyordu, {found} bulundu. Dosya degistirilmedi.")

choices = iter(CHOICES)


def pick(match):
    choice = next(choices)
    return match.group(2) if choice == "main" else choice


result = CONFLICT.sub(pick, source)
ast.parse(result)
path.write_text(result, encoding="utf-8")
print("Tamam: cakismalar cozuldu.")