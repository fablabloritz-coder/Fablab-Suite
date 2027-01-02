#!/usr/bin/env bash
# Canal beta FabLab Suite.
#
# Installe le code de `beta` dans $HOME/fablab-suite-beta, sur les ports du
# stable +100, avec une copie des donnees du stable. Le dossier stable, ses
# donnees et ses services ne sont JAMAIS modifies par ce script.
#
# Actions :
#   ./fabsuite_beta.sh preflight   etat du serveur (lignes beta_cle=valeur)
#   ./fabsuite_beta.sh prepare     clone ou met a jour le code de beta
#   ./fabsuite_beta.sh install     copie les donnees puis demarre la beta
#   ./fabsuite_beta.sh start       redemarre la beta deja installee, sans copie
#   ./fabsuite_beta.sh stop        arrete la beta, garde ses donnees
#   ./fabsuite_beta.sh backup      snapshot des donnees beta dans FABSUITE_BACKUP_DIR
#   ./fabsuite_beta.sh repair-env  migre TRUSTED_PROXIES du .env beta (sans helper stable)
#   ./fabsuite_beta.sh suite-admin-state --json
#   ./fabsuite_beta.sh reset-suite-admin --confirm --username IDENTIFIANT --password-stdin
#
# Ce script est appele par fabsuite_ssh_gui.py (boutons « Installer la beta »
# et « Revenir au stable »). Aucune entree utilisateur n'atteint Docker.

set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
HOME_DIR="${HOME:-/home/steven}"
BETA_DIR="${FABSUITE_BETA_DIR:-$HOME_DIR/fablab-suite-beta}"
STABLE_DIR="${FABSUITE_STABLE_DIR:-$HOME_DIR/fablab-suite}"
STABLE_ENV="$STABLE_DIR/fabsuite-ubuntu.env"
BETA_ENV="$BETA_DIR/.env"
BETA_BRANCH="beta"
# Source unique du code beta : la branche `beta`, integration des PR.
# `main` reste la version stable ; une beta en retard ou divergente est
# refusee avant toute modification (garde-fou ci-dessous).
BRANCHE_SOURCE="beta"
DEFAULT_REPO="https://github.com/fablabloritz-coder/FabLab-Suite.git"
APPS=(FabHome Fabtrack PretGo FabBoard FabInventory)
DATA_KEYS=(FABHOME_DATA_PATH FABHOME_ICONS_PATH FABTRACK_DATA_PATH FABTRACK_UPLOADS_PATH PRETGO_DATA_PATH PRETGO_UPLOADS_PATH FABBOARD_DATA_PATH FABBOARD_UPLOADS_PATH FABINVENTORY_DATA_PATH)
DATA_APPS=(FabHome FabHome Fabtrack Fabtrack PretGo PretGo FabBoard FabBoard FabInventory)
DATA_DEFAULTS=(./data ./icons ./docker-data/data ./docker-data/uploads ./docker-data/data ./docker-data/uploads/materiel ./docker-data/data ./docker-data/uploads ./docker-data/data)
ATTENTE_SECONDES=180

log() { echo "[beta] $*" ; }
echec() {
  echo "[beta] ECHEC: $*"
  return 1
}

# Refus avant toute action : ce script ne pilote que le dossier beta. Le
# stable a les memes noms de conteneurs sans suffixe ; deployer avec
# l'environnement du stable depuis ici recreerait ses conteneurs.
refuser_si_pas_beta() {
  local raison="" brut installe attendu
  attendu="$(resolve_path "$HOME_DIR" "$BETA_DIR")"
  if [[ "$attendu" == "$(resolve_path "$HOME_DIR" "$STABLE_DIR")" ]]; then
    raison="BETA_DIR et STABLE_DIR designent le meme dossier ($BETA_DIR)"
  elif [[ -f "$BETA_ENV" ]]; then
    if [[ "$(env_value "$BETA_ENV" FABSUITE_CHANNEL)" != "beta" ]]; then
      raison="$BETA_ENV n'a pas FABSUITE_CHANNEL=beta"
    else
      brut="$(env_value "$BETA_ENV" INSTALL_DIR)"
      installe="$(resolve_path "$HOME_DIR" "$brut")"
      if [[ -z "$brut" ]]; then
        raison="INSTALL_DIR absent de $BETA_ENV"
      elif [[ "$installe" != "$attendu" ]]; then
        raison="INSTALL_DIR de $BETA_ENV ($installe) ne pointe pas sur $BETA_DIR ($attendu)"
      fi
    fi
  fi
  if [[ -z "$raison" ]]; then
    return 0
  fi
  echo "[beta] REFUS: cet environnement n'est pas une installation beta (${raison})."
  echo "[beta] Le script beta ne touche jamais au stable : ses conteneurs"
  echo "[beta] s'appellent fabhome, fabtrack, pretgo, fabboard, fabinventory."
  echo "[beta] ACTION: pour le stable, lance ${STABLE_DIR}/fabsuite-ubuntu.sh <action>"
  echo "[beta]         (install, update, start, stop, restart, backup)."
  echo "[beta] Aucune action Docker n'a ete lancee."
  exit 2
}


container_beta() {
  case "$1" in
    FabHome) echo "fabhome-beta" ;;
    Fabtrack) echo "fabtrack-beta" ;;
    PretGo) echo "pretgo-beta" ;;
    FabBoard) echo "fabboard-beta" ;;
    FabInventory) echo "fabinventory-beta" ;;
    *) return 1 ;;
  esac
}

project_app() {
  case "$1" in
    FabHome) echo "fabsuite-beta-fabhome" ;;
    Fabtrack) echo "fabsuite-beta-fabtrack" ;;
    PretGo) echo "fabsuite-beta-pretgo" ;;
    FabBoard) echo "fabsuite-beta-fabboard" ;;
    FabInventory) echo "fabsuite-beta-fabinventory" ;;
    *) return 1 ;;
  esac
}

# Valeur d'une cle du fichier d'environnement, sans executer le fichier.
env_value() {
  local fichier="$1" cle="$2"
  [[ -f "$fichier" ]] || return 0
  sed -n "s/^[[:space:]]*${cle}=//p" "$fichier" 2>/dev/null | tail -n 1 \
    | tr -d '\r' \
    | sed -e 's/^"//' -e 's/"$//' -e "s/^'//" -e "s/'$//"
}

