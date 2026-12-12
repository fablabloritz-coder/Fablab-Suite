"""Mode chaos du chasseur : pannes injectées, réversibles, sur base jetable.

Chaque panne est appliquée sur la copie temporaire de l'application, puis
retirée. Le contrôle porte sur trois points : l'écran reste compréhensible,
les données de la base de test sont intactes, et l'application repart sans
redémarrage. Aucune base réelle n'est touchée.
"""

from __future__ import annotations

import random
import shutil
import sqlite3
import time
import traceback
from pathlib import Path

from typing import TYPE_CHECKING

from constantes import BRUIT_RESEAU, DB_FILES

if TYPE_CHECKING:
    from core import Hunter

PANNES = (
    "base_injoignable",
    "disque_plein",
    "donnees_manquantes",
    "cookie_invalide",
    "reponse_lente",
    "json_corrompu",
)

# Page lue par défaut : publique, donc aucune session à préparer.
CIBLES = {
    "pretgo": "/historique",
    "fabtrack": "/historique",
    "fabinventory": "/",
    "fabhome": "/",
    "fabboard": "/",
}

# Page réservée : un cookie invalide doit ramener à la connexion, pas à une
# erreur 500 ni à un écran blanc.
PROTEGEES = {
    "pretgo": "/admin/reglages",
    "fabtrack": "/parametres",
    "fabinventory": "/admin/",
    "fabhome": "/raccourcis",
    "fabboard": "/slides",
}

TABLES_TEMOIN = {
    "pretgo": "prets",
    "fabtrack": "consommations",
    "fabinventory": "masters",
    "fabhome": "shortcuts",
    "fabboard": "slides",
}

MOTS_ERREUR = (
    "erreur", "indisponible", "réessayer", "reessayer", "impossible",
    "problème", "probleme", "contactez", "contacte", "réessaie",
    "reessaie", "momentanément", "momentanement",
)

# Marqueurs de trace serveur, pas des noms de classe JavaScript qui peuvent
# apparaitre dans le code source d'une page saine.
TRACES = ("Traceback (most recent call last)", "sqlite3.OperationalError",
          "werkzeug.exceptions", "Werkzeug Debugger")


class Panne:
    """Une injection et son résultat, pour le journal du passage."""

    def __init__(self, nom: str):
        self.nom = nom
        self.verdict = "non testée"
        self.detail = ""


def _chemin_db(h: Hunter) -> Path:
    return Path(h.server.data_dir) / DB_FILES[h.app]


def _copie(h: Hunter) -> Path:
    """Sauvegarde la base de test avec l'API SQLite (WAL compris)."""
    source = sqlite3.connect(str(_chemin_db(h)))
    cible = sqlite3.connect(str(Path(h.server.data_dir) / "chaos-sauve.db"))
    try:
        source.backup(cible)
    finally:
        cible.close()
        source.close()
    return Path(h.server.data_dir) / "chaos-sauve.db"


def _restaure(h: Hunter, sauve: Path) -> None:
    """Remet la base dans son état d'avant la panne."""
    chemin = _chemin_db(h)
    try:
        chemin.chmod(0o644)
    except OSError:
        pass
    # Remplacer le fichier, avec ses journaux WAL, evite un verrou SQLite
    # laisse par la connexion de l'application pendant la panne.
    for suffixe in ("-wal", "-shm"):
        Path(str(chemin) + suffixe).unlink(missing_ok=True)
    shutil.copyfile(sauve, chemin)
    chemin.chmod(0o644)
    sauve.unlink(missing_ok=True)


def _compter(h: Hunter, table: str) -> int:
    try:
        return int(h.valeur(f"SELECT COUNT(*) FROM {table}") or 0)
    except Exception:
        return -1


def _ouvrir(h: Hunter, chemin: str):
    """Navigation brute : pas de constat générique, le chaos juge lui-même."""
    try:
        return h.page.goto(h.base + chemin, wait_until="domcontentloaded")
    except Exception:
        return None


def _texte(h: Hunter) -> str:
    try:
        return h.page.inner_text("body")
    except Exception:
        return ""


def _verdict_ecran(h: Hunter, panne: Panne, reponse, commande: str) -> None:
    """L'écran de panne est-il propre ? Ajoute un constat sinon."""
    corps = h.page.content() if h.page is not None else ""
    texte = _texte(h)
    defauts = []
    if len(texte.strip()) < 30:
        defauts.append("page presque vide")
    if any(trace in corps for trace in TRACES):
        defauts.append("trace technique dans la page")
    if corps.lstrip().startswith('{"'):
        defauts.append("réponse JSON brute à la place d'une page")
    amical = any(mot in texte.lower() for mot in MOTS_ERREUR)
    statut = reponse.status if reponse else 0
    if statut >= 500 and not amical:
        defauts.append("aucun message compréhensible")
    if not defauts:
        panne.verdict = "propre"
        return
    panne.verdict = "échec"
    panne.detail = ", ".join(defauts)
    gravite = "bloquant" if (
        "page presque vide" in defauts
        or "trace technique dans la page" in defauts
    ) else "genant"
    h.add(
        gravite,
        f"Panne {panne.nom} : écran non propre",
        "L'écran explique la panne en français, sans trace technique.",
        f"HTTP {statut} ; défauts : {panne.detail}.",
        fichier="templates/500.html",
        correctif="Afficher la page d'erreur conviviale de l'application.",
        commande=commande,
    )


