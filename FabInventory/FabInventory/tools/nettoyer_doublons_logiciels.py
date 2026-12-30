"""Nettoie les doublons de logiciels crees avant les garde-fous (idempotent).

Usage :
    python tools/nettoyer_doublons_logiciels.py [--db CHEMIN] [--apply]

Sans ``--apply``, affiche seulement ce qui serait fait : la base est ouverte
en lecture seule et n'est pas modifiee. Avec ``--apply``, l'outil fusionne
dans une transaction :

- les fiches ``logiciels`` qui partagent une cle de nom normalisee ou un
  alias (on garde la plus ancienne ; versions, plugins, guide, demandes et
  alias sont deplaces, les doublons internes sont fusionnes) ;
- les logiciels ajoutes a la main en double sur un meme master (on garde le
  plus ancien et on complete ses champs vides avec l'autre) ;
- les ajouts manuels qui recoupent deja le dernier scan du master.

Rejouer l'outil sur une base propre ne modifie rien. La base par defaut est
celle de l'application (``DB_PATH``, sinon ``/data/fabinventory.db``) : faire
une sauvegarde avant ``--apply``.
"""
import argparse
import os
import sqlite3
import sys
from urllib.parse import quote

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)

from software_names import software_comparison_key  # noqa: E402

DEFAULT_DB_PATH = "/data/fabinventory.db"


def analyser(conn):
    """Groupes de doublons a fusionner et manuels recouvrant un scan."""
    logiciels = conn.execute(
        "SELECT id, nom FROM logiciels ORDER BY id"
    ).fetchall()
    aliases = conn.execute(
        "SELECT logiciel_id, alias_nom, alias_norm FROM logiciel_aliases"
    ).fetchall()
    noms = {int(row["id"]): str(row["nom"] or "") for row in logiciels}
    parent = {identifiant: identifiant for identifiant in noms}

    def find(identifiant):
        while parent[identifiant] != identifiant:
            parent[identifiant] = parent[parent[identifiant]]
            identifiant = parent[identifiant]
        return identifiant

    def union(gauche, droite):
        racine_g, racine_d = find(gauche), find(droite)
        if racine_g == racine_d:
            return
        if racine_g < racine_d:
            parent[racine_d] = racine_g
        else:
            parent[racine_g] = racine_d

    vus = {}
    for identifiant, nom in noms.items():
        cle = software_comparison_key(nom)
        if not cle:
            continue
        if cle in vus:
            union(vus[cle], identifiant)
        else:
            vus[cle] = identifiant
    for row in aliases:
        identifiant = int(row["logiciel_id"])
        if identifiant not in parent:
            continue
        cle = software_comparison_key(row["alias_norm"] or row["alias_nom"])
        if not cle:
            continue
        if cle in vus:
            union(vus[cle], identifiant)
        else:
            vus[cle] = identifiant

    groupes = {}
    for identifiant in sorted(parent):
        groupes.setdefault(find(identifiant), []).append(identifiant)
    doublons_logiciels = [ids for ids in groupes.values() if len(ids) > 1]

    manuels = conn.execute(
        "SELECT id, master_id, software_name FROM software_manual ORDER BY id"
    ).fetchall()
    cles_scan = {}
    for row in conn.execute(
        "SELECT sm.master_id AS master_id, si.software_name AS software_name "
        "FROM software_manual sm "
        "JOIN latest_snapshots ls ON ls.master_id = sm.master_id "
        "JOIN software_index si ON si.snapshot_id = ls.id "
        "WHERE si.master_id = sm.master_id"
    ).fetchall():
        cles_scan.setdefault(int(row["master_id"]), set()).add(
            software_comparison_key(row["software_name"])
        )

    par_cle = {}
    for row in manuels:
        cle = software_comparison_key(row["software_name"])
        if not cle:
            continue
        par_cle.setdefault((int(row["master_id"]), cle), []).append(row)
    doublons_manuels = []
    manuels_scan = []
    for (master_id, cle), rows in sorted(par_cle.items()):
        if cle in cles_scan.get(master_id, set()):
            manuels_scan.extend(rows)
        elif len(rows) > 1:
            doublons_manuels.append([int(row["id"]) for row in rows])
    return {
        "logiciels": sorted(doublons_logiciels, key=lambda ids: ids[0]),
        "manuels": sorted(doublons_manuels, key=lambda ids: ids[0]),
        "manuels_scan": manuels_scan,
        "noms": noms,
    }


