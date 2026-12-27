#!/usr/bin/env python3
"""Captures avant/apres de la refonte du parcours graphique FabHome.

La maquette n'est pas une modification de `web/` : le script sert les vrais
fichiers de la branche beta (commit e4720663 par defaut, ou `--web-dir`) avec un
faux `/eel.js`, injecte un jeu de donnees unique, puis :

  * capture « avant » : page beta telle quelle ;
  * capture « apres » : meme page + `refonte_mockup.css` et
    `refonte_mockup.js`, qui deplacent et renomment les cartes existantes.

Les deux versions utilisent le meme viewport (1440 x 1000), le meme jeu de
donnees (etat de la beta reelle au 20/12/2026 pour le mode simple pret, serveur
neuf simule pour le mode simple a preparer) et le meme cadrage par ecran.

Prerequis : `pip install playwright==1.65.3` puis `playwright install chromium`.

    python3 tools/gui_capture/capture_refonte_gui.py --web-dir <dossier web beta>
"""

from __future__ import annotations

import argparse
import http.server
import json
import re
import sys
import threading
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs" / "captures" / "refonte-gui"
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

import capture_gui as base  # noqa: E402
from fabsuite_health import build_health_report  # noqa: E402

VIEWPORT = {"width": 1440, "height": 1000}
FREEZE_CSS = base.FREEZE_CSS

EEL_STUB = r"""
window.eel = new Proxy({}, {
  get(_cible, nom) {
    if (nom === "then") return undefined;
    if (nom === "expose") return () => {};
    const simples = {
      get_state: () => window.__eelState || {},
      simple_plan: () => window.__eelPlan || {},
      simple_repair_scan: () => window.__eelRepair || {},
      simple_repair_action: () => window.__eelRepair || {},
      simple_backup_settings: () => window.__eelBackupSettings || {},
      notify_status: () => window.__eelNotifyStatus || {},
      notify_preview: () => ({}),
      notify_test: () => ({}),
      simple_save_backup_settings: () => ({}),
      suite_admin_state: () => window.__eelSuiteAdmin || { connected: true, sso: true },
      suite_admin_reset: () => ({}),
      postes_list: () => window.__eelPostes || { ok: true, postes: [] },
      poste_add: () => ({ ok: true }),
      poste_revoke: () => ({ ok: true }),
      health_report: () => window.__eelHealth || {},
      keycloak_state: () => window.__eelKeycloak || {},
      keycloak_action: () => ({ ok: true, message: "Action simulee pour la maquette." }),
      beta_status: () => window.__eelBeta || {},
      entretien_status: () => window.__eelEntretien || {},
      outils_status: () => window.__eelOutils || { ok: true, tools: [] },
      outils_open_url: () => ({ ok: true }),
      outils_open_logs: () => ({ ok: true }),
      outils_restart: () => ({ ok: true, message: "Redémarrage simulé." }),
      outils_backup: () => ({ ok: true, message: "Sauvegarde simulée." }),
      outils_reset_password: () => ({ ok: true, message: "Réinitialisation simulée." }),
      outils_credentials: () =>
        window.__eelOutilsCredentials || {
          ok: true,
          outil: "glitchtip",
          label: "GlitchTip",
          url: "http://192.168.1.65:5800",
          identifiant: "admin@fabsuite.local",
          mot_de_passe: "EXEMPLE-MOT-DE-PASSE-NON-REEL",
          cree_le: "2026-12-27T14:50:00+00:00",
          note: "Compte admin dédié FabLab Suite.",
        },
      maintenance_status: () => window.__eelMaintenance || {},
      maintenance_logs: () => window.__eelMaintenanceLogs || { text: "Aucun log récent." },
      verify_timer_status: () => window.__eelVerifyTimer || {},
      backup_timer_status: () => window.__eelBackupTimer || {},
      backup_freshness: () => window.__eelBackupFreshness || {},
      offsite_status: () => window.__eelOffsite || {},
      offsite_task_status: () => window.__eelOffsiteTask || {},
      desktop_shortcut_status: () => ({ available: false }),
      connexion_au_demarrage: () => ({ etat: "connecte" }),
      test_ssh_connection: () => ({ ok: true }),
      refresh_actions_state: () => ({}),
      set_state: () => ({}),
    };
    return (...args) => () => {
      if (Object.prototype.hasOwnProperty.call(simples, nom)) {
        return Promise.resolve(simples[nom](...args));
      }
      return Promise.resolve({});
    };
  },
});
"""

