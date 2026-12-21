"""Canal beta FabLab Suite — logique pure, testable hors serveur.

Le canal beta installe le code de ``beta`` dans ``$HOME/fablab-suite-beta``.
Le dossier stable ``$HOME/fablab-suite`` n'est jamais modifie : la beta a sa
propre copie des donnees, ses ports (ceux du stable + 100) et ses conteneurs.
``fabsuite_beta.sh`` execute les operations Docker sur le serveur ; ce module
prepare l'environnement, les ports, les messages de refus et les URLs.
"""

import posixpath
import secrets

BETA_DIRNAME = "fablab-suite-beta"
BETA_BRANCH = "beta"
# Source du code beta : la branche `beta`, integration des PR. `main` reste
# la version stable. Une beta en retard ou divergente est refusee avant toute
# installation (voir ``refus``).
BRANCHE_SOURCE = "beta"
PORT_OFFSET = 100

# Ports publies du stable (valeurs par defaut du compose) ; la beta ajoute 100.
STABLE_PORTS = {
    "FABHOME_PORT": 3001,
    "FABTRACK_PORT": 5555,
    "PRETGO_PORT": 5000,
    "FABBOARD_PORT": 5580,
    "FABINVENTORY_PORT": 5590,
}

# Chemins de donnees : cle du fichier d'environnement -> (dossier de l'app,
# valeur par defaut relative a ce dossier). Le stable utilise les memes cles.
DATA_PATHS = {
    "FABHOME_DATA_PATH": ("FabHome", "./data"),
    "FABHOME_ICONS_PATH": ("FabHome", "./icons"),
    "FABTRACK_DATA_PATH": ("Fabtrack", "./docker-data/data"),
    "FABTRACK_UPLOADS_PATH": ("Fabtrack", "./docker-data/uploads"),
    "PRETGO_DATA_PATH": ("PretGo", "./docker-data/data"),
    "PRETGO_UPLOADS_PATH": ("PretGo", "./docker-data/uploads/materiel"),
    "FABBOARD_DATA_PATH": ("FabBoard", "./docker-data/data"),
    "FABBOARD_UPLOADS_PATH": ("FabBoard", "./docker-data/uploads"),
    "FABINVENTORY_DATA_PATH": ("FabInventory", "./docker-data/data"),
}

# Les cinq applications tournent en conteneurs separes : la beta joigne ses
# propres ports par host.docker.internal, jamais ceux du stable.
CONTAINER_URLS = (
    "FABTRACK_URL",
    "PRETGO_URL",
    "FABBOARD_URL",
    "FABINVENTORY_URL",
)

# Prefixes retires de la copie : une beta ne doit pas se connecter au SSO avec
# les URLs de retour du stable (elle renverrait l'operateur sur le stable).
OIDC_PREFIXES = (
    "FABSUITE_OIDC_",
    "FABHOME_OIDC_",
    "FABTRACK_OIDC_",
    "PRETGO_OIDC_",
    "FABBOARD_OIDC_",
    "FABINVENTORY_OIDC_",
)

CLEFS_REMPLACEES = (
    {
        "INSTALL_DIR",
        "GIT_BRANCH",
        "FABSUITE_CHANNEL",
        # Un secret propre a la beta : un cookie du stable ne doit jamais
        # etre lisible par la beta (les cookies ne sont pas limites au port).
        "FLASK_SECRET_KEY",
        "FABSUITE_SESSION_SECRET",
        "FABSUITE_BACKUP_DIR",
        "FABSUITE_RESTORE_DIR",
        "FABSUITE_BACKUP_COPY_DIR",
        "FABSUITE_ADMIN_AGENT_CONTAINER_NAME",
    }
    | set(STABLE_PORTS)
    | set(DATA_PATHS)
    | set(CONTAINER_URLS)
)