def _fusionner_versions(conn, keep, dup):
    for version in conn.execute(
        "SELECT * FROM logiciel_versions WHERE logiciel_id = ? ORDER BY id",
        (dup,),
    ).fetchall():
        existante = conn.execute(
            "SELECT * FROM logiciel_versions WHERE logiciel_id = ? "
            "AND lower(numero_version) = lower(?) ORDER BY id LIMIT 1",
            (keep, version["numero_version"]),
        ).fetchone()
        if not existante:
            conn.execute(
                "UPDATE logiciel_versions SET logiciel_id = ? WHERE id = ?",
                (keep, version["id"]),
            )
            continue
        # Meme numero : on complete la version gardee avant d'ecarter l'autre.
        champs = {
            colonne: version[colonne]
            for colonne in ("type_licence", "url_download", "commentaires")
            if not str(existante[colonne] or "").strip()
            and str(version[colonne] or "").strip()
        }
        if champs:
            affectations = ", ".join(f"{colonne} = ?" for colonne in champs)
            conn.execute(
                f"UPDATE logiciel_versions SET {affectations} WHERE id = ?",
                (*champs.values(), existante["id"]),
            )
        conn.execute(
            "UPDATE demandes SET version_id = ? WHERE version_id = ?",
            (existante["id"], version["id"]),
        )
        conn.execute(
            "DELETE FROM logiciel_versions WHERE id = ?", (version["id"],)
        )


def _fusionner_plugins(conn, keep, dup):
    for plugin in conn.execute(
        "SELECT * FROM logiciel_plugins WHERE logiciel_id = ? ORDER BY id",
        (dup,),
    ).fetchall():
        existant = conn.execute(
            "SELECT * FROM logiciel_plugins WHERE logiciel_id = ? "
            "AND lower(nom) = lower(?) ORDER BY id LIMIT 1",
            (keep, plugin["nom"]),
        ).fetchone()
        if not existant:
            conn.execute(
                "UPDATE logiciel_plugins SET logiciel_id = ? WHERE id = ?",
                (keep, plugin["id"]),
            )
            continue
        if int(plugin["optionnel"] or 0) == 0 and int(existant["optionnel"] or 0) == 1:
            conn.execute(
                "UPDATE logiciel_plugins SET optionnel = 0 WHERE id = ?",
                (existant["id"],),
            )
        for lien in conn.execute(
            "SELECT demande_id FROM demande_plugins WHERE plugin_id = ?",
            (plugin["id"],),
        ).fetchall():
            deja = conn.execute(
                "SELECT 1 FROM demande_plugins "
                "WHERE demande_id = ? AND plugin_id = ?",
                (lien["demande_id"], existant["id"]),
            ).fetchone()
            if deja:
                conn.execute(
                    "DELETE FROM demande_plugins "
                    "WHERE demande_id = ? AND plugin_id = ?",
                    (lien["demande_id"], plugin["id"]),
                )
            else:
                conn.execute(
                    "UPDATE demande_plugins SET plugin_id = ? "
                    "WHERE demande_id = ? AND plugin_id = ?",
                    (existant["id"], lien["demande_id"], plugin["id"]),
                )
        conn.execute(
            "DELETE FROM logiciel_plugins WHERE id = ?", (plugin["id"],)
        )


