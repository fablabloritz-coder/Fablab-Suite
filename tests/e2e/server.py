#!/usr/bin/env python3
"""Lance une application FabSuite avec un dossier de données jetable.

Ce script est exécuté dans le dossier de l'application, par la suite e2e.
Il ne sert jamais une installation réelle : la base, les uploads et le compte
admin sont créés dans le dossier temporaire fourni par le test.
"""

import json
import os
import shutil
import sys

E2E_ADMIN_PASSWORD = "E2e-Local-2026!"

APP = sys.argv[1]
PORT = int(sys.argv[2])
DATA_DIR = os.path.abspath(sys.argv[3])

os.makedirs(DATA_DIR, exist_ok=True)
sys.path.insert(0, os.getcwd())

# Ne jamais hériter des chemins ou secrets d'une instance réelle.
for key in (
    "ADMIN_PASSWORD",
    "COOKIE_SECURE",
    "DB_PATH",
    "FABBOARD_PORT",
    "FABHOME_APP_PORT",
    "FABHOME_DATA",
    "FABHOME_DB",
    "FABHOME_SECRET",
    "PORT",
    "UPLOAD_FOLDER",
):
    os.environ.pop(key, None)

BASE_SECRET = (
    "e2e-fabsuite-0123456789abcdefghijklmnopqrstuvwxyz-"
    "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
)
os.environ["FLASK_SECRET_KEY"] = BASE_SECRET


def _expirer_deverrouillage(app_module):
    """Route de test : périme le déverrouillage admin de la session.

    Les applications réelles gardent l'accès admin 30 minutes après une
    identification ou une confirmation. Les scénarios de la fenêtre de
    confirmation périment donc explicitement la session de test avant de
    déclencher l'action protégée.
    """
    from flask import jsonify, session
    import time

    @app_module.app.route("/__e2e__/expirer-deverrouillage")
    def _e2e_expirer_deverrouillage():
        if "admin_unlocked_at" in session:
            session["admin_unlocked_at"] = time.time() - 31 * 60
        return jsonify(ok=True)


def _run(app_module):
    print(f"[e2e] {APP} prêt sur http://127.0.0.1:{PORT}", flush=True)
    _expirer_deverrouillage(app_module)
    app_module.app.run(
        host="127.0.0.1",
        port=PORT,
        debug=False,
        use_reloader=False,
        threaded=True,
    )


# Quatre tuiles reconnues pour la régression visuelle du launchpad : leurs
# illustrations par défaut (static/img/apps/<app>.webp) et leurs libellés sont
# figés pour que les captures de référence restent stables. Les versions sont
# volontairement neutres : une vraie montée de version ne doit pas casser les
# références. Les URLs ne répondent pas : statut « Hors ligne » et favicon
# retiré, sans attente réseau.
VISUAL_APPS = [
    {
        "app": "fabtrack",
        "name": "Fabtrack",
        "version": "1.0.0",
        "status": "running",
        "description": "Machines et production",
        "icon": "bi-activity",
        "color": "#F59E0B",
    },
    {
        "app": "pretgo",
        "name": "PretGo",
        "version": "1.0.0",
        "status": "running",
        "description": "Prêts de matériel",
        "icon": "bi-calendar-check",
        "color": "#F472B6",
    },
    {
        "app": "fabboard",
        "name": "FabBoard",
        "version": "1.0.0",
        "status": "running",
        "description": "Affichage atelier",
        "icon": "bi-display",
        "color": "#A78BFA",
    },
    {
        "app": "fabinventory",
        "name": "FabInventory",
        "version": "1.0.0",
        "status": "running",
        "description": "Inventaire IT",
        "icon": "bi-database",
        "color": "#34D399",
    },
]

if APP in ("fabhome", "fabhome_visual"):
    os.environ["FABHOME_DATA"] = DATA_DIR
    os.environ["FABHOME_DB"] = os.path.join(DATA_DIR, "fabhome.db")
    os.environ["FABHOME_SECRET"] = BASE_SECRET
    import models

    # Une app FabSuite locale suffit pour tester le launchpad et ses statuts.
    # Le launchpad exclut volontairement FabHome de ses propres raccourcis :
    # utiliser app_id="fabhome" rendrait la tuile invisible.
    models.init_db()
    if APP == "fabhome_visual":
        for visual_app in VISUAL_APPS:
            models.create_suite_app(
                f"http://127.0.0.1:9/{visual_app['app']}", visual_app
            )
    else:
        models.create_suite_app(
            f"http://127.0.0.1:{PORT}",
            {
                "app": "e2e",
                "name": "E2E",
                "version": "e2e",
                "status": "running",
                "description": "Hub E2E",
                "icon": "bi-house-heart",
                "color": "#fd7e14",
            },
        )

    import app as app_module

    from fabsuite_core.auth import AdminAuth

    AdminAuth(DATA_DIR).reset_password(E2E_ADMIN_PASSWORD)
    _run(app_module)