# Chemin absolu d'une valeur relative au dossier d'une application.
resolve_path() {
  local base="$1" valeur="$2"
  case "$valeur" in
    "~/"*) echo "$HOME_DIR/${valeur#\~/}" ;;
    '$HOME/'*) echo "$HOME_DIR/${valeur#\$HOME/}" ;;
    /*) echo "$valeur" ;;
    "") echo "$base" ;;
    *) echo "$base/${valeur#./}" ;;
  esac
}

# Le fichier de reglages du stable peut vivre hors du dossier de code : chez
# Steven le code est dans ~/fablab-suite et les reglages dans
# ~/fabsuite-installer. On retient le premier candidat qui existe, en
# preferant le fichier de l'installateur a une ancienne copie du depot.
charger_stable() {
  local valeur candidat trouve=""
  local candidats=()
  [[ -n "${FABSUITE_STABLE_ENV:-}" ]] && candidats+=("$FABSUITE_STABLE_ENV")
  [[ -n "${FABSUITE_STABLE_DIR:-}" ]] && \
    candidats+=("${FABSUITE_STABLE_DIR%/}/fabsuite-ubuntu.env")
  candidats+=(
    "$HOME_DIR/fabsuite-installer/fabsuite-ubuntu.env"
    "$HOME_DIR/fablab-suite/fabsuite-ubuntu.env"
    "$HOME_DIR/fabsuite-ubuntu.env"
  )
  for candidat in "${candidats[@]}"; do
    if [[ -f "$candidat" ]]; then
      trouve="$candidat"
      break
    fi
  done

  if [[ -n "$trouve" ]]; then
    STABLE_ENV="$trouve"
    log "stable: environnement trouve ($STABLE_ENV)"
  fi

  # Le dossier de code stable vient d'INSTALL_DIR quand ce dossier existe
  # vraiment : un reglage lu ailleurs ne doit pas designer un dossier vide.
  valeur="$(env_value "$STABLE_ENV" INSTALL_DIR)"
  if [[ -n "$valeur" ]]; then
    candidat="$(resolve_path "$HOME_DIR" "$valeur")"
    if [[ -f "$candidat/docker-compose.yml" ]]; then
      STABLE_DIR="${candidat%/}"
    fi
  fi
  if [[ ! -f "$STABLE_DIR/docker-compose.yml" ]]; then
    candidat="$(dirname "$STABLE_ENV")"
    if [[ -f "$candidat/docker-compose.yml" ]]; then
      STABLE_DIR="$candidat"
    fi
  fi
  if [[ -z "$trouve" ]]; then
    STABLE_ENV="$HOME_DIR/fabsuite-installer/fabsuite-ubuntu.env"
  fi
}

port_beta() {
  local app="$1" cle defaut base
  case "$app" in
    FabHome) cle="FABHOME_PORT" ; defaut=3001 ;;
    Fabtrack) cle="FABTRACK_PORT" ; defaut=5555 ;;
    PretGo) cle="PRETGO_PORT" ; defaut=5000 ;;
    FabBoard) cle="FABBOARD_PORT" ; defaut=5580 ;;
    FabInventory) cle="FABINVENTORY_PORT" ; defaut=5590 ;;
    *) return 1 ;;
  esac
  base="$(env_value "$STABLE_ENV" "$cle")"
  [[ "$base" =~ ^[0-9]+$ ]] || base="$defaut"
  echo "$((base + 100))"
}

beta_tourne_app() {
  local nom
  nom="$(container_beta "$1")" || return 1
  docker ps --format '{{.Names}}' 2>/dev/null | grep -qx "$nom"
}

port_occupe() {
  local port="$1"
  if command -v ss >/dev/null 2>&1; then
    ss -ltn 2>/dev/null | awk '{print $4}' | grep -qE "[:.]${port}$"
  elif command -v netstat >/dev/null 2>&1; then
    netstat -ltn 2>/dev/null | awk '{print $4}' | grep -qE "[:.]${port}$"
  else
    return 1
  fi
}

# Un seul moteur Docker pour la suite, nomme explicitement.
#
# Deux demons Docker peuvent coexister : celui du snap et celui d'apt. Le 11
# decembre 2026, apt a pris /var/run/docker.sock et la beta, servie par le snap,
# est devenue invisible.
# Le controle des ports la prenait alors pour un occupant inconnu, et le GUI
# proposait d'arreter une beta introuvable. On utilise le demon qui heberge
# Keycloak (partage par la stable et la beta) ; il reste visible quand tous les
# conteneurs de la suite sont arretes. A defaut, un demon qui fait deja tourner
# la suite ; sans rien de visible, on garde le demon par defaut.
#
# Le GUI copie ce script seul dans ~/fabsuite-installer : le dossier scripts/
# manque alors. Le choix se fait donc aussi sans lui
# (FABSUITE_DOCKER_SOCKETS pour nommer d'autres sockets).
SOQUETS_SUITE_PAR_DEFAUT="unix:///run/snap.docker/docker.sock unix:///var/snap/docker/current/run/docker.sock unix:///var/run/docker.sock unix:///run/docker.sock"

demon_montre() {
  local hote="$1"
  local motif="$2"
  case "$hote" in
    unix://*) [[ -S "${hote#unix://}" ]] || return 1 ;;
  esac
  docker -H "$hote" ps --format '{{.Names}}' 2>/dev/null | grep -qE "$motif"
}

choisir_demon_suite_sans_script() {
  local hote motif
  # Le demon de Keycloak d'abord : c'est celui que la suite doit toujours
  # viser, y compris apres un arret complet de ses conteneurs.
  for motif in '^fabsuite-keycloak$' \
               '^(fabhome|fabtrack|pretgo|fabboard|fabinventory)-beta$' \
               '^(fabhome|fabtrack|pretgo|fabboard|fabinventory)(-beta)?$'; do
    for hote in ${FABSUITE_DOCKER_SOCKETS:-$SOQUETS_SUITE_PAR_DEFAUT}; do
      if demon_montre "$hote" "$motif"; then
        printf '%s\n' "$hote"
        return 0
      fi
    done
  done
  return 1
}

choisir_demon_suite() {
  local hote=""
  if [[ -n "${FABSUITE_DOCKER_HOST:-}" ]]; then
    export DOCKER_HOST="$FABSUITE_DOCKER_HOST"
    return 0
  fi
  if [[ -f "$SCRIPT_DIR/scripts/docker_suite_host.sh" ]]; then
    hote="$(sh "$SCRIPT_DIR/scripts/docker_suite_host.sh" --beta 2>/dev/null || true)"
  fi
  if [[ -z "$hote" ]]; then
    hote="$(choisir_demon_suite_sans_script || true)"
  fi
  if [[ -z "$hote" ]]; then
    return 0
  fi
  if [[ "$hote" != "${DOCKER_HOST:-}" ]]; then
    export DOCKER_HOST="$hote"
    log "docker: conteneurs de la suite trouves sur $hote"
  fi
}

# Socket que le CLI Docker vise vraiment (voir INSTALL_UBUNTU.md).
socket_docker_vise() {
  printf '%s\n' "${DOCKER_HOST:-unix:///var/run/docker.sock}"
}

moteur_docker_repond() {
  docker info --format '{{.ServerVersion}}' >/dev/null 2>&1
}

# Un moteur injoignable ne veut pas dire « ports occupes ».
verifier_moteur_docker() {
  moteur_docker_repond && return 0
  local socket
  socket="$(socket_docker_vise)"
  echec "moteur Docker injoignable (socket ${socket}). Les ports ne sont pas en cause : aucun conteneur de la suite n'est visible par ce moteur. Nomme le moteur avec FABSUITE_DOCKER_HOST=unix:///run/snap.docker/docker.sock, puis relance « Installer la beta »."
  return 1
}

# ─── Garde-fou au demarrage ───────────────────────────────────────────────
#
# Deux moteurs Docker (apt et snap) peuvent coexister. Un conteneur homonyme
# de l'autre moteur (meme nom, autre socket) prendrait les ports de la beta au
# redemarrage et servirait une ancienne image. Avant tout demarrage, on retire
# ces doublons (volumes et donnees conserves) et on refuse un port tenu par un
# conteneur etranger.
NOMS_CONTENEURS_BETA="fabhome-beta fabtrack-beta pretgo-beta fabboard-beta fabinventory-beta fabsuite-admin-agent-beta"

normaliser_socket_docker() {
  local hote="${1:-}"
  case "$hote" in
    "") ;;
    unix://*) printf '%s\n' "$hote" ;;
    /*) printf 'unix://%s\n' "$hote" ;;
    *) printf '%s\n' "$hote" ;;
  esac
}

sockets_docker_autres() {
  local cible hote
  cible="$(normaliser_socket_docker "$(socket_docker_vise)")"
  for hote in ${FABSUITE_DOCKER_SOCKETS:-$SOQUETS_SUITE_PAR_DEFAUT}; do
    hote="$(normaliser_socket_docker "$hote")"
    [[ "$hote" == "$cible" ]] && continue
    case "$hote" in
      unix://*) [[ -S "${hote#unix://}" ]] || continue ;;
    esac
    printf '%s\n' "$hote"
  done
}

conteneurs_public_port() {
  local hote="$1" port="$2"
  docker -H "$hote" ps --format '{{.Names}}|{{.Ports}}' 2>/dev/null \
    | awk -F'|' -v p="$port" '$2 ~ ("(^|[^0-9])" p "->") {print $1}' || true
}

nettoyer_homonymes_autres_moteurs() {
  local hote nom
  for hote in $(sockets_docker_autres); do
    for nom in $NOMS_CONTENEURS_BETA; do
      if docker -H "$hote" ps -a --format '{{.Names}}' 2>/dev/null | grep -qx "$nom"; then
        log "garde-fou: conteneur ${nom} present sur l'autre moteur ${hote} : suppression du doublon (volumes et donnees conserves)."
        if ! docker -H "$hote" rm -f "$nom" >/dev/null 2>&1; then
          log "ATTENTION: impossible de supprimer ${nom} du moteur ${hote}."
        fi
      fi
    done
  done
}

verifier_ports_beta() {
  local app port service occupants nom hote cible
  cible="$(normaliser_socket_docker "$(socket_docker_vise)")"
  for app in "${APPS[@]}"; do
    port="$(port_beta "$app")"
    service="$(container_beta "$app")"
    for hote in $(sockets_docker_autres); do
      occupants="$(conteneurs_public_port "$hote" "$port")"
      if [[ -n "$occupants" ]]; then
        echec "garde-fou: le port ${port} de ${app} (beta) est tenu par le conteneur $(printf '%s' "$occupants" | tr '\n' ' ') sur l'autre moteur ${hote}. Demarrage refuse pour ne pas servir une ancienne image. Retire ce conteneur de ${hote}, puis relance « Installer la beta »."
        return 2
      fi
    done
    occupants="$(conteneurs_public_port "$cible" "$port")"
    for nom in $occupants; do
      if [[ "$nom" != "$service" ]]; then
        echec "garde-fou: le port ${port} de ${app} (beta) est tenu par le conteneur ${nom} sur ${cible}, pas par ${service}. Demarrage refuse."
        return 2
      fi
    done
  done
  return 0
}

# Sous-reseau du canal beta, par application : 10.83.21.0/24 a 10.83.25.0/24.
# Le stable garde 10.83.1.0/24 a 10.83.5.0/24 : les deux canaux cohabitent sur
# le meme moteur Docker sans « Pool overlaps ».
sous_reseau_beta() {
  case "$1" in
    FabHome) echo "10.83.21.0/24" ;;
    Fabtrack) echo "10.83.22.0/24" ;;
    PretGo) echo "10.83.23.0/24" ;;
    FabBoard) echo "10.83.24.0/24" ;;
    FabInventory) echo "10.83.25.0/24" ;;
    *) return 1 ;;
  esac
}

# Fragment compose qui fixe le sous-reseau beta de l'application. Il passe
# apres les fichiers du dossier beta : une branche beta ancienne, sans section
# networks dans sa surcouche, ne peut donc plus reutiliser la plage du stable.
# Sans lui, compose echoue sur « invalid pool request: Pool overlaps » et
# FabHome ne demarre pas (incident du 11/12/2026). Hors du depot beta : aucune
# modification du dossier, donc aucune mise a jour bloquee.
fragment_reseaux_beta() {
  local app="$1" sous_reseau dossier fichier
  sous_reseau="$(sous_reseau_beta "$app")" || return 1
  dossier="${XDG_CACHE_HOME:-$HOME/.cache}/fabsuite-beta"
  mkdir -p "$dossier" 2>/dev/null || return 1
  fichier="$dossier/reseau-$app.yml"
  printf 'networks:\n  default:\n    ipam:\n      config:\n        - subnet: %s\n' \
    "$sous_reseau" >"$fichier" 2>/dev/null || return 1
  printf '%s\n' "$fichier"
}

compose_app() {
  local app="$1"
  shift
  # Chaque application a son compose a la racine de son dossier (FabInventory
  # compris : ./FabInventory/docker-compose.yml).
  local dossier="$BETA_DIR/$app"
  local args=(--project-name "$(project_app "$app")")
  [[ -f "$BETA_ENV" ]] && args+=(--env-file "$BETA_ENV")
  (
    cd "$dossier" || exit 1
    # Sans fichier d'environnement (arrete manuel), compose exige quand meme
    # FLASK_SECRET_KEY pour interpreter le fichier : une valeur factice suffit
    # a un `down`, elle ne cree aucun conteneur.
    local fichiers=(-f docker-compose.yml -f docker-compose.beta.yml)
    local reseaux
    if reseaux="$(fragment_reseaux_beta "$app")"; then
      fichiers+=(-f "$reseaux")
    fi
    if [[ -f "$BETA_ENV" ]]; then
      docker compose "${args[@]}" "${fichiers[@]}" "$@"
    else
      FLASK_SECRET_KEY=beta docker compose "${args[@]}" \
        "${fichiers[@]}" "$@"
    fi
  )
}

# ─── preflight ────────────────────────────────────────────────────────────

# Etat d'un dossier beta deja present, sans rien modifier.
# libre : rien ; present : beta FabLab Suite sur beta ou main ;
# branche_autre : beta FabLab Suite sur une autre branche ;
# autre_canal : installation FabLab Suite d'un autre canal ;
# etranger : dossier qui n'est pas une installation FabLab Suite.
classer_dossier_beta() {
  local dossier="$1" branche="" canal=""
  [[ -e "$dossier" ]] || { echo libre; return 0; }
  if [[ ! -d "$dossier/.git" ]] || [[ ! -f "$dossier/docker-compose.yml" ]]; then
    echo etranger
    return 0
  fi
  if [[ ! -f "$dossier/FabHome/docker-compose.beta.yml" ]]; then
    echo autre_canal
    return 0
  fi
  canal="$(env_value "$dossier/.env" FABSUITE_CHANNEL)"
  [[ -n "$canal" ]] || canal="$(env_value "$dossier/fabsuite-ubuntu.env" FABSUITE_CHANNEL)"
  if [[ "$canal" != "beta" ]]; then
    echo autre_canal
    return 0
  fi
  branche="$(git -C "$dossier" rev-parse --abbrev-ref HEAD 2>/dev/null)"
  case "$branche" in
    "$BETA_BRANCH"|main) echo present ;;
    *) echo branche_autre ;;
  esac
}

# Compare `beta` a `main` sur le depot, sans toucher au dossier beta.
# Publie ETAT_BETA, RETARD_BETA et AVANCE_BETA.
etat_beta_vs_main() {
  local repo="$1" tmp beta main
  ETAT_BETA="inconnue"
  RETARD_BETA=""
  AVANCE_BETA=""
  # D'abord les tetes : une branche absente est reconnue sans fetch.
  code=0
  sortie="$(GIT_TERMINAL_PROMPT=0 timeout 30 git ls-remote --heads "$repo" \
      refs/heads/main refs/heads/beta 2>/dev/null)" || code=$?
  if [[ $code -ne 0 ]]; then
    ETAT_BETA="reseau"
    return 0
  fi
  beta="$(printf '%s\n' "$sortie" | awk '$2 == "refs/heads/beta" {print $1; exit}')"
  main="$(printf '%s\n' "$sortie" | awk '$2 == "refs/heads/main" {print $1; exit}')"
  if [[ -z "$beta" ]]; then
    ETAT_BETA="beta_absente"
    return 0
  fi
  if [[ -z "$main" ]]; then
    ETAT_BETA="main_absente"
    return 0
  fi
  if [[ "$beta" == "$main" ]]; then
    ETAT_BETA="a_jour"
    return 0
  fi

  tmp="$(mktemp -d 2>/dev/null)" || return 0
  if ! GIT_TERMINAL_PROMPT=0 git -C "$tmp" init --bare -q 2>/dev/null; then
    rm -rf "$tmp"
    return 0
  fi
  # Les deux branches divergent : l'historique est necessaire pour l'ancetre.
  for ref in main beta; do
    if ! GIT_TERMINAL_PROMPT=0 timeout 60 git -C "$tmp" fetch --quiet "$repo" \
        "+refs/heads/$ref:refs/remotes/origin/$ref" 2>/dev/null; then
      rm -rf "$tmp"
      ETAT_BETA="reseau"
      return 0
    fi
  done
  if git -C "$tmp" merge-base --is-ancestor "$main" "$beta"; then
    ETAT_BETA="beta_en_avance"
    AVANCE_BETA="$(git -C "$tmp" rev-list --count "$main..$beta")"
  elif git -C "$tmp" merge-base --is-ancestor "$beta" "$main"; then
    ETAT_BETA="en_retard"
    RETARD_BETA="$(git -C "$tmp" rev-list --count "$beta..$main")"
  elif delta_main_est_fusions "$tmp" "$beta" "$main"; then
    # main ne contient que des fusions de branches deja presentes dans beta :
    # avancer depuis beta n'ecrase aucun travail. C'est le cas normal quand des
    # PR fusionnees dans beta ont ensuite ete fusionnees dans main.
    ETAT_BETA="beta_en_avance_fusions"
    RETARD_BETA="$(git -C "$tmp" rev-list --count "$beta..$main")"
    AVANCE_BETA="$(git -C "$tmp" rev-list --count "$main..$beta")"
  elif arbres_beta_main_identiques "$tmp" "$beta" "$main"; then
    # Meme contenu livre des deux cotes, meme quand les commits different
    # (squash-merge sur main, synchro de contenu sur beta) : avancer depuis
    # beta n'ecrase rien et beta contient deja tout main.
    ETAT_BETA="beta_en_avance_identique"
    RETARD_BETA="$(git -C "$tmp" rev-list --count "$beta..$main")"
    AVANCE_BETA="$(git -C "$tmp" rev-list --count "$main..$beta")"
  elif delta_main_est_deja_dans_beta "$tmp" "$beta" "$main"; then
    # Chaque commit de main absent de beta a son contenu deja present dans
    # beta, y compris les squash-merges a un seul parent : rien de main ne
    # manque.
    ETAT_BETA="beta_en_avance_contenu"
    RETARD_BETA="$(git -C "$tmp" rev-list --count "$beta..$main")"
    AVANCE_BETA="$(git -C "$tmp" rev-list --count "$main..$beta")"
  else
    ETAT_BETA="divergente"
    RETARD_BETA="$(git -C "$tmp" rev-list --count "$beta..$main")"
    AVANCE_BETA="$(git -C "$tmp" rev-list --count "$main..$beta")"
  fi
  rm -rf "$tmp"
}

# Vrai quand chaque commit de main absent de beta est une fusion (au moins
# deux parents) dont toutes les branches fusionnees sont deja dans beta.
# Un commit ordinaire, ou une fusion qui apporte un travail inconnu de beta,
# renvoie faux : rien n'est jamais force ni ecrase.
delta_main_est_fusions() {
  local depot="$1" beta="$2" main="$3" commit parents parent commits
  # Un git qui ne sait pas repondre ne vaut pas un accord : on refuse.
  commits="$(git -C "$depot" rev-list "$beta..$main" 2>/dev/null)" || return 1
  [[ -n "$commits" ]] || return 1
  for commit in $commits; do
    parents=($(git -C "$depot" rev-list --parents -n 1 "$commit" 2>/dev/null))
    [[ ${#parents[@]} -ge 3 ]] || return 1
    for parent in "${parents[@]:2}"; do
      git -C "$depot" merge-base --is-ancestor "$parent" "$beta" 2>/dev/null || return 1
    done
  done
  return 0
}

# Vrai quand beta et main ont exactement le meme arbre (meme contenu, tous
# fichiers confondus), quel que soit leur historique.
arbres_beta_main_identiques() {
  local depot="$1" beta="$2" main="$3" arbre_beta arbre_main
  arbre_beta="$(git -C "$depot" rev-parse --verify "${beta}^{tree}" 2>/dev/null)" || return 1
  arbre_main="$(git -C "$depot" rev-parse --verify "${main}^{tree}" 2>/dev/null)" || return 1
  [[ -n "$arbre_beta" && "$arbre_beta" == "$arbre_main" ]]
}

# Vrai quand beta contient deja le contenu de chaque commit de main absent
# d'elle : pour chaque fichier touche par un de ces commits, beta a le meme
# contenu que main. Reconnait les squash-merges a un seul parent dont le
# contenu a ete porte dans beta par un autre commit. Un fichier modifie,
# ajoute ou supprime differemment dans beta renvoie faux : rien n'est ecrase.
delta_main_est_deja_dans_beta() {
  local depot="$1" beta="$2" main="$3" commit chemin blob_beta blob_main commits liste
  # Un git qui ne sait pas repondre ne vaut pas un accord : on refuse.
  commits="$(git -C "$depot" rev-list "$beta..$main" 2>/dev/null)" || return 1
  [[ -n "$commits" ]] || return 1
  for commit in $commits; do
    # Liste des fichiers modifies par le commit (vs son premier parent).
    liste="$(git -C "$depot" -c core.quotepath=false diff-tree --no-commit-id \
      --name-only -r --root -m --first-parent "$commit" 2>/dev/null)" || return 1
    while IFS= read -r chemin; do
      [[ -n "$chemin" ]] || continue
      if ! blob_main="$(git -C "$depot" rev-parse --verify -q \
          "$main:$chemin" 2>/dev/null)"; then
        # Absent de main (suppression) : beta doit l'avoir supprime aussi.
        git -C "$depot" rev-parse --verify -q "$beta:$chemin" \
          >/dev/null 2>&1 && return 1
        continue
      fi
      blob_beta="$(git -C "$depot" rev-parse --verify -q \
        "$beta:$chemin" 2>/dev/null)" || return 1
      [[ "$blob_main" == "$blob_beta" ]] || return 1
    done <<< "$liste"
  done
  return 0
}

# Garde-fou : la beta n'installe que si `beta` est a jour ou en avance sur
# `main`. En retard ou divergente, rien n'est copie, construit ni demarre.
refuser_si_beta_decalee() {
  local repo="$1"
  etat_beta_vs_main "$repo"
  case "$ETAT_BETA" in
    a_jour|beta_en_avance) return 0 ;;
    beta_en_avance_fusions)
      log "garde-fou: beta est en avance de ${AVANCE_BETA:-?} commit(s) sur main ; les ${RETARD_BETA:-?} commit(s) de main absents de beta sont des fusions deja presentes dans beta. La mise a jour avance sans rien ecraser."
      return 0 ;;
    beta_en_avance_identique)
      log "garde-fou: beta est en avance de ${AVANCE_BETA:-?} commit(s) sur main et son arbre est identique a celui de main (${RETARD_BETA:-?} commit(s) de main sans changement de contenu). La mise a jour avance sans rien ecraser."
      return 0 ;;
    beta_en_avance_contenu)
      log "garde-fou: beta est en avance de ${AVANCE_BETA:-?} commit(s) sur main et contient deja le contenu des ${RETARD_BETA:-?} commit(s) de main absents d'elle (squash-merges compris). La mise a jour avance sans rien ecraser."
      return 0 ;;
    en_retard)
      echec "la branche beta est en retard de ${RETARD_BETA:-?} commit(s) sur main. Rien n'a ete modifie. Sur GitHub, ouvre une PR de main vers beta et fusionne-la, puis relance « Installer la beta »."
      return 6 ;;
    divergente)
      echec "la branche beta a diverge de main (${AVANCE_BETA:-?} commit(s) en avance, ${RETARD_BETA:-?} en retard). Rien n'a ete modifie. Fusionne main dans beta sur GitHub, puis relance « Installer la beta »."
      return 6 ;;
    beta_absente)
      echec "la branche beta n'existe pas sur le depot. Rien n'a ete modifie. Cree beta depuis main sur GitHub, puis relance « Installer la beta »."
      return 6 ;;
    main_absente)
      echec "la branche main n'existe pas sur le depot. Rien n'a ete modifie. Verifie le depot GitHub."
      return 6 ;;
    reseau)
      echec "le serveur ne joint pas le depot pour comparer beta et main. Rien n'a ete modifie. Verifie la connexion Internet, puis relance."
      return 6 ;;
    *)
      echec "impossible de comparer beta et main sur le depot. Rien n'a ete modifie. Relance apres avoir verifie le depot GitHub."
      return 6 ;;
  esac
}

cmd_preflight() {
  charger_stable
  choisir_demon_suite
  local repo sortie code ports_occupes=() app port code_ok=absent env_ok=absent

  echo "beta_dir=$BETA_DIR"
  echo "beta_stable_dir=$STABLE_DIR"
  echo "beta_stable_env=$STABLE_ENV"

  # Deux preuves separees : le GUI peut dire laquelle manque, sans terminal.
  [[ -f "$STABLE_DIR/docker-compose.yml" ]] && code_ok=ok
  [[ -f "$STABLE_ENV" ]] && env_ok=ok
  echo "beta_stable_code=$code_ok"
  echo "beta_stable_env_fichier=$env_ok"

  if [[ "$code_ok" == "ok" && "$env_ok" == "ok" ]]; then
    echo "beta_stable=ok"
  else
    echo "beta_stable=absent"
  fi

  if docker compose version >/dev/null 2>&1; then
    echo "beta_docker=ok"
  else
    echo "beta_docker=absent"
  fi

  repo="$(env_value "$STABLE_ENV" GIT_REPO_URL)"
  [[ -n "$repo" ]] || repo="$DEFAULT_REPO"
  echo "beta_repo=$repo"

  if [[ -d "$BETA_DIR/.git" ]]; then
    echo "beta_branche_actuelle=$(git -C "$BETA_DIR" rev-parse --abbrev-ref HEAD 2>/dev/null || echo inconnue)"
    echo "beta_commit=$(git -C "$BETA_DIR" rev-parse --short HEAD 2>/dev/null || echo inconnu)"
  else
    echo "beta_branche_actuelle=inconnue"
    echo "beta_commit=inconnu"
  fi
  echo "beta_dossier=$(classer_dossier_beta "$BETA_DIR")"

  if command -v git >/dev/null 2>&1; then
    # Source du code beta : la branche `beta`. Son etat par rapport a `main`
    # est publie pour que le GUI explique un refus avant toute action.
    echo "beta_branche_cible=$BRANCHE_SOURCE"
    etat_beta_vs_main "$repo"
    echo "beta_branche_etat=$ETAT_BETA"
    echo "beta_retard_commits=$RETARD_BETA"
    echo "beta_avance_commits=$AVANCE_BETA"
    # Fraicheur : contre `origin/<branche>` apres un `fetch`, jamais contre
    # l'autre dossier local. Sans fetch reussi, `beta_ecart` reste vide :
    # le GUI ne peut pas annoncer « deja a jour ».
    if [[ -d "$BETA_DIR/.git" ]]; then
      if GIT_TERMINAL_PROMPT=0 timeout 60 \
          git -C "$BETA_DIR" fetch --quiet origin "$BRANCHE_SOURCE" \
          >/dev/null 2>&1; then
        echo "beta_reseau=ok"
        echo "beta_distant_commit=$(git -C "$BETA_DIR" rev-parse "origin/$BRANCHE_SOURCE" 2>/dev/null)"
        echo "beta_ecart=$(git -C "$BETA_DIR" rev-list --count "HEAD..origin/$BRANCHE_SOURCE" 2>/dev/null)"
      else
        echo "beta_reseau=absent"
        echo "beta_distant_commit="
        echo "beta_ecart="
      fi
    else
      sortie="$(GIT_TERMINAL_PROMPT=0 timeout 30 git ls-remote --heads "$repo" "refs/heads/$BRANCHE_SOURCE" 2>/dev/null)"
      code=$?
      if [[ $code -ne 0 ]] || [[ -z "$sortie" ]]; then
        echo "beta_reseau=absent"
        echo "beta_distant_commit="
      else
        echo "beta_reseau=ok"
        echo "beta_distant_commit=$(printf '%s\n' "$sortie" | awk '{print $1; exit}')"
      fi
      echo "beta_ecart="
    fi
  else
    echo "beta_branche_cible=$BRANCHE_SOURCE"
    echo "beta_reseau=absent"
    echo "beta_distant_commit="
    echo "beta_ecart="
  fi

  local actifs=0
  for app in "${APPS[@]}"; do
    beta_tourne_app "$app" && actifs=$((actifs + 1))
  done
  if [[ $actifs -eq ${#APPS[@]} ]]; then
    echo "beta_etat=actif"
  else
    echo "beta_etat=arrete"
  fi

  for app in "${APPS[@]}"; do
    port="$(port_beta "$app")"
    if beta_tourne_app "$app"; then
      continue
    fi
    if port_occupe "$port"; then
      ports_occupes+=("$port")
    fi
  done
  # Sans moteur joignable, tout port parait tenu par un inconnu : dire que le
  # moteur est injoignable plutot que d'accuser les ports.
  if ! moteur_docker_repond; then
    echo "beta_engine=injoignable:$(socket_docker_vise)"
    echo "beta_ports=injoignable:$(socket_docker_vise)"
    return 0
  fi
  if [[ ${#ports_occupes[@]} -eq 0 ]]; then
    echo "beta_ports=ok"
  else
    echo "beta_ports=occupe:$(IFS=,; echo "${ports_occupes[*]}")"
  fi
}

# ─── prepare ──────────────────────────────────────────────────────────────

# La branche source existe-t-elle sur le depot ? Une branche absente n'est pas
# une panne reseau : le message doit dire laquelle des deux causes s'applique.
# Sortie : ok, absente ou reseau.
etat_branche_distante() {
  local repo="$1" branche="$2" sortie code
  sortie="$(GIT_TERMINAL_PROMPT=0 timeout 30 git ls-remote --heads "$repo" "$branche" 2>/dev/null)"
  code=$?
  if [[ $code -ne 0 ]]; then
    echo reseau
  elif [[ -z "$sortie" ]]; then
    echo absente
  else
    echo ok
  fi
}

cmd_prepare() {
  charger_stable
  refuser_si_pas_beta
  local repo branche actuelle sha
  repo="$(env_value "$STABLE_ENV" GIT_REPO_URL)"
  [[ -n "$repo" ]] || repo="$DEFAULT_REPO"
  # La beta part de la branche `beta`, integration des PR. L'argument `main`
  # reste accepte pour une ancienne copie du GUI : il designe la meme source.
  # Toute autre valeur est refusee avant le moindre appel git.
  case "${1:-}" in
    ""|"$BETA_BRANCH"|main) ;;
    *)
      echec "branche inconnue : '$1' (attendu : $BRANCHE_SOURCE). Rien n'a ete modifie."
      return 2
      ;;
  esac
  branche="$BRANCHE_SOURCE"
  refuser_si_beta_decalee "$repo" || return $?

  if [[ -d "$BETA_DIR/.git" ]]; then
    actuelle="$(git -C "$BETA_DIR" rev-parse --abbrev-ref HEAD 2>/dev/null)"
    log "code: mise a jour vers $branche (dossier sur ${actuelle:-inconnue})"
    if ! GIT_TERMINAL_PROMPT=0 git -C "$BETA_DIR" fetch --quiet origin "$branche"; then
      case "$(etat_branche_distante "$repo" "$branche")" in
        absente)
          echec "la branche $branche n'existe pas sur le depot. Rien n'a ete modifie."
          ;;
        reseau)
          echec "le serveur ne joint pas le depot $repo (connexion Internet ou adresse du depot). Rien n'a ete modifie."
          ;;
        *)
          echec "la mise a jour de la branche $branche a echoue. Rien n'a ete modifie."
          ;;
      esac
      return 4
    fi
    sha="$(git -C "$BETA_DIR" rev-parse --short FETCH_HEAD 2>/dev/null)"
    if [[ "$actuelle" == "$branche" ]]; then
      if ! git -C "$BETA_DIR" merge --ff-only FETCH_HEAD >/dev/null 2>&1; then
        echec "des fichiers locaux de la beta bloquent la mise a jour. La beta et ses donnees sont conservees : corrige ces fichiers (git status dans $BETA_DIR) puis relance « Installer la beta »."
        return 5
      fi
    else
      # Une beta existante peut suivre beta ou une ancienne branche de travail :
      # elle passe sur main, sans etre supprimee ni recreee. Les fichiers
      # locaux modifies, eux, bloquent.
      log "code: $BETA_DIR passe de ${actuelle:-inconnue} a $branche"
      if ! git -C "$BETA_DIR" checkout --quiet -B "$branche" FETCH_HEAD; then
        echec "impossible de passer $BETA_DIR sur la branche $branche (fichiers locaux modifies). La beta et ses donnees sont conservees : corrige ces fichiers puis relance « Installer la beta »."
        return 5
      fi
    fi
    log "code: beta sur $branche, commit ${sha:-inconnu}"
    chmod +x "$BETA_DIR/fabsuite_beta.sh" 2>/dev/null || true
    return 0
  fi

  if [[ -e "$BETA_DIR" ]] && [[ -n "$(find "$BETA_DIR" -mindepth 1 -maxdepth 1 -print -quit 2>/dev/null)" ]]; then
    case "$(classer_dossier_beta "$BETA_DIR")" in
      present|branche_autre)
        echec "le dossier $BETA_DIR est une beta FabLab Suite (branche $(git -C "$BETA_DIR" rev-parse --abbrev-ref HEAD 2>/dev/null)), mais il n'a pas de depot git utilisable. Rien n'est supprime : reinstalle la beta par le centre de controle."
        ;;
      *)
        echec "le dossier $BETA_DIR n'est pas une installation FabLab Suite. Choisis un autre dossier dans « Dossiers », ou renomme celui-ci toi-meme."
        ;;
    esac
    return 3
  fi

  mkdir -p "$BETA_DIR" || { echec "impossible de creer $BETA_DIR."; return 2; }
  log "code: clone de la branche $branche"
  if ! GIT_TERMINAL_PROMPT=0 git clone --quiet --branch "$branche" --single-branch "$repo" "$BETA_DIR"; then
    case "$(etat_branche_distante "$repo" "$branche")" in
      absente)
        echec "la branche $branche n'existe pas sur le depot : clone impossible. Rien n'a ete modifie."
        ;;
      reseau)
        echec "le serveur ne joint pas le depot $repo (connexion Internet ou adresse du depot)."
        ;;
      *)
        echec "le clone de la branche $branche a echoue depuis $repo."
        ;;
    esac
    return 4
  fi
  sha="$(git -C "$BETA_DIR" rev-parse --short HEAD 2>/dev/null)"
  log "code: beta sur $branche, commit ${sha:-inconnu}"
  chmod +x "$BETA_DIR/fabsuite_beta.sh" 2>/dev/null || true
}

# ─── donnees ──────────────────────────────────────────────────────────────

# Vrai quand le compte courant peut lire tout le contenu de la source.
# Sur servlefchr, les conteneurs recreent les fichiers de donnees en uid 100,
# gid 101, mode 600 : ils sont illisibles par l'operateur (uid 1000).
copie_directe_possible() {
  local src="$1" blocage
  [[ -r "$src" && -x "$src" ]] || return 1
  blocage="$(find "$src" \( -type d \( ! -readable -o ! -executable \) -o -type f ! -readable \) -print -quit 2>/dev/null)" || return 1
  [[ -z "$blocage" ]]
}

# Script execute dans un conteneur Jetable en root : il lit les fichiers 0600
# des conteneurs, la source est montee en lecture seule. Chaque copie est
# verifiee (existence, taille, PRAGMA integrity_check pour les bases) ; un
# ecart leve une erreur et fait echouer `docker run`. Les proprietes des
# fichiers source ne sont jamais modifiees. Les copies appartiennent a
# l'operateur (proprietaire du dossier cible).
_SCRIPT_COPIE_BETA_CONTENEUR='import os
import shutil
import sqlite3
import sys
import tempfile

source, cible = sys.argv[1], sys.argv[2]
try:
    reference = os.stat(cible)
    uid, gid = reference.st_uid, reference.st_gid
except OSError:
    uid, gid = None, None


def donner(chemin, mode):
    try:
        os.chmod(chemin, mode)
    except OSError:
        pass
    if uid is not None:
        try:
            os.chown(chemin, uid, gid)
        except OSError:
            pass


def copier_fichier(src, dst):
    dossier = os.path.dirname(dst)
    if dossier:
        os.makedirs(dossier, exist_ok=True)
    if os.path.lexists(dst) and not os.path.isdir(dst):
        os.remove(dst)
    shutil.copyfile(src, dst)
    donner(dst, 0o600)


def copier_sqlite(src, dst):
    dossier = os.path.dirname(dst)
    if dossier:
        os.makedirs(dossier, exist_ok=True)
    temporaire = dst + ".beta-tmp"
    if os.path.exists(temporaire):
        os.remove(temporaire)
    with tempfile.TemporaryDirectory(prefix="beta-sqlite-") as tmp:
        copie = os.path.join(tmp, "source.db")
        shutil.copyfile(src, copie)
        for suffixe in ("-wal", "-shm", "-journal"):
            compagnon = src + suffixe
            if os.path.isfile(compagnon):
                shutil.copyfile(compagnon, copie + suffixe)
        s = sqlite3.connect(copie)
        d = sqlite3.connect(temporaire)
        try:
            s.backup(d)
            mode = d.execute("PRAGMA journal_mode=DELETE").fetchone()
            if mode and str(mode[0]).lower() != "delete":
                raise RuntimeError("copie SQLite non autonome (%r)" % (mode[0],))
            integrite = d.execute("PRAGMA integrity_check").fetchone()
            if not integrite or str(integrite[0]).lower() != "ok":
                raise RuntimeError("copie SQLite invalide (%r)" % (integrite,))
        finally:
            d.close()
            s.close()
    os.replace(temporaire, dst)
    donner(dst, 0o600)
    for suffixe in ("-wal", "-shm", "-journal"):
        compagnon = dst + suffixe
        if os.path.exists(compagnon):
            os.remove(compagnon)


def copier_arbre(src, dst):
    os.makedirs(dst, exist_ok=True)
    donner(dst, 0o700)
    for racine, dossiers, fichiers in os.walk(src):
        relatif = os.path.relpath(racine, src)
        dossier_cible = dst if relatif == "." else os.path.join(dst, relatif)
        os.makedirs(dossier_cible, exist_ok=True)
        donner(dossier_cible, 0o700)
        dossiers[:] = [
            nom
            for nom in dossiers
            if not os.path.islink(os.path.join(racine, nom))
        ]
        for nom in fichiers:
            if nom.endswith(("-wal", "-shm", "-journal")):
                continue
            chemin_source = os.path.join(racine, nom)
            if os.path.islink(chemin_source) or not os.path.isfile(chemin_source):
                continue
            chemin_cible = os.path.join(dossier_cible, nom)
            if nom.endswith((".db", ".sqlite", ".sqlite3")):
                copier_sqlite(chemin_source, chemin_cible)
            else:
                copier_fichier(chemin_source, chemin_cible)


attendus = []
os.makedirs(cible, exist_ok=True)
for nom in sorted(os.listdir(source)):
    if nom.endswith(("-wal", "-shm", "-journal")):
        continue
    chemin_source = os.path.join(source, nom)
    chemin_cible = os.path.join(cible, nom)
    if os.path.islink(chemin_source):
        continue
    if os.path.isdir(chemin_source):
        copier_arbre(chemin_source, chemin_cible)
        for racine, _dossiers, fichiers in os.walk(chemin_source):
            relatif = os.path.relpath(racine, chemin_source)
            for fichier in fichiers:
                if fichier.endswith(("-wal", "-shm", "-journal")):
                    continue
                attendus.append(
                    (
                        os.path.join(racine, fichier),
                        os.path.join(chemin_cible, relatif, fichier),
                    )
                )
    elif nom.endswith((".db", ".sqlite", ".sqlite3")):
        copier_sqlite(chemin_source, chemin_cible)
        attendus.append((chemin_source, chemin_cible))
    else:
        copier_fichier(chemin_source, chemin_cible)
        attendus.append((chemin_source, chemin_cible))

for src, dst in attendus:
    if not os.path.isfile(dst):
        raise SystemExit("fichier manquant apres copie : %s" % dst)
    if dst.endswith((".db", ".sqlite", ".sqlite3")):
        conn = sqlite3.connect(dst)
        try:
            lignes = [str(r[0]) for r in conn.execute("PRAGMA integrity_check").fetchall()]
        finally:
            conn.close()
        if not lignes or lignes[0].lower() != "ok":
            raise SystemExit("base invalide apres copie : %s" % dst)
    elif os.path.getsize(src) != os.path.getsize(dst):
        raise SystemExit(
            "taille differente apres copie : %s (%s au lieu de %s)"
            % (dst, os.path.getsize(dst), os.path.getsize(src))
        )
'

copier_dossier_direct() {
  local src="$1" dst="$2" fichier nom
  while IFS= read -r fichier; do
    [[ -e "$fichier" ]] || continue
    nom="$(basename "$fichier")"
    case "$nom" in
      # Les journaux WAL partent avec leur base, jamais seuls : un `.db`
      # copie sans son `-wal` peut etre lu comme une base malformee.
      *-wal|*-shm) continue ;;
      *.db|*.sqlite|*.sqlite3)
        if command -v sqlite3 >/dev/null 2>&1; then
          if sqlite3 "$fichier" ".backup '$dst/$nom'" 2>/dev/null; then
            continue
          fi
        fi
        if command -v python3 >/dev/null 2>&1; then
          if python3 - "$fichier" "$dst/$nom" <<'PY'
import sqlite3, sys
source = sqlite3.connect("file:" + sys.argv[1] + "?mode=ro", uri=True)
cible = sqlite3.connect(sys.argv[2])
source.backup(cible)
cible.close()
source.close()
PY
          then
            continue
          fi
        fi
        # Repli : la base et ses journaux, copies ensemble ou pas du tout.
        if ! cp -a "$fichier" "$dst/$nom"; then
          echec "copie impossible : $fichier -> $dst/$nom"
          return 2
        fi
        for suffixe in -wal -shm; do
          if [[ -e "$fichier$suffixe" ]]; then
            if ! cp -a "$fichier$suffixe" "$dst/$nom$suffixe"; then
              echec "copie impossible : $fichier$suffixe -> $dst/$nom$suffixe"
              return 2
            fi
          fi
        done
        ;;
      *)
        if ! cp -a "$fichier" "$dst/$nom"; then
          echec "copie impossible : $fichier -> $dst/$nom"
          return 2
        fi
        ;;
    esac
  done < <(find "$src" -mindepth 1 -maxdepth 1 -print 2>/dev/null)
  return 0
}

copier_dossier_docker() {
  local src="$1" dst="$2" image sortie
  if ! command -v docker >/dev/null 2>&1; then
    echec "copie des donnees impossible : $src n'est pas lisible par $(id -un) et Docker est absent. Rien n'est copie. ACTION: rendre les fichiers lisibles ou installer Docker, puis relancer « Installer la beta »."
    return 2
  fi
  if ! moteur_docker_repond; then
    echec "copie des donnees impossible : $src n'est pas lisible par $(id -un) et le moteur Docker ne repond pas. Rien n'est copie. ACTION: demarrer Docker puis relancer « Installer la beta »."
    return 2
  fi
  image="$(beta_suite_admin_image || true)"
  if [[ -z "$image" ]]; then
    echec "copie des donnees impossible : $src n'est pas lisible par $(id -un) et aucune image de la suite n'est disponible pour une copie par conteneur. ACTION: installer ou mettre a jour la suite, puis relancer « Installer la beta »."
    return 2
  fi
  log "donnees: copie par conteneur Docker, source en lecture seule, image $image ($src -> $dst)"
  if ! sortie="$(printf '%s\n' "$_SCRIPT_COPIE_BETA_CONTENEUR" | docker run --rm -i --network none --user 0:0 \
      --entrypoint python3 \
      -v "$src:/beta/src:ro" -v "$dst:/beta/dst" \
      "$image" - /beta/src /beta/dst 2>&1)"; then
    echec "copie des donnees par conteneur impossible ($src -> $dst) : $(printf '%s' "$sortie" | tail -n 1)"
    return 2
  fi
  return 0
}

verifier_base_copie() {
  local copie="$1" resultat
  if command -v python3 >/dev/null 2>&1; then
    resultat="$(python3 - "$copie" <<'PY' 2>/dev/null
import sqlite3, sys
conn = sqlite3.connect(sys.argv[1])
try:
    lignes = [str(r[0]) for r in conn.execute("PRAGMA integrity_check").fetchall()]
finally:
    conn.close()
print("ok" if lignes and lignes[0].lower() == "ok" else "; ".join(lignes[:3]))
PY
)" || resultat=""
    [[ "$resultat" == "ok" ]]
    return $?
  fi
  if command -v sqlite3 >/dev/null 2>&1; then
    [[ "$(sqlite3 "$copie" 'PRAGMA integrity_check;' 2>/dev/null | head -n 1)" == "ok" ]]
    return $?
  fi
  return 0
}

# Chaque fichier source attendu doit exister dans la copie, avec la meme
# taille (hors bases), et chaque base doit passer PRAGMA integrity_check.
verifier_copie_dossier() {
  local src="$1" dst="$2" fichier relatif cible base taille_src taille_dst
  if copie_directe_possible "$src"; then
    while IFS= read -r -d '' fichier; do
      relatif="${fichier#"$src"/}"
      base="$(basename "$relatif")"
      case "$base" in
        *-wal|*-shm|*-journal) continue ;;
      esac
      cible="$dst/$relatif"
      if [[ ! -f "$cible" ]]; then
        echec "copie incomplete : fichier manquant $cible (source $fichier)"
        return 2
      fi
      case "$base" in
        *.db|*.sqlite|*.sqlite3)
          if ! verifier_base_copie "$cible"; then
            echec "copie invalide : PRAGMA integrity_check en echec sur $cible"
            return 2
          fi
          ;;
        *)
          taille_src="$(stat -c '%s' "$fichier" 2>/dev/null || true)"
          taille_dst="$(stat -c '%s' "$cible" 2>/dev/null || true)"
          if [[ -z "$taille_src" || "$taille_src" != "$taille_dst" ]]; then
            echec "copie incomplete : taille differente pour $cible (${taille_dst:-?} octets au lieu de ${taille_src:-?})"
            return 2
          fi
          ;;
      esac
    done < <(find "$src" -type f -print0 2>/dev/null)
  else
    # Source illisible par l'operateur (copie par conteneur deja verifiee
    # dans le conteneur) : la copie doit au moins etre lisible par lui.
    if [[ -n "$(find "$dst" -type f ! -readable -print -quit 2>/dev/null)" ]]; then
      echec "copie invalide : fichiers non lisibles par $(id -un) dans $dst"
      return 2
    fi
  fi
  return 0
}

copier_dossier() {
  local src="$1" dst="$2"
  [[ -n "$src" && -n "$dst" ]] || return 0
  if [[ "$src" == "$dst" ]]; then
    log "donnees: REFUS (chemin identique au stable: $src)"
    return 2
  fi
  if [[ ! -d "$src" ]]; then
    log "donnees: source absente ($src), ignoree"
    return 0
  fi
  if [[ -d "$dst" ]] && [[ -n "$(find "$dst" -mindepth 1 -maxdepth 1 -print -quit 2>/dev/null)" ]]; then
    log "donnees: conservees ($dst)"
    return 0
  fi
  mkdir -p "$dst" || { echec "impossible de creer $dst."; return 2; }
  if copie_directe_possible "$src"; then
    copier_dossier_direct "$src" "$dst" || return 2
  else
    copier_dossier_docker "$src" "$dst" || return 2
  fi
  if ! verifier_copie_dossier "$src" "$dst"; then
    # Ne pas laisser une copie partielle qui ferait dire « conservees » au
    # prochain essai.
    find "$dst" -mindepth 1 -delete 2>/dev/null || true
    return 2
  fi
  log "donnees: copiees ($src -> $dst)"
}

copier_donnees() {
  charger_stable
  local i cle app defaut val_stable val_beta src dst
  for i in "${!DATA_KEYS[@]}"; do
    cle="${DATA_KEYS[$i]}"
    app="${DATA_APPS[$i]}"
    defaut="${DATA_DEFAULTS[$i]}"
    val_stable="$(env_value "$STABLE_ENV" "$cle")"
    [[ -n "$val_stable" ]] || val_stable="$defaut"
    val_beta="$(env_value "$BETA_ENV" "$cle")"
    [[ -n "$val_beta" ]] || val_beta="$defaut"
    src="$(resolve_path "$STABLE_DIR/$app" "$val_stable")"
    dst="$(resolve_path "$BETA_DIR/$app" "$val_beta")"
    copier_dossier "$src" "$dst" || return 2
  done
}

# La base FabHome copiee garde les URLs des applications du stable. Sans ce
# reglage, une tuile de la beta ouvrirait le stable. La base appartient au
# compte de l'application dans le conteneur : l'operateur de l'hote ne peut
# pas l'ouvrir. Le SQL tourne donc dans le conteneur beta avec le compte app
# (jamais en root, jamais de chmod sur les donnees hote).
corriger_urls_fabhome() {
  local conteneur app beta_p paires="" cibles="" sortie
  conteneur="$(container_beta FabHome)" || return 2
  for app in "${APPS[@]}"; do
    beta_p="$(port_beta "$app")" || return 2
    paires="$paires $((beta_p - 100)):$beta_p"
    [[ "$app" == "FabHome" ]] || cibles="$cibles ${app}:${beta_p}"
  done
  # shellcheck disable=SC2086
  if ! sortie="$(docker exec -i --user app "$conteneur" python - "/app/data/fabhome.db" $paires 2>&1 <<'PY'
import os, sqlite3, sys
base_path = sys.argv[1]
if not os.path.exists(base_path):
    print("base FabHome absente, aucune URL a ajuster")
    raise SystemExit(0)
paires = [tuple(int(v) for v in arg.split(":", 1)) for arg in sys.argv[2:]]
base = sqlite3.connect(base_path)
try:
    modifies = 0
    for identifiant, url in base.execute("SELECT id, url FROM suite_apps").fetchall():
        neuf = url or ""
        for stable, beta in paires:
            neuf = neuf.replace(":" + str(stable), ":" + str(beta))
        if neuf != (url or ""):
            base.execute("UPDATE suite_apps SET url=? WHERE id=?", (neuf, identifiant))
            modifies += 1
    base.commit()
finally:
    base.close()
print("%d application(s) FabHome pointent vers la beta" % modifies)
PY
  )"; then
    echec "urls: ajustement FabHome impossible dans $conteneur : $(printf '%s' "$sortie" | tail -n 1). Les URL de FabHome beta n'ont pas ete ajustees ; elles doivent pointer vers ${cibles# }."
    return 1
  fi
  log "urls: $sortie"
}

# ─── agent des mots de passe ──────────────────────────────────────────────

# Meme agent root que le stable, avec les dossiers de la beta. Les cinq
# applications de la beta montent $BETA_DIR/suite-admin : le socket est donc
# partage sans toucher au stable. Un echec ne bloque pas la beta : l'ecran de
# mot de passe dit la cause et l'action.
demarrer_agent_beta() {
  local journal="${TMPDIR:-/tmp}/fabsuite-admin-agent-beta.log"
  if ! command -v docker >/dev/null 2>&1 || ! moteur_docker_repond; then
    log "ATTENTION: docker absent ou muet, l'agent des mots de passe de la beta n'a pas demarre"
    return 0
  fi
  if ! mkdir -p "$BETA_DIR/suite-admin/run" 2>/dev/null; then
    if [[ -d "$BETA_DIR/suite-admin" ]]; then
      # Docker cree le dossier en root:root au premier demarrage ; l'agent
      # root cree lui-meme run et le jeton. Ce n'est pas une erreur.
      log "agent: $BETA_DIR/suite-admin appartient a root (cree par Docker) ; l'agent root y cree run et le jeton"
    else
      log "ATTENTION: impossible de creer $BETA_DIR/suite-admin ; l'agent des mots de passe ne demarrera pas"
      return 0
    fi
  fi
  if ( cd "$BETA_DIR" && \
      FABSUITE_ADMIN_AGENT_CONTAINER_NAME=fabsuite-admin-agent-beta \
      docker compose --project-name fabsuite-beta-agent \
      --env-file "$BETA_ENV" -f docker-compose.yml up -d suite-admin ) \
      >"$journal" 2>&1; then
    log "agent: demarre (socket $BETA_DIR/suite-admin/run/admin.sock, un changement pour les cinq applications)"
    return 0
  fi
  log "ATTENTION: l'agent des mots de passe de la beta n'a pas demarre"
  log "agent: CAUSE $(tail -n 3 "$journal" 2>/dev/null | tr '\n' ' ')"
  log "agent: ACTION relance « Installer la beta » ; si l'echec revient, verifie les journaux Docker"
  return 0
}

arreter_agent_beta() {
  [[ -d "$BETA_DIR" ]] || return 0
  ( cd "$BETA_DIR" && docker compose --project-name fabsuite-beta-agent \
      --env-file "$BETA_ENV" -f docker-compose.yml down --remove-orphans suite-admin ) \
      >/dev/null 2>&1 || true
}

# ─── compte de secours de la beta ─────────────────────────────────────────

# Memes dossiers que les volumes compose de la beta, lus dans $BETA_ENV.
# Le stable n'est jamais lu ni modifie par ces deux commandes.
beta_suite_admin_prepare_dirs() {
  if [[ ! -f "$BETA_ENV" ]]; then
    echec "fichier d'environnement beta absent ($BETA_ENV). Relance « Installer la beta » depuis le GUI."
    return 2
  fi
  # Le module envoyé par le GUI dans le dossier du helper gagne s'il porte la
  # version compte de secours ; sinon on prend celui du depot beta.
  BETA_SUITE_ADMIN_SCRIPT=""
  local candidat
  for candidat in "$SCRIPT_DIR/suite_admin.py" "$BETA_DIR/suite_admin.py"; do
    if [[ -f "$candidat" ]] && grep -q 'compte-secours-v2' "$candidat" 2>/dev/null; then
      BETA_SUITE_ADMIN_SCRIPT="$candidat"
      break
    fi
  done
  if [[ -z "$BETA_SUITE_ADMIN_SCRIPT" ]]; then
    if [[ -f "$SCRIPT_DIR/suite_admin.py" ]]; then
      BETA_SUITE_ADMIN_SCRIPT="$SCRIPT_DIR/suite_admin.py"
    elif [[ -f "$BETA_DIR/suite_admin.py" ]]; then
      BETA_SUITE_ADMIN_SCRIPT="$BETA_DIR/suite_admin.py"
    fi
  fi
  if [[ -z "$BETA_SUITE_ADMIN_SCRIPT" ]]; then
    echo "[suite-admin] ERREUR: suite_admin.py introuvable dans $BETA_DIR ou $SCRIPT_DIR. Relance une mise a jour."
    return 1
  fi
  local entree app_name var_name raw_path valeur dossier dirs="" absents=""
  BETA_SUITE_ADMIN_DOSSIERS=()
  BETA_SUITE_ADMIN_CIBLES=()
  for entree in \
    "FabHome|FABHOME_DATA_PATH|./data" \
    "Fabtrack|FABTRACK_DATA_PATH|./docker-data/data" \
    "PretGo|PRETGO_DATA_PATH|./docker-data/data" \
    "FabBoard|FABBOARD_DATA_PATH|./docker-data/data"; do
    app_name="${entree%%|*}"
    var_name="${entree#*|}"
    var_name="${var_name%%|*}"
    raw_path="${entree##*|}"
    valeur="$(env_value "$BETA_ENV" "$var_name")"
    [[ -n "$valeur" ]] || valeur="$raw_path"
    dossier="$(resolve_path "$BETA_DIR/$app_name" "$valeur")"
    if [[ -d "$dossier" ]]; then
      dirs="${dirs}${app_name,,}=${dossier},"
      BETA_SUITE_ADMIN_DOSSIERS+=("$dossier")
    else
      absents="${absents}${app_name}, "
    fi
  done
  dirs="${dirs%,}"
  local inv_data="" inv_raw=""
  inv_raw="$(env_value "$BETA_ENV" FABINVENTORY_DATA_PATH)"
  [[ -n "$inv_raw" ]] || inv_raw="./docker-data/data"
  inv_data="$(resolve_path "$BETA_DIR/FabInventory" "$inv_raw")"
  if [[ ! -d "$inv_data" ]]; then
    absents="${absents}FabInventory, "
  fi
  if [[ -n "$absents" || -z "$dirs" ]]; then
    absents="${absents%, }"
    echo "[suite-admin] ERREUR: dossier de données beta absent pour ${absents:-aucune application}."
    echo "[suite-admin] Rien n'a été modifié. Le stable n'est pas touché."
    return 1
  fi
  BETA_SUITE_ADMIN_DIRS="$dirs"
  BETA_SUITE_ADMIN_INV_DB="${inv_data}/fabinventory.db"
  export FABINVENTORY_DB_PATH="$BETA_SUITE_ADMIN_INV_DB"
  for dossier in "${BETA_SUITE_ADMIN_DOSSIERS[@]}"; do
    BETA_SUITE_ADMIN_CIBLES+=("$dossier")
    if [[ -f "${dossier}/admin_auth.json" ]]; then
      BETA_SUITE_ADMIN_CIBLES+=("${dossier}/admin_auth.json")
    fi
  done
  BETA_SUITE_ADMIN_CIBLES+=("$inv_data")
  if [[ -f "$BETA_SUITE_ADMIN_INV_DB" ]]; then
    BETA_SUITE_ADMIN_CIBLES+=("$BETA_SUITE_ADMIN_INV_DB")
  fi
  return 0
}

beta_suite_admin_lisible() {
  local cible
  for cible in "$@"; do
    if [[ -d "$cible" ]]; then
      [[ -r "$cible" && -x "$cible" ]] || return 1
    else
      [[ -r "$cible" ]] || return 1
    fi
  done
  return 0
}

beta_suite_admin_inscriptible() {
  local cible
  for cible in "$@"; do
    if [[ -d "$cible" ]]; then
      [[ -w "$cible" && -x "$cible" ]] || return 1
    else
      [[ -r "$cible" && -w "$cible" ]] || return 1
    fi
  done
  return 0
}

beta_suite_admin_image() {
  local service image=""
  if [[ -n "${FABSUITE_ADMIN_IMAGE:-}" ]]; then
    printf '%s' "$FABSUITE_ADMIN_IMAGE"
    return 0
  fi
  for service in fabhome-beta fabhome fabtrack-beta fabtrack pretgo-beta pretgo fabboard-beta fabboard fabinventory-beta fabinventory; do
    image="$(docker inspect --format '{{.Config.Image}}' "$service" 2>/dev/null || true)"
    if [[ -n "$image" ]] && docker image inspect "$image" >/dev/null 2>&1; then
      printf '%s' "$image"
      return 0
    fi
  done
  image="$(docker image ls --format '{{.Repository}}' 2>/dev/null \
    | grep -Em1 '(^|[-_/])(fabhome|fabtrack|pretgo|fabboard|fabinventory)([-_][a-z0-9]+)?$' \
    || true)"
  if [[ -n "$image" ]]; then
    printf '%s' "$image"
    return 0
  fi
  return 1
}

beta_suite_admin_montages() {
  local dossier inv_data="${BETA_SUITE_ADMIN_INV_DB%/*}"
  BETA_SUITE_ADMIN_MONTAGES=()
  for dossier in "${BETA_SUITE_ADMIN_DOSSIERS[@]}"; do
    BETA_SUITE_ADMIN_MONTAGES+=(-v "${dossier}:${dossier}")
  done
  BETA_SUITE_ADMIN_MONTAGES+=(-v "${inv_data}:${inv_data}")
  BETA_SUITE_ADMIN_MONTAGES+=(-v "${BETA_SUITE_ADMIN_SCRIPT}:/opt/fabsuite/suite_admin.py:ro")
}

beta_suite_admin_docker_check() {
  if ! command -v docker >/dev/null 2>&1; then
    echo "[suite-admin] ERREUR: le compte SSH ne peut pas écrire dans les dossiers de données beta, et docker est absent."
    echo "[suite-admin] ACTION: un administrateur doit rendre ces dossiers à $(id -un), ou installer docker et ajouter ton compte au groupe docker. Rien n'a été modifié."
    return 1
  fi
  choisir_demon_suite
  if ! moteur_docker_repond; then
    echo "[suite-admin] ERREUR: le moteur Docker ne répond pas."
    echo "[suite-admin] ACTION: démarre Docker sur le serveur (« sudo systemctl start docker »), puis réessaie. Rien n'a été modifié."
    return 1
  fi
  local image=""
  image="$(beta_suite_admin_image || true)"
  if [[ -z "$image" ]]; then
    echo "[suite-admin] ERREUR: docker répond, mais aucune image de la beta n'est disponible pour lancer python3 en root."
    echo "[suite-admin] ACTION: relance « Installer la beta » pour construire les images, puis réessaie. Rien n'a été modifié."
    return 1
  fi
  BETA_SUITE_ADMIN_IMAGE="$image"
  return 0
}

cmd_suite_admin_state() {
  local json=0
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --json) json=1; shift ;;
      *) echec "argument inconnu pour suite-admin-state: $1"; return 2 ;;
    esac
  done
  refuser_si_pas_beta
  beta_suite_admin_prepare_dirs || return 1
  local sortie code=0
  if beta_suite_admin_lisible "${BETA_SUITE_ADMIN_CIBLES[@]}"; then
    sortie="$(python3 "$BETA_SUITE_ADMIN_SCRIPT" auth state --app all \
      --data-dirs "$BETA_SUITE_ADMIN_DIRS" --json 2>&1)" || code=$?
  else
    beta_suite_admin_docker_check || return 1
    beta_suite_admin_montages
    sortie="$(docker run --rm -u 0 --network none -w / \
      -e "FABINVENTORY_DB_PATH=$BETA_SUITE_ADMIN_INV_DB" \
      "${BETA_SUITE_ADMIN_MONTAGES[@]}" \
      --entrypoint python3 "$BETA_SUITE_ADMIN_IMAGE" /opt/fabsuite/suite_admin.py \
      auth state --app all --data-dirs "$BETA_SUITE_ADMIN_DIRS" --json 2>&1)" || code=$?
  fi
  printf '%s\n' "$sortie" | sed 's/^/[suite-admin] /'
  if [[ $code -ne 0 ]]; then
    echo "[suite-admin] ERREUR: l'état des comptes de secours de la beta n'a pas pu être lu (code $code)."
  fi
  return "$code"
}

cmd_reset_suite_admin() {
  local confirm="" username="" password_stdin="" generate=""
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --confirm) confirm=1; shift ;;
      --username)
        [[ $# -ge 2 ]] || { echec "--username exige une valeur."; return 2; }
        username="$2"; shift 2 ;;
      --username=*) username="${1#*=}"; shift ;;
      --password-stdin) password_stdin=1; shift ;;
      --generate) generate=1; shift ;;
      *) echec "argument inconnu pour reset-suite-admin: $1"; return 2 ;;
    esac
  done
  if [[ -z "$confirm" ]]; then
    echo "[suite-admin] ERREUR: réinitialisation refusée sans confirmation explicite."
    echo "[suite-admin] Relancez avec --confirm : ./fabsuite_beta.sh reset-suite-admin --confirm"
    return 1
  fi
  if [[ "$generate" == "1" && "$password_stdin" == "1" ]]; then
    echo "[suite-admin] ERREUR: choisir --generate ou --password-stdin, pas les deux."
    return 1
  fi
  if [[ "$generate" != "1" && "$password_stdin" != "1" ]]; then
    echo "[suite-admin] ERREUR: indique --password-stdin (mot de passe fourni par stdin) ou --generate."
    return 1
  fi
  refuser_si_pas_beta
  beta_suite_admin_prepare_dirs || return 1
  local -a args=(auth reset --app all --data-dirs "$BETA_SUITE_ADMIN_DIRS" --json --yes)
  if [[ -n "$username" ]]; then
    args+=(--username "$username")
  fi
  if [[ "$password_stdin" == "1" ]]; then
    args+=(--password-stdin --no-force-change --i-know)
  else
    args+=(--generate --show-password)
  fi
  local sortie code=0
  if beta_suite_admin_inscriptible "${BETA_SUITE_ADMIN_CIBLES[@]}"; then
    echo "[suite-admin] Compte de secours de la beta (cinq applications)"
    sortie="$(python3 "$BETA_SUITE_ADMIN_SCRIPT" "${args[@]}" 2>&1)" || code=$?
  else
    beta_suite_admin_docker_check || return 1
    beta_suite_admin_montages
    echo "[suite-admin] Méthode : Docker (conteneur root jetable, image ${BETA_SUITE_ADMIN_IMAGE}), car le compte SSH ne peut pas écrire dans les dossiers de données beta."
    echo "[suite-admin] Compte de secours de la beta (cinq applications)"
    sortie="$(docker run --rm -i -u 0 --network none -w / \
      -e "FABINVENTORY_DB_PATH=$BETA_SUITE_ADMIN_INV_DB" \
      "${BETA_SUITE_ADMIN_MONTAGES[@]}" \
      --entrypoint python3 "$BETA_SUITE_ADMIN_IMAGE" /opt/fabsuite/suite_admin.py \
      "${args[@]}" 2>&1)" || code=$?
  fi
  printf '%s\n' "$sortie" | sed 's/^/[suite-admin] /'
  if [[ $code -ne 0 ]]; then
    if printf '%s' "$sortie" | grep -q '"results"'; then
      echo "[suite-admin] ACTION: corrige l'application nommée ci-dessus, puis réessaie."
    else
      echo "[suite-admin] ERREUR: la réinitialisation de la beta n'a pas pu démarrer (code $code)."
      echo "[suite-admin] ACTION: vérifie les lignes ci-dessus, puis relance « Installer la beta »."
    fi
    echo "[suite-admin] Réinitialisation incomplète : certaines applications ont échoué."
  fi
  return "$code"
}

# ─── install ──────────────────────────────────────────────────────────────

attendre_ports() {
  local ecoule=0 app port restants
  while [[ $ecoule -lt $ATTENTE_SECONDES ]]; do
    restants=""
    for app in "${APPS[@]}"; do
      port="$(port_beta "$app")"
      if ! curl -fsS -m 3 -o /dev/null "http://127.0.0.1:$port/" 2>/dev/null; then
        restants="$restants $app:$port"
      fi
    done
    if [[ -z "$restants" ]]; then
      return 0
    fi
    sleep 3
    ecoule=$((ecoule + 3))
  done
  echec "la beta ne repond pas encore sur les ports :${restants}. Les lignes [beta] du journal du GUI donnent la cause ; « Revenir au stable » arrete la beta."
  return 4
}

# Dossier de sauvegarde declare par l'environnement beta. Le GUI ecrit cette
# ligne ; elle doit correspondre a un dossier reel, sinon la beta n'a aucune
# sauvegarde sans que personne ne le voie.
dossier_sauvegarde_beta() {
  local dossier
  dossier="$(sed -n 's/^FABSUITE_BACKUP_DIR=//p' "$BETA_ENV" 2>/dev/null | tail -n 1)"
  dossier="${dossier%\"}"; dossier="${dossier#\"}"
  dossier="${dossier%\'}"; dossier="${dossier#\'}"
  # Le GUI ecrit un chemin absolu ; un .env edite a la main peut garder
  # $HOME ou ~, que le shell du script ne developpe pas ici.
  dossier="${dossier//\$HOME/$HOME}"
  if [[ "$dossier" == "~"* ]]; then
    dossier="$HOME${dossier#\~}"
  fi
  printf '%s' "$dossier"
}

# Nos anciennes valeurs de TRUSTED_PROXIES ne couvrent pas les cinq
# sous-reseaux de la beta. Une valeur inconnue est signalee, jamais ecrasee.
TRUSTED_PROXIES_DEFAULT="10.83.0.0/16"
TRUSTED_PROXIES_ANCIENS="10.83.0.0/24 10.83.1.0/24 10.83.2.0/24 10.83.3.0/24 10.83.4.0/24 10.83.5.0/24 172.16.0.0/12 192.168.0.0/16"

# Valeur du fichier, avec espaces autour du `=` et commentaire de fin de ligne.
valeur_trusted_proxies() {
  local fichier="$1" brut
  [[ -f "$fichier" ]] || return 0
  brut="$(sed -n -E 's/^[[:space:]]*TRUSTED_PROXIES[[:space:]]*=[[:space:]]*//p' "$fichier" 2>/dev/null | tail -n 1 | tr -d '\r')"
  brut="${brut%%#*}"
  brut="$(printf '%s' "$brut" | sed -e 's/[[:space:]]*$//' -e 's/^"//' -e 's/"$//' -e "s/^'//" -e "s/'$//")"
  printf '%s' "$brut"
}