def _fusionner_guides(conn, keep, dup):
    garde = conn.execute(
        "SELECT * FROM logiciel_guides WHERE logiciel_id = ?", (keep,)
    ).fetchone()
    autre = conn.execute(
        "SELECT * FROM logiciel_guides WHERE logiciel_id = ?", (dup,)
    ).fetchone()
    if not autre:
        return
    if not garde:
        conn.execute(
            "UPDATE logiciel_guides SET logiciel_id = ? WHERE id = ?",
            (keep, autre["id"]),
        )
        return
    markdown = str(garde["guide_markdown"] or "")
    markdown_autre = str(autre["guide_markdown"] or "")
    if markdown_autre and markdown_autre not in markdown:
        markdown = (
            f"{markdown}\n\n---\n\n{markdown_autre}" if markdown else markdown_autre
        )
    champs = {"guide_markdown": markdown}
    for colonne in ("comptes_info", "troubleshooting_json"):
        if not str(garde[colonne] or "").strip() and str(autre[colonne] or "").strip():
            champs[colonne] = autre[colonne]
    affectations = ", ".join(f"{colonne} = ?" for colonne in champs)
    conn.execute(
        f"UPDATE logiciel_guides SET {affectations}, "
        "updated_at = CURRENT_TIMESTAMP WHERE id = ?",
        (*champs.values(), garde["id"]),
    )
    conn.execute("DELETE FROM logiciel_guides WHERE id = ?", (autre["id"],))


def _fusionner_logiciels(conn, ids):
    keep, duplicates = ids[0], ids[1:]
    for dup in duplicates:
        autre = conn.execute(
            "SELECT * FROM logiciels WHERE id = ?", (dup,)
        ).fetchone()
        garde = conn.execute(
            "SELECT * FROM logiciels WHERE id = ?", (keep,)
        ).fetchone()
        if not autre or not garde:
            continue
        champs = {}
        for colonne in ("categorie", "categorie_inventaire", "description"):
            if not str(garde[colonne] or "").strip() and str(
                autre[colonne] or ""
            ).strip():
                champs[colonne] = autre[colonne]
        if not int(garde["dans_pack_base"] or 0) and int(
            autre["dans_pack_base"] or 0
        ):
            champs["dans_pack_base"] = 1
        if not int(garde["actif"] or 0) and int(autre["actif"] or 0):
            champs["actif"] = 1
        if champs:
            affectations = ", ".join(f"{colonne} = ?" for colonne in champs)
            conn.execute(
                f"UPDATE logiciels SET {affectations} WHERE id = ?",
                (*champs.values(), keep),
            )

        _fusionner_versions(conn, keep, dup)
        _fusionner_plugins(conn, keep, dup)
        _fusionner_guides(conn, keep, dup)
        conn.execute(
            "UPDATE demandes SET logiciel_id = ? WHERE logiciel_id = ?",
            (keep, dup),
        )
        for alias in conn.execute(
            "SELECT id, alias_norm FROM logiciel_aliases WHERE logiciel_id = ? "
            "ORDER BY id",
            (dup,),
        ).fetchall():
            deja = conn.execute(
                "SELECT id FROM logiciel_aliases WHERE logiciel_id = ? "
                "AND alias_norm = ?",
                (keep, alias["alias_norm"]),
            ).fetchone()
            if deja:
                conn.execute(
                    "DELETE FROM logiciel_aliases WHERE id = ?", (alias["id"],)
                )
            else:
                conn.execute(
                    "UPDATE logiciel_aliases SET logiciel_id = ? WHERE id = ?",
                    (keep, alias["id"]),
                )
        conn.execute("DELETE FROM logiciels WHERE id = ?", (dup,))


def _fusionner_manuels(conn, ids):
    keep, duplicates = ids[0], ids[1:]
    for dup in duplicates:
        garde = conn.execute(
            "SELECT * FROM software_manual WHERE id = ?", (keep,)
        ).fetchone()
        autre = conn.execute(
            "SELECT * FROM software_manual WHERE id = ?", (dup,)
        ).fetchone()
        if not garde or not autre:
            continue
        champs = {}
        for colonne in ("software_version", "software_editor"):
            if not str(garde[colonne] or "").strip() and str(
                autre[colonne] or ""
            ).strip():
                champs[colonne] = autre[colonne]
        note = str(garde["note"] or "").strip()
        note_autre = str(autre["note"] or "").strip()
        if note_autre and note_autre not in note:
            champs["note"] = f"{note} ; {note_autre}" if note else note_autre
        if champs:
            affectations = ", ".join(f"{colonne} = ?" for colonne in champs)
            conn.execute(
                f"UPDATE software_manual SET {affectations}, "
                "updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (*champs.values(), keep),
            )
        conn.execute("DELETE FROM software_manual WHERE id = ?", (dup,))