# Réglages propres à la bêta qui survivent à une mise à jour du code : une
# mise à jour régénère l'environnement depuis la stable, mais ne doit pas
# effacer le domaine, l'exposition ni le SSO déjà choisis pour la bêta.
CLEFS_PRESERVEES_BETA = (
    "FABSUITE_EXPOSITION",
    "FABSUITE_DOMAINE",
    "FABSUITE_BIND_IP",
    "FABSUITE_LOCAL_IP",
    "FABSUITE_OIDC_ENABLED",
    "FABSUITE_OIDC_ISSUER",
    "FABSUITE_OIDC_ADMIN_GROUP",
    "FABSUITE_OIDC_CLIENT_SECRET",
    "TLS_HOST",
    "TLS_DOMAIN",
    "TLS_CERT_FILE",
    "TLS_KEY_FILE",
)


def fusionner_env_beta(genere, existant):
    """Remet dans l'environnement régénéré les réglages déjà choisis.

    Seules les clés gérées par le mode simple (exposition, domaine, SSO,
    certificat) et les clés OIDC des applications sont reprises de l'ancien
    fichier bêta. Ports, chemins de données et secrets de session restent
    ceux que le générateur vient de calculer : ils ne peuvent pas être écrasés
    par une ancienne copie.
    """
    ancien = parse_env(existant)
    if not ancien:
        return genere
    reprises = {}
    for cle, valeur in ancien.items():
        if cle in CLEFS_PRESERVEES_BETA or cle.endswith("_OIDC_CLIENT_ID") \
                or cle.endswith("_OIDC_CLIENT_SECRET") \
                or cle.endswith("_OIDC_REDIRECT_URL"):
            reprises[cle] = valeur
    if not reprises:
        return genere
    lignes = []
    vues = set()
    for ligne in (genere or "").splitlines():
        depouillee = ligne.strip()
        cle = ""
        if depouillee and not depouillee.startswith("#") and "=" in depouillee:
            cle = depouillee.split("=", 1)[0].strip()
        if cle in reprises:
            lignes.append(f"{cle}={_literal_env(reprises[cle])}")
            vues.add(cle)
        else:
            lignes.append(ligne.rstrip("\r"))
    for cle, valeur in reprises.items():
        if cle not in vues:
            lignes.append(f"{cle}={_literal_env(valeur)}")
    return "\n".join(lignes) + "\n"


def _literal_env(valeur):
    texte = str(valeur if valeur is not None else "")
    if texte and all(c.isalnum() or c in "_-./:" for c in texte):
        return texte
    return "'" + texte.replace("'", "'\\''") + "'"


def parse_env(texte):
    """Valeurs `CLE=valeur` d'un fichier d'environnement (sans commentaires)."""
    valeurs = {}
    for ligne in (texte or "").splitlines():
        texte_ligne = ligne.strip()
        if not texte_ligne or texte_ligne.startswith("#") or "=" not in texte_ligne:
            continue
        cle, _, valeur = texte_ligne.partition("=")
        cle = cle.strip()
        if not cle or not cle.replace("_", "").isalnum():
            continue
        valeurs[cle] = _sans_quotes(valeur.strip())
    return valeurs


def _sans_quotes(valeur):
    if len(valeur) >= 2 and valeur[0] == valeur[-1] and valeur[0] in ("'", '"'):
        return valeur[1:-1]
    return valeur


def beta_ports(texte_env_stable):
    """Ports de la beta : valeur du stable + 100, ou defaut + 100."""
    valeurs = parse_env(texte_env_stable)
    ports = {}
    for cle, defaut in STABLE_PORTS.items():
        brut = str(valeurs.get(cle, "")).strip()
        try:
            base = int(brut)
        except (TypeError, ValueError):
            base = defaut
        if base <= 0 or base + PORT_OFFSET > 65535:
            base = defaut
        ports[cle] = base + PORT_OFFSET
    return ports


def beta_data_paths(dossier_beta):
    """Chemins absolus des donnees de la beta, une copie par application."""
    chemins = {}
    for cle, (app, defaut) in DATA_PATHS.items():
        relatif = defaut[2:] if defaut.startswith("./") else defaut
        chemins[cle] = posixpath.join(dossier_beta, app, relatif)
    return chemins