elif APP == "fabtrack":
    # Annuaire FabHome simulé localement : depuis FT-8, les choix de personnes
    # viennent uniquement de l'Annuaire (plus de repli local silencieux).
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    class _AnnuaireE2E(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path.split("?", 1)[0] != "/api/annuaire/humains":
                self.send_response(404)
                self.end_headers()
                return
            corps = json.dumps({
                "humains": [{
                    "id": "h-e2e-1",
                    "nom": "E2E Préparateur",
                    "prenom": "",
                    "type_code": "preparateur",
                    "type_libelle": "Préparateur",
                    "statut": "actif",
                }]
            }, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(corps)))
            self.end_headers()
            self.wfile.write(corps)

        def log_message(self, *args):
            return None

    annuaire = ThreadingHTTPServer(("127.0.0.1", 0), _AnnuaireE2E)
    threading.Thread(target=annuaire.serve_forever, daemon=True).start()
    os.environ["FABHOME_URL"] = f"http://127.0.0.1:{annuaire.server_address[1]}"
    os.environ["PRETGO_API_TOKEN"] = "e2e-annuaire-token"

    import models

    models.DATA_DIR = DATA_DIR
    models.DB_PATH = os.path.join(DATA_DIR, "fabtrack.db")
    # Fabtrack initialise au premier accès : on prépare ici la base vide pour
    # que la saisie soit utilisable sans passer par /setup.
    models.init_db()
    models.apply_starter_pack("empty")
    # Données minimales du parcours métier e2e : sans elles, le formulaire
    # n'aurait ni préparateur ni type d'activité à sélectionner.
    db = models.get_db()
    try:
        db.execute(
            "INSERT INTO preparateurs (nom, actif) VALUES (?, 1)",
            ("E2E Préparateur",),
        )
        db.execute(
            "INSERT INTO types_activite (nom, actif) VALUES (?, 1)",
            ("E2E Type",),
        )
        db.commit()
    finally:
        db.close()

    import app as app_module

    from fabsuite_core.auth import AdminAuth

    AdminAuth(DATA_DIR).reset_password(E2E_ADMIN_PASSWORD)
    _run(app_module)

elif APP == "pretgo":
    # Annuaire FabHome simulé : la liste rouge et les emprunteurs suivent
    # désormais les fiches de l'Annuaire (PT-2/PT-5).
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    class _AnnuairePretgoE2E(BaseHTTPRequestHandler):
        def do_GET(self):
            chemin = self.path.split("?", 1)[0]
            if chemin == "/api/annuaire/humains":
                corps_json = {
                    "humains": [{
                        "id": "h-0042",
                        "nom": "Prêt",
                        "prenom": "E2E",
                        "type_code": "enseignant",
                        "type_libelle": "Enseignant",
                        "statut": "actif",
                    }]
                }
            elif chemin == "/api/annuaire/champs-lies":
                corps_json = {
                    "version": 1,
                    "champs": [
                        {
                            "cle": "pretgo.liste_rouge.personne",
                            "app": "pretgo",
                            "libelle": "Personne de la liste rouge",
                            "description": "",
                            "source": {"mode": "tout", "valeurs": []},
                            "choix_multiple": False,
                            "texte_libre": False,
                            "modifiable": True,
                        },
                        {
                            "cle": "pretgo.emprunteur",
                            "app": "pretgo",
                            "libelle": "Emprunteur",
                            "description": "",
                            "source": {"mode": "tout", "valeurs": []},
                            "choix_multiple": False,
                            "texte_libre": False,
                            "modifiable": True,
                        },
                    ],
                }
            else:
                self.send_response(404)
                self.end_headers()
                return
            corps = json.dumps(
                corps_json, ensure_ascii=False
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(corps)))
            self.end_headers()
            self.wfile.write(corps)

        def log_message(self, *args):
            return None

    annuaire = ThreadingHTTPServer(("127.0.0.1", 0), _AnnuairePretgoE2E)
    threading.Thread(target=annuaire.serve_forever, daemon=True).start()
    os.environ[
        "FABHOME_URL"
    ] = f"http://127.0.0.1:{annuaire.server_address[1]}"
    os.environ["PRETGO_API_TOKEN"] = "e2e-pretgo-token"

    import database

    database.DATA_DIR = DATA_DIR
    database.DATABASE_PATH = os.path.join(DATA_DIR, "gestion_prets.db")
    import app as app_module

    from fabsuite_core.auth import AdminAuth

    AdminAuth(DATA_DIR).reset_password(E2E_ADMIN_PASSWORD)

    # Une personne liée à la fiche Annuaire suffit pour le parcours de prêt.
    conn = database.get_db()
    try:
        colonnes = {
            ligne[1]
            for ligne in conn.execute("PRAGMA table_info(personnes)")
        }
        if "annuaire_id" in colonnes:
            conn.execute(
                "INSERT INTO personnes "
                "(nom, prenom, categorie, annuaire_id, annuaire_nom) "
                "VALUES (?, ?, ?, ?, ?)",
                ("E2E", "Prêt", "enseignant", "h-0042", "E2E Prêt"),
            )
        else:
            conn.execute(
                "INSERT INTO personnes (nom, prenom, categorie) "
                "VALUES (?, ?, ?)",
                ("E2E", "Prêt", "enseignant"),
            )
        conn.commit()
    finally:
        conn.close()

    _run(app_module)