def _reprise(h: Hunter, panne: Panne, avant: int, commande: str,
             verifier_donnees: bool = True) -> None:
    """Après retrait de la panne : la page repart et les données sont là."""
    reponse = _ouvrir(h, CIBLES[h.app])
    if reponse and reponse.status >= 500:
        panne.verdict = "échec"
        panne.detail = f"page encore en HTTP {reponse.status} après retrait"
        h.add(
            "bloquant",
            f"Panne {panne.nom} : pas de retour à la normale",
            "Après le retrait de la panne, la page répond normalement.",
            f"HTTP {reponse.status} sur {CIBLES[h.app]} sans redémarrage.",
            fichier="routes/",
            correctif="Vérifier la connexion SQLite et le cache d'erreur.",
            commande=commande,
        )
        return
    if not verifier_donnees:
        return
    apres = _compter(h, TABLES_TEMOIN[h.app])
    if avant >= 0 and apres != avant:
        panne.verdict = "échec"
        panne.detail = f"{avant} ligne(s) avant, {apres} après"
        h.add(
            "bloquant",
            f"Panne {panne.nom} : données perdues",
            "La base de test garde le même nombre de lignes.",
            f"{avant} ligne(s) avant la panne, {apres} après.",
            fichier="database.py",
            commande=commande,
        )


def base_injoignable(h: Hunter, rng: random.Random) -> Panne:
    panne = Panne("base_injoignable")
    commande = _commande(h, "base_injoignable")
    avant = _compter(h, TABLES_TEMOIN[h.app])
    sauve = _copie(h)
    _chemin_db(h).chmod(0o000)
    try:
        h.etape("Chaos — base injoignable",
                "Rendre la base illisible", f"Ouvrir {CIBLES[h.app]}")
        reponse = _ouvrir(h, CIBLES[h.app])
        _verdict_ecran(h, panne, reponse, commande)
    finally:
        _restaure(h, sauve)
    _reprise(h, panne, avant, commande, verifier_donnees=False)
    return panne


def disque_plein(h: Hunter, rng: random.Random) -> Panne:
    """Écriture refusée : simulateur d'un disque plein.

    Le disque n'est pas réellement rempli (pas de root). La base passe en
    lecture seule : toute écriture échoue comme sur un volume plein.
    """
    panne = Panne("disque_plein")
    commande = _commande(h, "disque_plein")
    if h.app != "pretgo":
        panne.verdict = "non testée"
        panne.detail = "aucune action d'écriture sans session préparée"
        h.note_limite(
            f"Chaos disque plein non testé sur {h.app} : aucune action "
            "d'écriture ne peut être déclenchée sans préparer une session.")
        return panne
    from scenarios import _materiel, _personne, _pret
    personne = _personne(h, "Panne", "Disque")
    materiel = _materiel(h, "TAB-CHAOS-01")
    pret = _pret(h, personne, [(materiel, "Tablette chaos")],
                 __import__("datetime").datetime.now(), duree_jours=7)
    avant = _compter(h, "prets")
    sauve = _copie(h)
    _chemin_db(h).chmod(0o444)
    try:
        h.etape("Chaos — disque plein (écriture refusée)",
                f"Ouvrir /pret/{pret}", "Cliquer « +1 jour »")
        _ouvrir(h, f"/pret/{pret}")
        h.page.locator("button", has_text="+1 jour").first.click()
        h.page.wait_for_load_state("domcontentloaded")
        _verdict_ecran(h, panne, None, commande)
    finally:
        _restaure(h, sauve)
    _reprise(h, panne, avant, commande)
    return panne


def donnees_manquantes(h: Hunter, rng: random.Random) -> Panne:
    panne = Panne("donnees_manquantes")
    commande = _commande(h, "donnees_manquantes")
    table = TABLES_TEMOIN[h.app]
    avant = _compter(h, table)
    sauve = _copie(h)
    try:
        conn = h.db(ecriture=True)
        try:
            conn.execute(f"DELETE FROM {table}")
            conn.commit()
        finally:
            conn.close()
        h.etape("Chaos — données manquantes",
                f"Vider la table {table}", f"Ouvrir {CIBLES[h.app]}")
        reponse = _ouvrir(h, CIBLES[h.app])
        _verdict_ecran(h, panne, reponse, commande)
    finally:
        _restaure(h, sauve)
    _reprise(h, panne, avant, commande)
    return panne