def beta_urls(ports):
    """URLs Docker internes de la beta (les conteneurs beta entre eux)."""
    return {
        "FABTRACK_URL": f"http://host.docker.internal:{ports['FABTRACK_PORT']}",
        "PRETGO_URL": f"http://host.docker.internal:{ports['PRETGO_PORT']}",
        "FABBOARD_URL": f"http://host.docker.internal:{ports['FABBOARD_PORT']}",
        "FABINVENTORY_URL": f"http://host.docker.internal:{ports['FABINVENTORY_PORT']}",
    }


def urls_navigateur(hote, ports):
    """URLs a ouvrir depuis le navigateur de l'operateur (beta seulement)."""
    hote = (hote or "localhost").strip() or "localhost"
    return {
        "FabHome": f"http://{hote}:{ports['FABHOME_PORT']}",
        "Fabtrack": f"http://{hote}:{ports['FABTRACK_PORT']}",
        "PretGo": f"http://{hote}:{ports['PRETGO_PORT']}",
        "FabBoard": f"http://{hote}:{ports['FABBOARD_PORT']}",
        "FabInventory": f"http://{hote}:{ports['FABINVENTORY_PORT']}",
    }


def beta_env(texte_env_stable, dossier_beta, branche=BRANCHE_SOURCE):
    """Fichier d'environnement de la beta, derive de celui du stable.

    Les valeurs partagees (jeton PretGo, fuseau, secret Flask) sont reprises.
    Les ports, les chemins de donnees, les URLs inter-apps et le SSO sont
    remplaces : la beta ne doit jamais ecrire dans le stable ni s'y connecter.
    ``branche`` est celle reellement installee (``beta``) : le GUI affiche
    ainsi la vraie source.
    """
    ports = beta_ports(texte_env_stable)
    valeurs = parse_env(texte_env_stable)
    lignes = []
    for ligne in (texte_env_stable or "").splitlines():
        texte_ligne = ligne.strip()
        if texte_ligne and not texte_ligne.startswith("#") and "=" in texte_ligne:
            cle = texte_ligne.split("=", 1)[0].strip()
            if cle in CLEFS_REMPLACEES:
                continue
            if any(cle.startswith(prefixe) for prefixe in OIDC_PREFIXES):
                continue
        lignes.append(ligne.rstrip("\r"))

    secret = secrets.token_hex(24)
    ajouts = [
        "",
        "# ── Canal beta (genere par le GUI) ─────────────────────────────",
        "# Le stable garde ses ports, ses donnees et ses services. Le tag",
        "# FABSUITE_CHANNEL affiche le bandeau beta dans les applications.",
        f"INSTALL_DIR={dossier_beta}",
        f"GIT_BRANCH={branche}",
        "FABSUITE_CHANNEL=beta",
        f"FLASK_SECRET_KEY={secret}",
        # La session admin partagee de la beta a son propre secret : le cookie
        # commun du stable ne doit jamais ouvrir la beta, et inversement.
        f"FABSUITE_SESSION_SECRET={secrets.token_hex(24)}",
        # L'agent des mots de passe de la beta ne doit pas entrer en conflit
        # avec le conteneur fabsuite-admin-agent du stable.
        "FABSUITE_ADMIN_AGENT_CONTAINER_NAME=fabsuite-admin-agent-beta",
    ]
    # La beta garde ses sauvegardes et ses restaurations chez elle : aucun
    # snapshot ne doit partir dans le dossier de sauvegarde du stable.
    maison = posixpath.dirname(dossier_beta.rstrip("/"))
    ajouts.append(f"FABSUITE_BACKUP_DIR={posixpath.join(maison, 'backup-fabsuite-beta')}")
    ajouts.append(
        f"FABSUITE_RESTORE_DIR={posixpath.join(maison, 'restore-fabsuite-beta')}"
    )
    ajouts.extend(f"{cle}={ports[cle]}" for cle in STABLE_PORTS)
    chemins = beta_data_paths(dossier_beta)
    ajouts.extend(f"{cle}={chemins[cle]}" for cle in DATA_PATHS)
    urls = beta_urls(ports)
    ajouts.extend(f"{cle}={urls[cle]}" for cle in CONTAINER_URLS)

    return "\n".join(lignes + ajouts) + "\n"


