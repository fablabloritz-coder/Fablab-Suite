#!/usr/bin/env python3
"""Captures Playwright du centre de controle (mode simple et interface avancee).

Le GUI est une page statique (`web/`) pilotee par Eel. Le script la sert avec un
petit serveur local et un faux `/eel.js`, injecte un journal de sante reel
(`build_health_report`) puis ecrit les captures dans
`docs/captures/gui-mode-simple/`.

Prerequis : `pip install playwright==1.65.3` puis `playwright install chromium`.

    python3 tools/gui_capture/capture_gui.py

Aucune connexion SSH n'est utilisee : les donnees viennent de
`build_health_report`, comme la vraie lecture du GUI.
"""

from __future__ import annotations

import http.server
import json
import socket
import sys
import threading
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "web"
OUT = ROOT / "docs" / "captures" / "gui-mode-simple"
OUT_POSTES = ROOT / "docs" / "captures" / "postes-comptoir"
sys.path.insert(0, str(ROOT))

from fabsuite_health import build_health_report  # noqa: E402

APPS = ("FabHome", "Fabtrack", "PretGo", "FabBoard", "FabInventory")

# Le GUI appelle `eel.expose` au chargement puis `eel.xxx()` pour chaque appel.
# Ce faux module repond a tout sans backend.
EEL_STUB = """
window.eel = new Proxy({}, {
  get(_cible, nom) {
    if (nom === "then") return undefined;
    if (nom === "expose") return () => {};
    return (...args) => () => {
      if (nom === "get_state") return Promise.resolve(window.__eelState || {});
      if (nom === "test_ssh_connection") {
        return Promise.resolve(window.__eelConnexion || {});
      }
      if (nom === "connexion_au_demarrage") {
        return Promise.resolve(window.__eelDemarrage || {});
      }
      if (nom === "simple_plan") {
        return Promise.resolve(window.__eelPlan || {});
      }
      if (nom === "desktop_shortcut_status") {
        return Promise.resolve(window.__eelRaccourci || { available: false });
      }
      if (nom === "simple_repair_scan" || nom === "simple_repair_action") {
        return Promise.resolve(window.__eelRepair || {});
      }
      if (nom === "simple_backup_settings") {
        return Promise.resolve(window.__eelBackupSettings || {});
      }
      if (nom === "notify_status") {
        return Promise.resolve(window.__eelNotifyStatus || {});
      }
      if (nom === "notify_preview") {
        return Promise.resolve(window.__eelNotifyPreview || {});
      }
      if (nom === "notify_test") {
        return Promise.resolve(window.__eelNotifyTest || {});
      }
      if (nom === "simple_save_backup_settings") {
        return Promise.resolve(window.__eelSave || {});
      }
      if (nom === "suite_admin_state") {
        return Promise.resolve(window.__eelSuiteAdminState || {
          connected: true, sso: false, channel: "stable", channel_label: "stable",
          unified: true, different: false, username: "admin",
          apps: [], accounts_ok: true, accounts_error: ""
        });
      }
      if (nom === "suite_admin_reset") {
        return Promise.resolve(window.__eelSuiteAdminReset || {});
      }
      if (nom === "postes_list") {
        return Promise.resolve(window.__eelPostes || { postes: [] });
      }
      if (nom === "poste_add" || nom === "poste_revoke") {
        return Promise.resolve({ ok: true });
      }
      if (nom === "create_desktop_shortcut") {
        return Promise.resolve({ ok: true, path: "C:\\Users\\fablab\\Desktop\\FabLab Suite.lnk" });
      }
      return Promise.resolve({});
    };
  },
});
"""

# Meme gel que les captures FabHome : aucune animation ni curseur dans l'image.
FREEZE_CSS = """
*, *::before, *::after {
  animation: none !important;
  transition: none !important;
  caret-color: transparent !important;
}
"""

JOURNAL_SAIN = [
    ("18h04 sauvegarde suite-2026-12-12-180400 verifiee (sha256 OK)", "log_ok"),
    ("18h05 audit serveur : 0 erreur", "log_ok"),
    ("18h05 sauvegarde ok", "log_ok"),
    ("18h06 controle sante : 0 blocage", "log_info"),
    ("18h06 canal stable : rien a faire", "log_normal"),
]

POSTES_EXEMPLE = {
    "ok": True,
    "postes": [
        {
            "id": "p-1a2b3c4d",
            "nom": "Comptoir prêts",
            "cree_le": "2026-12-12 09:10:00",
            "cree_par": "fablab",
            "revoque_le": "",
            "liens": [
                {
                    "app": "Fabtrack",
                    "url": "http://192.168.1.50:5555/fabsuite/poste/activer?poste=p-1a2b3c4d&code=secret-1",
                },
                {
                    "app": "PretGo",
                    "url": "http://192.168.1.50:5000/fabsuite/poste/activer?poste=p-1a2b3c4d&code=secret-1",
                },
            ],
        },
        {
            "id": "p-9f8e7d6c",
            "nom": "Comptoir atelier",
            "cree_le": "2026-11-20 14:00:00",
            "cree_par": "fablab",
            "revoque_le": "2026-12-01 17:30:00",
            "liens": [],
        },
    ],
}

# Reponses de `beta_status` : versions installees lues sur le serveur.
VERSIONS_STABLE = {
    "stable_commit": "0f0fa3d",
    "stable_date": "2026-12-12",
    "stable_installed": True,
    "beta_commit": "d72fc30",
    "beta_date": "2026-12-10",
    "beta_installed": True,
    "beta_containers": 0,
    "beta_local_seulement": 0,
    "stable_local_seulement": 2,
}
VERSIONS_BETA = {
    "stable_commit": "0f0fa3d",
    "stable_date": "2026-12-09",
    "stable_installed": True,
    "beta_commit": "d72fc30",
    "beta_date": "2026-12-12",
    "beta_installed": True,
    "beta_containers": 2,
    "beta_local_seulement": 3,
    "stable_local_seulement": 0,
}
# Reponses du test de connexion du premier ecran (memes textes que le backend).
ECHECS_CONNEXION = {
    "injoignable": {
        "ok": False,
        "code": "injoignable",
        "titre": "Serveur injoignable",
        "message": "Le serveur 192.168.1.50 ne répond pas.",
        "action": "Vérifie que la machine est allumée, branchée au réseau, et que l'adresse IP est la bonne.",
    },
    "ssh-ferme": {
        "ok": False,
        "code": "ssh_ferme",
        "titre": "SSH n'est pas ouvert",
        "message": "Le serveur 192.168.1.50 répond, mais rien n'écoute en SSH sur le port 22.",
        "action": "Active le service SSH sur le serveur (voir le tutoriel), puis réessaie.",
    },
    "identifiants": {
        "ok": False,
        "code": "identifiants",
        "titre": "Identifiants refusés",
        "message": "Le serveur 192.168.1.50 a refusé l'utilisateur « fablab » ou le mot de passe.",
        "action": "Vérifie l'identifiant et le mot de passe, puis réessaie. Une clé SSH évite de ressaisir le mot de passe.",
    },
    "droits": {
        "ok": False,
        "code": "droits",
        "titre": "Droits insuffisants",
        "message": "La connexion à 192.168.1.50 a réussi, mais le compte « fablab » n'a pas les droits nécessaires.",
        "action": "Utilise un compte du groupe sudo (administrateur), puis réessaie.",
    },
}
CONNEXION_REUSSIE = {
    "ok": True,
    "code": "ok",
    "titre": "Connexion réussie",
    "message": "Serveur fablab@192.168.1.50 enregistré.",
    "action": "",
    "key_message": (
        "C'est bon. La prochaine fois, plus de mot de passe : ce poste a maintenant sa clé."
    ),
}
CONNEXION_CLE_ECHEC = dict(
    CONNEXION_REUSSIE,
    key_message="",
    key_error="Le serveur n'a pas accepté la clé.",
)
ETAT_SERVEUR_CONNU = {
    "host": "192.168.1.50",
    "user": "fablab",
    "target": "fablab@192.168.1.50",
    "port": "22",
    "auth": "password",
    "run_mode": "ssh",
}

ADRESSES_LOCAL = [
    {"nom": "FabHome", "url": "http://192.168.1.50:3001", "note": ""},
    {"nom": "Fabtrack", "url": "http://192.168.1.50:5555", "note": ""},
    {"nom": "PretGo", "url": "http://192.168.1.50:5000", "note": ""},
    {"nom": "FabBoard", "url": "http://192.168.1.50:5580", "note": ""},
    {"nom": "FabInventory", "url": "http://192.168.1.50:5590", "note": ""},
]
ADRESSES_DOMAINE = [
    {"nom": "FabHome", "url": "https://fabhome.fablab.example", "note": ""},
    {"nom": "Fabtrack", "url": "https://fabtrack.fablab.example", "note": ""},
    {"nom": "PretGo", "url": "https://pretgo.fablab.example", "note": ""},
    {"nom": "FabBoard", "url": "https://fabboard.fablab.example", "note": ""},
    {"nom": "FabInventory", "url": "https://fabinventory.fablab.example", "note": ""},
]
ADRESSES_LOCAL_ONLY = [
    {"nom": nom, "url": f"http://127.0.0.1:{port}", "note": ""}
    for nom, port in (
        ("FabHome", 3001),
        ("Fabtrack", 5555),
        ("PretGo", 5000),
        ("FabBoard", 5580),
        ("FabInventory", 5590),
    )
]