migrer_trusted_proxies() {
  local fichier="$1" actuel reseau inconnu=0 ancien=0
  [[ -f "$fichier" ]] || return 0
  actuel="$(valeur_trusted_proxies "$fichier")"
  if [[ -z "$actuel" ]]; then
    log "TRUSTED_PROXIES: absent, le defaut ${TRUSTED_PROXIES_DEFAULT} s'applique"
    return 0
  fi

  local -a reseaux
  IFS=',' read -r -a reseaux <<< "$actuel"
  for reseau in "${reseaux[@]}"; do
    reseau="${reseau//[[:space:]]/}"
    [[ -z "$reseau" ]] && continue
    [[ "$reseau" == "$TRUSTED_PROXIES_DEFAULT" ]] && continue
    if [[ " $TRUSTED_PROXIES_ANCIENS " == *" $reseau "* ]]; then
      ancien=1
    else
      inconnu=1
    fi
  done

  if (( inconnu )); then
    # Le script ne sait pas lire un CIDR : il ne peut pas affirmer que la
    # valeur ne couvre pas les passerelles. Il dit donc ce qu'il exige.
    log "ATTENTION: TRUSTED_PROXIES=${actuel} contient une valeur choisie : non modifiee."
    log "ATTENTION: cette valeur doit couvrir 10.83.0.0/16 (passerelles 10.83.0.1 a 10.83.5.1), sinon le cookie de session ne sera pas Secure."
    log "ACTION: retirer la ligne TRUSTED_PROXIES de $fichier, ou mettre ${TRUSTED_PROXIES_DEFAULT}."
    return 0
  fi
  if (( ancien )); then
    if ! sed -i -E "s|^([[:space:]]*)TRUSTED_PROXIES[[:space:]]*=.*$|\1TRUSTED_PROXIES=${TRUSTED_PROXIES_DEFAULT}|" "$fichier"; then
      echec "impossible d'ecrire $fichier (droits ou disque plein). TRUSTED_PROXIES non modifie."
      return 2
    fi
    log "MIGRATION TRUSTED_PROXIES: ${actuel} -> ${TRUSTED_PROXIES_DEFAULT} (sous-reseaux Docker de la suite et de la beta)"
    MIGRATION_BETA=1
    return 0
  fi
  log "TRUSTED_PROXIES: deja correct (${TRUSTED_PROXIES_DEFAULT})"
}