def parse_preflight(sortie):
    """Lit les lignes `beta_cle=valeur` du controle distant."""
    faits = {}
    for ligne in (sortie or "").splitlines():
        texte = ligne.strip()
        if not texte.startswith("beta_") or "=" not in texte:
            continue
        cle, _, valeur = texte.partition("=")
        faits[cle.strip()] = valeur.strip()
    return faits


def branche_a_installer(faits):
    """Branche dont part la beta : toujours ``beta``, integration des PR.

    ``faits`` reste dans la signature pour les appelants.
    """
    return BRANCHE_SOURCE


def refus(faits):
    """Cause et action faisable pour un refus, ou None si tout est pret."""
    if faits.get("beta_stable") != "ok":
        dossier = faits.get("beta_stable_dir") or "$HOME/fablab-suite"
        env = faits.get("beta_stable_env") or "$HOME/fablab-suite/fabsuite-ubuntu.env"
        code_ok = faits.get("beta_stable_code", "absent") == "ok"
        env_ok = faits.get("beta_stable_env_fichier", "absent") == "ok"
        if code_ok and not env_ok:
            # Le code stable est la, seuls les reglages manquent : recreer le
            # fichier est le geste le plus leger, et il se fait depuis le GUI.
            return (
                "Bêta impossible : réglages du stable introuvables",
                f"CAUSE : le fichier d'environnement {env} manque sur le "
                "serveur.\n\n"
                "ACTION : clique sur « Repair env » pour créer ce fichier, "
                "puis relance « Installer la bêta ».",
            )
        manques = []
        if not code_ok:
            manques.append(f"le dossier stable {dossier} (docker-compose.yml)")
        if not env_ok:
            manques.append(f"le fichier d'environnement {env}")
        if not manques:
            # Preflight coherent ne produit pas ce cas ; une cause vide serait
            # pire qu'une cause large si un autre appelant fournit les faits.
            manques.append(f"le dossier stable {dossier} (docker-compose.yml)")
            manques.append(f"le fichier d'environnement {env}")
        verbe = "manque" if len(manques) == 1 else "manquent"
        return (
            "Bêta impossible : installation stable introuvable",
            f"CAUSE : {' et '.join(manques)} {verbe} sur le serveur.\n\n"
            "ACTION : clique sur « Installer » pour installer le stable, "
            "puis relance « Installer la bêta ».",
        )
    if faits.get("beta_docker") != "ok":
        return (
            "Bêta impossible : Docker n'est pas prêt",
            "CAUSE : la commande « docker compose » ne répond pas sur le "
            "serveur.\n\n"
            "ACTION : clique sur « Préparer hôte », attends la fin, puis "
            "relance « Installer la bêta ».",
        )
    if faits.get("beta_reseau") == "absent":
        return (
            "Bêta impossible : réseau ou branche inaccessible",
            "CAUSE : le serveur ne joint pas le dépôt GitHub, ou la branche "
            "beta n'existe pas sur le dépôt.\n\n"
            "ACTION : vérifie la connexion Internet du serveur, puis relance "
            "« Installer la bêta ». Rien n'a été modifié.",
        )
    dossier = faits.get("beta_dossier", "")
    if dossier == "autre_canal":
        chemin = faits.get("beta_dir") or "$HOME/fablab-suite-beta"
        return (
            "Bêta impossible : ce dossier est le stable",
            f"CAUSE : {chemin} est une installation FabLab Suite du canal "
            "stable, pas une bêta.\n\n"
            "ACTION : choisis un autre dossier dans « Dossiers » pour la bêta, "
            "ou garde celui-ci pour le stable. Ne le renomme pas : le stable "
            "et ses données sont là.",
        )
    if dossier in ("etranger", "occupe"):
        chemin = faits.get("beta_dir") or "$HOME/fablab-suite-beta"
        return (
            "Bêta impossible : dossier non reconnu",
            f"CAUSE : {chemin} n'est pas une installation FabLab Suite : pas de "
            "dépôt git ni de docker-compose.yml reconnu.\n\n"
            "ACTION : choisis un autre dossier dans « Dossiers ». Ce dossier "
            "ne fait pas partie de la suite : la bêta ne le modifiera pas.",
        )
    etat_branche = faits.get("beta_branche_etat", "")
    if etat_branche in ("en_retard", "divergente", "beta_absente"):
        retard = faits.get("beta_retard_commits") or "?"
        avance = faits.get("beta_avance_commits") or "?"
        if etat_branche == "beta_absente":
            return (
                "Bêta impossible : la branche beta n'existe pas",
                "CAUSE : la branche beta n'existe pas sur le dépôt GitHub.\n\n"
                "ACTION : crée la branche beta depuis main sur GitHub, puis "
                "relance « Installer la bêta ». Rien n'a été installé.",
            )
        if etat_branche == "divergente":
            return (
                "Bêta impossible : beta a divergé de main",
                f"CAUSE : beta contient {avance} commit(s) absents de main et "
                f"il lui manque {retard} commit(s) de main.\n\n"
                "ACTION : sur GitHub, ouvre une PR de main vers beta et "
                "fusionne-la (ou fusionne main dans beta), puis relance "
                "« Installer la bêta ». Rien n'a été installé.",
            )
        return (
            "Bêta impossible : beta est en retard sur main",
            f"CAUSE : il manque {retard} commit(s) de main dans beta.\n\n"
            "ACTION : sur GitHub, ouvre une PR de main vers beta et "
            "fusionne-la, puis relance « Installer la bêta ». "
            "Rien n'a été installé.",
        )
    ports = faits.get("beta_ports", "ok")
    if str(ports).startswith("injoignable"):
        socket = str(ports).split(":", 1)[1] if ":" in str(ports) else "inconnu"
        return (
            "Bêta impossible : moteur Docker injoignable",
            f"CAUSE : le moteur Docker ne répond pas sur {socket}. Aucun "
            "conteneur de la suite n'est visible, donc les ports ne sont pas "
            "en cause.\n\n"
            "ACTION : nomme le moteur qui sert la suite, par exemple "
            "FABSUITE_DOCKER_HOST=unix:///run/snap.docker/docker.sock, puis "
            "relance « Installer la bêta ». Le stable n'est pas touché.",
        )
    if ports not in ("ok", ""):
        occupes = ports.split(":", 1)[1] if ":" in ports else ports
        return (
            "Bêta impossible : ports déjà utilisés",
            f"CAUSE : les ports {occupes} sont déjà utilisés par un autre "
            "service du serveur.\n\n"
            "ACTION : clique sur « Revenir au stable » pour arrêter une bêta "
            "déjà lancée, ou libère ces ports, puis relance « Installer la "
            "bêta ». Le stable n'est pas touché.",
        )
    return None