PLAN_A_JOUR = {
    "ok": True,
    "installed": True,
    "update_available": False,
    "exposition": "local",
    "connexion": "local",
    "sso_available": False,
    "addresses": ADRESSES_LOCAL,
}
PLAN_MISE_A_JOUR = dict(PLAN_A_JOUR, update_available=True, ahead=3)
PLAN_RIEN_INSTALLE = dict(PLAN_A_JOUR, installed=False)
PLAN_SSO = dict(PLAN_A_JOUR, sso_available=True)
PLAN_DOMAINE = dict(PLAN_A_JOUR, exposition="domaine", addresses=ADRESSES_DOMAINE)
PLAN_LOCAL_ONLY = dict(
    PLAN_A_JOUR, exposition="local-only", addresses=ADRESSES_LOCAL_ONLY
)
TLS_LOCAL_OK = {
    "available": True,
    "configured": True,
    "enabled": True,
    "mode": "auto",
    "timer": True,
    "fingerprint": (
        "56:53:11:00:12:F4:79:CA:51:C6:0E:0A:0E:CD:F1:C7:D6:"
        "81:E8:19:CE:4C:BF:C5:0E:07:1C:52:58:47:3C:87"
    ),
    "names": ["localhost", "127.0.0.1", "::1", "serveur-fablab.local", "192.168.1.50"],
    "end_date": "13/12/2027",
    "days_left": 365,
    "renew_before": 30,
    "renew_now": False,
    "key_present": True,
    "error": "",
}
ADRESSES_HTTPS_LOCAL = [
    {"nom": nom, "url": f"https://192.168.1.50:{3443 + i}", "note": ""}
    for i, nom in enumerate(APPS)
]
PLAN_HTTPS_LOCAL = dict(
    PLAN_A_JOUR,
    exposition="https-local",
    addresses=ADRESSES_HTTPS_LOCAL,
    tls=TLS_LOCAL_OK,
)
ADRESSES_PORT_4001 = [
    {"nom": "FabHome", "url": "http://192.168.1.50:4001", "note": ""},
    {"nom": "Fabtrack", "url": "http://192.168.1.50:5555", "note": ""},
    {"nom": "PretGo", "url": "http://192.168.1.50:5000", "note": ""},
    {"nom": "FabBoard", "url": "http://192.168.1.50:5580", "note": ""},
    {"nom": "FabInventory", "url": "http://192.168.1.50:5590", "note": ""},
]
PLAN_PORT_4001 = dict(PLAN_A_JOUR, addresses=ADRESSES_PORT_4001)