# Docker snap : le profil AppArmor du snap refuse no-new-privileges. runc
# echoue alors sur « exec /entrypoint.sh: operation not permitted » (noyau :
# apparmor="DENIED" info="no new privs" profile="snap.docker.dockerd") et les
# cinq conteneurs redemarrent en boucle. Le stable a ce garde-fou dans
# fabsuite-ubuntu.sh ; sans lui ici, un install depuis le GUI ecrit un .env
# sans la cle, compose retombe sur « :-true » et la beta ne demarre plus.
profil_securite_docker() {
  local detecteur="$SCRIPT_DIR/scripts/docker_snap_check.sh" genre
  [[ -f "$detecteur" ]] || return 0
  genre="$(sh "$detecteur" 2>/dev/null || echo apt)"
  if [[ "$genre" != "snap" ]]; then
    return 0
  fi
  if [[ "$(env_value "$BETA_ENV" FABSUITE_NO_NEW_PRIVILEGES)" == "false" ]]; then
    log "FABSUITE_NO_NEW_PRIVILEGES: deja false dans $BETA_ENV, fichier inchange"
    return 0
  fi
  if grep -qE "^[[:space:]]*FABSUITE_NO_NEW_PRIVILEGES[[:space:]]*=" "$BETA_ENV" 2>/dev/null; then
    if ! sed -i -E "s|^([[:space:]]*)FABSUITE_NO_NEW_PRIVILEGES[[:space:]]*=.*$|\1FABSUITE_NO_NEW_PRIVILEGES=false|" "$BETA_ENV"; then
      echec "impossible d'ecrire $BETA_ENV (droits ou disque plein). Conteneurs beta non demarres."
      return 2
    fi
  else
    if ! printf '%s\n' "FABSUITE_NO_NEW_PRIVILEGES=false" >> "$BETA_ENV"; then
      echec "impossible d'ecrire $BETA_ENV (droits ou disque plein). Conteneurs beta non demarres."
      return 2
    fi
  fi
  log "Docker snap detecte : no-new-privileges doit etre desactive pour que les conteneurs beta demarrent."
  log "FABSUITE_NO_NEW_PRIVILEGES=false ecrit dans $BETA_ENV (applique au prochain demarrage des conteneurs)"
}