def beta_deja_a_jour(faits, branche):
    """Vrai quand la bêta ne manque aucun commit de `origin/<branche>`.

    La comparaison se fait avec la reference distante lue apres un `fetch`
    (`beta_ecart`), jamais avec l'autre dossier local. Sans cette lecture
    (reseau absent), la reponse est False : on ne pretend pas « a jour ».
    """
    if faits.get("beta_dossier") not in ("present", "branche_autre"):
        return False
    if faits.get("beta_etat") != "actif":
        return False
    if faits.get("beta_branche_actuelle") != branche:
        return False
    return str(faits.get("beta_ecart") or "").strip() == "0"


def message_beta_a_jour(faits):
    """Texte quand la bêta est déjà à jour : rien à faire, rien n'est modifié."""
    chemin = faits.get("beta_dir") or "$HOME/fablab-suite-beta"
    branche = faits.get("beta_branche_actuelle") or "inconnue"
    commit = faits.get("beta_commit") or "inconnu"
    return (
        f"La bêta est déjà à jour.\n\n"
        f"Dossier : {chemin}\n"
        f"Branche : {branche}\n"
        f"Commit : {commit}\n"
        "Les cinq conteneurs bêta sont actifs.\n\n"
        "Rien n'a été modifié."
    )


def cause_echec(sortie):
    """Derniere cause lisible envoyee par le script beta, sans ligne de shell."""
    for ligne in reversed((sortie or "").splitlines()):
        texte = ligne.strip()
        if texte.startswith("[beta] ECHEC:") or texte.startswith("[beta] ERROR:"):
            return texte.split(":", 1)[1].strip()
    return ""