# ── Jeu de donnees : etat de la beta reelle au 20/12/2026 (sans secret) ──

ETAT_BETA = {
    "host": "192.168.1.65",
    "user": "steven",
    "target": "steven@192.168.1.65",
    "port": "22",
    "auth": "password",
    "run_mode": "ssh",
}
VERSIONS_BETA = {
    "stable_commit": "0cad7f7",
    "stable_date": "2026-12-18",
    "stable_installed": True,
    "beta_commit": "e472066",
    "beta_date": "2026-12-20",
    "beta_installed": True,
    "beta_containers": 5,
    "beta_local_seulement": 0,
    "stable_local_seulement": 0,
}
ADRESSES_BETA = [
    {"nom": "FabHome", "url": "http://192.168.1.65:3101", "note": ""},
    {"nom": "Fabtrack", "url": "http://192.168.1.65:5655", "note": ""},
    {"nom": "PretGo", "url": "http://192.168.1.65:5100", "note": ""},
    {"nom": "FabBoard", "url": "http://192.168.1.65:5680", "note": ""},
    {"nom": "FabInventory", "url": "http://192.168.1.65:5690", "note": ""},
]
PLAN_BETA = {
    "ok": True,
    "installed": True,
    "update_available": False,
    "exposition": "local",
    "connexion": "sso",
    "connexion_suggeree": "sso",
    "sso_available": True,
    "keycloak_ready": True,
    "keycloak_etat": "pret",
    "keycloak_mode": "local",
    "keycloak_message": "Keycloak répond : les 5 applications sont branchées.",
    "apps_connected": True,
    "first_account_ready": True,
    "first_account_username": "admin",
    "addresses": ADRESSES_BETA,
}
PLAN_FRAIS = {
    "ok": True,
    "installed": False,
    "update_available": False,
    "exposition": "local",
    "connexion": "local",
    "connexion_suggeree": "sso",
    "sso_available": False,
    "keycloak_ready": False,
    "keycloak_etat": "",
    "keycloak_mode": "local",
    "keycloak_message": "",
    "apps_connected": False,
    "first_account_ready": False,
    "first_account_username": "admin",
    "addresses": [],
}
KEYCLOAK_BETA = {
    "ok": True,
    "mode": "local",
    "etat": "pret",
    "message": "Keycloak répond : les 5 applications sont branchées.",
    "version": "26.0",
    "port": 8080,
    "issuer": "http://192.168.1.65:8080/realms/fabsuite",
    "issuer_local": "http://192.168.1.65:8080/realms/fabsuite",
    "console_url": "http://192.168.1.65:8080",
    "realm": "fabsuite",
    "console_username": "kcadmin",
    "shared_username": "admin",
    "console_note": "",
    "clients": [
        {
            "app": app,
            "client_id": app,
            "secret_configure": True,
            "redirect_uris": [f"http://192.168.1.65:{port}/*"],
        }
        for app, port in (
            ("fabhome", 3101),
            ("fabtrack", 5655),
            ("pretgo", 5100),
            ("fabboard", 5680),
            ("fabinventory", 5690),
        )
    ],
}
POSTES = {
    "ok": True,
    "postes": [
        {
            "id": "p-1a2b3c4d",
            "nom": "Comptoir prêts",
            "cree_le": "2026-12-12 09:10:00",
            "cree_par": "steven",
            "revoque_le": "",
            "liens": [
                {"app": "Fabtrack", "url": "http://192.168.1.65:5655/fabsuite/poste/activer?poste=p-1a2b3c4d&code=exemple"},
                {"app": "PretGo", "url": "http://192.168.1.65:5100/fabsuite/poste/activer?poste=p-1a2b3c4d&code=exemple"},
            ],
        },
        {
            "id": "p-9f8e7d6c",
            "nom": "Comptoir atelier",
            "cree_le": "2026-11-20 14:00:00",
            "cree_par": "steven",
            "revoque_le": "2026-12-01 17:30:00",
            "liens": [],
        },
    ],
}

OIDC_ENV = "\n".join(
    ["FABSUITE_DOMAINE=fablab.exemple", "FABSUITE_OIDC_ENABLED=1"]
    + ["FABSUITE_OIDC_ISSUER=http://192.168.1.65:8080/realms/fabsuite"]
    + [
        f"{app}_{suffix}={value}"
        for app in ("FABHOME", "FABTRACK", "PRETGO", "FABBOARD", "FABINVENTORY")
        for suffix, value in (
            ("OIDC_CLIENT_ID", app.lower()),
            ("OIDC_CLIENT_SECRET", "exemple"),
            ("OIDC_REDIRECT_URL", f"http://192.168.1.65:3101/{app.lower()}"),
        )
    ]
)