cmd_repair_env() {
  charger_stable
  choisir_demon_suite
  refuser_si_pas_beta
  if [[ ! -f "$BETA_ENV" ]]; then
    echec "fichier d'environnement beta absent ($BETA_ENV). Relance « Installer la beta »."
    return 2
  fi
  migrer_trusted_proxies "$BETA_ENV" || return 2
  profil_securite_docker || return 2
  nettoyer_homonymes_autres_moteurs
  if [[ "${MIGRATION_BETA:-0}" == "1" ]]; then
    # Le fichier corrige ne suffit pas : un conteneur deja lance garde
    # l'ancienne valeur. On redemarre ceux qui tournent, sans reconstruire.
    local app redemarre=0
    for app in "${APPS[@]}"; do
      if beta_tourne_app "$app"; then
        log "$app: redemarrage pour appliquer TRUSTED_PROXIES"
        compose_app "$app" up -d >/dev/null 2>&1 || log "ATTENTION: $app n'a pas redemarre"
        redemarre=1
      fi
    done
    if [[ "$redemarre" == "0" ]]; then
      log "aucun conteneur beta en marche : la valeur sera appliquee au prochain install"
    fi
  fi
  log "environnement beta : TRUSTED_PROXIES et profil Docker snap controles ; le reste n'est pas verifie"
}

