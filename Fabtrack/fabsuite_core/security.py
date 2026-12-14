"""
fabsuite_core.security — clé secrète et garde des redirections.

Usage :
    from fabsuite_core.security import load_secret_key, chemin_interne

    app.secret_key = load_secret_key(data_dir="data")
    return redirect(chemin_interne(request.args.get("next"), "/"))
"""

import os
import secrets
from urllib.parse import urlsplit

# Une valeur contrôlée par l'utilisateur ne doit jamais produire une
# redirection hors du site. Ce module donne l'unique réponse de la suite.


def chemin_interne(valeur, defaut=None):
    """Chemin interne sûr pour une redirection, sinon ``defaut``.

    N'accepte qu'un chemin de ce site : barre oblique initiale, jamais « // »,
    jamais de schéma ni de domaine. Refuse aussi l'antislash (certains
    navigateurs le lisent comme « / ») et les caractères de contrôle, qui
    casseraient l'en-tête ``Location``.
    """
    if not isinstance(valeur, str):
        return defaut
    texte = valeur.strip()
    if not texte or "\\" in texte:
        return defaut
    if not texte.startswith("/") or texte.startswith("//"):
        return defaut
    if any(ord(caractere) < 32 or ord(caractere) == 127 for caractere in texte):
        return defaut
    try:
        analyse = urlsplit(texte)
    except ValueError:
        return defaut
    if analyse.scheme or analyse.netloc:
        return defaut
    return texte


def cible_redirection(valeur, defaut="/"):
    """Cible de redirection interne, reconstruite depuis la racine du site.

    Même garde que ``chemin_interne``, puis la valeur est réécrite en
    « / » + le reste du chemin : le début de l'URL est fixé par le code, donc
    une valeur reçue ne peut jamais désigner un autre site.
    """
    cible = chemin_interne(valeur, defaut)
    if not isinstance(cible, str) or not cible.startswith("/"):
        return "/"
    return "/" + cible[1:]


def load_secret_key(data_dir="data", env_var="FLASK_SECRET_KEY"):
    """Charge ou génère la clé secrète Flask.

    Ordre de priorité :
    1. Variable d'environnement (env_var)
    2. Fichier data_dir/secret_key.txt (persisté)
    3. Génération aléatoire + écriture dans le fichier

    Retourne la clé secrète (str).
    """
    # 1. Variable d'environnement
    env_key = os.environ.get(env_var)
    if env_key and len(env_key) >= 32:
        return env_key

    # 2. Fichier persisté
    os.makedirs(data_dir, exist_ok=True)
    key_path = os.path.join(data_dir, 'secret_key.txt')

    if os.path.exists(key_path):
        with open(key_path, 'r', encoding='utf-8') as f:
            key = f.read().strip()
            if len(key) >= 32:
                return key

    # 3. Générer une nouvelle clé
    key = secrets.token_hex(32)
    with open(key_path, 'w', encoding='utf-8') as f:
        f.write(key)
    return key