# Reponses du moteur de reparation, telles que le backend les rend.
REPAIR_REPARE = {
    "ok": True,
    "state": "ok",
    "problems": [],
    "main": None,
    "others": [],
    "repaired": [
        {
            "id": "docker-engine",
            "message": "Le moteur des applications a été relancé.",
        }
    ],
    "journal": ["Le moteur des applications a été relancé."],
    "counts": {"total": 0, "blocked": 0, "attention": 0},
}
REPAIR_DECISION = {
    "ok": True,
    "state": "blocked",
    "problems": [
        {
            "id": "disk-full",
            "severity": "blocked",
            "title": "Le disque du serveur est presque plein.",
            "cause": "Il reste 1,8 Go libres sur 98 Go (2 %).",
            "consequence": "Les sauvegardes et les mises à jour peuvent échouer.",
            "action": (
                "Ouvre le mode avancé, onglet Nettoyage, pour supprimer les "
                "anciennes images et les conteneurs arrêtés. Je ne supprime rien "
                "tout seul."
            ),
            "auto": False,
            "confirm": "",
            "details": [],
        }
    ],
    "main": None,
    "others": [],
    "repaired": [],
    "journal": [],
    "counts": {"total": 1, "blocked": 1, "attention": 0},
}
REPAIR_MOTEUR_INSTALLE = {
    "ok": True,
    "state": "ok",
    "problems": [],
    "main": None,
    "others": [],
    "repaired": [
        {
            "id": "docker-missing",
            "message": "Le moteur des applications est installé.",
            "kind": "",
        }
    ],
    "journal": ["Le moteur des applications est installé."],
    "counts": {"total": 0, "blocked": 0, "attention": 0},
}
REPAIR_MOTEUR_SANS_DROITS = {
    "ok": True,
    "state": "blocked",
    "problems": [
        {
            "id": "docker-missing",
            "severity": "blocked",
            "title": "Le moteur des applications n'est pas installé.",
            "cause": "Le moteur des applications (Docker) n'est pas présent sur ce serveur.",
            "consequence": "Les applications ne peuvent pas tourner.",
            "action": (
                "L'installation a déjà été tentée. Demande à une personne qui a "
                "les droits d'administrateur de lancer la ligne affichée, puis "
                "reviens vérifier."
            ),
            "auto": False,
            "repair": "install-docker",
            "confirm": "",
            "exhausted": True,
            "command": (
                "cd /home/fablab/fablab-suite && NON_INTERACTIVE=1 "
                "./fabsuite-ubuntu.sh prepare-host"
            ),
            "details": [],
        }
    ],
    "main": None,
    "others": [],
    "repaired": [],
    "journal": [],
    "counts": {"total": 1, "blocked": 1, "attention": 0},
}
REPAIR_PORT_ANCIENNE = {
    "ok": True,
    "state": "blocked",
    "problems": [
        {
            "id": "port-old-suite-fabhome",
            "severity": "blocked",
            "title": "Le port 3001 est déjà pris par une ancienne installation.",
            "cause": (
                "Le conteneur fabhome-beta (projet fabsuite-beta) utilise le "
                "port 3001."
            ),
            "consequence": "FabHome ne peut pas démarrer sur ce port.",
            "action": (
                "Je peux arrêter proprement l'ancienne installation. Rien n'est "
                "arrêté sans ton accord."
            ),
            "auto": False,
            "repair": "stop-old-suite",
            "confirm": (
                "Arrêter l'ancienne installation ? Ses données restent en place."
            ),
            "details": ["Conteneur : fabhome-beta (projet fabsuite-beta)."],
        }
    ],
    "main": None,
    "others": [],
    "repaired": [],
    "journal": [],
    "counts": {"total": 1, "blocked": 1, "attention": 0},
}
REPAIR_PORT_SUITE = {
    "ok": True,
    "state": "ok",
    "problems": [
        {
            "id": "port-suite-running",
            "severity": "info",
            "title": (
                "FabLab Suite est déjà en marche sur les ports "
                "3001, 5555, 5580 et 5590."
            ),
            "cause": "C'est la même installation que celle que je regarde.",
            "consequence": (
                "Rien n'est à réparer : les applications ont déjà leur place."
            ),
            "action": (
                "Pour passer à la dernière version, ouvre « Mettre à jour la "
                "suite » ci-dessous. Rien n'est arrêté."
            ),
            "auto": False,
            "repair": "update-suite",
            "confirm": "",
            "command": "run_fabsuite_ssh.ps1 -Update",
            "details": [
                "FabHome : port 3001.",
                "Fabtrack : port 5555.",
                "Fabboard : port 5580.",
                "FabInventory : port 5590.",
            ],
        }
    ],
    "main": None,
    "others": [],
    "repaired": [],
    "journal": [],
    "counts": {"total": 1, "blocked": 0, "attention": 0},
}
REPAIR_PORT_AUTRE = {
    "ok": True,
    "state": "blocked",
    "problems": [
        {
            "id": "port-other-fabhome",
            "severity": "blocked",
            "title": "Le port 3001 est utilisé par Apache.",
            "cause": "Le port 3001 est déjà pris par Apache.",
            "consequence": "FabHome ne peut pas démarrer sur ce port.",
            "action": (
                "Je peux choisir le port libre 4001 et mettre à jour les "
                "adresses. Rien n'est supprimé."
            ),
            "auto": False,
            "repair": "change-port",
            "confirm": "Changer le port de FabHome ? Les adresses changeront.",
            "details": ["Programme : Apache (pid 1234)."],
        }
    ],
    "main": None,
    "others": [],
    "repaired": [],
    "journal": [],
    "counts": {"total": 1, "blocked": 1, "attention": 0},
}
REPAIR_PORT_AUTRE_REPARE = {
    "ok": True,
    "state": "ok",
    "problems": [],
    "main": None,
    "others": [],
    "repaired": [
        {
            "id": "port-other-fabhome",
            "message": (
                "Le port de FabHome est maintenant 4001. Les adresses sont "
                "mises à jour."
            ),
            "kind": "port",
        }
    ],
    "journal": ["Le port de FabHome est maintenant 4001."],
    "counts": {"total": 0, "blocked": 0, "attention": 0},
}
REPAIR_PORT_INCONNU = {
    "ok": True,
    "state": "attention",
    "problems": [
        {
            "id": "port-unknown-fabhome",
            "severity": "attention",
            "title": "Le port 3001 est déjà pris.",
            "cause": (
                "Le port 3001 est occupé, mais le programme qui le tient n'est "
                "pas connu."
            ),
            "consequence": "FabHome ne peut pas démarrer sur ce port.",
            "action": (
                "Ouvre le mode avancé pour voir ce qui tient le port. Je ne "
                "touche à rien."
            ),
            "auto": False,
            "confirm": "",
            "details": [
                "Le programme qui tient le port 3001 n'a pas pu être identifié."
            ],
        }
    ],
    "main": None,
    "others": [],
    "repaired": [],
    "journal": [],
    "counts": {"total": 1, "blocked": 0, "attention": 1},
}
REPAIR_PLUSIEURS = {
    "ok": True,
    "state": "blocked",
    "problems": [
        {
            "id": "app-stopped-fabtrack",
            "severity": "blocked",
            "title": "L'application Fabtrack est arrêtée.",
            "cause": (
                "Le conteneur fabsuite-fabtrack-1 n'est pas démarré "
                "(état « exited »)."
            ),
            "consequence": "Les utilisateurs ne peuvent pas ouvrir Fabtrack.",
            "action": "Je la redémarre une fois, puis je revérifie.",
            "auto": True,
            "confirm": "",
            "details": [],
        },
        {
            "id": "disk-full",
            "severity": "blocked",
            "title": "Le disque du serveur est presque plein.",
            "cause": "Il reste 1,8 Go libres sur 98 Go (2 %).",
            "consequence": "Les sauvegardes et les mises à jour peuvent échouer.",
            "action": (
                "Ouvre le mode avancé, onglet Nettoyage, pour supprimer les "
                "anciennes images et les conteneurs arrêtés. Je ne supprime rien "
                "tout seul."
            ),
            "auto": False,
            "confirm": "",
            "details": [],
        },
        {
            "id": "port-unknown-fabhome",
            "severity": "attention",
            "title": "Le port 3001 est déjà pris.",
            "cause": "Le programme qui tient le port 3001 n'est pas connu.",
            "consequence": "FabHome ne peut pas démarrer.",
            "action": "Ouvre le mode avancé. Je ne touche à rien.",
            "auto": False,
            "confirm": "",
            "details": [
                "Le programme qui tient le port 3001 n'a pas pu être identifié."
            ],
        },
    ],
    "main": None,
    "others": [],
    "repaired": [],
    "journal": [],
    "counts": {"total": 3, "blocked": 2, "attention": 1},
}
REPAIR_DOMAINE_NON_REGLE = {
    "ok": True,
    "state": "attention",
    "problems": [
        {
            "id": "domain-not-set",
            "severity": "attention",
            "title": "Le domaine n'est pas réglé.",
            "cause": (
                "Aucun nom de domaine n'est enregistré dans le centre de "
                "contrôle."
            ),
            "consequence": "Le site n'est joignable que par l'adresse IP du serveur.",
            "action": (
                "Renseigne le domaine dans le centre de contrôle, onglet Accès. "
                "Je ne touche à rien."
            ),
            "auto": False,
            "confirm": "",
            "details": [],
        },
        {
            "id": "cert-none",
            "severity": "info",
            "title": "Pas de certificat à surveiller.",
            "cause": "Pas de domaine réglé, donc pas de certificat à surveiller.",
            "consequence": "Le HTTPS public n'est pas actif.",
            "action": "Renseigne le domaine si tu veux HTTPS.",
            "auto": False,
            "confirm": "",
            "details": [],
        },
    ],
    "main": None,
    "others": [],
    "repaired": [],
    "journal": [],
    "counts": {"total": 2, "blocked": 0, "attention": 1},
}
REPAIR_DOMAINE_AUTRE = {
    "ok": True,
    "state": "blocked",
    "problems": [
        {
            "id": "domain-other-address",
            "severity": "blocked",
            "title": "Le domaine pointe vers une autre adresse.",
            "cause": (
                "Le domaine fablab.example répond avec 203.0.113.9. Ce n'est "
                "ni l'adresse locale de ce serveur (192.0.2.10) ni son adresse "
                "publique (198.51.100.7)."
            ),
            "consequence": "Le site ne s'ouvre pas sur ce serveur.",
            "action": (
                "Vérifie l'adresse chez l'hébergeur. Si ta box redirige le "
                "domaine vers ce serveur, c'est l'adresse publique qui compte."
            ),
            "auto": False,
            "confirm": "",
            "details": [
                "Adresse locale du serveur : 192.0.2.10.",
                "Adresse publique du serveur : 198.51.100.7.",
                "Adresse du domaine fablab.example : 203.0.113.9.",
            ],
        }
    ],
    "main": None,
    "others": [],
    "repaired": [],
    "journal": [],
    "counts": {"total": 1, "blocked": 1, "attention": 0},
}
REPAIR_ROUTEUR_ARRETE = {
    "ok": True,
    "state": "blocked",
    "problems": [
        {
            "id": "router-stopped",
            "severity": "blocked",
            "title": "Le routeur du domaine est arrêté.",
            "cause": "Le routeur du domaine (NPM, port 81) ne répond pas.",
            "consequence": "Le site ne s'ouvre pas, même si la suite tourne.",
            "action": (
                "Je peux relancer le routeur. Rien n'est relancé sans ton accord."
            ),
            "auto": False,
            "repair": "restart-router",
            "confirm": "Relancer le routeur du domaine ? Ça prend une minute.",
            "details": [
                "Le routeur est le programme qui reçoit le domaine et dirige "
                "vers la suite."
            ],
        }
    ],
    "main": None,
    "others": [],
    "repaired": [],
    "journal": [],
    "counts": {"total": 1, "blocked": 1, "attention": 0},
}
REPAIR_CERT_BIENTOT = {
    "ok": True,
    "state": "attention",
    "problems": [
        {
            "id": "cert-soon",
            "severity": "attention",
            "title": "Le certificat HTTPS expire bientôt.",
            "cause": "Il expire dans 5 jours, le 17/12/2026.",
            "consequence": (
                "Le navigateur affichera un avertissement après cette date."
            ),
            "action": (
                "Le routeur le renouvelle seul. Je peux lancer le renouvellement "
                "maintenant."
            ),
            "auto": False,
            "repair": "renew-cert",
            "confirm": (
                "Renouveler le certificat ? Le routeur peut redémarrer une minute."
            ),
            "details": ["Aucune clé privée n'est lue ni affichée."],
        }
    ],
    "main": None,
    "others": [],
    "repaired": [],
    "journal": [],
    "counts": {"total": 1, "blocked": 0, "attention": 1},
}
REPAIR_CERT_EXPIRE = {
    "ok": True,
    "state": "blocked",
    "problems": [
        {
            "id": "cert-expired",
            "severity": "blocked",
            "title": "Le certificat HTTPS a expiré.",
            "cause": "Le certificat a expiré le 01/12/2026.",
            "consequence": (
                "Le navigateur affiche un avertissement. Ce n'est pas une "
                "attaque : le certificat doit être renouvelé."
            ),
            "action": (
                "Je peux lancer le renouvellement. Rien n'est touché sans ton "
                "accord."
            ),
            "auto": False,
            "repair": "renew-cert",
            "confirm": (
                "Renouveler le certificat ? Le routeur peut redémarrer une minute."
            ),
            "details": ["Aucune clé privée n'est lue ni affichée."],
        }
    ],
    "main": None,
    "others": [],
    "repaired": [],
    "journal": [],
    "counts": {"total": 1, "blocked": 1, "attention": 0},
}
REPAIR_EPUISE = {
    "ok": True,
    "state": "blocked",
    "problems": [
        {
            "id": "docker-engine",
            "severity": "blocked",
            "title": "Le moteur des applications ne répond pas.",
            "cause": "La réparation a déjà été tentée et n'a pas suffi.",
            "consequence": "Les applications restent arrêtées.",
            "action": (
                "La réparation a déjà été tentée. Vérifie le serveur, puis "
                "revérifie. Le mode avancé donne le journal complet."
            ),
            "auto": False,
            "repair": "restart-docker",
            "confirm": "",
            "exhausted": True,
            "command": "",
            "details": [],
        }
    ],
    "main": None,
    "others": [],
    "repaired": [],
    "journal": [],
    "counts": {"total": 1, "blocked": 1, "attention": 0},
}
REPAIR_HEURE_DECALEE = {
    "ok": True,
    "state": "attention",
    "problems": [
        {
            "id": "time-drift",
            "severity": "attention",
            "title": "L'heure du serveur est décalée.",
            "cause": (
                "Le serveur est en retard de 2 minutes par rapport à l'heure "
                "de référence (125 secondes)."
            ),
            "consequence": (
                "Les certificats et les connexions peuvent refuser une machine "
                "dont l'heure est fausse."
            ),
            "action": (
                "Je peux resynchroniser l'heure. Rien n'est changé sans ton "
                "accord."
            ),
            "auto": False,
            "repair": "resync-time",
            "confirm": "Resynchroniser l'heure du serveur ?",
            "details": ["C'est le problème le plus souvent invisible."],
        }
    ],
    "main": None,
    "others": [],
    "repaired": [],
    "journal": [],
    "counts": {"total": 1, "blocked": 0, "attention": 1},
}
REPAIR_HEURE_APRES = {
    "ok": True,
    "state": "ok",
    "problems": [],
    "main": None,
    "others": [],
    "repaired": [
        {
            "id": "time-drift",
            "message": (
                "L'heure est resynchronisée. L'écart est maintenant de 12 "
                "secondes."
            ),
            "kind": "time",
        }
    ],
    "journal": ["L'heure est resynchronisée."],
    "counts": {"total": 0, "blocked": 0, "attention": 0},
}
REPAIR_PRONOTE = {
    "ok": True,
    "state": "ok",
    "problems": [
        {
            "id": "pronote-unreachable",
            "severity": "info",
            "title": "Pronote ne répond pas en ce moment.",
            "cause": (
                "Pronote ne répond pas en ce moment, ce n'est pas votre "
                "installation."
            ),
            "consequence": "Les synchros Pronote de PretGo sont en attente.",
            "action": "Rien à faire sur le serveur. Réessaie plus tard dans PretGo.",
            "auto": False,
            "confirm": "",
            "details": [
                "Dernier état connu : injoignable (journal des dernières 24 h)."
            ],
        }
    ],
    "main": None,
    "others": [],
    "repaired": [],
    "journal": [],
    "counts": {"total": 1, "blocked": 0, "attention": 0},
}