ecrire_fiche_beta() {
  # Fiche d'etat commune, ecrite apres chaque installation ou demarrage beta.
  # Le canal actif reste celui du marqueur, puis de la fiche d'etat : une
  # beta installee ou demarree a cote d'un stable actif ne doit pas le voler.
  local marqueur="$HOME_DIR/fabsuite-active-channel"
  local fiche="${FABSUITE_FICHE_FILE:-$HOME_DIR/fabsuite-install-state.json}"
  local actif=""
  if [[ -r "$marqueur" ]]; then
    actif="$(tr -d '[:space:]' < "$marqueur" 2>/dev/null | tr '[:upper:]' '[:lower:]')"
  fi
  if [[ "$actif" != "stable" && "$actif" != "beta" ]]; then
    actif=""
    if [[ -r "$fiche" ]] && command -v python3 >/dev/null 2>&1; then
      actif="$(python3 - "$fiche" 2>/dev/null <<'PY'
import json
import sys

try:
    with open(sys.argv[1], encoding='utf-8', errors='replace') as flux:
        print(str((json.load(flux) or {}).get('channel') or '').strip().lower())
except Exception:
    pass
PY
)"
    fi
  fi
  if [[ "$actif" == "stable" ]]; then
    log "canal actif inchangé : stable"
    return 0
  fi
  local script="$SCRIPT_DIR/fabsuite_fiche.py"
  if [[ ! -f "$script" ]]; then
    script="$BETA_DIR/fabsuite_fiche.py"
  fi
  if [[ ! -f "$script" ]]; then
    log "ATTENTION: fabsuite_fiche.py introuvable, fiche d'etat non ecrite"
    return 0
  fi
  if ! command -v python3 >/dev/null 2>&1; then
    log "ATTENTION: python3 absent, fiche d'etat non ecrite"
    return 0
  fi
  log "canal actif : beta"
  if ! printf '%s\n' beta > "$marqueur" 2>/dev/null; then
    log "ATTENTION: marqueur de canal non ecrit"
  fi
  if python3 "$script" regenerer --env-file "$BETA_ENV" --channel beta \
    --install-dir "$BETA_DIR" --marqueur "$marqueur" \
    --fiche "$fiche" >/dev/null; then
    log "fiche d'etat ecrite: $fiche"
  else
    log "ATTENTION: fiche d'etat non ecrite"
  fi
  return 0
}