def rapport_beta() -> dict:
    return build_health_report(
        env_text=OIDC_ENV + "\n",
        env_file="/home/steven/fablab-suite-beta/fabsuite-ubuntu.env",
        containers=[base._conteneur(app) for app in base.APPS],
        backup={
            "snapshots": 4,
            "valid": 4,
            "invalid": 0,
            "quarantined": 0,
            "stale": "0",
            "age_days": 0.1,
            "last": "/home/steven/backups/suite-2026-12-20-033000",
        },
        backup_timer=base._timer("Sun 2026-12-21 03:30:00 CET"),
        verify_timer=base._timer("Sun 2026-12-21 04:30:00 CET"),
        notify=base._notify(),
        apps=base._apps(),
        offsite={
            "dest": "D:\\copies-fabsuite",
            "freshness": {"state": "ok", "jours": 0, "age_seconds": 7200, "snapshot": "suite-2026-12-20-033000"},
        },
        pretgo_logs="pretgo demarre, aucun refus",
        icons_count=8,
        generated_at="2026-12-20T17:10:00+01:00",
    )


def etats_backend() -> dict:
    timer = {
        "installed": True,
        "active": "active (waiting)",
        "enabled": "enabled",
        "next": "2026-12-21T03:30:00+01:00",
        "marker": "",
        "last_code": "0",
        "last_at": "2026-12-20 03:30:00",
        "last_run": "2026-12-20 03:30:00",
        "last_result": "succes",
        "manual": "",
        "calendar": "Sun *-*-* 03:30:00",
        "schedule": "tous les jours à 03:30",
    }
    verify = dict(timer, next="2026-12-21T04:30:00+01:00", calendar="Sun *-*-* 04:30:00")
    entretien = {
        "installed": True,
        "active": "active",
        "dernier": {"date": "2026-12-13T04:00:00", "espace": 1288490188},
        "last_run": "2026-12-13T04:00:00",
        "next": "dimanche 27/12/2026 à 04:00",
        "invalid_age_days": 14,
        "journal_max": "300M",
        "calendar": "Sun *-*-* 04:00:00",
    }
    maintenance = {
        "read_at": "2026-12-20T17:10:00+01:00",
        "disk": {"total_bytes": 98 * 1024**3, "free_bytes": 61 * 1024**3, "mount": "/"},
        "docker": {
            "mode": "json",
            "total_label": "2,4 Go",
            "rows": [
                {"type": "images", "count": "12", "size": "1,8 Go", "reclaimable": "420 Mo"},
                {"type": "containers", "count": "10", "size": "180 Mo", "reclaimable": "0 o"},
                {"type": "volumes", "count": "8", "size": "420 Mo", "reclaimable": "0 o"},
                {"type": "build_cache", "count": "0", "size": "0 o", "reclaimable": "0 o"},
            ],
        },
        "containers": {"count": 0, "rows": []},
        "backup": {
            "snapshots": 4,
            "valid": 4,
            "invalid": 0,
            "quarantined": 0,
            "stale": "0",
            "age_days": 0.5,
            "status": "ok",
            "volume": "volume fabsuite-backups",
            "last": "/home/steven/backups/suite-2026-12-20-033000",
            "last_name": "suite-2026-12-20-033000",
            "last_size": "210 Mo",
            "offsite": r"D:\copies-fabsuite",
        },
        "journal": {"size": "248 Mo"},
        "logs": {"apps": "fabhome 17:02:11 conteneur demarre\nfabtrack 17:02:18 pret", "timers": "backup.timer actif"},
    }
    outils = {
        "ok": True,
        "unknown": False,
        "error": "",
        "action": "",
        "tools": [
            {
                "id": "glitchtip", "label": "GlitchTip", "state": "running",
                "state_label": "en marche", "detail": "", "version": "6.2.6",
                "description": "Remonte les erreurs des apps pour comprendre ce qui plante.",
                "memory": "84 Mo / 256 Mo", "can_open": True, "can_logs": True,
                "can_restart": True, "can_backup": True, "can_reset_password": True,
                "has_credentials": True, "identifiant": "admin@fabsuite.local",
            },
            {
                "id": "dozzle", "label": "Dozzle", "state": "running",
                "state_label": "en marche", "detail": "", "version": "11.6.7",
                "description": "Affiche les journaux des conteneurs, sans terminal.",
                "memory": "18 Mo / 64 Mo", "can_open": True, "can_logs": True,
                "can_restart": True, "can_backup": False, "can_reset_password": False,
                "has_credentials": True, "identifiant": "Steven",
            },
            {
                "id": "beszel", "label": "Beszel", "state": "running",
                "state_label": "en marche", "detail": "", "version": "0.21.2",
                "description": "Montre la mémoire, le processeur et le disque en direct.",
                "memory": "31 Mo / 64 Mo", "can_open": True, "can_logs": True,
                "can_restart": True, "can_backup": False, "can_reset_password": False,
                "has_credentials": True, "identifiant": "contact@example.org",
            },
            {
                "id": "diun", "label": "Diun", "state": "running",
                "state_label": "en marche", "detail": "", "version": "4.34.0",
                "description": "Prévient quand une image a une nouvelle version disponible.",
                "memory": "22 Mo / 64 Mo", "can_open": False, "can_logs": True,
                "can_restart": True, "can_backup": False, "can_reset_password": False,
            },
            {
                "id": "healthchecks", "label": "Healthchecks", "state": "running",
                "state_label": "en marche", "detail": "", "version": "5.0.3",
                "description": "Surveille les tâches prévues : sauvegardes et reboot.",
                "memory": "244 Mo / 384 Mo", "can_open": True, "can_logs": True,
                "can_restart": True, "can_backup": False, "can_reset_password": False,
                "has_credentials": True, "identifiant": "contact@example.org",
            },
        ],
    }
    return {
        "state": ETAT_BETA,
        "plan": PLAN_BETA,
        "plan_frais": PLAN_FRAIS,
        "health": rapport_beta(),
        "keycloak": KEYCLOAK_BETA,
        "beta": VERSIONS_BETA,
        "postes": POSTES,
        "entretien": entretien,
        "outils": outils,
        "maintenance": maintenance,
        "verify_timer": verify,
        "backup_timer": timer,
        "backup_freshness": {
            "snapshots": 4,
            "last": "suite-2026-12-20-033000",
            "age_seconds": 3600 * 14,
        },
        "notify": {
            "webhook": True,
            "email": True,
            "test_at": "2026-12-19 10:00:00",
            "test_ok": True,
            "backup": {"present": True, "state": "inactif", "alert_at": ""},
            "verify": {"present": True, "state": "inactif", "alert_at": ""},
        },
        "offsite": {
            "dest": "D:\\copies-fabsuite",
            "hour": "12:30",
            "freshness": {
                "state": "ok",
                "jours": 0,
                "age_seconds": 7200,
                "snapshot": "suite-2026-12-20-033000",
            },
            "task": {"installed": True, "active": True},
        },
    }