def cookie_invalide(h: Hunter, rng: random.Random) -> Panne:
    panne = Panne("cookie_invalide")
    commande = _commande(h, "cookie_invalide")
    avant = _compter(h, TABLES_TEMOIN[h.app])
    h.context.clear_cookies()
    h.context.add_cookies([{
        "name": "session", "value": "invalide", "url": h.base,
    }])
    h.etape("Chaos — cookie invalide",
            "Remplacer le cookie de session", f"Ouvrir {PROTEGEES[h.app]}")
    reponse = _ouvrir(h, PROTEGEES[h.app])
    _verdict_ecran(h, panne, reponse, commande)
    h.context.clear_cookies()
    _reprise(h, panne, avant, commande, verifier_donnees=False)
    return panne


def reponse_lente(h: Hunter, rng: random.Random) -> Panne:
    panne = Panne("reponse_lente")
    commande = _commande(h, "reponse_lente")
    avant = _compter(h, TABLES_TEMOIN[h.app])

    def ralentir(route):
        # time.sleep, pas un appel page : un handler de route ne doit pas
        # attendre une autre commande du meme navigateur.
        time.sleep(4)
        route.continue_()

    h.page.route("**/api/**", ralentir)
    try:
        h.etape("Chaos — réponse lente",
                "Retarder les appels API de 4 s", f"Ouvrir {CIBLES[h.app]}")
        reponse = _ouvrir(h, CIBLES[h.app])
        h.page.wait_for_timeout(500)
        _verdict_ecran(h, panne, reponse, commande)
        h.page.wait_for_timeout(4500)
        erreurs = h.page_errors + [
            message for message in h.console
            if not BRUIT_RESEAU.search(message)
        ]
        if erreurs:
            panne.verdict = "échec"
            panne.detail = f"{len(erreurs)} erreur(s) console"
            h.add(
                "genant",
                "Panne reponse_lente : erreurs dans la console",
                "Une réponse lente ne produit aucune erreur console.",
                f"{len(erreurs)} erreur(s), première : {erreurs[0][:200]}",
                fichier="static/js/",
                commande=commande,
            )
        h.console.clear()
        h.page_errors.clear()
    finally:
        h.page.unroute("**/api/**", ralentir)
    _reprise(h, panne, avant, commande, verifier_donnees=False)
    return panne


def json_corrompu(h: Hunter, rng: random.Random) -> Panne:
    panne = Panne("json_corrompu")
    commande = _commande(h, "json_corrompu")
    avant = _compter(h, TABLES_TEMOIN[h.app])

    def corrompre(route):
        route.fulfill(status=200, content_type="application/json",
                      body='{"invalide": ')

    h.page.route("**/api/**", corrompre)
    try:
        h.etape("Chaos — JSON corrompu",
                "Renvoyer un JSON invalide sur les API",
                f"Ouvrir {CIBLES[h.app]}")
        reponse = _ouvrir(h, CIBLES[h.app])
        h.page.wait_for_timeout(800)
        _verdict_ecran(h, panne, reponse, commande)
        erreurs = h.page_errors + [
            message for message in h.console
            if not BRUIT_RESEAU.search(message)
        ]
        if erreurs:
            panne.verdict = "échec"
            panne.detail = "erreur console non gérée"
            h.add(
                "genant",
                "Panne json_corrompu : erreur console non gérée",
                "Un JSON invalide affiche un message, sans exception JS.",
                f"Première erreur : {erreurs[0][:200]}",
                fichier="static/js/",
                correctif="Traiter l'échec de parse JSON et prévenir "
                          "l'utilisateur.",
                commande=commande,
            )
        h.console.clear()
        h.page_errors.clear()
    finally:
        h.page.unroute("**/api/**", corrompre)
    _reprise(h, panne, avant, commande, verifier_donnees=False)
    return panne


FONCTIONS = {
    "base_injoignable": base_injoignable,
    "disque_plein": disque_plein,
    "donnees_manquantes": donnees_manquantes,
    "cookie_invalide": cookie_invalide,
    "reponse_lente": reponse_lente,
    "json_corrompu": json_corrompu,
}


def _commande(h: Hunter, panne: str) -> str:
    return (
        "python3 tools/bug_hunter/hunter.py "
        f"--apps {h.app} --modes chaos --chaos {panne} "
        f"--graine {h.graine} --largeurs {h.page.viewport_size['width']}"
    )


def passage(h: Hunter, rng: random.Random, pannes: list[str]) -> list[Panne]:
    """Joue les pannes demandées dans un ordre reproductible."""
    choix = [nom for nom in pannes if nom in FONCTIONS]
    rng.shuffle(choix)
    resultats = []
    for nom in choix:
        try:
            panne = FONCTIONS[nom](h, rng)
        except Exception as erreur:
            panne = Panne(nom)
            panne.verdict = "non testée"
            panne.detail = traceback.format_exc()[-400:]
            h.note_limite(
                f"Chaos {nom} ({h.app}) interrompu : "
                f"{traceback.format_exc()[-600:]}")
        resultats.append(panne)
        h.passage.pannes.append(
            f"{h.app}@{h.page.viewport_size['width'] if h.page else '?'} "
            f"{nom} : {panne.verdict}")
    return resultats