elif APP == "fabboard":
    # FabBoard calcule son DATA_DIR depuis son propre dossier : on copie
    # l'application pour que le compte admin et la clé secrète restent dans
    # le dossier temporaire.
    source = os.getcwd()
    work = os.path.join(DATA_DIR, "app")
    shutil.copytree(
        source,
        work,
        ignore=shutil.ignore_patterns(
            "data", "docker-data", ".venv", "venv",
            "__pycache__", "*.pyc", "tests"
        ),
    )
    os.chdir(work)
    sys.path.insert(0, work)

    import models

    models.DB_PATH = os.path.join(DATA_DIR, "fabboard.db")

    import sync_worker

    sync_worker.start_sync_worker = lambda *args, **kwargs: None
    sync_worker.stop_sync_worker = lambda *args, **kwargs: None

    import app as app_module

    from fabsuite_core.auth import AdminAuth

    AdminAuth(app_module.DATA_DIR).reset_password(E2E_ADMIN_PASSWORD)
    _run(app_module)

elif APP == "fabinventory":
    os.environ["DB_PATH"] = os.path.join(DATA_DIR, "fabinventory.db")
    os.environ["UPLOAD_FOLDER"] = os.path.join(DATA_DIR, "uploads")
    os.environ["SECRET_KEY"] = BASE_SECRET
    os.makedirs(os.environ["UPLOAD_FOLDER"], exist_ok=True)

    import app as app_module

    # Un master inventorie minimal alimente la selection « logiciels deja
    # analyses » et la liste de preparation du parcours metier.
    from werkzeug.security import generate_password_hash

    with app_module.app.app_context():
        db = app_module.get_db()
        # Compte de secours local de test : la production n'en crée plus par
        # défaut (Keycloak est la voie normale, le local reste un secours).
        db.execute(
            "INSERT OR IGNORE INTO admin_users "
            "(username, password_hash, role, is_active) "
            "VALUES ('admin', ?, 'admin', 1)",
            (generate_password_hash(E2E_ADMIN_PASSWORD),),
        )
        master_id = db.execute(
            "INSERT INTO masters (pc_name, pc_name_key, workflow_type) "
            "VALUES ('E2E-SOURCE', 'e2e-source', 'inventory')"
        ).lastrowid
        software = [
            {
                "n": "Firefox E2E",
                "v": "128.0",
                "e": "Mozilla",
                "src": "Registre",
                "cat": "main",
            },
            {
                "n": "Blender E2E",
                "v": "4.2",
                "e": "Blender Foundation",
                "src": "Registre",
                "cat": "main",
            },
        ]
        snapshot_id = db.execute(
            "INSERT INTO snapshots "
            "(master_id, scan_date, software_json, total_software) "
            "VALUES (?, '02/12/2026 09:00', ?, ?)",
            (master_id, json.dumps(software), len(software)),
        ).lastrowid
        app_module._upsert_snapshot_software_index(
            db, snapshot_id, master_id, software
        )
        db.commit()

    _run(app_module)

else:
    raise SystemExit(f"Application inconnue : {APP}")