def servir(web_dir: Path, port: int) -> http.server.ThreadingHTTPServer:
    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(web_dir), **kwargs)

        def do_GET(self):
            if urlparse(self.path).path == "/eel.js":
                body = EEL_STUB.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/javascript; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            super().do_GET()

        def log_message(self, *args):
            pass

    return http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)


def preparer_page(page, data: dict, plan: dict) -> None:
    page.evaluate(
        """(data) => {
            if (typeof window.applyBackendState === "function") {
                window.applyBackendState(data.state || { run_mode: "ssh" });
            }
            if (typeof window.set_actions_enabled === "function") {
                window.set_actions_enabled(true);
            }
            if (typeof window.set_connection_status === "function") {
                window.set_connection_status("Connecté", true);
            }
        }""",
        data,
    )
    lignes = [ligne for ligne, _tag in base.JOURNAL_SAIN]
    tags = [tag for _ligne, tag in base.JOURNAL_SAIN]
    page.evaluate(
        """([lignes, tags, data]) => {
            for (let i = 0; i < lignes.length; i += 1) {
                if (typeof window.log_append === "function") {
                    window.log_append(lignes[i], tags[i]);
                }
            }
            if (typeof window.setSimpleChannelsFromStatus === "function") {
                window.setSimpleChannelsFromStatus(data.beta);
            }
            if (typeof window.setSimpleChannel === "function") {
                window.setSimpleChannel("bêta");
            }
            if (typeof window.renderHealthReport === "function") {
                window.renderHealthReport(data.health);
            }
            if (typeof window.setSimpleChannelsFromStatus === "function") {
                window.setSimpleChannelsFromStatus(data.beta);
            }
        }""",
        [lignes, tags, data],
    )