def nettoyer(conn, apply=False):
    """Analyse la base et, avec ``apply=True``, applique les fusions."""
    rapport = analyser(conn)
    resume = {
        "logiciels_groupes": len(rapport["logiciels"]),
        "logiciels_supprimes": sum(
            len(ids) - 1 for ids in rapport["logiciels"]
        ),
        "manuels_supprimes": sum(len(ids) - 1 for ids in rapport["manuels"]),
        "manuels_scan_supprimes": len(rapport["manuels_scan"]),
    }
    if apply and (
        rapport["logiciels"] or rapport["manuels"] or rapport["manuels_scan"]
    ):
        conn.execute("PRAGMA foreign_keys = ON")
        with conn:
            for ids in rapport["logiciels"]:
                _fusionner_logiciels(conn, ids)
            for ids in rapport["manuels"]:
                _fusionner_manuels(conn, ids)
            for row in rapport["manuels_scan"]:
                conn.execute(
                    "DELETE FROM software_manual WHERE id = ?", (row["id"],)
                )
    return resume, rapport


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Nettoie les doublons de logiciels FabInventory (idempotent)."
    )
    parser.add_argument(
        "--db",
        default=os.environ.get("DB_PATH", DEFAULT_DB_PATH),
        help="chemin de la base SQLite (defaut : DB_PATH ou /data/fabinventory.db)",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="applique les fusions (sans cette option : simple rapport)",
    )
    args = parser.parse_args(argv)
    if not os.path.exists(args.db):
        print(f"Base introuvable : {args.db}", file=sys.stderr)
        return 1
    try:
        if args.apply:
            conn = sqlite3.connect(args.db)
        else:
            conn = sqlite3.connect(
                f"file:{quote(os.path.abspath(args.db))}?mode=ro", uri=True
            )
        conn.row_factory = sqlite3.Row
        resume, rapport = nettoyer(conn, apply=args.apply)
        noms = rapport["noms"]
        for ids in rapport["logiciels"]:
            print(
                "logiciels a fusionner : "
                + " | ".join(
                    f"{identifiant} {noms.get(identifiant, '')}"
                    for identifiant in ids
                )
            )
        for ids in rapport["manuels"]:
            print(
                "logiciels manuels a fusionner : "
                + ", ".join(str(identifiant) for identifiant in ids)
            )
        for row in rapport["manuels_scan"]:
            print(
                "ajout manuel recouvrant le dernier scan : "
                f"{row['software_name']} (master {row['master_id']})"
            )
        if not (
            rapport["logiciels"] or rapport["manuels"] or rapport["manuels_scan"]
        ):
            print("Aucun doublon de logiciel detecte.")
            return 0
        if args.apply:
            print(
                "Fusion appliquee : "
                f"{resume['logiciels_supprimes']} fiche(s) logiciel, "
                f"{resume['manuels_supprimes']} entree(s) manuelle en double et "
                f"{resume['manuels_scan_supprimes']} ajout(s) manuel(s) deja "
                "dans le scan supprime(s)."
            )
        else:
            print(
                "Simulation : "
                f"{resume['logiciels_supprimes']} fiche(s) logiciel, "
                f"{resume['manuels_supprimes']} entree(s) manuelle en double et "
                f"{resume['manuels_scan_supprimes']} ajout(s) manuel(s) deja "
                "dans le scan seraient supprime(s). "
                "Relancer avec --apply pour appliquer."
            )
        return 0
    except sqlite3.Error as erreur:
        print(f"Base illisible : {erreur}", file=sys.stderr)
        return 1
    finally:
        if "conn" in locals():
            conn.close()


if __name__ == "__main__":
    sys.exit(main())
