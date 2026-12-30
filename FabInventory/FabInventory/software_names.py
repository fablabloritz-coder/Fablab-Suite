"""Normalisation partagee des noms de logiciels.

Utilisee par l'application (catalogue, couverture, ajouts manuels) et par
l'outil de nettoyage des doublons, pour que les deux comparent les noms de la
meme facon.
"""
import re
import unicodedata

# Prefixes editeurs et suffixes d'edition retires pour comparer les noms de
# logiciels sans faux positifs (Java/JavaScript, Office/OpenOffice...).
EDITOR_PREFIXES = {
    "adobe",
    "apache",
    "apple",
    "autodesk",
    "cisco",
    "google",
    "hp",
    "intel",
    "lenovo",
    "microsoft",
    "mozilla",
    "nvidia",
    "oracle",
    "realtek",
    "vmware",
}
EDITION_SUFFIXES = {
    "dc",
    "edition",
    "enterprise",
    "home",
    "ltsb",
    "ltsc",
    "plus",
    "pro",
    "professional",
    "standard",
    "update",
    "x64",
    "x86",
}


def normalize_software_name(value):
    """Cle de comparaison d'un nom de logiciel.

    Minuscules, sans accents ni ponctuation, sans prefixe d'editeur ni suffixe
    d'edition ou de version. La correspondance reste exacte sur cette cle (ou
    via un alias), pour ne pas confondre Java avec JavaScript ni Visual Studio
    avec Visual Studio Code.
    """
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(char for char in text if not unicodedata.combining(char))
    text = text.lower().replace("&", " et ")
    tokens = re.sub(r"[^a-z0-9]+", " ", text).split()
    if len(tokens) > 1 and tokens[0] in EDITOR_PREFIXES:
        tokens = tokens[1:]
    # Une annee au milieu du nom (Office Professional Plus 2019,
    # Visual C++ 2015-2022) est une version, pas le nom du produit.
    tokens = [
        token
        for token in tokens
        if not (len(token) == 4 and token.isdigit() and 1990 <= int(token) <= 2099)
    ]
    while len(tokens) > 1 and (
        tokens[-1].isdigit() or tokens[-1] in EDITION_SUFFIXES
    ):
        tokens.pop()
    return " ".join(tokens)


def software_comparison_key(value):
    """Cle de comparaison, avec repli sur le nom brut si la cle est vide.

    Un nom reduit a de la ponctuation ou a un numero garde ainsi une cle
    distincte au lieu de se confondre avec tous les autres noms vides.
    """
    text = str(value or "").strip()
    return normalize_software_name(text) or text.casefold()