cmd_install() {
  local app bloque="" sauvegarde repo
  charger_stable
  choisir_demon_suite
  verifier_moteur_docker || return 2
  refuser_si_pas_beta
  repo="$(env_value "$STABLE_ENV" GIT_REPO_URL)"
  [[ -n "$repo" ]] || repo="$DEFAULT_REPO"
  refuser_si_beta_decalee "$repo" || return $?
  if [[ ! -f "$BETA_ENV" ]]; then
    echec "fichier d'environnement beta absent ($BETA_ENV). Relance « Installer la beta » depuis le GUI."
    return 2
  fi
  if [[ ! -d "$BETA_DIR/.git" ]]; then
    echec "le code beta n'est pas encore present dans $BETA_DIR. Relance « Installer la beta » depuis le GUI."
    return 2
  fi

  sauvegarde="$(dossier_sauvegarde_beta)"
  if [[ -n "$sauvegarde" ]]; then
    if mkdir -p "$sauvegarde" 2>/dev/null && [[ -w "$sauvegarde" ]]; then
      log "sauvegarde: dossier pret ($sauvegarde)"
    else
      echec "dossier de sauvegarde beta impossible a creer ou a ecrire: $sauvegarde. Corrige FABSUITE_BACKUP_DIR dans $BETA_ENV, puis relance « Installer la beta »."
      return 2
    fi
  else
    log "sauvegarde: aucun dossier declare (les snapshots beta restent manuels)"
  fi

  profil_securite_docker || return 2
  migrer_trusted_proxies "$BETA_ENV"
  nettoyer_homonymes_autres_moteurs
  verifier_ports_beta || return 2
  copier_donnees || return 2
  corriger_urls_fabhome

  for app in "${APPS[@]}"; do
    log "$app: docker compose up -d --build"
    if ! compose_app "$app" up -d --build; then
      bloque="$app"
      break
    fi
  done
  if [[ -n "$bloque" ]]; then
    echec "le service $bloque ne demarre pas (docker compose up). Les lignes [beta] du journal du GUI donnent la cause ; « Revenir au stable » arrete la beta."
    return 3
  fi

  attendre_ports || return 4
  corriger_urls_fabhome || return 5
  demarrer_agent_beta
  ecrire_fiche_beta
  log "etat: actif"
  for app in "${APPS[@]}"; do
    log "url: $app http://127.0.0.1:$(port_beta "$app")"
  done
}