def capturer(page, fichier: str) -> None:
    page.wait_for_timeout(180)
    cible = OUT / fichier
    cible.parent.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(cible))
    print(f"ecrit {cible.relative_to(ROOT)}")


def appliquer_apres(page) -> None:
    page.add_style_tag(path=str(HERE / "refonte_mockup.css"))
    page.add_script_tag(path=str(HERE / "refonte_mockup.js"))


def main() -> int:
    global OUT
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--web-dir",
        default=str(ROOT / "web"),
        help="dossier web/ beta a servir (ex. export du commit e4720663)",
    )
    parser.add_argument("--out", default=str(OUT))
    args = parser.parse_args()
    OUT = Path(args.out).resolve()
    web_dir = Path(args.web_dir).resolve()
    if not (web_dir / "index.html").is_file():
        print(f"index.html introuvable dans {web_dir}", file=sys.stderr)
        return 2

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("playwright est requis : pip install playwright==1.65.3", file=sys.stderr)
        return 2

    OUT.mkdir(parents=True, exist_ok=True)
    port = base._free_port()
    serveur = servir(web_dir, port)
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{port}/index.html"
    data = etats_backend()
    print(f"web : {web_dir} · sante : {data['health']['state']}")

    with sync_playwright() as p:
        navigateur = p.chromium.launch()

        def nouvelle_page(plan: dict):
            contexte = navigateur.new_context(
                viewport=VIEWPORT, device_scale_factor=1, locale="fr-FR"
            )
            init = {
                "state": data["state"],
                "plan": plan,
                "health": data["health"],
                "keycloak": data["keycloak"],
                "beta": data["beta"],
                "postes": data["postes"],
                "entretien": data["entretien"],
                "outils": data.get("outils", {"ok": True, "tools": []}),
                "maintenance": data["maintenance"],
                "maintenanceLogs": {"text": "fabhome 17:02:11 conteneur demarre\nfabtrack 17:02:18 pret\npretgo 17:02:20 pret"},
                "verifyTimer": data["verify_timer"],
                "backupTimer": data["backup_timer"],
                "backupFreshness": data["backup_freshness"],
                "notify": data["notify"],
                "offsite": data["offsite"],
                "offsiteTask": {"available": True, "installed": True, "state": "actif", "last": "20/12/2026 12:30", "next": "21/12/2026 12:30", "result": 0},
                "suiteAdmin": {"connected": True, "sso": True},
            }
            contexte.add_init_script(
                "window.__eelState = %s; window.__eelPlan = %s; window.__eelHealth = %s; "
                "window.__eelKeycloak = %s; window.__eelBeta = %s; window.__eelPostes = %s; "
                "window.__eelEntretien = %s; window.__eelOutils = %s; window.__eelMaintenance = %s; window.__eelMaintenanceLogs = %s; "
                "window.__eelVerifyTimer = %s; window.__eelBackupTimer = %s; "
                "window.__eelBackupFreshness = %s; window.__eelNotifyStatus = %s; "
                "window.__eelOffsite = %s; window.__eelOffsiteTask = %s; window.__eelSuiteAdmin = %s; "
                "window.__eelRepair = %s; window.__eelBackupSettings = %s;"
                % tuple(
                    json.dumps(v, ensure_ascii=False)
                    for v in (
                        init["state"],
                        init["plan"],
                        init["health"],
                        init["keycloak"],
                        init["beta"],
                        init["postes"],
                        init["entretien"],
                        init["outils"],
                        init["maintenance"],
                        init["maintenanceLogs"],
                        init["verifyTimer"],
                        init["backupTimer"],
                        init["backupFreshness"],
                        init["notify"],
                        init["offsite"],
                        init["offsiteTask"],
                        init["suiteAdmin"],
                        base.REPAIR_SAIN,
                        base.BACKUP_SETTINGS_AUCUNE,
                    )
                )
            )
            page = contexte.new_page()
            page.goto(url)
            page.wait_for_function("() => document.fonts.status === 'loaded'")
            page.add_style_tag(content=FREEZE_CSS)
            page.wait_for_selector("#firstRun.d-none", state="attached")
            return contexte, page

        def cadrer_debut(page, selecteur: str) -> None:
            page.evaluate(
                """(sel) => {
                    const el = document.querySelector(sel);
                    const shell = document.querySelector('.simple-shell');
                    if (!el) return;
                    if (shell && shell.classList.contains('simple-shell')) {
                        const top = el.getBoundingClientRect().top
                          + shell.scrollTop - shell.getBoundingClientRect().top - 12;
                        shell.scrollTop = Math.max(0, top);
                    } else {
                        el.scrollIntoView({ block: 'start' });
                    }
                }""",
                selecteur,
            )

        def simple(plan: dict, apres: bool, nom: str) -> None:
            contexte, page = nouvelle_page(plan)
            try:
                page.evaluate("() => window.setInterfaceMode && window.setInterfaceMode(false, false)")
                preparer_page(page, data, plan)
                page.wait_for_function(
                    "() => document.getElementById('simpleSetupNote').textContent.length > 0"
                )
                if apres:
                    appliquer_apres(page)
                    page.evaluate("(plan) => window.applyMockupSimple(plan)", plan)
                cadrer_debut(page, "#simpleSetup")
                capturer(page, nom)
            finally:
                contexte.close()

        # ── Mode simple : serveur beta reel, pret ──
        simple(PLAN_BETA, False, "01-simple-pret-avant.png")
        simple(PLAN_BETA, True, "02-simple-pret-apres.png")
        # ── Mode simple : serveur neuf, tout est a preparer ──
        simple(PLAN_FRAIS, False, "03-simple-a-preparer-avant.png")
        simple(PLAN_FRAIS, True, "04-simple-a-preparer-apres.png")

        def avance(apres: bool, vue: str, nom: str, action=None) -> None:
            contexte, page = nouvelle_page(PLAN_BETA)
            try:
                page.evaluate("() => window.setInterfaceMode && window.setInterfaceMode(true, false)")
                preparer_page(page, data, PLAN_BETA)
                if apres:
                    appliquer_apres(page)
                    page.evaluate("() => window.applyMockupAvance()")
                # Ouvre la vue demandee (ou la carte avant transformation).
                if action:
                    action(page)
                else:
                    page.click(f'#mainNav [data-view="{vue}"]')
                page.wait_for_timeout(250)
                capturer(page, nom)
            finally:
                contexte.close()

        def ouvrir_avant_sante_carte(page, selecteur: str) -> None:
            page.click('#mainNav [data-view="sante"]')
            page.wait_for_timeout(250)
            page.evaluate(
                """(sel) => {
                    const el = document.querySelector(sel);
                    if (el) el.scrollIntoView({ block: 'start' });
                }""",
                selecteur,
            )

        def ouvrir_apres_vue(page, vue: str, selecteur=None) -> None:
            page.click(f'#mainNav [data-view="{vue}"]')
            page.wait_for_timeout(300)
            if selecteur:
                page.evaluate(
                    """(sel) => {
                        const el = document.querySelector(sel);
                        if (el) el.scrollIntoView({ block: 'start' });
                    }""",
                    selecteur,
                )

        # ── Mode avance, vue par vue ──
        # Sante
        avance(False, "sante", "05-avance-sante-avant.png")
        avance(True, "sante", "06-avance-sante-apres.png")
        # Installation (stable, onglet Serveur SSH)
        def montrer_ssh(page):
            page.click('#mainNav [data-view="installation"]')
            page.wait_for_timeout(150)
            page.click("#sshTab")
            page.wait_for_timeout(250)
            page.evaluate("() => { const el = document.getElementById('view-installation'); if (el) el.scrollIntoView({block:'start'}); }")

        def montrer_ssh_apres(page):
            page.click('#mainNav [data-view="installation"]')
            page.wait_for_timeout(150)
            page.click("#sshTab")
            page.wait_for_timeout(250)
            page.evaluate("() => { const el = document.querySelector('.view-container'); if (el) el.scrollTop = 0; }")

        avance(False, "installation", "07-avance-installation-avant.png", montrer_ssh)
        avance(True, "installation", "08-avance-installation-apres.png", montrer_ssh_apres)

        # Canal beta : avant dans sa vue, apres dans l'onglet Beta d'Installation.
        def montrer_beta_avant(page):
            page.click('#mainNav [data-view="beta"]')
            page.wait_for_timeout(350)

        def montrer_beta_apres(page):
            page.click('#mainNav [data-view="installation"]')
            page.wait_for_timeout(250)
            page.click("#betaTab")
            page.wait_for_timeout(300)
            page.evaluate("() => { const el = document.querySelector('#view-installation'); if (el) el.scrollIntoView({block:'start'}); }")

        avance(False, "beta", "09-avance-beta-avant.png", montrer_beta_avant)
        avance(True, "installation", "10-avance-beta-apres.png", montrer_beta_apres)

        # Connexion : avant la carte Keycloak dans Sante, apres la vue Connexion.
        avance(False, "sante", "11-avance-connexion-avant.png", lambda page: ouvrir_avant_sante_carte(page, "#keycloakCard"))
        avance(True, "connexion", "12-avance-connexion-apres.png", lambda page: ouvrir_apres_vue(page, "connexion"))

        # Sauvegardes
        avance(False, "sauvegardes", "13-avance-sauvegardes-avant.png")
        avance(True, "sauvegardes", "14-avance-sauvegardes-apres.png")

        # Alertes
        avance(False, "alertes", "15-avance-alertes-avant.png")
        avance(True, "alertes", "16-avance-alertes-apres.png")

        # Entretien : avant la carte Entretien dans Sante, apres la vue Entretien.
        avance(False, "sante", "17-avance-entretien-avant.png", lambda page: ouvrir_avant_sante_carte(page, "#entretienCard"))

        def montrer_entretien_apres(page):
            ouvrir_apres_vue(page, "nettoyage")
            page.evaluate(
                "() => { if (typeof refreshEntretien === 'function') refreshEntretien(); if (typeof refreshOutils === 'function') refreshOutils(); if (typeof refreshMaintenance === 'function') refreshMaintenance(); }"
            )
            page.wait_for_timeout(350)
            page.evaluate("() => { const el = document.querySelector('.view-container'); if (el) el.scrollTop = 0; }")

        avance(True, "nettoyage", "18-avance-entretien-apres.png", montrer_entretien_apres)

        # Journal : avant terminal seul, apres journal recent + terminal.
        def montrer_journal_apres(page):
            page.click('#mainNav [data-view="journal"]')
            page.wait_for_timeout(250)

        avance(False, "journal", "19-avance-journal-avant.png")
        avance(True, "journal", "20-avance-journal-apres.png", montrer_journal_apres)

        # Verification automatique de la maquette (actions conservees, doublons retires).
        def collecter_avance(apres: bool) -> dict:
            contexte, page = nouvelle_page(PLAN_BETA)
            try:
                page.evaluate(
                    "() => window.setInterfaceMode && window.setInterfaceMode(true, false)"
                )
                preparer_page(page, data, PLAN_BETA)
                if apres:
                    appliquer_apres(page)
                    page.evaluate("() => window.applyMockupAvance()")
                return page.evaluate(
                    """() => ({
                        actions: Array.from(document.querySelectorAll('[data-action]')).map(e => e.dataset.action),
                        health: Array.from(document.querySelectorAll('[data-health-action]')).map(e => e.dataset.healthAction),
                        nav: Array.from(document.querySelectorAll('#mainNav .sidebar-link')).map(e => e.dataset.view),
                        ids: Array.from(document.querySelectorAll('[id]')).map(e => e.id),
                        clearInAlertes: !!document.querySelector('#view-alertes [data-action="action_clear_markers"]'),
                        kcBackupInSauvegardes: !!document.querySelector('#view-sauvegardes #refonteKeycloakBackup #keycloakBackup'),
                        kcRestoreInSauvegardes: !!document.querySelector('#view-sauvegardes #refonteKeycloakBackup #keycloakRestore'),
                        journalCard: !!document.getElementById('healthJournalCard'),
                        betaActions: document.querySelectorAll('[data-action="action_install_beta"]').length,
                        cardsInConnexion: ['keycloakCard', 'posteCard', 'pretgoAdminCard'].every(
                            id => !!document.querySelector('#view-connexion #' + id)
                        ) && !!document.querySelector('#view-connexion .suite-admin-card[data-suite-admin]'),
                        cardsInEntretien: ['outilsCard', 'entretienCard', 'maintenanceCard', 'cleanupCard', 'dirsCard'].every(
                            id => !!document.querySelector('#view-nettoyage #' + id)
                        ),
                    })"""
                )
            finally:
                contexte.close()

        erreurs = []
        avant = collecter_avance(False)
        apres = collecter_avance(True)
        actions_perdues = sorted(set(avant["actions"]) - set(apres["actions"]))
        if actions_perdues:
            erreurs.append("actions perdues : " + ", ".join(actions_perdues))
        ids_supprimes = {
            "view-beta", "healthJournalCard", "healthAlertsValue",
            "healthAlertsDetail", "healthBetaValue", "healthBetaDetail",
            "journalToggle", "journalHint", "journalBody", "journalPreview",
        }
        ids_perdus = sorted((set(avant["ids"]) - set(apres["ids"])) - ids_supprimes)
        if ids_perdus:
            erreurs.append("identifiants perdus : " + ", ".join(ids_perdus))
        if len(apres["ids"]) != len(set(apres["ids"])):
            doublons = sorted({i for i in apres["ids"] if apres["ids"].count(i) > 1})
            erreurs.append("identifiants dupliques : " + ", ".join(doublons))
        if apres["nav"] != ["sante", "installation", "connexion", "sauvegardes", "alertes", "nettoyage", "journal"]:
            erreurs.append("menu inattendu : " + repr(apres["nav"]))
        if avant["betaActions"] != 2 or apres["betaActions"] != 1:
            erreurs.append(
                f"doublon beta : avant={avant['betaActions']} apres={apres['betaActions']}"
            )
        if not apres["clearInAlertes"]:
            erreurs.append("Acquitter les alertes absent de la vue Alertes")
        if not (apres["kcBackupInSauvegardes"] and apres["kcRestoreInSauvegardes"]):
            erreurs.append("sauvegarde Keycloak absente de Sauvegardes")
        if apres["journalCard"]:
            erreurs.append("journal recent toujours present dans Sante")
        if not apres["cardsInConnexion"]:
            erreurs.append("cartes de comptes absentes de Connexion")
        if not apres["cardsInEntretien"]:
            erreurs.append("cartes d'entretien absentes de la vue Entretien")

        def collecter_simple(plan: dict) -> dict:
            contexte, page = nouvelle_page(plan)
            try:
                page.evaluate(
                    "() => window.setInterfaceMode && window.setInterfaceMode(false, false)"
                )
                preparer_page(page, data, plan)
                page.wait_for_function(
                    "() => document.getElementById('simpleSetupNote').textContent.length > 0"
                )
                appliquer_apres(page)
                page.evaluate("(plan) => window.applyMockupSimple(plan)", plan)
                return page.evaluate(
                    """() => ({
                        texte: document.getElementById('simpleShell').innerText,
                        ssr_desactive: document.getElementById('simpleSsoRadio').disabled,
                        ssr_coche: document.getElementById('simpleSsoRadio').checked,
                        readiness: !!document.getElementById('refonteReadiness'),
                        boutons: document.querySelectorAll('#simpleInstallUpdate').length,
                        bouton_texte: document.getElementById('simpleInstallUpdate').textContent,
                        note: document.getElementById('simpleSetupNote').textContent,
                    })"""
                )
            finally:
                contexte.close()

        simple_pret = collecter_simple(PLAN_BETA)
        simple_frais = collecter_simple(PLAN_FRAIS)
        for etat in (simple_pret, simple_frais):
            texte = etat["texte"]
            for mot in ("realm", "issuer", "client secret", "sso"):
                if mot == "sso":
                    trouve = re.search(r"(?i)(?<![a-z])sso(?![a-z])", texte)
                else:
                    trouve = re.search(r"(?i)" + re.escape(mot), texte)
                if trouve:
                    extrait = texte[max(0, trouve.start() - 30): trouve.end() + 30].replace(chr(10), " ")
                    erreurs.append(f"mot technique dans le mode simple : {mot} ({extrait!r})")
            if etat["boutons"] != 1:
                erreurs.append("bouton unique du mode simple introuvable")
            if etat["ssr_desactive"] or not etat["ssr_coche"]:
                erreurs.append("choix « un compte pour tout le monde » non selectionnable")
            if not etat["readiness"]:
                erreurs.append("recapitulatif de connexion absent")
        if "Tout est prêt" not in simple_pret["bouton_texte"]:
            erreurs.append("etat pret inattendu : " + simple_pret["bouton_texte"])
        if "Installer et préparer la connexion" not in simple_frais["bouton_texte"]:
            erreurs.append("etat a preparer inattendu : " + simple_frais["bouton_texte"])

        if erreurs:
            print("verification maquette : ECHEC")
            for erreur in erreurs:
                print("  - " + erreur)
            navigateur.close()
            serveur.shutdown()
            return 1
        print(
            "verification maquette : OK · "
            f"{len(set(apres['actions']))} actions conservees · "
            f"{len(apres['nav'])} vues · 1 bouton beta · "
            "mode simple sans jargon"
        )

        navigateur.close()

    serveur.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