REPAIR_SAIN = {
    "ok": True,
    "state": "ok",
    "problems": [],
    "main": None,
    "others": [],
    "repaired": [],
    "journal": [],
    "counts": {"total": 0, "blocked": 0, "attention": 0},
}

REPAIR_APP_ET_SAUVEGARDE = {
    "ok": True,
    "state": "blocked",
    "problems": [
        {
            "id": "app-stopped-fabtrack",
            "severity": "blocked",
            "title": "L'application Fabtrack est arrêtée.",
            "cause": "Le conteneur fabsuite-fabtrack-1 n'est pas démarré.",
            "consequence": "Les utilisateurs ne peuvent pas ouvrir Fabtrack.",
            "action": "Je la redémarre une fois, puis je revérifie.",
            "auto": True,
            "repair": "restart-app",
            "confirm": "",
            "details": [],
        },
        {
            "id": "backup-failed",
            "severity": "blocked",
            "title": "La dernière sauvegarde a échoué.",
            "cause": "Le 12/12/2026 à 03:30 : le dossier de sauvegarde n'est pas accessible.",
            "consequence": (
                "Sans sauvegarde récente, une panne ou une erreur ne peut pas "
                "être annulée."
            ),
            "action": (
                "Je peux relancer une sauvegarde maintenant. Le mode avancé "
                "montre le journal complet. Je ne supprime ni ne restaure rien."
            ),
            "auto": False,
            "repair": "run-backup",
            "confirm": "Relancer une sauvegarde maintenant ?",
            "details": ["Le mode avancé, onglet Sauvegardes, donne le détail."],
        },
    ],
    "main": None,
    "others": [],
    "repaired": [],
    "journal": [],
    "counts": {"total": 2, "blocked": 2, "attention": 0},
}

REPAIR_BACKUP_FAILED = {
    "ok": True,
    "state": "blocked",
    "problems": [
        {
            "id": "backup-failed",
            "severity": "blocked",
            "title": "La dernière sauvegarde a échoué.",
            "cause": "Le 12/12/2026 à 03:30 : le dossier de sauvegarde n'est pas accessible.",
            "consequence": (
                "Sans sauvegarde récente, une panne ou une erreur ne peut pas "
                "être annulée."
            ),
            "action": (
                "Je peux relancer une sauvegarde maintenant. Le mode avancé "
                "montre le journal complet. Je ne supprime ni ne restaure rien."
            ),
            "auto": False,
            "repair": "run-backup",
            "confirm": "Relancer une sauvegarde maintenant ?",
            "details": ["Le mode avancé, onglet Sauvegardes, donne le détail."],
        }
    ],
    "main": None,
    "others": [],
    "repaired": [],
    "journal": [],
    "counts": {"total": 1, "blocked": 1, "attention": 0},
}
REPAIR_BACKUP_STALE = {
    "ok": True,
    "state": "attention",
    "problems": [
        {
            "id": "backup-stale",
            "severity": "attention",
            "title": "La dernière sauvegarde est trop vieille.",
            "cause": "La dernière sauvegarde date du 03/12/2026 : 9 jours.",
            "consequence": (
                "Une panne récente ne pourrait pas être annulée. Le seuil est "
                "de 7 jours."
            ),
            "action": (
                "Je peux lancer une sauvegarde maintenant. Rien n'est supprimé "
                "et aucun horaire n'est changé."
            ),
            "auto": False,
            "repair": "run-backup",
            "confirm": "Lancer une sauvegarde maintenant ?",
            "details": [],
        }
    ],
    "main": None,
    "others": [],
    "repaired": [],
    "journal": [],
    "counts": {"total": 1, "blocked": 0, "attention": 1},
}
REPAIR_BACKUP_NONE = {
    "ok": True,
    "state": "ok",
    "problems": [
        {
            "id": "backup-none",
            "severity": "info",
            "title": "Aucune sauvegarde n'a encore été faite.",
            "cause": "Ce serveur est nouveau : il n'a pas encore de sauvegarde.",
            "consequence": (
                "Une panne ou une erreur ne pourrait pas être annulée. "
                "Ce n'est pas une panne du serveur."
            ),
            "action": (
                "Je peux lancer une première sauvegarde maintenant. "
                "Rien n'est supprimé et aucun horaire n'est changé."
            ),
            "auto": False,
            "repair": "run-backup",
            "confirm": "Lancer une première sauvegarde maintenant ?",
            "details": [],
        }
    ],
    "main": None,
    "others": [],
    "repaired": [],
    "journal": [],
    "counts": {"total": 1, "blocked": 0, "attention": 0},
}

REPAIR_PLUSIEURS["main"] = REPAIR_PLUSIEURS["problems"][0]
REPAIR_PLUSIEURS["others"] = REPAIR_PLUSIEURS["problems"][1:]
REPAIR_DECISION["main"] = REPAIR_DECISION["problems"][0]
REPAIR_MOTEUR_SANS_DROITS["main"] = REPAIR_MOTEUR_SANS_DROITS["problems"][0]
REPAIR_PORT_ANCIENNE["main"] = REPAIR_PORT_ANCIENNE["problems"][0]
REPAIR_PORT_SUITE["main"] = REPAIR_PORT_SUITE["problems"][0]
REPAIR_PORT_AUTRE["main"] = REPAIR_PORT_AUTRE["problems"][0]
REPAIR_PORT_INCONNU["main"] = REPAIR_PORT_INCONNU["problems"][0]
REPAIR_DOMAINE_NON_REGLE["main"] = REPAIR_DOMAINE_NON_REGLE["problems"][0]
REPAIR_DOMAINE_NON_REGLE["others"] = REPAIR_DOMAINE_NON_REGLE["problems"][1:]
REPAIR_DOMAINE_AUTRE["main"] = REPAIR_DOMAINE_AUTRE["problems"][0]
REPAIR_ROUTEUR_ARRETE["main"] = REPAIR_ROUTEUR_ARRETE["problems"][0]
REPAIR_CERT_BIENTOT["main"] = REPAIR_CERT_BIENTOT["problems"][0]
REPAIR_CERT_EXPIRE["main"] = REPAIR_CERT_EXPIRE["problems"][0]
REPAIR_HEURE_DECALEE["main"] = REPAIR_HEURE_DECALEE["problems"][0]
REPAIR_PRONOTE["main"] = REPAIR_PRONOTE["problems"][0]
REPAIR_APP_ET_SAUVEGARDE["main"] = REPAIR_APP_ET_SAUVEGARDE["problems"][0]
REPAIR_APP_ET_SAUVEGARDE["others"] = REPAIR_APP_ET_SAUVEGARDE["problems"][1:]
REPAIR_BACKUP_FAILED["main"] = REPAIR_BACKUP_FAILED["problems"][0]
REPAIR_BACKUP_STALE["main"] = REPAIR_BACKUP_STALE["problems"][0]
REPAIR_BACKUP_NONE["main"] = REPAIR_BACKUP_NONE["problems"][0]

VERSIONS_IDENTIQUES = {
    "stable_commit": "d72fc30",
    "stable_date": "2026-12-12",
    "stable_installed": True,
    "beta_commit": "d72fc30",
    "beta_date": "2026-12-12",
    "beta_installed": True,
    "beta_containers": 0,
    "beta_local_seulement": 0,
    "stable_local_seulement": 0,
}

JOURNAL_PROBLEME = [
    ("18h05 audit serveur : fabtrack ne repond pas", "log_warn"),
    ("[ERREUR] fabsuite-fabtrack-1 est arrete (Exited (1))", "log_err"),
    ("[ERREUR] sauvegarde impossible : aucun snapshot valide", "log_err"),
]


def _conteneur(app: str, state: str = "running", status: str = "Up 3 hours (healthy)"):
    return {
        "name": f"fabsuite-{app.lower()}-1",
        "state": state,
        "status": status,
        "image": f"fabsuite-{app.lower()}:latest",
    }


def _timer(next_run: str = "Sat 2026-12-13 03:30:00 CET"):
    return {
        "installed": True,
        "active": "active (waiting)",
        "enabled": "enabled",
        "next": next_run,
        "marker": "",
        "last_code": "0",
        "last_at": "Fri 2026-12-12 03:30:00 CET",
        "manual": "",
        "schedule": "tous les jours a 03:30",
    }


def _notify():
    return {
        "backup_dir": "/home/fablab/backups",
        "webhook": True,
        "email": True,
        "backup": {"state": "", "present": False, "symlink": False, "alert_at": ""},
        "verify": {"state": "", "present": False, "symlink": False, "alert_at": ""},
    }