# ─── start ────────────────────────────────────────────────────────────────
#
# Relance les cinq applications deja installees, sans copier les donnees ni
# reconstruire les images. Utile apres un redemarrage ou une mise a jour du
# compose beta.
cmd_start() {
  charger_stable
  choisir_demon_suite
  verifier_moteur_docker || return 2
  refuser_si_pas_beta
  if [[ ! -f "$BETA_ENV" || ! -d "$BETA_DIR/.git" ]]; then
    echec "la beta n'est pas installee ($BETA_DIR ou $BETA_ENV absent). Relance « Installer la beta »."
    return 2
  fi
  nettoyer_homonymes_autres_moteurs
  verifier_ports_beta || return 2
  local app
  for app in "${APPS[@]}"; do
    log "$app: docker compose up -d"
    if ! compose_app "$app" up -d; then
      echec "le service $app ne demarre pas (docker compose up). Les lignes [beta] du journal du GUI donnent la cause ; « Revenir au stable » arrete la beta."
      return 3
    fi
  done
  attendre_ports || return 4
  demarrer_agent_beta
  ecrire_fiche_beta
  log "etat: actif"
}

# ─── stop ─────────────────────────────────────────────────────────────────

cmd_stop() {
  local app dossier
  charger_stable
  choisir_demon_suite
  refuser_si_pas_beta
  if [[ -d "$BETA_DIR" ]]; then
    for app in "${APPS[@]}"; do
      dossier="$BETA_DIR/$app"
      [[ -f "$dossier/docker-compose.beta.yml" ]] || continue
      compose_app "$app" down --remove-orphans >/dev/null 2>&1 || true
    done
    arreter_agent_beta
  fi
  log "etat: arrete (donnees de la beta conservees)"
}

# Snapshot beta : le helper stable refuse desormais un environnement beta
# (voir refuser_canal_beta), donc la sauvegarde beta vit ici. Meme module
# suite_backup.py, mêmes roles, conteneurs suffixes -beta.
cmd_backup() {
  charger_stable
  choisir_demon_suite
  refuser_si_pas_beta
  if [[ ! -f "$BETA_ENV" ]]; then
    echec "fichier d'environnement beta absent ($BETA_ENV). Relance « Installer la beta »."
    return 2
  fi
  local module="$BETA_DIR/suite_backup.py"
  [[ -f "$module" ]] || module="$SCRIPT_DIR/suite_backup.py"
  if [[ ! -f "$module" ]]; then
    echec "suite_backup.py introuvable ($BETA_DIR ou $SCRIPT_DIR)."
    return 2
  fi

  # shellcheck disable=SC1090
  set -a; . "$BETA_ENV"; set +a
  local dest="${FABSUITE_BACKUP_DIR:-$HOME_DIR/backup-fabsuite-beta}"
  if ! mkdir -p "$dest" 2>/dev/null || [[ ! -w "$dest" ]]; then
    echec "dossier de sauvegarde beta non inscriptible: $dest"
    return 2
  fi

  local -a specs=(
    "FabHome|data|FABHOME_DATA_PATH|/app/data"
    "FabHome|icons|FABHOME_ICONS_PATH|/app/static/icons"
    "Fabtrack|data|FABTRACK_DATA_PATH|/app/data"
    "Fabtrack|uploads|FABTRACK_UPLOADS_PATH|/app/static/uploads"
    "PretGo|data|PRETGO_DATA_PATH|/app/data"
    "PretGo|uploads|PRETGO_UPLOADS_PATH|/app/static/uploads/materiel"
    "FabBoard|data|FABBOARD_DATA_PATH|/app/data"
    "FabBoard|uploads|FABBOARD_UPLOADS_PATH|/app/static/uploads"
    "FabInventory|data|FABINVENTORY_DATA_PATH|/data"
  )
  local -a args=()
  local spec app role variable conteneur chemin_docker chemin
  for spec in "${specs[@]}"; do
    IFS='|' read -r app role variable chemin_docker <<< "$spec"
    chemin="${!variable:-}"
    if [[ -z "$chemin" ]]; then
      echec "$variable absent de $BETA_ENV : snapshot annule."
      return 2
    fi
    args+=(--source "${app}|${role}|${chemin}|$(container_beta "$app")|${chemin_docker}")
  done

  log "sauvegarde: snapshot vers $dest"
  python3 "$module" snapshot --dest "$dest" "${args[@]}"
}

case "${1:-}" in
  preflight) cmd_preflight ;;
  prepare) cmd_prepare "${2:-}" ;;
  install) cmd_install ;;
  start) cmd_start ;;
  stop) cmd_stop ;;
  backup) cmd_backup ;;
  repair-env) cmd_repair_env ;;
  suite-admin-state) shift; cmd_suite_admin_state "$@" ;;
  reset-suite-admin) shift; cmd_reset_suite_admin "$@" ;;
  *)
    echec "action inconnue: ${1:-aucune} (attendu: preflight, prepare, install, stop, backup, repair-env, suite-admin-state, reset-suite-admin)"
    exit 2
    ;;
esac
