"""Seed synthétique PretGo pour les captures (avant ou après le volet 2)."""
import json
import os
import sys
from datetime import datetime, timezone

from werkzeug.security import generate_password_hash

APP_DIR = os.getcwd()
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)
VERSION = sys.argv[1] if len(sys.argv) > 1 else "after"

import database  # noqa: E402
import correspondance_annuaire as corr  # noqa: E402

database.init_db()
conn = database.get_db()
cols_p = {r[1] for r in conn.execute("PRAGMA table_info(personnes)")}
cols_lr = {r[1] for r in conn.execute("PRAGMA table_info(liste_rouge)")}


def add_personne(nom, prenom, categorie="eleve", classe="6A", email="", actif=1,
                 annuaire_id=""):
    data = {
        "nom": nom, "prenom": prenom, "categorie": categorie, "classe": classe,
        "email": email, "actif": actif, "annuaire_id": annuaire_id,
        "annuaire_nom": "",
    }
    if "nom_normalise" in cols_p:
        data["nom_normalise"] = corr.normaliser_identite(nom)
        data["prenom_normalise"] = corr.normaliser_identite(prenom)
    keys = [k for k in data if k in cols_p]
    cur = conn.execute(
        "INSERT INTO personnes (" + ", ".join(keys) + ") VALUES ("
        + ", ".join("?" for _ in keys) + ")",
        tuple(data[k] for k in keys),
    )
    return cur.lastrowid


def add_red(raison, personne_id=None, annuaire_id=None):
    data = {"raison": raison, "ajoute_par": "admin",
            "ajoute_par_identifiant": "admin-capture"}
    if personne_id is not None:
        data["personne_id"] = personne_id
    if annuaire_id is not None and "annuaire_id" in cols_lr:
        data["annuaire_id"] = annuaire_id
    keys = [k for k in data if k in cols_lr]
    conn.execute(
        "INSERT INTO liste_rouge (" + ", ".join(keys) + ") VALUES ("
        + ", ".join("?" for _ in keys) + ")",
        tuple(data[k] for k in keys),
    )


dupont = add_personne("DUPONT", "Alice", "eleve", "6A")
martin = add_personne("MARTIN", "Paul", "enseignant", "", annuaire_id="h-0043")
petit = add_personne("PETIT", "Chloé", "eleve", "5B", annuaire_id="h-0044")
add_personne("SANS FICHE", "Un", "eleve", "6B")
add_personne("SANS FICHE", "Deux", "eleve", "6C")
add_personne("SANS FICHE", "Trois", "personnel", "")
add_personne("SANS FICHE", "Quatre", "eleve", "5A")
add_personne("INACTIF", "Cinq", "eleve", "3A", actif=0)
add_personne("BERNARD", "Tom", "personnel", "")

add_red("Matériel non rendu (historique local)", personne_id=dupont)
if VERSION == "after":
    add_red("Signalement porté sur la fiche Annuaire", annuaire_id="h-0042")

for entite, nom_champ, label in (
    ("materiel", "systeme", "Système d'exploitation"),
    ("personne", "classe_hist", "Classe historique"),
):
    if not conn.execute(
        "SELECT 1 FROM champs_personnalises WHERE entite=? AND label=?",
        (entite, label),
    ).fetchone():
        conn.execute(
            "INSERT INTO champs_personnalises "
            "(entite, nom_champ, label, type_champ, options, obligatoire, ordre) "
            "VALUES (?, ?, ?, 'texte', '', 0, 1)",
            (entite, nom_champ, label),
        )
conn.commit()

humains = [
    {"id": "h-0042", "nom": "Durand", "prenom": "Alice", "type_code": "eleve",
     "type_libelle": "Élève", "classe": "6A", "statut": "actif"},
    {"id": "h-0043", "nom": "Martin", "prenom": "Paul", "type_code": "enseignant",
     "type_libelle": "Enseignant", "classe": "", "statut": "actif"},
    {"id": "h-0044", "nom": "Petit", "prenom": "Chloé", "type_code": "eleve",
     "type_libelle": "Élève", "classe": "5B", "statut": "actif"},
    {"id": "h-0045", "nom": "Moreau", "prenom": "Léa", "type_code": "eleve",
     "type_libelle": "Élève", "classe": "4C", "statut": "actif"},
    {"id": "h-0046", "nom": "Bernard", "prenom": "Tom", "type_code": "personnel",
     "type_libelle": "Personnel", "classe": "", "statut": "actif"},
]
corr.ecrire_snapshot(
    corr.chemin_snapshot(database.DATA_DIR),
    corr.normaliser_fiches(humains)[0],
    nom_fichier="capture.json",
    source="test",
)
table = corr.table_vide()
maintenant = datetime.now().isoformat(timespec="seconds")
for pid, aid, nom in ((martin, "h-0043", "MARTIN Paul"),
                      (petit, "h-0044", "PETIT Chloé")):
    table["liens"][str(pid)] = {
        "annuaire_id": aid,
        "nom_local_au_lien": nom,
        "categorie_locale_au_lien": "eleve",
        "confirme_le": maintenant,
        "historique": [],
    }
table["mis_a_jour_le"] = maintenant
corr.ecrire_table(corr.chemin_table(database.DATA_DIR), table)
conn.close()

os.makedirs(database.DATA_DIR, exist_ok=True)
now = datetime.now(timezone.utc).isoformat(timespec="microseconds")
with open(os.path.join(database.DATA_DIR, "admin_auth.json"), "w",
          encoding="utf-8") as handle:
    json.dump({
        "username": "admin",
        "password_hash": generate_password_hash("CapturePass2026!"),
        "must_change_password": False,
        "session_version": 0,
        "password_changed_at": now,
        "updated_at": now,
    }, handle)
print("seed pretgo", VERSION, "ok", database.DATA_DIR)