BACKUP_SETTINGS_AUCUNE = {
    "ok": True,
    "notify": {"webhook": False, "email": False, "prefix": "", "suffix": ""},
    "backup_timer": {"calendar": "*-*-* 03:30:00"},
    "verify_timer": {"calendar": "*-*-* 04:30:00"},
}
BACKUP_SETTINGS_DISCORD = {
    "ok": True,
    "notify": {
        "webhook": True,
        "email": False,
        "format": "discord",
        "prefix": "[Atelier]",
        "suffix": "",
    },
    "backup_timer": {"calendar": "*-*-* 03:30:00"},
    "verify_timer": {"calendar": "*-*-* 04:30:00"},
}
NOTIFY_PREVIEW_DISCORD = {
    "format": "discord",
    "unsaved": False,
    "text": (
        "[Atelier] FabLab Suite : la sauvegarde planifiee a echoue (code 1) "
        "sur serveur. Consulte le journal : journalctl -u fabsuite-backup.service"
    ),
}


def _apps():
    return [
        {"app_id": "fabtrack", "name": "Fabtrack", "url": "http://srv:5555", "status": "running"},
        {"app_id": "pretgo", "name": "PretGo", "url": "http://srv:5000", "status": "running"},
        {"app_id": "fabboard", "name": "FabBoard", "url": "http://srv:5580", "status": "running"},
        {"app_id": "fabinventory", "name": "FabInventory", "url": "http://srv:5590", "status": "running"},
    ]


def rapport_sain() -> dict:
    return build_health_report(
        env_text="FABSUITE_DOMAINE=fablab.example\nFABSUITE_OIDC_ENABLED=0\n",
        env_file="/home/fablab/fablab-suite/fabsuite-ubuntu.env",
        containers=[_conteneur(app) for app in APPS],
        backup={
            "snapshots": 4,
            "valid": 4,
            "invalid": 0,
            "quarantined": 0,
            "stale": "0",
            "age_days": 0.1,
            "last": "/home/fablab/backups/suite-2026-12-12-180400",
        },
        backup_timer=_timer(),
        verify_timer=_timer("Sat 2026-12-13 04:30:00 CET"),
        notify=_notify(),
        apps=_apps(),
        offsite={
            "dest": "D:\\copies-fabsuite",
            "freshness": {"state": "ok", "jours": 0, "snapshot": "suite-2026-12-12-180400"},
        },
        pretgo_logs="pretgo demarre, aucun refus",
        icons_count=8,
        generated_at="2026-12-12T18:06:00+01:00",
    )


def rapport_probleme() -> dict:
    return build_health_report(
        env_text="FABSUITE_DOMAINE=fablab.example\nFABSUITE_OIDC_ENABLED=0\n",
        env_file="/home/fablab/fablab-suite/fabsuite-ubuntu.env",
        containers=[
            _conteneur("FabHome"),
            _conteneur("Fabtrack", "exited", "Exited (1) 2 hours ago"),
            _conteneur("PretGo"),
            _conteneur("FabBoard"),
            _conteneur("FabInventory"),
        ],
        backup={"snapshots": 0, "valid": 0, "invalid": 0, "stale": "", "last": ""},
        backup_timer=_timer(),
        verify_timer=_timer("Sat 2026-12-13 04:30:00 CET"),
        notify=_notify(),
        apps=_apps(),
        offsite={
            "dest": "D:\\copies-fabsuite",
            "freshness": {"state": "attention", "jours": 9, "snapshot": "suite-2026-12-03-180000"},
        },
        pretgo_logs="pretgo demarre, aucun refus",
        icons_count=8,
        generated_at="2026-12-12T18:06:00+01:00",
    )


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def servir(port: int) -> http.server.ThreadingHTTPServer:
    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(WEB), **kwargs)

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


def injecter(page, journal, rapport, versions=None) -> None:
    # Etat « serveur connecte » : les deux actions sont actives, comme apres une
    # connexion SSH reelle. Aucun appel Eel n'est fait par ces deux fonctions.
    page.evaluate(
        """() => {
            if (typeof window.applyBackendState === "function") {
                window.applyBackendState({ run_mode: "ssh" });
            }
            if (typeof window.set_actions_enabled === "function") {
                window.set_actions_enabled(true);
            }
            if (typeof window.set_connection_status === "function") {
                window.set_connection_status("Connecté", true);
            }
        }"""
    )
    lignes = [ligne for ligne, _tag in journal]
    tags = [tag for _ligne, tag in journal]
    page.evaluate(
        """([lignes, tags, rapport, versions]) => {
            for (let i = 0; i < lignes.length; i += 1) {
                if (typeof window.log_append === "function") {
                    window.log_append(lignes[i], tags[i]);
                }
            }
            if (typeof window.setSimpleChannelsFromStatus === "function" && versions) {
                window.setSimpleChannelsFromStatus(versions);
            }
            if (typeof window.setSimpleChannel === "function") {
                window.setSimpleChannel(
                    versions && versions.beta_containers > 0 ? "bêta" : "stable"
                );
            }
            if (typeof window.renderHealthReport === "function") {
                window.renderHealthReport(rapport);
            }
        }""",
        [lignes, tags, rapport, versions],
    )


def capturer(page, fichier: str, dossier=None) -> None:
    page.wait_for_timeout(120)
    cible = Path(dossier or OUT) / fichier
    cible.parent.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(cible))
    print(f"ecrit {cible}")


