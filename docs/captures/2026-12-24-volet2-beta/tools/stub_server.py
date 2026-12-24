"""Serveur stub local FabHome + FabTrack pour les captures du volet 2."""
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 3199
TOKEN = "capture-token"

HUMAINS = {
    "humains": [
        {"id": "h-0042", "nom": "Durand", "prenom": "Alice", "statut": "actif",
         "type_code": "eleve", "type_libelle": "Élève", "classe": "6A"},
        {"id": "h-0043", "nom": "Martin", "prenom": "Paul", "statut": "actif",
         "type_code": "enseignant", "type_libelle": "Enseignant",
         "courriel": "paul.martin@example.org"},
        {"id": "h-0044", "nom": "Petit", "prenom": "Chloé", "statut": "actif",
         "type_code": "eleve", "type_libelle": "Élève", "classe": "5B"},
        {"id": "h-0045", "nom": "Moreau", "prenom": "Léa", "statut": "actif",
         "type_code": "eleve", "type_libelle": "Élève", "classe": "4C"},
        {"id": "h-0046", "nom": "Bernard", "prenom": "Tom", "statut": "actif",
         "type_code": "personnel", "type_libelle": "Personnel"},
        {"id": "h-2953", "nom": "HIRTZ", "prenom": "Benjamin", "statut": "actif",
         "type_code": "personnel", "type_libelle": "Personnel"},
        {"id": "h-0010", "nom": "Martin", "prenom": "Paul", "statut": "actif",
         "type_code": "enseignant", "type_libelle": "Enseignant",
         "courriel": "prof@example.org", "email": "prof@example.org"},
    ]
}

CHAMPS = {
    "version": 1,
    "champs": [
        {"cle": "pretgo.liste_rouge.personne", "app": "pretgo",
         "libelle": "Personne de la liste rouge", "description": "",
         "source": {"mode": "tout", "valeurs": []},
         "choix_multiple": False, "texte_libre": False, "modifiable": True},
        {"cle": "pretgo.emprunteur", "app": "pretgo", "libelle": "Emprunteur",
         "description": "", "source": {"mode": "tout", "valeurs": []},
         "choix_multiple": False, "texte_libre": False, "modifiable": True},
    ],
}

SUMMARY = {
    "total_interventions": 5,
    "total_3d_grammes": 120,
    "total_decoupe_m2": 0,
    "total_papier_feuilles": 0,
    "periode": {"debut": "2026-09-01", "fin": "2026-12-24"},
    "periode_label": "Année scolaire 2026-2027",
    "by_type": [{"nom": "Impression 3D", "couleur": "#f59e0b", "total": 1}],
}

CONSO = {
    "data": [
        {
            "id": 1,
            "date_saisie": "2026-12-20 11:00",
            "type_activite_nom": "Impression 3D",
            "nom_type_activite": "Impression 3D",
            "machine_nom": "Raise 3D Pro 2",
            "nom_machine": "Raise 3D Pro 2",
            "materiau_nom": "PLA",
            "nom_materiau": "PLA",
            "poids_grammes": 42,
            "projet_nom": "Hélice",
            "nom_projet": "Hélice",
            "preparateur_fiche_id": "h-2953",
            "preparateur_annuaire_id": "h-2953",
            "preparateur_nom": "Ancien Nom",
            "nom_preparateur": "Ancien Nom",
            "referent_fiche_id": "h-2953",
            "referent_annuaire_id": "h-2953",
            "referent_nom": "Ancien Nom",
            "nom_referent": "Ancien Nom",
        }
    ],
    "total": 1,
}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _json(self, payload, code=200):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urlsplit(self.path).path
        if path.startswith("/api/annuaire/"):
            if (self.headers.get("X-FabSuite-Token") or "") != TOKEN:
                return self._json({"error": "Jeton absent ou invalide."}, 401)
            if path == "/api/annuaire/humains":
                return self._json(HUMAINS)
            if path == "/api/annuaire/champs-lies":
                return self._json(CHAMPS)
            if path == "/api/annuaire/regles-tri/classements":
                return self._json({"classements": []})
            return self._json({})
        if path in ("/api/stats/school-year-summary", "/api/stats/summary"):
            return self._json(SUMMARY)
        if path == "/api/consommations":
            return self._json(CONSO)
        if path == "/api/stats/depassements":
            return self._json({"rows": []})
        if path == "/missions/api/list":
            return self._json({"missions": []})
        if path == "/api/reference":
            return self._json({})
        return self._json({})


if __name__ == "__main__":
    ThreadingHTTPServer.allow_reuse_address = True
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    print(f"stub ready on {PORT}", flush=True)
    server.serve_forever()