def main() -> int:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("playwright est requis : pip install playwright==1.65.3", file=sys.stderr)
        return 2

    OUT.mkdir(parents=True, exist_ok=True)
    port = _free_port()
    serveur = servir(port)
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{port}/index.html"
    sain = rapport_sain()
    probleme = rapport_probleme()
    print(f"etat sain : {sain['state']} · etat simule : {probleme['state']}")

    with sync_playwright() as p:
        navigateur = p.chromium.launch()

        def page_pour(
            largeur: int,
            hauteur: int,
            etat=None,
            connexion=None,
            plan=None,
            raccourci=None,
            repair=None,
            backup_settings=None,
            notify_preview=None,
            notify_test=None,
            save=None,
            postes=None,
        ):
            contexte = navigateur.new_context(
                viewport={"width": largeur, "height": hauteur},
                device_scale_factor=1,
                locale="fr-FR",
            )
            # Reponse de `get_state` et du test SSH, avant le chargement du script.
            contexte.add_init_script(
                "window.__eelState = %s; window.__eelConnexion = %s; "
                "window.__eelPlan = %s; window.__eelRaccourci = %s; "
                "window.__eelRepair = %s; window.__eelBackupSettings = %s; "
                "window.__eelNotifyPreview = %s; window.__eelNotifyTest = %s; "
                "window.__eelSave = %s; window.__eelPostes = %s;"
                % (
                    json.dumps(ETAT_SERVEUR_CONNU if etat is None else etat),
                    json.dumps(connexion or {}, ensure_ascii=False),
                    json.dumps(plan or PLAN_A_JOUR, ensure_ascii=False),
                    json.dumps(
                        raccourci or {"available": False}, ensure_ascii=False
                    ),
                    json.dumps(repair or REPAIR_SAIN, ensure_ascii=False),
                    json.dumps(backup_settings or {}, ensure_ascii=False),
                    json.dumps(notify_preview or {}, ensure_ascii=False),
                    json.dumps(notify_test or {}, ensure_ascii=False),
                    json.dumps(save or {}, ensure_ascii=False),
                    json.dumps(postes or {"ok": True, "postes": []}, ensure_ascii=False),
                )
            )
            page = contexte.new_page()
            page.goto(url)
            page.wait_for_function("() => document.fonts.status === 'loaded'")
            page.add_style_tag(content=FREEZE_CSS)
            return contexte, page

        # Premier ecran : deux choix, connexion, quatre echecs, guide.
        for largeur, hauteur, nom in (
            (1440, 900, "apres-premier-ecran-choix-1440.png"),
            (390, 844, "apres-premier-ecran-choix-390.png"),
        ):
            contexte, page = page_pour(largeur, hauteur, etat={})
            page.wait_for_selector("#firstRun:not(.d-none)")
            capturer(page, nom)
            contexte.close()

        contexte, page = page_pour(1440, 900, etat={})
        page.wait_for_selector("#firstRun:not(.d-none)")
        page.click("#firstRunHasServer")
        page.fill("#firstRunHost", "192.168.1.50")
        page.fill("#firstRunUser", "fablab")
        page.fill("#firstRunPassword", "mot-de-passe-de-test")
        capturer(page, "apres-premier-ecran-connexion-1440.png")
        contexte.close()

        # Le meme ecran avec « Cle SSH » cochee : le champ dit quand il sert.
        contexte, page = page_pour(1440, 900, etat={})
        page.wait_for_selector("#firstRun:not(.d-none)")
        page.click("#firstRunHasServer")
        page.fill("#firstRunHost", "192.168.1.50")
        page.fill("#firstRunUser", "fablab")
        page.click("#firstRunAuthKey")
        capturer(page, "apres-premier-ecran-connexion-cle-1440.png")
        contexte.close()

        for cle, reponse in ECHECS_CONNEXION.items():
            contexte, page = page_pour(1440, 900, etat={}, connexion=reponse)
            page.wait_for_selector("#firstRun:not(.d-none)")
            page.click("#firstRunHasServer")
            page.fill("#firstRunHost", "192.168.1.50")
            page.fill("#firstRunUser", "fablab")
            page.fill("#firstRunPassword", "mot-de-passe-de-test")
            page.click("#firstRunTest")
            page.wait_for_selector("#firstRunError:not(.d-none)")
            capturer(page, f"apres-premier-ecran-echec-{cle}-1440.png")
            contexte.close()

        contexte, page = page_pour(1440, 900, etat={}, connexion=CONNEXION_REUSSIE)
        page.wait_for_selector("#firstRun:not(.d-none)")
        page.click("#firstRunHasServer")
        page.fill("#firstRunHost", "192.168.1.50")
        page.fill("#firstRunUser", "fablab")
        page.fill("#firstRunPassword", "mot-de-passe-de-test")
        page.click("#firstRunTest")
        page.wait_for_selector("#firstRunSuccess:not(.d-none)")
        capturer(page, "apres-premier-ecran-succes-1440.png")
        contexte.close()

        # Cle impossible : la connexion reste bonne, le message n'alarme pas.
        contexte, page = page_pour(
            1440, 900, etat={}, connexion=CONNEXION_CLE_ECHEC
        )
        page.wait_for_selector("#firstRun:not(.d-none)")
        page.click("#firstRunHasServer")
        page.fill("#firstRunHost", "192.168.1.50")
        page.fill("#firstRunUser", "fablab")
        page.fill("#firstRunPassword", "mot-de-passe-de-test")
        page.click("#firstRunTest")
        page.wait_for_selector("#firstRunSuccess:not(.d-none)")
        capturer(page, "apres-premier-ecran-cle-echec-1440.png")
        contexte.close()

        contexte, page = page_pour(1440, 900, etat={})
        page.wait_for_selector("#firstRun:not(.d-none)")
        page.click("#firstRunNoServer")
        capturer(page, "apres-premier-ecran-tutoriel-1440.png")
        page.evaluate("window.scrollTo(0, 560)")
        capturer(page, "apres-premier-ecran-tutoriel-etapes-1440.png")
        contexte.close()

        # Mode simple, etat normal : 1440, portable, telephone.
        for largeur, hauteur, nom in (
            (1440, 900, "apres-mode-simple-1440.png"),
            (1280, 800, "apres-mode-simple-1280.png"),
            (390, 844, "apres-mode-simple-390.png"),
        ):
            contexte, page = page_pour(largeur, hauteur)
            page.wait_for_selector("#firstRun.d-none", state="attached")
            page.evaluate("() => window.setInterfaceMode && window.setInterfaceMode(false, false)")
            injecter(page, JOURNAL_SAIN, sain, VERSIONS_STABLE)
            capturer(page, nom)
            contexte.close()

        # Mode simple, probleme simule : app arretee, sauvegarde en echec.
        contexte, page = page_pour(1440, 900, repair=REPAIR_APP_ET_SAUVEGARDE)
        page.wait_for_selector("#firstRun.d-none", state="attached")
        page.evaluate("() => window.setInterfaceMode && window.setInterfaceMode(false, false)")
        injecter(page, JOURNAL_PROBLEME, probleme, VERSIONS_STABLE)
        page.wait_for_selector("#simpleRepair:not(.d-none)")
        page.wait_for_function(
            "() => document.getElementById('simpleRepairBadge').textContent !== 'Vérification…'"
        )
        capturer(page, "apres-mode-simple-probleme-1440.png")
        contexte.close()

        # Trois etats de versions : stable actif, beta active et en avance,
        # puis les deux canaux identiques.
        for versions, nom in (
            (VERSIONS_STABLE, "apres-mode-simple-version-stable-1440.png"),
            (VERSIONS_BETA, "apres-mode-simple-version-beta-1440.png"),
            (VERSIONS_IDENTIQUES, "apres-mode-simple-version-identiques-1440.png"),
        ):
            contexte, page = page_pour(1440, 900)
            page.wait_for_selector("#firstRun.d-none", state="attached")
            page.evaluate("() => window.setInterfaceMode && window.setInterfaceMode(false, false)")
            injecter(page, JOURNAL_SAIN, sain, versions)
            capturer(page, nom)
            contexte.close()

        # Mise en route : les trois expositions, l'etat a jour, la mise a jour
        # disponible, l'action en cours et un echec.
        for plan, nom in (
            (PLAN_A_JOUR, "apres-mise-en-route-a-jour-1440.png"),
            (PLAN_MISE_A_JOUR, "apres-mise-en-route-mise-a-jour-1440.png"),
            (PLAN_RIEN_INSTALLE, "apres-mise-en-route-installer-1440.png"),
        ):
            contexte, page = page_pour(1440, 900, plan=plan)
            page.wait_for_selector("#firstRun.d-none", state="attached")
            page.evaluate("() => window.setInterfaceMode && window.setInterfaceMode(false, false)")
            injecter(page, JOURNAL_SAIN, sain, VERSIONS_STABLE)
            page.wait_for_function(
                "() => document.getElementById('simpleSetupNote').textContent.length > 0"
            )
            capturer(page, nom)
            contexte.close()

        for choix, nom in (
            ("#simpleExpoHttpsLocal", "apres-mise-en-route-https-1440.png"),
            ("#simpleExpoDomaine", "apres-mise-en-route-domaine-1440.png"),
        ):
            contexte, page = page_pour(1440, 900, plan=PLAN_A_JOUR)
            page.wait_for_selector("#firstRun.d-none", state="attached")
            page.evaluate("() => window.setInterfaceMode && window.setInterfaceMode(false, false)")
            injecter(page, JOURNAL_SAIN, sain, VERSIONS_STABLE)
            page.wait_for_function(
                "() => document.getElementById('simpleSetupNote').textContent.length > 0"
            )
            page.click(choix)
            capturer(page, nom)
            contexte.close()

        # HTTPS local choisi mais pas encore applique : le bloc annonce ce qui
        # va etre fabrique, sans inventer d'empreinte.
        contexte, page = page_pour(1440, 900, plan=PLAN_A_JOUR)
        page.wait_for_selector("#firstRun.d-none", state="attached")
        page.evaluate("() => window.setInterfaceMode && window.setInterfaceMode(false, false)")
        injecter(page, JOURNAL_SAIN, sain, VERSIONS_STABLE)
        page.click("#simpleExpoHttpsLocal")
        page.wait_for_selector("#simpleHttpsPanel:not(.d-none)")
        page.evaluate(
            """() => {
                const el = document.getElementById('simpleHttpsPanel');
                const shell = document.querySelector('.simple-shell');
                if (shell) shell.scrollTop = el.offsetTop - 90;
                el.scrollIntoView({ block: 'start' });
            }"""
        )
        capturer(page, "apres-https-local-choisi-1440.png")
        contexte.close()

        # HTTPS local : certificat installe, avertissement explique, empreinte,
        # renouvellement automatique, adresses https et retour a HTTP.
        contexte, page = page_pour(1440, 900, plan=PLAN_HTTPS_LOCAL)
        page.wait_for_selector("#firstRun.d-none", state="attached")
        page.evaluate("() => window.setInterfaceMode && window.setInterfaceMode(false, false)")
        injecter(page, JOURNAL_SAIN, sain, VERSIONS_STABLE)
        page.wait_for_selector("#simpleHttpsPanel:not(.d-none)")
        page.evaluate(
            """() => {
                const el = document.getElementById('simpleHttpsPanel');
                const shell = document.querySelector('.simple-shell');
                if (shell) shell.scrollTop = el.offsetTop - 90;
                el.scrollIntoView({ block: 'start' });
            }"""
        )
        capturer(page, "apres-https-local-certificat-1440.png")
        page.click(".simple-https-help summary")
        capturer(page, "apres-https-local-avertissement-1440.png")
        page.evaluate(
            """() => {
                const el = document.getElementById('simpleAddresses');
                const shell = document.querySelector('.simple-shell');
                if (shell) shell.scrollTop = el.offsetTop - 90;
                el.scrollIntoView({ block: 'start' });
            }"""
        )
        capturer(page, "apres-https-local-adresses-1440.png")
        page.evaluate(
            """() => {
                const el = document.getElementById('simpleHttpsPanel');
                const shell = document.querySelector('.simple-shell');
                if (shell) shell.scrollTop = el.offsetTop - 90;
                el.scrollIntoView({ block: 'start' });
            }"""
        )
        page.click("#simpleHttpsToHttp")
        page.wait_for_selector("#confirmModal.show")
        capturer(page, "apres-https-local-retour-http-1440.png")
        contexte.close()

        # Mode avance : fournir le certificat et la cle de l'etablissement.
        contexte, page = page_pour(1440, 900, plan=PLAN_HTTPS_LOCAL)
        page.wait_for_selector("#firstRun.d-none", state="attached")
        page.evaluate("() => window.setInterfaceMode && window.setInterfaceMode(false, false)")
        injecter(page, JOURNAL_SAIN, sain, VERSIONS_STABLE)
        page.evaluate(
            "() => window.openHealthConfig('oidc', {exposition: 'https-local'})"
        )
        page.wait_for_selector("#healthConfigTlsCustom:not(.d-none)")
        page.wait_for_selector("#healthConfigModal.show")
        capturer(page, "apres-https-local-mode-avance-1440.png")
        contexte.close()

        contexte, page = page_pour(1440, 900, plan=PLAN_MISE_A_JOUR)
        page.wait_for_selector("#firstRun.d-none", state="attached")
        page.evaluate("() => window.setInterfaceMode && window.setInterfaceMode(false, false)")
        injecter(page, JOURNAL_SAIN, sain, VERSIONS_STABLE)
        page.wait_for_function(
            "() => document.getElementById('simpleSetupNote').textContent.length > 0"
        )
        page.evaluate(
            """() => {
                window.simple_progress({ etape: "choix", pourcentage: 4, texte: "On enregistre vos choix…" });
                window.simple_progress({ etape: "fichiers", pourcentage: 14, texte: "On envoie les fichiers d'installation…" });
                window.simple_progress({ etape: "audit", pourcentage: 32, texte: "On vérifie le serveur…" });
            }"""
        )
        page.evaluate(
            "() => { const el = document.querySelector('.simple-shell'); if (el) el.scrollTop = 360; }"
        )
        capturer(page, "apres-mise-en-route-en-cours-1440.png")
        contexte.close()

        contexte, page = page_pour(1440, 900, plan=PLAN_MISE_A_JOUR)
        page.wait_for_selector("#firstRun.d-none", state="attached")
        page.evaluate("() => window.setInterfaceMode && window.setInterfaceMode(false, false)")
        injecter(page, JOURNAL_SAIN, sain, VERSIONS_STABLE)
        page.wait_for_function(
            "() => document.getElementById('simpleSetupNote').textContent.length > 0"
        )
        page.evaluate(
            """() => window.simple_done({
                ok: false,
                titre: "L'action n'a pas abouti",
                message: "La connexion au serveur a été coupée.",
                action: "Vérifie le réseau, reconnecte-toi, puis réessaie.",
            })"""
        )
        page.evaluate("(rapport) => window.renderHealthReport(rapport)", sain)
        page.evaluate(
            "() => { const el = document.querySelector('.simple-shell'); if (el) el.scrollTop = 360; }"
        )
        capturer(page, "apres-mise-en-route-echec-1440.png")
        contexte.close()

        contexte, page = page_pour(390, 844, plan=PLAN_A_JOUR)
        page.wait_for_selector("#firstRun.d-none", state="attached")
        page.evaluate("() => window.setInterfaceMode && window.setInterfaceMode(false, false)")
        injecter(page, JOURNAL_SAIN, sain, VERSIONS_STABLE)
        page.wait_for_function(
            "() => document.getElementById('simpleSetupNote').textContent.length > 0"
        )
        page.evaluate(
            "() => { const el = document.querySelector('.simple-shell'); if (el) el.scrollTop = 420; }"
        )
        capturer(page, "apres-mise-en-route-390.png")
        contexte.close()

        # Adresses : local (IP du serveur), domaine, local seul. L'encart vert
        # et l'encart mise a jour sont visibles en haut.
        for plan, nom in (
            (PLAN_A_JOUR, "apres-adresses-local-1440.png"),
            (PLAN_DOMAINE, "apres-adresses-domaine-1440.png"),
            (PLAN_LOCAL_ONLY, "apres-adresses-local-seulement-1440.png"),
        ):
            contexte, page = page_pour(1440, 900, plan=plan)
            page.wait_for_selector("#firstRun.d-none", state="attached")
            page.evaluate("() => window.setInterfaceMode && window.setInterfaceMode(false, false)")
            injecter(page, JOURNAL_SAIN, sain, VERSIONS_STABLE)
            page.wait_for_function(
                "() => document.getElementById('simpleAddressesList').children.length === 5"
            )
            page.evaluate(
                "() => document.getElementById('simpleAddresses').scrollIntoView({ block: 'center' })"
            )
            capturer(page, nom)
            contexte.close()

        for plan, nom in (
            (PLAN_A_JOUR, "apres-etat-a-jour-1440.png"),
            (PLAN_MISE_A_JOUR, "apres-etat-mise-a-jour-1440.png"),
        ):
            contexte, page = page_pour(1440, 900, plan=plan)
            page.wait_for_selector("#firstRun.d-none", state="attached")
            page.evaluate("() => window.setInterfaceMode && window.setInterfaceMode(false, false)")
            injecter(page, JOURNAL_SAIN, sain, VERSIONS_STABLE)
            page.wait_for_function(
                "() => document.getElementById('simpleStatusExtra').textContent.length > 0"
            )
            page.evaluate(
                "() => { const el = document.querySelector('.simple-shell'); if (el) el.scrollTop = 0; }"
            )
            capturer(page, nom)
            contexte.close()

        contexte, page = page_pour(390, 844, plan=PLAN_A_JOUR)
        page.wait_for_selector("#firstRun.d-none", state="attached")
        page.evaluate("() => window.setInterfaceMode && window.setInterfaceMode(false, false)")
        injecter(page, JOURNAL_SAIN, sain, VERSIONS_STABLE)
        page.wait_for_function(
            "() => document.getElementById('simpleAddressesList').children.length === 5"
        )
        page.evaluate(
            "() => document.getElementById('simpleAddresses').scrollIntoView({ block: 'start' })"
        )
        capturer(page, "apres-adresses-390.png")
        contexte.close()

        # Raccourci du bureau : proposition, puis cas ou il existe deja.
        for raccourci, nom in (
            (
                {
                    "available": True,
                    "exists": False,
                    "path": "C:\\Users\\fablab\\Desktop\\FabLab Suite.lnk",
                },
                "apres-raccourci-propose-1440.png",
            ),
            (
                {
                    "available": True,
                    "exists": True,
                    "path": "C:\\Users\\fablab\\Desktop\\FabLab Suite.lnk",
                },
                "apres-raccourci-existant-1440.png",
            ),
        ):
            contexte, page = page_pour(
                1440, 900, plan=PLAN_A_JOUR, raccourci=raccourci
            )
            page.wait_for_selector("#firstRun.d-none", state="attached")
            page.evaluate(
                "() => window.setInterfaceMode && window.setInterfaceMode(false, false)"
            )
            injecter(page, JOURNAL_SAIN, sain, VERSIONS_STABLE)
            page.evaluate(
                """() => {
                    localStorage.removeItem('fabsuite.raccourciPropose');
                    window.refreshShortcutProposal();
                }"""
            )
            page.wait_for_function(
                "() => !document.getElementById('simpleShortcut').classList.contains('d-none')"
            )
            page.evaluate(
                "() => document.getElementById('simpleShortcut').scrollIntoView({ block: 'center' })"
            )
            capturer(page, nom)
            contexte.close()

        contexte, page = page_pour(
            1280,
            800,
            plan=PLAN_A_JOUR,
            raccourci={
                "available": True,
                "exists": False,
                "path": "C:\\Users\\fablab\\Desktop\\FabLab Suite.lnk",
            },
        )
        page.wait_for_selector("#firstRun.d-none", state="attached")
        page.evaluate(
            "() => window.setInterfaceMode && window.setInterfaceMode(false, false)"
        )
        injecter(page, JOURNAL_SAIN, sain, VERSIONS_STABLE)
        page.evaluate(
            """() => {
                localStorage.removeItem('fabsuite.raccourciPropose');
                window.refreshShortcutProposal();
            }"""
        )
        page.wait_for_function(
            "() => !document.getElementById('simpleShortcut').classList.contains('d-none')"
        )
        page.evaluate(
            "() => document.getElementById('simpleShortcut').scrollIntoView({ block: 'center' })"
        )
        capturer(page, "apres-raccourci-propose-1280.png")
        contexte.close()

        contexte, page = page_pour(
            390,
            844,
            plan=PLAN_A_JOUR,
            raccourci={
                "available": True,
                "exists": False,
                "path": "C:\\Users\\fablab\\Desktop\\FabLab Suite.lnk",
            },
        )
        page.wait_for_selector("#firstRun.d-none", state="attached")
        page.evaluate(
            "() => window.setInterfaceMode && window.setInterfaceMode(false, false)"
        )
        injecter(page, JOURNAL_SAIN, sain, VERSIONS_STABLE)
        page.evaluate(
            """() => {
                localStorage.removeItem('fabsuite.raccourciPropose');
                window.refreshShortcutProposal();
            }"""
        )
        page.wait_for_function(
            "() => !document.getElementById('simpleShortcut').classList.contains('d-none')"
        )
        page.evaluate(
            "() => document.getElementById('simpleShortcut').scrollIntoView({ block: 'start' })"
        )
        capturer(page, "apres-raccourci-propose-390.png")
        contexte.close()

        # Moteur de reparation : un probleme repare tout seul, un probleme qui
        # demande une decision, plusieurs problemes, puis le telephone.
        for repair, nom, largeur, hauteur, plan, cible in (
            (REPAIR_REPARE, "apres-reparation-automatique-1440.png", 1440, 900, PLAN_A_JOUR, "#simpleRepair"),
            (REPAIR_DECISION, "apres-reparation-decision-1440.png", 1440, 900, PLAN_A_JOUR, "#simpleRepair"),
            (REPAIR_PLUSIEURS, "apres-reparation-plusieurs-1440.png", 1440, 900, PLAN_A_JOUR, "#simpleRepair"),
            (REPAIR_PLUSIEURS, "apres-reparation-plusieurs-390.png", 390, 844, PLAN_A_JOUR, "#simpleRepair"),
            (REPAIR_MOTEUR_INSTALLE, "apres-reparation-moteur-installe-1440.png", 1440, 900, PLAN_A_JOUR, "#simpleRepair"),
            (REPAIR_MOTEUR_SANS_DROITS, "apres-reparation-moteur-sans-droits-1440.png", 1440, 900, PLAN_A_JOUR, "#simpleRepair"),
            (REPAIR_PORT_ANCIENNE, "apres-reparation-port-ancienne-1440.png", 1440, 900, PLAN_A_JOUR, "#simpleRepair"),
            (REPAIR_PORT_SUITE, "apres-reparation-port-suite-en-marche-1440.png", 1440, 900, PLAN_A_JOUR, "#simpleRepair"),
            (REPAIR_PORT_AUTRE, "apres-reparation-port-autre-decision-1440.png", 1440, 900, PLAN_A_JOUR, "#simpleRepair"),
            (REPAIR_PORT_AUTRE_REPARE, "apres-reparation-port-autre-adresses-1440.png", 1440, 900, PLAN_PORT_4001, "#simpleAddresses"),
            (REPAIR_PORT_INCONNU, "apres-reparation-port-inconnu-1440.png", 1440, 900, PLAN_A_JOUR, "#simpleRepair"),
            (REPAIR_DOMAINE_NON_REGLE, "apres-reparation-domaine-non-regle-1440.png", 1440, 900, PLAN_A_JOUR, "#simpleRepair"),
            (REPAIR_DOMAINE_AUTRE, "apres-reparation-domaine-autre-adresse-1440.png", 1440, 900, PLAN_A_JOUR, "#simpleRepair"),
            (REPAIR_ROUTEUR_ARRETE, "apres-reparation-routeur-arrete-1440.png", 1440, 900, PLAN_A_JOUR, "#simpleRepair"),
            (REPAIR_CERT_BIENTOT, "apres-reparation-certificat-bientot-1440.png", 1440, 900, PLAN_A_JOUR, "#simpleRepair"),
            (REPAIR_CERT_EXPIRE, "apres-reparation-certificat-expire-1440.png", 1440, 900, PLAN_A_JOUR, "#simpleRepair"),
            (REPAIR_EPUISE, "apres-reparation-epuisee-1440.png", 1440, 900, PLAN_A_JOUR, "#simpleRepair"),
            (REPAIR_HEURE_DECALEE, "apres-reparation-heure-decalee-1440.png", 1440, 900, PLAN_A_JOUR, "#simpleRepair"),
            (REPAIR_HEURE_APRES, "apres-reparation-heure-resynchronisee-1440.png", 1440, 900, PLAN_A_JOUR, "#simpleRepair"),
            (REPAIR_PRONOTE, "apres-reparation-pronote-injoignable-1440.png", 1440, 900, PLAN_A_JOUR, "#simpleRepair"),
        ):
            contexte, page = page_pour(
                largeur, hauteur, plan=plan, repair=repair
            )
            page.wait_for_selector("#firstRun.d-none", state="attached")
            page.evaluate(
                "() => window.setInterfaceMode && window.setInterfaceMode(false, false)"
            )
            injecter(page, JOURNAL_PROBLEME, probleme, VERSIONS_STABLE)
            page.wait_for_selector("#simpleRepair:not(.d-none)")
            page.wait_for_function(
                "() => document.getElementById('simpleRepairBadge').textContent !== 'Vérification…'"
            )
            page.evaluate(
                "(selecteur) => document.querySelector(selecteur).scrollIntoView({ block: 'center' })",
                cible,
            )
            capturer(page, nom)
            contexte.close()

        # Alertes de sauvegarde : les trois etats de panne, la case decochee
        # par defaut, le choix Discord avec apercu, l'essai reussi et refuse.
        for repair, nom in (
            (REPAIR_BACKUP_FAILED, "apres-sauvegarde-en-echec-1440.png"),
            (REPAIR_BACKUP_STALE, "apres-sauvegarde-trop-vieille-1440.png"),
            (REPAIR_BACKUP_NONE, "apres-sauvegarde-absente-1440.png"),
        ):
            contexte, page = page_pour(
                1440,
                900,
                plan=PLAN_A_JOUR,
                repair=repair,
                backup_settings=BACKUP_SETTINGS_AUCUNE,
            )
            page.wait_for_selector("#firstRun.d-none", state="attached")
            page.evaluate(
                "() => window.setInterfaceMode && window.setInterfaceMode(false, false)"
            )
            injecter(page, JOURNAL_PROBLEME, probleme, VERSIONS_STABLE)
            page.wait_for_selector("#simpleRepair:not(.d-none)")
            page.wait_for_function(
                "() => document.getElementById('simpleRepairBadge').textContent !== 'Vérification…'"
            )
            page.evaluate(
                "() => document.getElementById('simpleRepair').scrollIntoView({ block: 'center' })"
            )
            capturer(page, nom)
            contexte.close()

        contexte, page = page_pour(
            1440, 900, plan=PLAN_A_JOUR, backup_settings=BACKUP_SETTINGS_AUCUNE
        )
        page.wait_for_selector("#firstRun.d-none", state="attached")
        page.evaluate(
            "() => window.setInterfaceMode && window.setInterfaceMode(false, false)"
        )
        injecter(page, JOURNAL_SAIN, sain, VERSIONS_STABLE)
        page.wait_for_function(
            "() => document.getElementById('simpleNotifyTestResult').textContent.length > 0"
        )
        page.wait_for_function(
            "() => document.getElementById('simpleRepair').classList.contains('d-none') || document.getElementById('simpleRepairBadge').textContent !== 'Vérification…'"
        )
        page.evaluate(
            "() => document.getElementById('simpleBackupAlerts').scrollIntoView({ block: 'center' })"
        )
        capturer(page, "apres-alertes-sauvegarde-decochee-1440.png")
        contexte.close()

        contexte, page = page_pour(
            1440,
            900,
            plan=PLAN_A_JOUR,
            backup_settings=BACKUP_SETTINGS_DISCORD,
            notify_preview=NOTIFY_PREVIEW_DISCORD,
        )
        page.wait_for_selector("#firstRun.d-none", state="attached")
        page.evaluate(
            "() => window.setInterfaceMode && window.setInterfaceMode(false, false)"
        )
        injecter(page, JOURNAL_SAIN, sain, VERSIONS_STABLE)
        page.wait_for_function(
            "() => document.getElementById('simpleNotifyEnabled').checked"
        )
        page.wait_for_function(
            "() => document.getElementById('simpleRepair').classList.contains('d-none') || document.getElementById('simpleRepairBadge').textContent !== 'Vérification…'"
        )
        page.click("#simpleNotifyPreviewBtn")
        page.wait_for_function(
            "() => document.getElementById('simpleNotifyPreview').textContent.includes('la sauvegarde planifiee a echoue')"
        )
        page.evaluate(
            "() => document.getElementById('simpleBackupAlerts').scrollIntoView({ block: 'center' })"
        )
        capturer(page, "apres-alertes-sauvegarde-discord-apercu-1440.png")
        contexte.close()

        for reponse, nom in (
            (
                {
                    "ok": True,
                    "http_code": "204",
                    "detail": "message accepte",
                    "format": "discord",
                },
                "apres-alertes-sauvegarde-essai-reussi-1440.png",
            ),
            (
                {
                    "ok": False,
                    "http_code": "404",
                    "detail": "Unknown Webhook",
                    "format": "discord",
                },
                "apres-alertes-sauvegarde-essai-refuse-1440.png",
            ),
        ):
            contexte, page = page_pour(
                1440,
                900,
                plan=PLAN_A_JOUR,
                backup_settings=BACKUP_SETTINGS_DISCORD,
                notify_test=reponse,
            )
            page.wait_for_selector("#firstRun.d-none", state="attached")
            page.evaluate(
                "() => window.setInterfaceMode && window.setInterfaceMode(false, false)"
            )
            injecter(page, JOURNAL_SAIN, sain, VERSIONS_STABLE)
            page.wait_for_function(
                "() => document.getElementById('simpleNotifyEnabled').checked"
            )
            page.wait_for_function(
                "() => document.getElementById('simpleRepair').classList.contains('d-none') || document.getElementById('simpleRepairBadge').textContent !== 'Vérification…'"
            )
            page.click("#simpleNotifyTest")
            page.wait_for_function(
                "() => document.getElementById('simpleNotifyTestResult').textContent.includes('essai')"
            )
            page.evaluate(
                "() => document.getElementById('simpleBackupAlerts').scrollIntoView({ block: 'center' })"
            )
            capturer(page, nom)
            contexte.close()

        # Retour a l'interface avancee, identique a aujourd'hui.
        contexte, page = page_pour(1440, 900)
        page.wait_for_selector("#firstRun.d-none", state="attached")
        page.evaluate("() => window.setInterfaceMode && window.setInterfaceMode(true, false)")
        injecter(page, JOURNAL_SAIN, sain, VERSIONS_STABLE)
        capturer(page, "apres-interface-avancee-1440.png")
        contexte.close()

        # Postes de comptoir : carte de l'interface avancee, un poste actif
        # avec ses deux liens et un poste revoque.
        for largeur, hauteur, nom in (
            (1440, 900, "1440-comptoir.png"),
            (390, 844, "390-comptoir.png"),
        ):
            contexte, page = page_pour(largeur, hauteur, postes=POSTES_EXEMPLE)
            page.wait_for_selector("#firstRun.d-none", state="attached")
            page.evaluate(
                "() => window.setInterfaceMode && window.setInterfaceMode(true, false)"
            )
            page.wait_for_selector("#posteRows .poste-revoquer")
            page.evaluate(
                "() => document.getElementById('posteCard').scrollIntoView({ block: 'center' })"
            )
            capturer(page, nom, OUT_POSTES)
            contexte.close()

        navigateur.close()

    serveur.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
