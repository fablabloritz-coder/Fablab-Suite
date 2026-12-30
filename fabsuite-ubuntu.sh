#!/usr/bin/env bash
set -euo pipefail

# Self-heal: if uploaded from Windows with CRLF, fix and re-exec.
if LC_ALL=C grep -q $'\r' "${BASH_SOURCE[0]}" 2>/dev/null; then
  sed -i 's/\r$//' "${BASH_SOURCE[0]}"
  exec bash "${BASH_SOURCE[0]}" "$@"
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENV_FILE="${SCRIPT_DIR}/fabsuite-ubuntu.env"
ACTION=""
CLEANUP_CONFIRM=""
LOG_APP=""
RESTORE_SNAPSHOT=""
RESTORE_DEST=""
RESTORE_SOURCES=()
COPY_TARGET=""
TLS_HOST_ARG=""
TLS_CERT_SOURCE=""
TLS_KEY_SOURCE=""
MAX_AGE_DAYS=""
VERIFY_ALL=""
VERIFY_MANUAL=""
QUARANTINE_INVENTORY=""
QUARANTINE_NAMES=()
NOTIFY_SERVICE=""
NOTIFY_CODE=""
NOTIFY_FORMAT_ARG=""
NOTIFY_MENTION_ARG=""
NOTIFY_PREFIX_ARG=""
NOTIFY_SUFFIX_ARG=""
NOTIFY_FORMAT_SET=0
NOTIFY_MENTION_SET=0
NOTIFY_PREFIX_SET=0
NOTIFY_SUFFIX_SET=0
NOTIFY_SELECTION_SET=0
NOTIFY_WEBHOOK_STDIN=0
RESET_GENERATE=""
RESET_PASSWORD_STDIN=""
KEYCLOAK_URL=""
KEYCLOAK_REALM=""
KEYCLOAK_CLIENT_ID=""
KEYCLOAK_VERSION_ARG=""
KEYCLOAK_ISSUER_ARG=""
KEYCLOAK_REDIRECT_URL_ARG=""
KEYCLOAK_APPS_ARG=""
KEYCLOAK_SECRET_STDIN=0
KEYCLOAK_ADMIN_PASSWORD_STDIN=0
DEFAULT_MONOREPO_URL="https://github.com/fablabloritz-coder/Fablab-Suite.git"
HELPER_VERSION="2026-12-30-sauvegarde-root-v53"
SUDO_PASSWORD_REFUSEE=0
SUDO_COMPTE_MESSAGE_DIT=0

usage() {
  cat <<'EOF'
FabLab Suite - Ubuntu helper (monorepo + compose individuel par app)

Usage:
  ./fabsuite-ubuntu.sh prepare-host
  ./fabsuite-ubuntu.sh audit
  ./fabsuite-ubuntu.sh cleanup-safe --confirm
  ./fabsuite-ubuntu.sh repair-env [--env-file /path/to/fabsuite-ubuntu.env]
  ./fabsuite-ubuntu.sh check-data-safety [--env-file /path/to/fabsuite-ubuntu.env]
  ./fabsuite-ubuntu.sh backup [--env-file /path/to/fabsuite-ubuntu.env]
  ./fabsuite-ubuntu.sh restore --snapshot /path/to/suite-AAAA-MM-JJ-HHMMSS [--dest /chemin/vide] [--source APP|ROLE]...
  ./fabsuite-ubuntu.sh snapshots
  ./fabsuite-ubuntu.sh volumes --snapshot /path/to/suite-AAAA-MM-JJ-HHMMSS
  ./fabsuite-ubuntu.sh verify --snapshot /path/to/suite-AAAA-MM-JJ-HHMMSS
  ./fabsuite-ubuntu.sh verify --all [--dest /path/to/backups]
  ./fabsuite-ubuntu.sh copy-offsite [--snapshot /path/to/suite-AAAA-MM-JJ-HHMMSS] [--dest /media/sauvegardes]
  ./fabsuite-ubuntu.sh drill [--snapshot /path/to/suite-AAAA-MM-JJ-HHMMSS] [--dest /chemin/temporaire]
  ./fabsuite-ubuntu.sh report [--dest /path/to/backups] [--target /media/sauvegardes]
  ./fabsuite-ubuntu.sh quarantine [--inventory|--confirm] [--dest /path/to/backups]
  ./fabsuite-ubuntu.sh stale [--dest /path/to/backups] [--max-age-days N]
  ./fabsuite-ubuntu.sh install-verify-timer [--env-file /path/to/fabsuite-ubuntu.env]
  ./fabsuite-ubuntu.sh verify-timer-status [--env-file /path/to/fabsuite-ubuntu.env]
  ./fabsuite-ubuntu.sh disable-verify-timer [--env-file /path/to/fabsuite-ubuntu.env]
  ./fabsuite-ubuntu.sh install-backup-timer [--env-file /path/to/fabsuite-ubuntu.env]
  ./fabsuite-ubuntu.sh backup-timer-status [--env-file /path/to/fabsuite-ubuntu.env]
  ./fabsuite-ubuntu.sh disable-backup-timer [--env-file /path/to/fabsuite-ubuntu.env]
  ./fabsuite-ubuntu.sh entretien-analyse [--env-file /path/to/fabsuite-ubuntu.env]
  ./fabsuite-ubuntu.sh entretien-appliquer [--env-file /path/to/fabsuite-ubuntu.env]
  ./fabsuite-ubuntu.sh install-maintenance-timer [--env-file /path/to/fabsuite-ubuntu.env]
  ./fabsuite-ubuntu.sh maintenance-timer-status [--env-file /path/to/fabsuite-ubuntu.env]
  ./fabsuite-ubuntu.sh enable-https-local [--host nom-ou-ip] [--env-file /path/to/fabsuite-ubuntu.env]
  ./fabsuite-ubuntu.sh import-tls-certificate --cert-source /chemin/cert.pem --key-source /chemin/key.pem
  ./fabsuite-ubuntu.sh https-local-status [--env-file /path/to/fabsuite-ubuntu.env]
  ./fabsuite-ubuntu.sh renew-https-local [--env-file /path/to/fabsuite-ubuntu.env]
  ./fabsuite-ubuntu.sh disable-https-local [--env-file /path/to/fabsuite-ubuntu.env]
  ./fabsuite-ubuntu.sh install-tls-timer [--env-file /path/to/fabsuite-ubuntu.env]
  ./fabsuite-ubuntu.sh tls-timer-status [--env-file /path/to/fabsuite-ubuntu.env]
  ./fabsuite-ubuntu.sh disable-tls-timer [--env-file /path/to/fabsuite-ubuntu.env]
  ./fabsuite-ubuntu.sh clear-markers [--env-file /path/to/fabsuite-ubuntu.env]
  ./fabsuite-ubuntu.sh notify-failure --notify-service backup|verify --notify-code N [--env-file /path/to/fabsuite-ubuntu.env]
  ./fabsuite-ubuntu.sh notify-reset --notify-service backup|verify [--env-file /path/to/fabsuite-ubuntu.env]
  ./fabsuite-ubuntu.sh notify-status [--env-file /path/to/fabsuite-ubuntu.env]
  ./fabsuite-ubuntu.sh notify-test [--format discord|slack|generic] [--mention none|everyone|here]
                                   [--prefix "texte"] [--suffix "texte"] [--webhook-stdin]
                                   [--env-file /path/to/fabsuite-ubuntu.env]
  ./fabsuite-ubuntu.sh notify-preview [--format discord|slack|generic] [--mention none|everyone|here]
                                      [--prefix "texte"] [--suffix "texte"]
                                      [--env-file /path/to/fabsuite-ubuntu.env]
  ./fabsuite-ubuntu.sh reset-password --confirm [--generate|--password-stdin] [--env-file /path/to/fabsuite-ubuntu.env]
  ./fabsuite-ubuntu.sh install [--env-file /path/to/fabsuite-ubuntu.env]
  ./fabsuite-ubuntu.sh bootstrap [--env-file /path/to/fabsuite-ubuntu.env]
  ./fabsuite-ubuntu.sh update [--env-file /path/to/fabsuite-ubuntu.env]
  ./fabsuite-ubuntu.sh start [--env-file /path/to/fabsuite-ubuntu.env]
  ./fabsuite-ubuntu.sh stop [--env-file /path/to/fabsuite-ubuntu.env]
  ./fabsuite-ubuntu.sh restart [--env-file /path/to/fabsuite-ubuntu.env]
  ./fabsuite-ubuntu.sh status [--env-file /path/to/fabsuite-ubuntu.env]
  ./fabsuite-ubuntu.sh logs [AppName] [--env-file /path/to/fabsuite-ubuntu.env]

Examples:
  ./fabsuite-ubuntu.sh prepare-host
  ./fabsuite-ubuntu.sh audit
  ./fabsuite-ubuntu.sh cleanup-safe --confirm
  ./fabsuite-ubuntu.sh repair-env
  ./fabsuite-ubuntu.sh register-apps
  ./fabsuite-ubuntu.sh check-data-safety
  ./fabsuite-ubuntu.sh backup
  ./fabsuite-ubuntu.sh restore --snapshot ~/backup-fabsuite/suite-2026-11-19-120000
  ./fabsuite-ubuntu.sh restore --snapshot <dossier> --source Fabtrack/data
  ./fabsuite-ubuntu.sh copy-offsite --dest /media/sauvegardes
  ./fabsuite-ubuntu.sh drill
  ./fabsuite-ubuntu.sh report --target /media/sauvegardes
  ./fabsuite-ubuntu.sh reset-password --confirm
  ./fabsuite-ubuntu.sh reset-password --confirm --generate
  ./fabsuite-ubuntu.sh reset-suite-admin --confirm --username admin --password-stdin
  ./fabsuite-ubuntu.sh suite-admin-state --json
  ./fabsuite-ubuntu.sh keycloak-status|keycloak-install|keycloak-reinstall|keycloak-start|keycloak-stop|keycloak-repair
  ./fabsuite-ubuntu.sh keycloak-reset-password|keycloak-console-password|keycloak-console-reset-password
  ./fabsuite-ubuntu.sh keycloak-backup|keycloak-restore|keycloak-update|keycloak-logs
  ./fabsuite-ubuntu.sh keycloak-external --url URL --realm REALM --client-id ID --secret-stdin
  ./fabsuite-ubuntu.sh keycloak-app-env --issuer http://<hote>:8080/realms/fabsuite [--apps fabhome,fabtrack,pretgo]
  ./fabsuite-ubuntu.sh admin-agent
  ./fabsuite-ubuntu.sh install
  ./fabsuite-ubuntu.sh status
  ./fabsuite-ubuntu.sh logs Fabtrack
EOF
}

while [[ $# -gt 0 ]]; do
  # Tolerance de forme : le GUI et le helper peuvent etre desynchronises
  # (script en cache, ancienne copie restee sur le serveur). `--flag=valeur`
  # est ramene a deux tokens pour que le `case` et ses `shift 2` restent
  # identiques ; les flags booleens ne sont pas concernes.
  if [[ "$1" == --*=* ]]; then
    option_inline="${1%%=*}"
    case "$option_inline" in
      --env-file|--snapshot|--dest|--source|--name|--target|--max-age-days|--notify-service|--notify-code|--format|--mention|--prefix|--suffix|--host|--cert-source|--key-source|--url|--realm|--client-id|--version|--username)
        value_inline="${1#*=}"
        set -- "$option_inline" "$value_inline" "${@:2}"
        ;;
    esac
  fi
  case "$1" in
    prepare-host|audit|cleanup-safe|repair-env|register-apps|check-data-safety|backup|restore|snapshots|volumes|verify|copy-offsite|drill|report|quarantine|stale|install-verify-timer|verify-timer-status|disable-verify-timer|install-backup-timer|backup-timer-status|disable-backup-timer|entretien-analyse|entretien-appliquer|install-maintenance-timer|maintenance-timer-status|enable-https-local|https-local-status|renew-https-local|disable-https-local|import-tls-certificate|install-tls-timer|tls-timer-status|disable-tls-timer|clear-markers|notify-failure|notify-reset|notify-status|notify-test|notify-preview|reset-password|reset-suite-admin|suite-admin-state|admin-agent|keycloak-status|keycloak-install|keycloak-reinstall|keycloak-start|keycloak-stop|keycloak-repair|keycloak-reset-password|keycloak-console-password|keycloak-console-reset-password|keycloak-backup|keycloak-restore|keycloak-update|keycloak-logs|keycloak-external|keycloak-app-env|install|bootstrap|update|start|stop|restart|status|logs|help)
      ACTION="$1"
      shift
      ;;
    --confirm)
      CLEANUP_CONFIRM="1"
      shift
      ;;
    --generate)
      RESET_GENERATE="1"
      shift
      ;;
    --password-stdin)
      RESET_PASSWORD_STDIN="1"
      shift
      ;;
    --env-file)
      if [[ $# -lt 2 ]]; then
        echo "ERROR: --env-file requires a value"
        exit 1
      fi
      ENV_FILE="$2"
      shift 2
      ;;
    --snapshot)
      if [[ $# -lt 2 ]]; then
        echo "ERROR: --snapshot requires a value"
        exit 1
      fi
      RESTORE_SNAPSHOT="$2"
      shift 2
      ;;
    --dest)
      if [[ $# -lt 2 ]]; then
        echo "ERROR: --dest requires a value"
        exit 1
      fi
      RESTORE_DEST="$2"
      shift 2
      ;;
    --source)
      if [[ $# -lt 2 ]]; then
        echo "ERROR: --source requires a value"
        exit 1
      fi
      RESTORE_SOURCES+=("$2")
      shift 2
      ;;
    --all)
      VERIFY_ALL="1"
      shift
      ;;
    --manual)
      VERIFY_MANUAL="1"
      shift
      ;;
    --inventory)
      QUARANTINE_INVENTORY="1"
      shift
      ;;
    --name)
      if [[ $# -lt 2 ]]; then
        echo "ERROR: --name requires a value"
        exit 1
      fi
      QUARANTINE_NAMES+=("$2")
      shift 2
      ;;
    --target)
      if [[ $# -lt 2 ]]; then
        echo "ERROR: --target requires a value"
        exit 1
      fi
      COPY_TARGET="$2"
      shift 2
      ;;
    --max-age-days)
      if [[ $# -lt 2 ]]; then
        echo "ERROR: --max-age-days requires a value"
        exit 1
      fi
      MAX_AGE_DAYS="$2"
      shift 2
      ;;
    --host)
      if [[ $# -lt 2 ]]; then
        echo "ERROR: --host requires a value"
        exit 1
      fi
      TLS_HOST_ARG="$2"
      shift 2
      ;;
    --cert-source)
      if [[ $# -lt 2 ]]; then
        echo "ERROR: --cert-source requires a value"
        exit 1
      fi
      TLS_CERT_SOURCE="$2"
      shift 2
      ;;
    --key-source)
      if [[ $# -lt 2 ]]; then
        echo "ERROR: --key-source requires a value"
        exit 1
      fi
      TLS_KEY_SOURCE="$2"
      shift 2
      ;;
    --url)
      if [[ $# -lt 2 ]]; then
        echo "ERROR: --url requires a value"
        exit 1
      fi
      KEYCLOAK_URL="$2"
      shift 2
      ;;
    --realm)
      if [[ $# -lt 2 ]]; then
        echo "ERROR: --realm requires a value"
        exit 1
      fi
      KEYCLOAK_REALM="$2"
      shift 2
      ;;
    --client-id)
      if [[ $# -lt 2 ]]; then
        echo "ERROR: --client-id requires a value"
        exit 1
      fi
      KEYCLOAK_CLIENT_ID="$2"
      shift 2
      ;;
    --version)
      if [[ $# -lt 2 ]]; then
        echo "ERROR: --version requires a value"
        exit 1
      fi
      KEYCLOAK_VERSION_ARG="$2"
      shift 2
      ;;
    --issuer)
      if [[ $# -lt 2 ]]; then
        echo "ERROR: --issuer requires a value"
        exit 1
      fi
      KEYCLOAK_ISSUER_ARG="$2"
      shift 2
      ;;
    --redirect-url)
      if [[ $# -lt 2 ]]; then
        echo "ERROR: --redirect-url requires a value"
        exit 1
      fi
      KEYCLOAK_REDIRECT_URL_ARG="$2"
      shift 2
      ;;
    --apps)
      if [[ $# -lt 2 ]]; then
        echo "ERROR: --apps requires a value"
        exit 1
      fi
      KEYCLOAK_APPS_ARG="$2"
      shift 2
      ;;
    --secret-stdin)
      KEYCLOAK_SECRET_STDIN=1
      shift
      ;;
    --admin-password-stdin)
      KEYCLOAK_ADMIN_PASSWORD_STDIN=1
      shift
      ;;
    --username)
      if [[ $# -lt 2 ]]; then
        echo "ERROR: --username requires a value"
        exit 1
      fi
      SUITE_ADMIN_USERNAME="$2"
      shift 2
      ;;
    --json)
      if [[ "$ACTION" != "suite-admin-state" ]]; then
        echo "ERROR: unknown argument '$1'" >&2
        exit 1
      fi
      shift
      ;;
    --notify-service)
      if [[ $# -lt 2 ]]; then
        echo "ERROR: --notify-service requires a value"
        exit 1
      fi
      NOTIFY_SERVICE="$2"
      shift 2
      ;;
    --notify-code)
      if [[ $# -lt 2 ]]; then
        echo "ERROR: --notify-code requires a value"
        exit 1
      fi
      NOTIFY_CODE="$2"
      shift 2
      ;;
    --format)
      # Selection affichee dans le GUI : elle prime sur le fichier pour
      # l'apercu et le test, sans jamais l'ecrire.
      if [[ $# -lt 2 ]]; then
        echo "ERROR: --format requires a value"
        exit 1
      fi
      NOTIFY_FORMAT_ARG="$2"
      NOTIFY_FORMAT_SET=1
      NOTIFY_SELECTION_SET=1
      shift 2
      ;;
    --mention)
      if [[ $# -lt 2 ]]; then
        echo "ERROR: --mention requires a value"
        exit 1
      fi
      NOTIFY_MENTION_ARG="$2"
      NOTIFY_MENTION_SET=1
      NOTIFY_SELECTION_SET=1
      shift 2
      ;;
    --prefix)
      # Une valeur vide est valide : c'est ainsi qu'on retire un prefixe.
      if [[ $# -lt 2 ]]; then
        echo "ERROR: --prefix requires a value"
        exit 1
      fi
      NOTIFY_PREFIX_ARG="$2"
      NOTIFY_PREFIX_SET=1
      NOTIFY_SELECTION_SET=1
      shift 2
      ;;
    --suffix)
      if [[ $# -lt 2 ]]; then
        echo "ERROR: --suffix requires a value"
        exit 1
      fi
      NOTIFY_SUFFIX_ARG="$2"
      NOTIFY_SUFFIX_SET=1
      NOTIFY_SELECTION_SET=1
      shift 2
      ;;
    --webhook-stdin)
      # L'URL est un secret : elle arrive par stdin, jamais par la ligne de
      # commande (visible dans `ps` sur les deux machines).
      NOTIFY_WEBHOOK_STDIN=1
      NOTIFY_SELECTION_SET=1
      shift
      ;;
    -h|--help)
      ACTION="help"
      shift
      ;;
    *)
      # Un seul cas accepte un argument positionnel : `logs <app>`. Tout
      # autre mot inconnu est une vraie erreur (code 1), jamais une aide
      # silencieuse en code 0 : le lanceur croyait l'action executee alors
      # que le script n'avait rien fait.
      if [[ "$ACTION" == "logs" && -z "$LOG_APP" ]]; then
        LOG_APP="$1"
      else
        echo "ERROR: unknown argument '$1'" >&2
        exit 1
      fi
      shift
      ;;
  esac
done

if [[ -z "$ACTION" ]]; then
  ACTION="help"
fi

if [[ "$ACTION" == "help" ]]; then
  usage
  exit 0
fi

echo "[helper] version=${HELPER_VERSION} action=${ACTION}"

require_cmd() {
  local cmd="$1"
  if ! command -v "$cmd" >/dev/null 2>&1; then
    echo "ERROR: command not found: $cmd"
    exit 1
  fi
}

require_docker_compose() {
  require_cmd docker
  if ! docker compose version >/dev/null 2>&1; then
    echo "ERROR: docker compose plugin is not available"
    exit 1
  fi
}

run_privileged() {
  if [[ "$(id -u)" -eq 0 ]]; then
    "$@"
    return
  fi

  if ! command -v sudo >/dev/null 2>&1; then
    echo "ERROR: sudo not found and current user is not root"
    exit 1
  fi

  if [[ -n "${SUDO_PASSWORD:-}" ]]; then
    # Un seul essai par action : un mot de passe refuse ne sera pas retente
    # par un appel suivant (evite les blocages sudo).
    if [[ "${SUDO_PASSWORD_REFUSEE:-0}" == "1" ]]; then
      return 1
    fi
    # Validation du mot de passe seul : une commande qui echoue ensuite n'est
    # pas confondue avec un refus d'identifiants.
    if ! printf '%s\n' "$SUDO_PASSWORD" | sudo -k -S -p '' -v >/dev/null 2>&1; then
      SUDO_PASSWORD_REFUSEE=1
      if [[ "${FABSUITE_SUDO_SOURCE:-}" == "compte" ]]; then
        echo "Le mot de passe du compte n'a pas permis l'administration du serveur." >&2
      else
        echo "Le mot de passe administrateur a été refusé." >&2
      fi
      echo "Saisis le mot de passe administrateur dans le champ « Sudo » de la section Avancé, puis réessaie." >&2
      return 1
    fi
    if ! printf '%s\n' "$SUDO_PASSWORD" | sudo -S -p '' "$@"; then
      return 1
    fi
    if [[ "${FABSUITE_SUDO_SOURCE:-}" == "compte" && "${SUDO_COMPTE_MESSAGE_DIT:-0}" != "1" ]]; then
      SUDO_COMPTE_MESSAGE_DIT=1
      echo "Administrateur : mot de passe du compte utilisé."
    fi
    return 0
  elif [[ "${NON_INTERACTIVE:-0}" == "1" ]]; then
    if ! sudo -n "$@"; then
      echo "Mot de passe administrateur requis." >&2
      echo "Saisis le mot de passe administrateur dans le champ « Sudo » de la section Avancé, puis réessaie." >&2
      return 1
    fi
  else
    sudo "$@"
  fi
}

# Socket Docker de l'audit : meme source que les autres actions du helper.
# Une surcharge explicite gagne ; sinon le fichier d'environnement, puis les
# sockets presents, puis le contexte du CLI Docker. Le chemin par defaut
# /var/run/docker.sock n'est jamais prefere a un socket reel.
AUDIT_DOCKER_HOST=""
AUDIT_DOCKER_SOURCE=""

normaliser_socket_docker() {
  local hote="${1:-}"
  case "$hote" in
    "") ;;
    unix://*) printf '%s\n' "$hote" ;;
    /*) printf 'unix://%s\n' "$hote" ;;
    *) printf '%s\n' "$hote" ;;
  esac
}

socket_docker_est_defaut() {
  case "${1:-}" in
    ""|"unix:///var/run/docker.sock"|"/var/run/docker.sock") return 0 ;;
  esac
  return 1
}

socket_docker_depuis_contexte() {
  command -v docker >/dev/null 2>&1 || return 1
  local hote=""
  hote="$(docker context inspect --format '{{.Endpoints.docker.Host}}' 2>/dev/null || true)"
  if [[ -z "$hote" ]]; then
    hote="$(docker context inspect 2>/dev/null | python3 -c 'import json,sys; d=json.load(sys.stdin); d=d[0] if isinstance(d,list) else d; print((((d.get("Endpoints") or {}).get("docker") or {}).get("Host") or ""))' 2>/dev/null || true)"
  fi
  hote="$(printf '%s' "$hote" | tr -d '\r' | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//')"
  hote="$(normaliser_socket_docker "$hote")"
  case "$hote" in
    unix://*) printf '%s\n' "$hote" ; return 0 ;;
  esac
  return 1
}

resoudre_socket_docker_audit() {
  local processus="${1:-}" fichier="${2:-}" hote="" source="" candidat="" chemin="" fiche_hote=""
  AUDIT_DOCKER_HOST=""
  AUDIT_DOCKER_SOURCE=""

  if [[ -n "$fichier" ]]; then
    :
  else
    fichier="$(valeur_env_fichier DOCKER_HOST)"
  fi

  if [[ -n "$processus" ]] && ! socket_docker_est_defaut "$processus"; then
    hote="$(normaliser_socket_docker "$processus")"
    source="variable DOCKER_HOST"
  fi

  if [[ -z "$hote" && -n "$fichier" ]] && ! socket_docker_est_defaut "$fichier"; then
    hote="$(normaliser_socket_docker "$fichier")"
    source="fichier ${ENV_FILE}"
  fi

  # La fiche d'etat donne le moteur de l'installation avant tout socket devine.
  if [[ -z "$hote" ]]; then
    fiche_hote="$(fiche_moteur_docker)"
    if [[ -n "$fiche_hote" ]]; then
      hote="$(normaliser_socket_docker "$fiche_hote")"
      source="fiche d'etat"
    fi
  fi

  if [[ -z "$hote" ]]; then
    for candidat in ${FABSUITE_DOCKER_SOCKETS:-unix:///run/snap.docker/docker.sock unix:///var/run/docker.sock}; do
      chemin="${candidat#unix://}"
      if [[ "$chemin" == /* && -S "$chemin" ]]; then
        hote="unix://${chemin}"
        source="socket présent ${chemin}"
        break
      fi
    done
  fi

  if [[ -z "$hote" && -n "${XDG_RUNTIME_DIR:-}" && -S "${XDG_RUNTIME_DIR}/docker.sock" ]]; then
    hote="unix://${XDG_RUNTIME_DIR}/docker.sock"
    source="socket présent ${XDG_RUNTIME_DIR}/docker.sock"
  fi

  if [[ -z "$hote" ]]; then
    hote="$(socket_docker_depuis_contexte || true)"
    if [[ -n "$hote" ]]; then
      source="contexte docker"
    fi
  fi

  if [[ -z "$hote" ]]; then
    hote="unix:///var/run/docker.sock"
    source="repli par defaut"
  fi

  AUDIT_DOCKER_HOST="$hote"
  AUDIT_DOCKER_SOURCE="$source"
}

cause_docker_injoignable() {
  local erreur="${1:-}" hote="${2:-}"
  if [[ "$erreur" == *"permission denied"* ]]; then
    printf "votre compte n'a pas le droit de lire le socket %s" "$hote"
  elif [[ "$erreur" == *"no such file"* || "$erreur" == *"Cannot connect"* || "$erreur" == *"connection refused"* ]]; then
    printf "le socket %s n'existe pas ou le démon Docker ne répond pas" "$hote"
  else
    printf "le moteur Docker ne répond pas sur %s" "$hote"
  fi
}

afficher_reparation_docker() {
  echo "[audit] Réparation : vérifiez que le moteur Docker tourne (lecture seule : « snap services docker » ou « systemctl status docker »)."
  echo "[audit]              puis mettez DOCKER_HOST=unix:///run/snap.docker/docker.sock dans ${ENV_FILE} et relancez « Audit server »."
  echo "[audit]              sans changer de moteur : le socket du snap est celui des conteneurs de la suite."
}

run_audit() {

  # Valeurs par defaut d'une installation neuve (jetons issus du registre
  # fabsuite_modes) ; la fiche d'etat et le fichier d'environnement les
  # remplacent des qu'ils existent.
  local audit_fabhome_port=3001
  local audit_fabtrack_port=5555
  local audit_pretgo_port=5000
  local audit_fabboard_port=5580
  local audit_fabinventory_port=5590
  local audit_fabhome_health=""
  local audit_fabtrack_health=""
  local audit_pretgo_health=""
  local audit_fabboard_health=""
  local audit_fabinventory_health=""
  local audit_fabhome_url_host="http://127.0.0.1:${audit_fabhome_port}"
  local audit_fabtrack_url=""
  local audit_fabtrack_url_host="http://127.0.0.1:${audit_fabtrack_port}"
  local audit_pretgo_url_host="http://127.0.0.1:${audit_pretgo_port}"
  local audit_fabboard_url_host="http://127.0.0.1:${audit_fabboard_port}"
  local audit_fabinventory_url_host="http://127.0.0.1:${audit_fabinventory_port}"
  local audit_fabboard_container="fabboard"
  local audit_docker_ok=0
  local audit_docker_host_processus="${DOCKER_HOST:-}"
  local audit_docker_host_fichier=""
  # audit ne charge pas load_env : donner le meme defaut que les autres
  # actions pour que le rapport de sauvegarde puisse chercher suite_backup.py.
  INSTALL_DIR="${INSTALL_DIR:-${HOME:-/root}/fablab-suite}"

  # Charger la config si disponible (audit n'exige pas l'env, mais l'utilise si présent).
  if [[ -f "$ENV_FILE" ]]; then
    normalize_env_file "$ENV_FILE" || true
    if source "$ENV_FILE" >/dev/null 2>&1; then
      audit_fabhome_port="${FABHOME_PORT:-$audit_fabhome_port}"
      audit_fabtrack_port="${FABTRACK_PORT:-$audit_fabtrack_port}"
      audit_pretgo_port="${PRETGO_PORT:-$audit_pretgo_port}"
      audit_fabboard_port="${FABBOARD_PORT:-$audit_fabboard_port}"
      audit_fabinventory_port="${FABINVENTORY_PORT:-$audit_fabinventory_port}"
      audit_fabtrack_url="${FABTRACK_URL:-}"
      audit_docker_host_fichier="${DOCKER_HOST:-}"
    else
      echo "[audit] Warning: impossible de charger $ENV_FILE, valeurs par défaut utilisées"
    fi
  fi

  # La fiche d'etat est la source de l'installation reelle : ports, adresses
  # de sonde et nom du conteneur. Sans fiche, les valeurs ci-dessus restent.
  local _audit_fiche_valeur
  _audit_fiche_valeur="$(fiche_valeur_app fabhome port)"
  [[ "$_audit_fiche_valeur" =~ ^[0-9]+$ ]] && audit_fabhome_port="$_audit_fiche_valeur"
  _audit_fiche_valeur="$(fiche_valeur_app fabtrack port)"
  [[ "$_audit_fiche_valeur" =~ ^[0-9]+$ ]] && audit_fabtrack_port="$_audit_fiche_valeur"
  _audit_fiche_valeur="$(fiche_valeur_app pretgo port)"
  [[ "$_audit_fiche_valeur" =~ ^[0-9]+$ ]] && audit_pretgo_port="$_audit_fiche_valeur"
  _audit_fiche_valeur="$(fiche_valeur_app fabboard port)"
  [[ "$_audit_fiche_valeur" =~ ^[0-9]+$ ]] && audit_fabboard_port="$_audit_fiche_valeur"
  _audit_fiche_valeur="$(fiche_valeur_app fabinventory port)"
  [[ "$_audit_fiche_valeur" =~ ^[0-9]+$ ]] && audit_fabinventory_port="$_audit_fiche_valeur"
  _audit_fiche_valeur="$(fiche_valeur_app fabhome health_url)"
  [[ -n "$_audit_fiche_valeur" ]] && audit_fabhome_health="$_audit_fiche_valeur"
  _audit_fiche_valeur="$(fiche_valeur_app fabtrack health_url)"
  [[ -n "$_audit_fiche_valeur" ]] && audit_fabtrack_health="$_audit_fiche_valeur"
  _audit_fiche_valeur="$(fiche_valeur_app pretgo health_url)"
  [[ -n "$_audit_fiche_valeur" ]] && audit_pretgo_health="$_audit_fiche_valeur"
  _audit_fiche_valeur="$(fiche_valeur_app fabboard health_url)"
  [[ -n "$_audit_fiche_valeur" ]] && audit_fabboard_health="$_audit_fiche_valeur"
  _audit_fiche_valeur="$(fiche_valeur_app fabinventory health_url)"
  [[ -n "$_audit_fiche_valeur" ]] && audit_fabinventory_health="$_audit_fiche_valeur"
  _audit_fiche_valeur="$(fiche_valeur_app fabboard container)"
  [[ -n "$_audit_fiche_valeur" ]] && audit_fabboard_container="$_audit_fiche_valeur"
  _audit_fiche_valeur="$(fiche_valeur_app fabhome local_url)"
  audit_fabhome_url_host="${_audit_fiche_valeur%/}"
  [[ -n "$audit_fabhome_url_host" ]] || audit_fabhome_url_host="http://127.0.0.1:${audit_fabhome_port}"
  _audit_fiche_valeur="$(fiche_valeur_app fabtrack local_url)"
  audit_fabtrack_url_host="${_audit_fiche_valeur%/}"
  [[ -n "$audit_fabtrack_url_host" ]] || audit_fabtrack_url_host="http://127.0.0.1:${audit_fabtrack_port}"
  _audit_fiche_valeur="$(fiche_valeur_app pretgo local_url)"
  audit_pretgo_url_host="${_audit_fiche_valeur%/}"
  [[ -n "$audit_pretgo_url_host" ]] || audit_pretgo_url_host="http://127.0.0.1:${audit_pretgo_port}"
  _audit_fiche_valeur="$(fiche_valeur_app fabboard local_url)"
  audit_fabboard_url_host="${_audit_fiche_valeur%/}"
  [[ -n "$audit_fabboard_url_host" ]] || audit_fabboard_url_host="http://127.0.0.1:${audit_fabboard_port}"
  _audit_fiche_valeur="$(fiche_valeur_app fabinventory local_url)"
  audit_fabinventory_url_host="${_audit_fiche_valeur%/}"
  [[ -n "$audit_fabinventory_url_host" ]] || audit_fabinventory_url_host="http://127.0.0.1:${audit_fabinventory_port}"

  local audit_host
  audit_host="$(hostname)"
  if [[ -z "$audit_fabtrack_url" ]]; then
    audit_fabtrack_url="http://${audit_host}:${audit_fabtrack_port}"
  fi
  # IMPORTANT: depuis l'hôte, host.docker.internal n'est pas garanti.
  # Pour les tests host->service, 127.0.0.1:port (ou l'URL de la fiche) sert de base.

  _check_host_health_url() {
    local label="$1"
    local url="$2"
    if curl -fsS --max-time 4 "$url" >/dev/null 2>&1; then
      echo "[OK] Host -> ${label} health"
    else
      echo "[KO] Host -> ${label} health"
    fi
  }

  _check_host_health() {
    local label="$1"
    local base_url="$2"
    local sonde="${3:-}"
    if [[ -n "$sonde" ]]; then
      if curl -fsS --max-time 4 "${base_url%/}${sonde}" >/dev/null 2>&1; then
        echo "[OK] Host -> ${label} health"
      else
        echo "[KO] Host -> ${label} health"
      fi
      return 0
    fi
    if curl -fsS --max-time 4 "${base_url%/}/api/fabsuite/health" >/dev/null 2>&1 || \
       curl -fsS --max-time 4 "${base_url%/}/api/health" >/dev/null 2>&1; then
      echo "[OK] Host -> ${label} health"
    else
      echo "[KO] Host -> ${label} health"
    fi
  }

  echo "===== Docker containers ====="
  resoudre_socket_docker_audit "$audit_docker_host_processus" "$audit_docker_host_fichier"
  export DOCKER_HOST="$AUDIT_DOCKER_HOST"
  echo "[audit] socket Docker retenu: ${AUDIT_DOCKER_HOST} (${AUDIT_DOCKER_SOURCE})."

  if ! command -v docker >/dev/null 2>&1; then
    echo "[KO] Moteur Docker injoignable."
    echo "[audit] Cause : la commande docker est absente ; le client Docker n'est pas installé ou n'est pas dans le PATH."
    echo "[audit] Réparation : installez le client Docker ou utilisez le GUI avec le helper fourni, puis relancez « Audit server »."
  else
    local audit_docker_erreur=""
    if moteur_docker_repond; then
      audit_docker_ok=1
      local audit_docker_ps=""
      if ! audit_docker_ps="$(docker ps -a --format "table {{.Names}}\t{{.Status}}\t{{.Ports}}" 2>&1)"; then
        audit_docker_ok=0
        echo "[KO] Moteur Docker injoignable."
        echo "[audit] Cause : $(cause_docker_injoignable "$audit_docker_ps" "$AUDIT_DOCKER_HOST")."
        afficher_reparation_docker
      else
        printf '%s\n' "$audit_docker_ps"
      fi
    else
      audit_docker_erreur="$(docker info --format '{{.ServerVersion}}' 2>&1 >/dev/null | tail -n 3 || true)"
      echo "[KO] Moteur Docker injoignable."
      echo "[audit] Cause : $(cause_docker_injoignable "$audit_docker_erreur" "$AUDIT_DOCKER_HOST")."
      afficher_reparation_docker
    fi
  fi

  echo
  echo "===== Docker compose projects ====="
  if [[ "$audit_docker_ok" -eq 1 ]]; then
    docker compose ls || true
  else
    echo "[INFO] Section ignorée : moteur Docker injoignable."
  fi

  echo
  echo "===== FabSuite ports ====="
  local _audit_ports_motif=":(${audit_fabhome_port}|${audit_fabtrack_port}|${audit_pretgo_port}|${audit_fabboard_port}|${audit_fabinventory_port})"
  if command -v ss >/dev/null 2>&1; then
    # Use sudo for full process info (non-root can't see other users' PIDs).
    run_privileged ss -ltnp 2>/dev/null | grep -E "$_audit_ports_motif" || \
    ss -ltn 2>/dev/null | grep -E "$_audit_ports_motif" || true
  elif command -v netstat >/dev/null 2>&1; then
    run_privileged netstat -lntp 2>/dev/null | grep -E "$_audit_ports_motif" || \
    netstat -lnt 2>/dev/null | grep -E "$_audit_ports_motif" || true
  else
    echo "Neither ss nor netstat is available"
  fi

  echo
  echo "===== Inter-app connectivity (host) ====="
  if command -v curl >/dev/null 2>&1; then
    if [[ -n "$audit_fabhome_health" ]]; then
      _check_host_health_url "FabHome" "$audit_fabhome_health"
    else
      _check_host_health "FabHome" "$audit_fabhome_url_host"
    fi
    if [[ -n "$audit_fabtrack_health" ]]; then
      _check_host_health_url "Fabtrack" "$audit_fabtrack_health"
    else
      _check_host_health "Fabtrack" "$audit_fabtrack_url_host"
    fi
    if [[ -n "$audit_pretgo_health" ]]; then
      _check_host_health_url "PretGo" "$audit_pretgo_health"
    else
      _check_host_health "PretGo" "$audit_pretgo_url_host"
    fi
    if [[ -n "$audit_fabboard_health" ]]; then
      _check_host_health_url "FabBoard" "$audit_fabboard_health"
    else
      _check_host_health "FabBoard" "$audit_fabboard_url_host"
    fi
    if [[ -n "$audit_fabinventory_health" ]]; then
      _check_host_health_url "FabInventory" "$audit_fabinventory_health"
    else
      _check_host_health "FabInventory" "$audit_fabinventory_url_host" "/admin/login"
    fi

    if curl -fsS --max-time 4 "${audit_fabtrack_url_host%/}/missions/api/list" >/dev/null 2>&1; then
      echo "[OK] Host -> Fabtrack missions (${audit_fabtrack_url_host%/}/missions/api/list)"
    else
      echo "[KO] Host -> Fabtrack missions (${audit_fabtrack_url_host%/}/missions/api/list)"
    fi
  else
    echo "[INFO] curl absent: tests HTTP host ignorés"
  fi

  echo
  echo "===== FabBoard sync diagnostics ====="
  if command -v curl >/dev/null 2>&1 && command -v python3 >/dev/null 2>&1; then
    local _worker_url _worker_tmp _worker_http _worker_time _worker_json
    _worker_url="${audit_fabboard_url_host%/}/api/worker/status"
    _worker_tmp="$(mktemp)"
    read -r _worker_http _worker_time <<< "$(curl -sS --max-time 12 -o "$_worker_tmp" -w '%{http_code} %{time_total}' "$_worker_url" 2>/dev/null || echo '000 0')"

    if [[ "$_worker_http" == "200" ]]; then
      _worker_json="$(cat "$_worker_tmp")"
      python3 - "$_worker_json" <<'PY'
import json
import sys

try:
    raw = sys.argv[1] if len(sys.argv) > 1 else ''
    data = json.loads(raw)
except Exception as exc:
    print(f"[KO] Réponse worker/status invalide: {exc}")
    sys.exit(0)

if not data.get('success'):
    print(f"[KO] worker/status en erreur: {data.get('error', 'inconnue')}")
    sys.exit(0)

print(f"[INFO] Worker running: {bool(data.get('worker_running'))}")

sources = data.get('sources') or []
fabtrack = None
for s in sources:
    if str(s.get('type', '')).lower() == 'fabtrack':
        fabtrack = s
        break

if not fabtrack:
    print('[WARN] Aucune source Fabtrack trouvée dans FabBoard')
    sys.exit(0)

print(
    "[INFO] Source Fabtrack: "
    f"actif={fabtrack.get('actif')} "
    f"interval={fabtrack.get('sync_interval_sec')}s "
    f"derniere_sync={fabtrack.get('derniere_sync') or '-'} "
    f"cache_valid={fabtrack.get('cache_valid')}"
)

err = (fabtrack.get('derniere_erreur') or '').strip()
if err:
    print(f"[KO] Dernière erreur source Fabtrack: {err}")
PY
    python3 - "${_worker_time:-0}" <<'PY'
import sys
try:
  t = float(sys.argv[1])
except Exception:
  t = 0.0
if t > 4.0:
  if t > 6.0:
    print(f"[WARN] /api/worker/status lent ({t:.2f}s). Possible blocage sync/worker à investiguer.")
  else:
    print(f"[INFO] /api/worker/status un peu lent ({t:.2f}s), mais sans alerte critique.")
PY
    else
      echo "[KO] Impossible d'interroger /api/worker/status sur FabBoard (HTTP ${_worker_http})"
      if [[ -s "$_worker_tmp" ]]; then
        echo "[INFO] Réponse: $(head -c 220 "$_worker_tmp" | tr '\n' ' ')"
      fi

      if [[ "$audit_docker_ok" -eq 1 ]] && docker inspect -f '{{.State.Running}}' "$audit_fabboard_container" 2>/dev/null | grep -q true; then
        if docker exec -i "$audit_fabboard_container" python - <<'PY'
import urllib.request
import sys

url = 'http://localhost:5580/api/worker/status'
try:
  with urllib.request.urlopen(url, timeout=10) as resp:
    code = getattr(resp, 'status', 200)
    print(f"[INFO] FabBoard interne -> worker/status OK (HTTP {code})")
except Exception as exc:
    print(f"[KO] FabBoard interne -> worker/status: {exc}")
    sys.exit(2)
PY
        then
          :
        else
          echo "[HINT] Si cet endpoint reste lent/KO: déployer la dernière version FabBoard (fix worker lifecycle + cache expiré)."
        fi

        if docker exec -i "$audit_fabboard_container" python - <<'PY'
from pathlib import Path
import sys

app_py = Path('/app/app.py')
try:
    txt = app_py.read_text(encoding='utf-8', errors='ignore')
except Exception:
    sys.exit(1)

# Ancienne version: arrêt du worker à chaque requête via teardown_appcontext.
if 'teardown_appcontext' in txt:
    print('[WARN] Build FabBoard potentiellement ancien: teardown_appcontext détecté dans /app/app.py')
    sys.exit(2)
sys.exit(0)
PY
        then
          :
        else
          echo "[HINT] Mettre à jour/rebuild FabBoard recommandé (code app.py non aligné avec le fix lifecycle worker)."
        fi
      fi
    fi

    rm -f "$_worker_tmp"
  else
    echo "[INFO] curl/python3 absent: diagnostic worker ignoré"
  fi

  echo
  echo "===== Inter-app connectivity (FabBoard container -> Fabtrack) ====="
  if [[ "$audit_docker_ok" -eq 1 ]] && docker inspect -f '{{.State.Running}}' "$audit_fabboard_container" 2>/dev/null | grep -q true; then
    if ! docker exec -i "$audit_fabboard_container" python - <<'PY'
import os
import sys
import urllib.request

base = (os.environ.get('FABTRACK_URL') or '').rstrip('/')
if not base:
    print('[WARN] FABTRACK_URL absent dans le conteneur fabboard')
    sys.exit(0)

checks = [
    ('/api/stats/summary', 'stats'),
    ('/missions/api/list', 'missions'),
]

ok = True
for path, label in checks:
    url = base + path
    try:
        with urllib.request.urlopen(url, timeout=4) as resp:
            code = getattr(resp, 'status', 200)
        print(f'[OK] FabBoard -> Fabtrack {label}: {url} (HTTP {code})')
    except Exception as exc:
        ok = False
        print(f'[KO] FabBoard -> Fabtrack {label}: {url} ({exc})')

if not ok:
    sys.exit(2)
PY
    then
      echo "[audit] Vérifie Paramètres > Sources dans FabBoard (URL source Fabtrack + bouton Test)."
    fi
  elif [[ "$audit_docker_ok" -eq 1 ]]; then
    echo "[INFO] FabBoard non démarré: test intra-conteneur ignoré"
  else
    echo "[INFO] Test intra-conteneur ignoré : moteur Docker injoignable"
  fi

  # Ces trois lectures ne dependent pas de Docker : elles doivent rester
  # visibles dans un rapport degrade. Leurs erreurs sont affichees, jamais
  # propagees, pour ne pas interrompre le reste de l'audit.
  echo
  echo "===== Sauvegardes ====="
  if command -v python3 >/dev/null 2>&1; then
    if ! run_suite_report; then
      echo "[audit] Sauvegardes : rapport indisponible (suite_backup.py absent ou snapshot illisible)."
      echo "[audit] Réparation : lancez « ./fabsuite-ubuntu.sh update », puis relancez l'audit."
    fi
  else
    echo "[INFO] python3 absent : rapport de sauvegarde ignoré"
  fi

  echo
  echo "===== Timers ====="
  if ! run_verify_timer_status; then
    echo "[audit] Timer de verification : etat illisible (voir le message ci-dessus)."
  fi
  if ! run_backup_timer_status; then
    echo "[audit] Timer de sauvegarde : etat illisible (voir le message ci-dessus)."
  fi

  echo
  echo "===== Notifications ====="
  if ! run_notify_status; then
    echo "[audit] Notifications : etat illisible (voir le message ci-dessus)."
  fi
}

run_cleanup_safe() {
  if [[ "${CLEANUP_CONFIRM:-}" != "1" ]]; then
    echo "[cleanup-safe] ERROR: confirmation explicite requise."
    echo "[cleanup-safe] Relance avec: ./fabsuite-ubuntu.sh cleanup-safe --confirm"
    return 2
  fi

  require_docker_compose

  local c_fabhome c_fabtrack c_pretgo c_fabboard c_fabinventory
  c_fabhome="$(fiche_valeur_app fabhome container)"
  c_fabhome="${c_fabhome:-fabhome}"
  c_fabtrack="$(fiche_valeur_app fabtrack container)"
  c_fabtrack="${c_fabtrack:-fabtrack}"
  c_pretgo="$(fiche_valeur_app pretgo container)"
  c_pretgo="${c_pretgo:-pretgo}"
  c_fabboard="$(fiche_valeur_app fabboard container)"
  c_fabboard="${c_fabboard:-fabboard}"
  c_fabinventory="$(fiche_valeur_app fabinventory container)"
  c_fabinventory="${c_fabinventory:-fabinventory}"
  local containers=("$c_fabhome" "$c_fabtrack" "$c_pretgo" "$c_fabboard" "$c_fabinventory")
  local removed=0
  local c

  echo "[cleanup-safe] Snapshot vérifié obligatoire avant toute suppression..."
  # Desactiver la rotation : le cleanup ne doit supprimer que les conteneurs
  # nommes, jamais d'anciens snapshots ni de copies hors-site.
  if ! (
    export FABSUITE_BACKUP_RETENTION_COUNT=0
    export FABSUITE_BACKUP_RETENTION_DAYS=0
    run_suite_backup
  ); then
    echo "[cleanup-safe] ERROR: snapshot invalide ou impossible; aucune suppression effectuée."
    return 2
  fi

  echo "[cleanup-safe] Suppression limitée aux conteneurs FabSuite nommés..."
  for c in "${containers[@]}"; do
    if ! docker inspect "$c" >/dev/null 2>&1; then
      echo "[cleanup-safe] Absent: $c"
      continue
    fi
    echo "[cleanup-safe] Suppression: $c"
    if ! docker rm -f "$c" >/dev/null; then
      echo "[cleanup-safe] ERROR: suppression impossible: $c"
      return 1
    fi
    removed=$((removed + 1))
  done

  echo
  echo "[cleanup-safe] Terminé: ${removed} conteneur(s) supprimé(s)."
  echo "[cleanup-safe] Aucun volume, aucune donnée, aucune image et aucun réseau n'ont été supprimés."
}

run_prepare_host() {
  require_cmd apt-get
  require_cmd curl
  require_cmd gpg

  local codename
  codename="$(. /etc/os-release && echo "$VERSION_CODENAME")"

  echo "[prepare-host] Installing system prerequisites..."
  run_privileged apt-get update
  run_privileged apt-get install -y ca-certificates curl gnupg git

  echo "[prepare-host] Configuring Docker apt repository..."
  run_privileged install -m 0755 -d /etc/apt/keyrings

  local docker_gpg_url tmp_gpg tmp_dearmored tmp_list arch
  docker_gpg_url="https://download.docker.com/linux/ubuntu/gpg"
  tmp_gpg="$(mktemp)"
  tmp_dearmored="$(mktemp)"
  tmp_list="$(mktemp)"
  arch="$(dpkg --print-architecture)"

  curl -fsSL "$docker_gpg_url" -o "$tmp_gpg"
  if [ ! -s "$tmp_gpg" ]; then
    echo "ERROR: Docker GPG key download failed (empty file)."
    echo "URL: $docker_gpg_url"
    rm -f "$tmp_gpg" "$tmp_dearmored" "$tmp_list"
    exit 1
  fi

  # Dearmor as current user (avoids sudo/pipe issues with gpg).
  # If the key is already binary or dearmor fails, copy as-is.
  if gpg --batch --dearmor --yes -o "$tmp_dearmored" "$tmp_gpg" 2>/dev/null; then
    run_privileged install -m 0644 "$tmp_dearmored" /etc/apt/keyrings/docker.gpg
  elif file "$tmp_gpg" 2>/dev/null | grep -qi 'pgp\|gpg\|public.key'; then
    echo "[prepare-host] GPG key appears binary, installing directly."
    run_privileged install -m 0644 "$tmp_gpg" /etc/apt/keyrings/docker.gpg
  else
    echo "ERROR: Docker GPG key download returned unexpected content."
    echo "URL: $docker_gpg_url"
    echo "First lines of response:"
    sed -n '1,5p' "$tmp_gpg" || true
    rm -f "$tmp_gpg" "$tmp_dearmored" "$tmp_list"
    exit 1
  fi

  printf 'deb [arch=%s signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/ubuntu %s stable\n' "$arch" "$codename" > "$tmp_list"
  run_privileged install -m 0644 "$tmp_list" /etc/apt/sources.list.d/docker.list

  rm -f "$tmp_gpg" "$tmp_dearmored" "$tmp_list"

  echo "[prepare-host] Installing Docker Engine + Compose plugin..."
  run_privileged apt-get update
  run_privileged apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin

  local user_name="${SUDO_USER:-${USER:-}}"
  if [[ -n "$user_name" ]]; then
    run_privileged usermod -aG docker "$user_name" || true
  fi

  echo
  echo "Host preparation complete."
  echo "If this is the first install, re-login (or run 'newgrp docker') before using docker without sudo."
}

create_env_from_example() {
  local env_dir
  env_dir="$(dirname "$ENV_FILE")"
  mkdir -p "$env_dir"

  if [[ -f "$ENV_FILE" ]]; then
    return
  fi

  if [[ -f "${SCRIPT_DIR}/fabsuite-ubuntu.env.example" ]]; then
    cp "${SCRIPT_DIR}/fabsuite-ubuntu.env.example" "$ENV_FILE"
  else
    cat > "$ENV_FILE" <<'EOF'
GIT_REPO_URL=https://github.com/fablabloritz-coder/Fablab-Suite.git
GIT_BRANCH=main
INSTALL_DIR=$HOME/fablab-suite
APPS="FabHome Fabtrack PretGo FabBoard FabInventory"
TZ=Europe/Paris
FLASK_SECRET_KEY=
FABHOME_PORT=3001
FABTRACK_PORT=5555
PRETGO_PORT=5000
FABBOARD_PORT=5580
FABINVENTORY_PORT=5590
FABHOME_DATA_PATH=./data
FABHOME_ICONS_PATH=./icons
FABTRACK_URL=
PRETGO_URL=
FABBOARD_URL=
FABINVENTORY_URL=
EOF
  fi

  normalize_env_file "$ENV_FILE"

  echo "Created env file: $ENV_FILE"
}

ensure_app_in_list() {
  local list="$1"
  local app="$2"
  if [[ " ${list} " == *" ${app} "* ]]; then
    echo "$list"
  else
    echo "${list} ${app}"
  fi
}

is_app_in_list() {
  local list="$1"
  local app="$2"
  [[ " ${list} " == *" ${app} "* ]]
}

is_valid_tcp_port() {
  local p="$1"
  [[ "$p" =~ ^[0-9]+$ ]] || return 1
  (( p >= 1 && p <= 65535 ))
}

run_suite_preflight() {
  local -a required_apps=(FabHome Fabtrack PretGo FabBoard FabInventory)
  local -a app_list=()
  local -a unknown_apps=()
  local -a missing_apps=()
  local -a missing_paths=()
  local -a invalid_ports=()
  local app port

  read -r -a app_list <<< "$APPS"

  for app in "${app_list[@]}"; do
    if [[ -z "$(service_name_for_app "$app")" ]]; then
      unknown_apps+=("$app")
    fi
  done

  for app in "${required_apps[@]}"; do
    if ! is_app_in_list "$APPS" "$app"; then
      missing_apps+=("$app")
    fi

    if [[ ! -f "${INSTALL_DIR}/${app}/docker-compose.yml" ]]; then
      missing_paths+=("${INSTALL_DIR}/${app}/docker-compose.yml")
    fi

    port="$(port_for_app "$app")"
    if ! is_valid_tcp_port "$port"; then
      invalid_ports+=("${app}:${port}")
    fi
  done

  if [[ ${#unknown_apps[@]} -gt 0 ]]; then
    echo "[preflight] ERROR: apps inconnues dans APPS: ${unknown_apps[*]}"
    return 1
  fi

  if [[ ${#missing_apps[@]} -gt 0 ]]; then
    echo "[preflight] ERROR: apps requises absentes de APPS: ${missing_apps[*]}"
    return 1
  fi

  if [[ ${#invalid_ports[@]} -gt 0 ]]; then
    echo "[preflight] ERROR: ports invalides: ${invalid_ports[*]}"
    return 1
  fi

  if [[ ${#missing_paths[@]} -gt 0 ]]; then
    echo "[preflight] ERROR: fichiers compose manquants:"
    local p
    for p in "${missing_paths[@]}"; do
      echo "  - $p"
    done
    return 1
  fi

  echo "[preflight] OK: suite cohérente (apps, ports, compose)"
  return 0
}

normalize_env_file() {
  local file="$1"
  [[ -f "$file" ]] || return 0

  # Tolerate Windows uploads: source fails on CRLF with "$'\\r': command not found".
  if LC_ALL=C grep -q $'\r' "$file"; then
    sed -i 's/\r$//' "$file"
    echo "Normalized CRLF -> LF: $file"
  fi

  # Backward compatibility: old placeholder '<owner>' breaks shell parsing on source.
  if grep -q '<owner>' "$file"; then
    sed -i 's#<owner>#fablabloritz-coder#g' "$file"
    echo "Normalized unsafe placeholder '<owner>' -> 'fablabloritz-coder': $file"
  fi

  # Normalize legacy placeholder owner to the default monorepo owner.
  if grep -q 'OWNER_OR_ORG' "$file"; then
    sed -i 's#OWNER_OR_ORG#fablabloritz-coder#g' "$file"
    echo "Normalized placeholder 'OWNER_OR_ORG' -> 'fablabloritz-coder': $file"
  fi

  # Auto-heal malformed APPS declarations from older helper versions.
  # Some legacy writes produced unquoted/multi-line APPS blocks that break `source`.
    if (grep -qE '^APPS=' "$file" && ! grep -qE '^APPS=".*"$' "$file") || \
      grep -qE '^[[:space:]]*(FabHome|Fabtrack|PretGo|FabBoard|FabInventory)([[:space:]].*)?$' "$file"; then
    awk '
      BEGIN { apps_fixed=0 }
      /^APPS=/ {
        if (!apps_fixed) {
          print "APPS=\"FabHome Fabtrack PretGo FabBoard FabInventory\""
          apps_fixed=1
        }
        next
      }
      /^[[:space:]]*(FabHome|Fabtrack|PretGo|FabBoard|FabInventory)([[:space:]].*)?$/ {
        # Drop stray legacy continuation lines from malformed APPS blocks.
        next
      }
      { print }
      END {
        if (!apps_fixed) {
          print "APPS=\"FabHome Fabtrack PretGo FabBoard FabInventory\""
        }
      }
    ' "$file" > "${file}.tmp"
    mv "${file}.tmp" "$file"
    echo "Normalized malformed APPS declaration: $file"
  fi
}

set_env_var() {
  local key="$1"
  local value="$2"
  local assignment
  local escaped

  if [[ "$value" =~ ^[A-Za-z0-9_./:@%+-]+$ ]]; then
    assignment="${key}=${value}"
  else
    escaped="${value//\\/\\\\}"
    escaped="${escaped//\"/\\\"}"
    escaped="${escaped//\$/\\\$}"
    escaped="${escaped//\`/\\\`}"
    assignment="${key}=\"${escaped}\""
  fi

  escaped="${assignment//&/\\&}"

  if grep -qE "^${key}=" "$ENV_FILE"; then
    sed -i "s|^${key}=.*|${escaped}|" "$ENV_FILE"
  else
    printf '%s\n' "$assignment" >> "$ENV_FILE"
  fi
}

# Valeur d'une cle du fichier d'environnement, avec espaces autour du `=` et
# commentaire de fin de ligne. Vide si la cle est absente.
valeur_env_fichier() {
  local cle="$1" fichier="${2:-${ENV_FILE:-}}" brut=""
  [[ -n "$fichier" && -f "$fichier" ]] || return 0
  brut="$(sed -n -E "s/^[[:space:]]*${cle}[[:space:]]*=[[:space:]]*//p" "$fichier" 2>/dev/null | tail -n 1 | tr -d '\r')"
  brut="${brut%%#*}"
  brut="$(printf '%s' "$brut" | sed -e 's/[[:space:]]*$//' -e 's/^"//' -e 's/"$//' -e "s/^'//" -e "s/'$//")"
  printf '%s' "$brut"
}

ensure_docker_security_profile() {
  # Docker snap : le profil AppArmor du snap refuse no-new-privileges et les
  # conteneurs bouclent (snapd LP#1908448). On desactive l'option pour ce cas
  # seulement ; une installation apt garde le durcissement complet.
  local detector="${SCRIPT_DIR}/scripts/docker_snap_check.sh"
  local kind="apt"
  if [[ -f "$detector" ]]; then
    kind="$(sh "$detector" 2>/dev/null || echo apt)"
  elif [[ -d /snap/docker || -d /var/snap/docker ]]; then
    # Le GUI copie le helper seul dans ~/fabsuite-installer : le detecteur
    # manque alors. Le dossier du snap nomme le moteur sans lui.
    kind="snap"
  fi
  if [[ "$kind" != "snap" ]]; then
    return 0
  fi

  FABSUITE_NO_NEW_PRIVILEGES="false"
  export FABSUITE_NO_NEW_PRIVILEGES
  # Valeur deja correcte dans le fichier : aucune ecriture, aucun message.
  if [[ "$(valeur_env_fichier FABSUITE_NO_NEW_PRIVILEGES)" == "false" ]]; then
    return 0
  fi
  set_env_var FABSUITE_NO_NEW_PRIVILEGES "false"
  echo "[suite] Docker snap detecte : no-new-privileges desactive pour que les conteneurs demarrent (FABSUITE_NO_NEW_PRIVILEGES=false ecrit dans $ENV_FILE)."
}

# Le cookie de session n'est Secure que si TRUSTED_PROXIES couvre la passerelle
# du reseau de l'application. Le deploiement stable met les cinq apps sur
# 10.83.0.0/24 (passerelle 10.83.0.1) ; la beta, un projet Docker par app, les
# met sur 10.83.1.0/24 a 10.83.5.0/24 (passerelles 10.83.1.1 a 10.83.5.1).
# La plage de confiance couvre donc tous nos sous-reseaux Docker, 10.83.0.0/16,
# et rien d'autre. L'ancien contournement 172.16.0.0/12,192.168.0.0/16 ne
# couvrait pas la beta : il est remplace. Une valeur volontairement differente
# est seulement signalee, jamais ecrasee.
TRUSTED_PROXIES_DEFAULT="10.83.0.0/16"
# Anciennes valeurs que nous avons ecrites nous-memes. /24 ne couvre pas les
# cinq sous-reseaux de la beta : une installation existante doit etre migree.
TRUSTED_PROXIES_ANCIENS="10.83.0.0/24 10.83.1.0/24 10.83.2.0/24 10.83.3.0/24 10.83.4.0/24 10.83.5.0/24 172.16.0.0/12 192.168.0.0/16"

# Valeur du fichier, avec espaces autour du `=` et commentaire de fin de ligne.
valeur_trusted_proxies_fichier() {
  local fichier="${ENV_FILE:-}" brut
  [[ -n "$fichier" && -f "$fichier" ]] || return 0
  brut="$(sed -n -E 's/^[[:space:]]*TRUSTED_PROXIES[[:space:]]*=[[:space:]]*//p' "$fichier" 2>/dev/null | tail -n 1 | tr -d '\r')"
  brut="${brut%%#*}"
  brut="$(printf '%s' "$brut" | sed -e 's/[[:space:]]*$//' -e 's/^"//' -e 's/"$//' -e "s/^'//" -e "s/'$//")"
  printf '%s' "$brut"
}

ensure_trusted_proxies_network() {
  local subnet="${FABSUITE_SUBNET:-10.83.0.0/24}"
  local current
  local reseau inconnu=0 ancien=0

  current="$(valeur_trusted_proxies_fichier)"
  [[ -n "$current" ]] || current="${TRUSTED_PROXIES:-}"
  if [[ -z "$current" ]]; then
    return 0
  fi

  local -a reseaux
  IFS=',' read -r -a reseaux <<< "$current"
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
    echo "[repair-env] ATTENTION: TRUSTED_PROXIES=${current} contient une valeur choisie : elle n'est pas modifiee."
    echo "[repair-env] Elle ne couvre pas ${subnet} ni toutes les passerelles de la beta."
    echo "[repair-env] Le cookie de session ne sera pas Secure derriere Caddy."
    echo "[repair-env] Retirez la ligne TRUSTED_PROXIES de ${ENV_FILE}, ou mettez ${TRUSTED_PROXIES_DEFAULT}."
    return 0
  fi

  if (( ancien )); then
    if ! sed -i -E "s|^([[:space:]]*)TRUSTED_PROXIES[[:space:]]*=.*$|\1TRUSTED_PROXIES=${TRUSTED_PROXIES_DEFAULT}|" "$ENV_FILE"; then
      echo "[repair-env] ERROR: impossible d'ecrire ${ENV_FILE}. TRUSTED_PROXIES n'est pas modifie."
      return 2
    fi
    TRUSTED_PROXIES="$TRUSTED_PROXIES_DEFAULT"
    export TRUSTED_PROXIES
    TRUSTED_PROXIES_MIGRE=1
    echo "[repair-env] MIGRATION TRUSTED_PROXIES: ${current} -> ${TRUSTED_PROXIES_DEFAULT} (sous-reseaux Docker de la suite et de la beta)"
    return 0
  fi

  echo "[repair-env] TRUSTED_PROXIES deja correct (${TRUSTED_PROXIES_DEFAULT})."
}

# Un fichier d'environnement beta ne doit jamais etre pilote par ce helper :
# ses conteneurs portent les noms stables (fabhome, fabtrack...). La detection
# lit l'environnement, jamais le nom du dossier. Preuves acceptees :
# FABSUITE_CHANNEL=beta, GIT_BRANCH=beta, dossiers de sauvegarde/restauration
# en -beta, projet Compose beta, et au moins trois des cinq ports stables +100.
PORTS_BETA_DEFAUT=(3101 5655 5100 5680 5690)

# Nombre de ports beta (+100 des defauts stables) presents dans l'environnement.
compter_ports_beta() {
  local n=0 port
  local -a valeurs=("${FABHOME_PORT:-}" "${FABTRACK_PORT:-}" "${PRETGO_PORT:-}"
                    "${FABBOARD_PORT:-}" "${FABINVENTORY_PORT:-}")
  local i
  for i in "${!valeurs[@]}"; do
    if [[ "${valeurs[$i]}" == "${PORTS_BETA_DEFAUT[$i]}" ]]; then
      n=$((n + 1))
    fi
  done
  echo "$n"
}

refuser_canal_beta() {
  local raison="${1:-}"
  if [[ -z "$raison" ]]; then
    [[ "${FABSUITE_CHANNEL:-}" == "beta" ]] && raison="FABSUITE_CHANNEL=beta"
    [[ -z "$raison" && "${GIT_BRANCH:-}" == "beta" ]] && raison="GIT_BRANCH=beta"
    [[ -z "$raison" && "${FABSUITE_BACKUP_DIR:-}" == */backup-fabsuite-beta ]] && raison="FABSUITE_BACKUP_DIR=${FABSUITE_BACKUP_DIR}"
    [[ -z "$raison" && "${FABSUITE_RESTORE_DIR:-}" == */restore-fabsuite-beta ]] && raison="FABSUITE_RESTORE_DIR=${FABSUITE_RESTORE_DIR}"
    [[ -z "$raison" && "${COMPOSE_PROJECT_NAME:-}" == *fabsuite-beta* ]] && raison="COMPOSE_PROJECT_NAME=${COMPOSE_PROJECT_NAME}"
    if [[ -z "$raison" ]] && (( $(compter_ports_beta) >= 3 )); then
      raison="ports beta (${FABHOME_PORT:-?}/${FABTRACK_PORT:-?}/${PRETGO_PORT:-?}/${FABBOARD_PORT:-?}/${FABINVENTORY_PORT:-?})"
    fi
  fi
  if [[ -z "$raison" ]]; then
    return 0
  fi

  echo "[canal] REFUS: cet environnement est une installation beta (${raison})."
  echo "[canal] fabsuite-ubuntu.sh ne pilote que le canal stable : ses conteneurs"
  echo "[canal] s'appellent fabhome, fabtrack, pretgo, fabboard et fabinventory."
  echo "[canal] Lancer update ou install ici recreerait ces conteneurs stables avec"
  echo "[canal] les ports et les donnees de la beta, et casserait la production."
  echo "[canal] ACTION: pour la beta, lance ${SCRIPT_DIR}/fabsuite_beta.sh install"
  echo "[canal]         (ou prepare, stop, backup), ou le bouton « Installer la beta » du GUI."
  echo "[canal] Aucune action Docker n'a ete lancee."
  exit 2
}

# Meme refus, mais lu dans le fichier avant `create_env_from_example` : ce
# dernier ajoute FLASK_SECRET_KEY et PRETGO_API_TOKEN, et le refus doit
# arriver avant toute ecriture.
refuser_canal_beta_fichier() {
  [[ -f "$ENV_FILE" ]] || return 0
  local cle valeur n=0
  local -A vus=()
  while IFS='=' read -r cle valeur; do
    cle="${cle//[[:space:]]/}"
    valeur="${valeur%$'\r'}"
    valeur="${valeur%\"}"; valeur="${valeur#\"}"
    valeur="${valeur%\'}"; valeur="${valeur#\'}"
    vus["$cle"]="$valeur"
    case "$cle" in
      FABSUITE_CHANNEL|GIT_BRANCH)
        if [[ "$valeur" == "beta" ]]; then
          refuser_canal_beta "${cle}=beta"
        fi
        ;;
      FABSUITE_BACKUP_DIR|FABSUITE_RESTORE_DIR)
        if [[ "$valeur" == */backup-fabsuite-beta || "$valeur" == */restore-fabsuite-beta ]]; then
          refuser_canal_beta "${cle}=${valeur}"
        fi
        ;;
      COMPOSE_PROJECT_NAME)
        if [[ "$valeur" == *fabsuite-beta* ]]; then
          refuser_canal_beta "${cle}=${valeur}"
        fi
        ;;
    esac
  done < <(grep -E '^[[:space:]]*(FABSUITE_CHANNEL|GIT_BRANCH|FABSUITE_BACKUP_DIR|FABSUITE_RESTORE_DIR|COMPOSE_PROJECT_NAME|FABHOME_PORT|FABTRACK_PORT|PRETGO_PORT|FABBOARD_PORT|FABINVENTORY_PORT)=' "$ENV_FILE" 2>/dev/null)
  local i=0
  for cle in FABHOME_PORT FABTRACK_PORT PRETGO_PORT FABBOARD_PORT FABINVENTORY_PORT; do
    if [[ "${vus[$cle]:-}" == "${PORTS_BETA_DEFAUT[$i]}" ]]; then
      n=$((n + 1))
    fi
    i=$((i + 1))
  done
  if (( n >= 3 )); then
    refuser_canal_beta "ports beta (${vus[FABHOME_PORT]:-?}/${vus[FABTRACK_PORT]:-?}/${vus[PRETGO_PORT]:-?}/${vus[FABBOARD_PORT]:-?}/${vus[FABINVENTORY_PORT]:-?})"
  fi
  return 0
}

# Best effort : signale un reseau Docker fabsuite cree avec une autre plage.
check_fixed_network() {
  command -v docker >/dev/null 2>&1 || return 0
  local subnet="${FABSUITE_SUBNET:-10.83.0.0/24}"
  local found
  found="$(docker network inspect fabsuite --format '{{range .IPAM.Config}}{{.Subnet}}{{end}}' 2>/dev/null || true)"
  if [[ -n "$found" && "$found" != "$subnet" ]]; then
    echo "[repair-env] ATTENTION: le reseau Docker fabsuite existe avec ${found}, attendu ${subnet}."
    echo "[repair-env] Quand aucun conteneur ne l'utilise : docker network rm fabsuite"
  fi
}

is_placeholder_repo_url() {
  local url="$1"
  [[ "$url" == *"<owner>"* || "$url" == *"OWNER_OR_ORG"* ]]
}

has_legacy_suite_layout() {
  local base="$1"
  [[ -f "$base/FabHome/docker-compose.yml" && -f "$base/Fabtrack/docker-compose.yml" && -f "$base/PretGo/docker-compose.yml" && -f "$base/FabBoard/docker-compose.yml" ]]
}

require_valid_repo_url() {
  local url="$1"
  if is_placeholder_repo_url "$url"; then
    echo "ERROR: GIT_REPO_URL is not configured (placeholder detected)."
    echo "Edit $ENV_FILE and set e.g.:"
    echo "  GIT_REPO_URL=${DEFAULT_MONOREPO_URL}"
    return 1
  fi
  return 0
}

normalize_github_repo_url() {
  local raw="$1"
  if [[ "$raw" =~ ^https://github\.com/([^/]+)/([^/]+)(\.git)?$ ]]; then
    local owner="${BASH_REMATCH[1]}"
    local repo="${BASH_REMATCH[2]}"
    repo="${repo%.git}"
    echo "https://github.com/${owner}/${repo}.git"
    return 0
  fi
  if [[ "$raw" =~ ^git@github\.com:([^/]+)/([^/]+)(\.git)?$ ]]; then
    local owner="${BASH_REMATCH[1]}"
    local repo="${BASH_REMATCH[2]}"
    repo="${repo%.git}"
    echo "https://github.com/${owner}/${repo}.git"
    return 0
  fi
  echo "$raw"
}

github_owner_from_remote_url() {
  local raw="$1"
  if [[ "$raw" =~ ^https://github\.com/([^/]+)/[^/]+(\.git)?$ ]]; then
    echo "${BASH_REMATCH[1]}"
    return 0
  fi
  if [[ "$raw" =~ ^git@github\.com:([^/]+)/[^/]+(\.git)?$ ]]; then
    echo "${BASH_REMATCH[1]}"
    return 0
  fi
  return 1
}

detect_repo_url_from_existing_checkouts() {
  local dir remote normalized owner app base

  # 1) Try monorepo checkouts first.
  for dir in "$INSTALL_DIR" "$HOME/fablab-suite" "$HOME/fabsuite"; do
    if [[ -d "$dir/.git" ]]; then
      remote="$(git -C "$dir" remote get-url origin 2>/dev/null || true)"
      if [[ -n "$remote" ]]; then
        normalized="$(normalize_github_repo_url "$remote")"
        echo "$normalized"
        return 0
      fi
    fi
  done

  # 2) Try legacy per-app repositories and infer monorepo owner.
  for base in "$INSTALL_DIR" "$HOME/fabsuite" "$HOME/fablab-suite"; do
    for app in FabHome Fabtrack PretGo FabBoard FabInventory; do
      dir="$base/$app"
      if [[ -d "$dir/.git" ]]; then
        remote="$(git -C "$dir" remote get-url origin 2>/dev/null || true)"
        owner="$(github_owner_from_remote_url "$remote" 2>/dev/null || true)"
        if [[ -n "$owner" ]]; then
          echo "https://github.com/${owner}/Fablab-Suite.git"
          return 0
        fi
      fi
    done
  done

  return 1
}

resolve_bind_source_path() {
  local app="$1"
  local raw_path="$2"
  local app_dir="${INSTALL_DIR}/${app}"
  local abs_path=""

  if [[ "$raw_path" = /* ]]; then
    abs_path="$raw_path"
  else
    abs_path="${app_dir}/${raw_path}"
  fi

  if command -v readlink >/dev/null 2>&1; then
    readlink -m "$abs_path"
  else
    echo "$abs_path"
  fi
}

# Le registre des postes de comptoir vit a la racine du monorepo, a cote du
# fichier compose, et non dans le dossier d'une application : un chemin
# relatif part donc de INSTALL_DIR, comme le fait Compose.
resolve_comptoir_source_path() {
  local raw_path="${1:-${FABSUITE_COMPTOIR_PATH:-./comptoir}}"
  local abs_path=""

  if [[ "$raw_path" = /* ]]; then
    abs_path="$raw_path"
  else
    abs_path="${INSTALL_DIR%/}/${raw_path#./}"
  fi

  if command -v readlink >/dev/null 2>&1; then
    readlink -m "$abs_path"
  else
    echo "$abs_path"
  fi
}

container_bind_source_for_dest() {
  local container="$1"
  local dest="$2"

  if ! docker inspect "$container" >/dev/null 2>&1; then
    echo ""
    return 0
  fi

  docker inspect "$container" 2>/dev/null | python3 -c $'import json\nimport sys\n\ndest = sys.argv[1]\ntry:\n    payload = json.load(sys.stdin)\n    mounts = payload[0].get("Mounts", []) if payload else []\nexcept Exception:\n    print("")\n    raise SystemExit(0)\n\nfor mount in mounts:\n    if mount.get("Type") == "bind" and (mount.get("Destination") or "") == dest:\n        print(mount.get("Source") or "")\n        break\nelse:\n    print("")\n' "$dest"
}

path_has_data() {
  local p="$1"
  if [[ -d "$p" ]]; then
    [[ -n "$(find "$p" -mindepth 1 -print -quit 2>/dev/null)" ]]
    return
  fi
  [[ -f "$p" ]]
}

path_state_label() {
  local p="$1"
  if path_has_data "$p"; then
    echo "has-data"
  elif [[ -e "$p" ]]; then
    echo "exists-empty"
  else
    echo "missing"
  fi
}

generate_secret_key() {
  local secret=""
  if command -v openssl >/dev/null 2>&1; then
    secret="$(openssl rand -hex 32)"
  elif command -v python3 >/dev/null 2>&1; then
    secret="$(python3 - <<'PY'
import secrets
print(secrets.token_hex(32))
PY
)"
  else
    secret="$(head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n')"
  fi
  echo "$secret"
}

ensure_pretgo_token() {
  # Jeton partage PretGo -> FabBoard. Il est genere une seule fois, puis
  # conserve tel quel : une valeur existante (meme personnalisee) n'est
  # jamais remplacee. Hex 64 = sur pour .env, les URLs et les en-tetes HTTP.
  local token="${PRETGO_API_TOKEN:-}"
  if [[ -n "$token" ]]; then
    PRETGO_API_TOKEN="$token"
    return 0
  fi

  token="$(generate_secret_key 2>/dev/null || true)"
  if [[ ! "$token" =~ ^[0-9a-fA-F]{64}$ ]]; then
    # Ne jamais bloquer un demarrage ou une maintenance : sans jeton, les
    # applications restent utilisables et signalent l'API/widgets indisponibles.
    echo "WARNING: impossible de generer PRETGO_API_TOKEN (openssl/python3/urandom indisponibles) ; poursuite sans jeton." >&2
    return 0
  fi

  PRETGO_API_TOKEN="$token"
  set_env_var "PRETGO_API_TOKEN" "$PRETGO_API_TOKEN"
  echo "[env] Generated shared PRETGO_API_TOKEN in $ENV_FILE (PretGo + FabBoard)"
}

# Un seul moteur Docker pour la suite, nomme explicitement.
#
# Deux demons Docker peuvent coexister : celui du snap et celui d'apt. Le 11
# decembre 2026, apt a pris /var/run/docker.sock ; la suite, servie par le snap,
# est devenue invisible et un demarrage a echoue sur des ports occupes par ses
# propres conteneurs. On utilise le demon qui heberge Keycloak (partage par la
# stable et la beta) ; il reste visible quand tous les conteneurs de la suite
# sont arretes. A defaut, un demon qui fait deja tourner la suite ; sans rien
# de visible, on garde le demon par defaut.
#
# Le GUI copie le helper seul dans ~/fabsuite-installer : le dossier scripts/
# manque alors. Le choix se fait donc aussi sans ce script, avec la meme liste
# de sockets (FABSUITE_DOCKER_SOCKETS pour la remplacer).
SOQUETS_SUITE_PAR_DEFAUT="unix:///run/snap.docker/docker.sock unix:///var/snap/docker/current/run/docker.sock unix:///var/run/docker.sock unix:///run/docker.sock"

demon_montre_suite() {
  local hote="$1" motif="${2:-'^(fabhome|fabtrack|pretgo|fabboard|fabinventory)(-beta)?$'}"
  case "$hote" in
    unix://*) [[ -S "${hote#unix://}" ]] || return 1 ;;
  esac
  docker -H "$hote" ps --format '{{.Names}}' 2>/dev/null \
    | grep -qE "$motif"
}

choisir_demon_suite_sans_script() {
  local hote motif
  # Le demon de Keycloak d'abord : c'est celui que la suite doit toujours
  # viser, y compris apres un arret complet de ses conteneurs.
  for motif in '^fabsuite-keycloak$' \
               '^(fabhome|fabtrack|pretgo|fabboard|fabinventory)(-beta)?$'; do
    for hote in ${FABSUITE_DOCKER_SOCKETS:-$SOQUETS_SUITE_PAR_DEFAUT}; do
      if demon_montre_suite "$hote" "$motif"; then
        printf '%s\n' "$hote"
        return 0
      fi
    done
  done
  return 1
}

choisir_demon_suite() {
  local hote="" selecteur="${SCRIPT_DIR}/scripts/docker_suite_host.sh"
  if [[ -n "${FABSUITE_DOCKER_HOST:-}" ]]; then
    export DOCKER_HOST="$FABSUITE_DOCKER_HOST"
    return 0
  fi
  if [[ -f "$selecteur" ]]; then
    hote="$(sh "$selecteur" 2>/dev/null || true)"
  fi
  if [[ -z "$hote" ]]; then
    hote="$(choisir_demon_suite_sans_script || true)"
    # Le GUI copie le helper seul : le dossier scripts/ manque alors. On le dit
    # une seule fois par commande, avec le moteur trouve, sans le repeter.
    if [[ -n "$hote" && ! -f "$selecteur" && "${FABSUITE_SCRIPTS_SIGNALES:-0}" != "1" ]]; then
      echo "[suite] dossier scripts/ absent : moteur Docker deduit de la suite (${hote})."
      FABSUITE_SCRIPTS_SIGNALES=1
    fi
  fi
  if [[ -n "$hote" && "$hote" != "${DOCKER_HOST:-}" ]]; then
    export DOCKER_HOST="$hote"
  fi
}

# Le moteur retenu va dans le fichier d'environnement : le GUI, les timers et
# les commandes suivantes visent le meme demon sans dependre de
# /var/run/docker.sock. Valeur deja correcte : aucune ecriture, aucun message.
retenir_moteur_docker() {
  local hote="${DOCKER_HOST:-}"
  [[ -n "$hote" ]] || return 0
  [[ -n "${ENV_FILE:-}" && -f "$ENV_FILE" ]] || return 0
  [[ "$(valeur_env_fichier DOCKER_HOST)" == "$hote" ]] && return 0
  set_env_var DOCKER_HOST "$hote"
  echo "[suite] moteur Docker retenu : $hote (ecrit dans $ENV_FILE)."
}

# Socket que le CLI Docker vise vraiment. Sans DOCKER_HOST, c'est celui des
# paquets apt ; le demon du snap ecoute /run/snap.docker/docker.sock.
socket_docker_vise() {
  printf '%s\n' "${DOCKER_HOST:-unix:///var/run/docker.sock}"
}

moteur_docker_repond() {
  docker info --format '{{.ServerVersion}}' >/dev/null 2>&1
}

# Un moteur injoignable ne veut pas dire « ports occupes » : la suite n'est
# simplement pas visible. Nommer la cause, le socket essaye et la marche a
# suivre, au lieu d'accuser les ports.
verifier_moteur_docker() {
  moteur_docker_repond && return 0
  local socket
  socket="$(socket_docker_vise)"
  # Une seule ligne : le socket essaye, la cause probable et la marche a suivre.
  echo "ERROR: moteur Docker injoignable (socket ${socket}) : les ports ne sont pas en cause. Fix: FABSUITE_DOCKER_HOST=unix:///run/snap.docker/docker.sock ./fabsuite-ubuntu.sh install (verifier : snap services docker)"
  return 1
}

# ─── Garde-fou au demarrage ───────────────────────────────────────────────
#
# Deux moteurs Docker (apt et snap) peuvent coexister. Au redemarrage, les
# conteneurs de l'autre moteur qui portent le meme nom prennent les ports de
# la suite avant ceux du bon moteur : le serveur sert alors de vieilles images
# (FabBoard lent, erreurs 500).
#
# Avant tout demarrage, on retire les conteneurs homonymes de l'autre moteur
# (leurs volumes et donnees restent en place), et on refuse de demarrer si un
# port attendu est tenu par un conteneur etranger ou un autre programme.
NOMS_CONTENEURS_SUITE="fabhome fabtrack pretgo fabboard fabinventory fabsuite-admin-agent"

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
    for nom in $NOMS_CONTENEURS_SUITE; do
      if docker -H "$hote" ps -a --format '{{.Names}}' 2>/dev/null | grep -qx "$nom"; then
        echo "[garde-fou] conteneur ${nom} present sur l'autre moteur ${hote} : suppression du doublon (volumes et donnees conserves)."
        if ! docker -H "$hote" rm -f "$nom" >/dev/null 2>&1; then
          echo "[garde-fou] ATTENTION: impossible de supprimer ${nom} du moteur ${hote}."
        fi
      fi
    done
  done
}

load_env() {
  if [[ ! -f "$ENV_FILE" ]]; then
    echo "ERROR: env file not found: $ENV_FILE"
    echo "Tip: run install first, or create it from fabsuite-ubuntu.env.example"
    exit 1
  fi

  normalize_env_file "$ENV_FILE"

  set -a
  # shellcheck disable=SC1090
  source "$ENV_FILE"
  set +a

  GIT_REPO_URL="${GIT_REPO_URL:-${DEFAULT_MONOREPO_URL}}"
  GIT_BRANCH="${GIT_BRANCH:-main}"
  INSTALL_DIR="${INSTALL_DIR:-$HOME/fablab-suite}"
  APPS="${APPS:-FabHome Fabtrack PretGo FabBoard FabInventory}"
  APPS="$(ensure_app_in_list "$APPS" "FabInventory")"
  set_env_var "APPS" "$APPS"
  FABHOME_DATA_PATH="${FABHOME_DATA_PATH:-./data}"
  FABHOME_ICONS_PATH="${FABHOME_ICONS_PATH:-./icons}"

  if is_placeholder_repo_url "$GIT_REPO_URL"; then
    local _detected_url
    _detected_url="$(detect_repo_url_from_existing_checkouts || true)"
    if [[ -n "$_detected_url" ]]; then
      GIT_REPO_URL="$_detected_url"
      set_env_var "GIT_REPO_URL" "$GIT_REPO_URL"
      echo "Auto-detected GIT_REPO_URL from existing checkout: $GIT_REPO_URL"
    else
      GIT_REPO_URL="$DEFAULT_MONOREPO_URL"
      set_env_var "GIT_REPO_URL" "$GIT_REPO_URL"
      echo "Normalized placeholder GIT_REPO_URL -> $GIT_REPO_URL"
    fi
  fi

  TZ="${TZ:-Europe/Paris}"
  FLASK_SECRET_KEY="${FLASK_SECRET_KEY:-}"

  FABHOME_PORT="${FABHOME_PORT:-3001}"
  FABTRACK_PORT="${FABTRACK_PORT:-5555}"
  PRETGO_PORT="${PRETGO_PORT:-5000}"
  FABBOARD_PORT="${FABBOARD_PORT:-5580}"
  FABINVENTORY_PORT="${FABINVENTORY_PORT:-5590}"

  # Choix du demon Docker qui fait deja tourner la suite.
  choisir_demon_suite
  retenir_moteur_docker

  # Docker snap ou apt : ajuste no-new-privileges avant tout demarrage.
  ensure_docker_security_profile

  # Compute container-safe inter-app URLs.
  # All app compose files define host.docker.internal:host-gateway.
  local _srv_host _legacy_fabtrack_url _legacy_pretgo_url _legacy_fabboard_url _legacy_fabinventory_url
  _srv_host="$(hostname)"
  _legacy_fabtrack_url="http://${_srv_host}:${FABTRACK_PORT:-5555}"
  _legacy_pretgo_url="http://${_srv_host}:${PRETGO_PORT:-5000}"
  _legacy_fabboard_url="http://${_srv_host}:${FABBOARD_PORT:-5580}"
  _legacy_fabinventory_url="http://${_srv_host}:${FABINVENTORY_PORT:-5590}"

  # Auto-migrate legacy defaults (hostname-based) to host-gateway URLs.
  if [[ "${FABTRACK_URL:-}" == "$_legacy_fabtrack_url" ]]; then
    FABTRACK_URL=""
  fi
  if [[ "${PRETGO_URL:-}" == "$_legacy_pretgo_url" ]]; then
    PRETGO_URL=""
  fi
  if [[ "${FABBOARD_URL:-}" == "$_legacy_fabboard_url" ]]; then
    FABBOARD_URL=""
  fi
  if [[ "${FABINVENTORY_URL:-}" == "$_legacy_fabinventory_url" ]]; then
    FABINVENTORY_URL=""
  fi

  FABTRACK_URL="${FABTRACK_URL:-http://host.docker.internal:${FABTRACK_PORT:-5555}}"
  PRETGO_URL="${PRETGO_URL:-http://host.docker.internal:${PRETGO_PORT:-5000}}"
  FABBOARD_URL="${FABBOARD_URL:-http://host.docker.internal:${FABBOARD_PORT:-5580}}"
  FABINVENTORY_URL="${FABINVENTORY_URL:-http://host.docker.internal:${FABINVENTORY_PORT:-5590}}"

  # localhost URLs are not reachable from containers; normalize automatically.
  if [[ "$FABTRACK_URL" =~ ^https?://(localhost|127\.0\.0\.1)(:|/|$) ]]; then
    FABTRACK_URL="http://host.docker.internal:${FABTRACK_PORT:-5555}"
  fi
  if [[ "$PRETGO_URL" =~ ^https?://(localhost|127\.0\.0\.1)(:|/|$) ]]; then
    PRETGO_URL="http://host.docker.internal:${PRETGO_PORT:-5000}"
  fi
  if [[ "$FABBOARD_URL" =~ ^https?://(localhost|127\.0\.0\.1)(:|/|$) ]]; then
    FABBOARD_URL="http://host.docker.internal:${FABBOARD_PORT:-5580}"
  fi
  if [[ "$FABINVENTORY_URL" =~ ^https?://(localhost|127\.0\.0\.1)(:|/|$) ]]; then
    FABINVENTORY_URL="http://host.docker.internal:${FABINVENTORY_PORT:-5590}"
  fi

  if [[ -z "$FLASK_SECRET_KEY" ]]; then
    FLASK_SECRET_KEY="$(generate_secret_key)"
    set_env_var "FLASK_SECRET_KEY" "$FLASK_SECRET_KEY"
    echo "Generated FLASK_SECRET_KEY in $ENV_FILE"
  fi

  # Session admin partagée des cinq applications (administration locale).
  # Un seul secret pour le canal : se connecter sur une application ouvre les
  # quatre autres. Vide, chaque application garde son cookie.
  FABSUITE_SESSION_SECRET="${FABSUITE_SESSION_SECRET:-}"
  if [[ -z "$FABSUITE_SESSION_SECRET" ]]; then
    FABSUITE_SESSION_SECRET="$(generate_secret_key)"
    set_env_var "FABSUITE_SESSION_SECRET" "$FABSUITE_SESSION_SECRET"
    echo "Generated FABSUITE_SESSION_SECRET in $ENV_FILE"
  fi
  FABSUITE_SHARED_SESSION_HOURS="${FABSUITE_SHARED_SESSION_HOURS:-24}"
  set_env_var "FABSUITE_SHARED_SESSION_HOURS" "$FABSUITE_SHARED_SESSION_HOURS"
  # Niveau 3 : chaque application a son nom (fabhome.domaine, pretgo.domaine).
  # Le cookie commun doit alors couvrir le domaine, sinon le navigateur ne
  # l'envoie pas d'un nom à l'autre.
  if [[ -z "${FABSUITE_SHARED_SESSION_DOMAIN:-}" ]]; then
    _domaine_partage="${FABSUITE_DOMAINE:-${TLS_DOMAIN:-}}"
    if [[ -n "$_domaine_partage" ]]; then
      FABSUITE_SHARED_SESSION_DOMAIN=".${_domaine_partage#.}"
      set_env_var "FABSUITE_SHARED_SESSION_DOMAIN" "$FABSUITE_SHARED_SESSION_DOMAIN"
    fi
  fi

  ensure_pretgo_token

  # Keep key defaults explicit in env file for readability.
  set_env_var "GIT_REPO_URL" "$GIT_REPO_URL"
  set_env_var "TZ" "$TZ"
  set_env_var "FABHOME_DATA_PATH" "$FABHOME_DATA_PATH"
  set_env_var "FABHOME_ICONS_PATH" "$FABHOME_ICONS_PATH"
  set_env_var "FABTRACK_URL" "$FABTRACK_URL"
  set_env_var "PRETGO_URL" "$PRETGO_URL"
  set_env_var "FABBOARD_URL" "$FABBOARD_URL"
  set_env_var "FABINVENTORY_URL" "$FABINVENTORY_URL"

  if is_placeholder_repo_url "$GIT_REPO_URL"; then
    echo "WARNING: GIT_REPO_URL uses a placeholder owner value."
    echo "Edit $ENV_FILE and set your real GitHub repo URL before install/update."
  fi
}

# Chargement strictement passif pour les commandes de lecture (report,
# snapshots, logs). Contrairement a load_env, cette fonction ne cree pas
# l'env, ne le normalise pas et n'ecrit aucune valeur : un panneau de
# maintenance ne doit jamais modifier le serveur pour l'afficher.
load_env_readonly() {
  if [[ ! -f "$ENV_FILE" ]]; then
    echo "ERROR: env file not found: $ENV_FILE" >&2
    echo "Read-only: fichier non cree. Lance install ou repair-env d'abord." >&2
    exit 1
  fi

  set -a
  # shellcheck disable=SC1090
  source <(sed 's/\r$//' "$ENV_FILE")
  set +a

  GIT_REPO_URL="${GIT_REPO_URL:-${DEFAULT_MONOREPO_URL}}"
  GIT_BRANCH="${GIT_BRANCH:-main}"
  INSTALL_DIR="${INSTALL_DIR:-$HOME/fablab-suite}"
  APPS="${APPS:-FabHome Fabtrack PretGo FabBoard FabInventory}"
  APPS="$(ensure_app_in_list "$APPS" "FabInventory")"
  FABHOME_DATA_PATH="${FABHOME_DATA_PATH:-./data}"
  FABHOME_ICONS_PATH="${FABHOME_ICONS_PATH:-./icons}"
  TZ="${TZ:-Europe/Paris}"
  FABHOME_PORT="${FABHOME_PORT:-3001}"
  FABTRACK_PORT="${FABTRACK_PORT:-5555}"
  PRETGO_PORT="${PRETGO_PORT:-5000}"
  FABBOARD_PORT="${FABBOARD_PORT:-5580}"
  FABINVENTORY_PORT="${FABINVENTORY_PORT:-5590}"

  choisir_demon_suite
}

run_repair_env() {
  create_env_from_example
  load_env
  refuser_canal_beta

  echo "[repair-env] ENV file: $ENV_FILE"
  echo "[repair-env] INSTALL_DIR: $INSTALL_DIR"
  echo "[repair-env] APPS: $APPS"

  if is_placeholder_repo_url "$GIT_REPO_URL"; then
    echo "[repair-env] ERROR: GIT_REPO_URL est encore un placeholder."
    echo "[repair-env] Renseigne GIT_REPO_URL dans $ENV_FILE ou via la GUI (champ URL repo monorepo)."
    exit 1
  else
    echo "[repair-env] OK: GIT_REPO_URL=$GIT_REPO_URL"
  fi

  ensure_trusted_proxies_network || exit 2
  check_fixed_network

  if [[ -d "$INSTALL_DIR" && ! -d "$INSTALL_DIR/.git" ]]; then
    if [[ -n "$(find "$INSTALL_DIR" -mindepth 1 -maxdepth 1 -print -quit 2>/dev/null)" ]]; then
      if has_legacy_suite_layout "$INSTALL_DIR"; then
        local legacy_dir monorepo_dir
        legacy_dir="$INSTALL_DIR"
        monorepo_dir="$HOME/fablab-suite"

        if [[ "$legacy_dir" == "$monorepo_dir" ]]; then
          echo "[repair-env] ERROR: dossier legacy détecté mais INSTALL_DIR pointe déjà vers $monorepo_dir"
          echo "[repair-env] Déplace/renomme l'ancien dossier puis relance repair-env."
          exit 1
        fi

        INSTALL_DIR="$monorepo_dir"
        mkdir -p "$INSTALL_DIR"
        set_env_var "INSTALL_DIR" "$INSTALL_DIR"

        FABHOME_DATA_PATH="${legacy_dir}/FabHome/data"
        FABHOME_ICONS_PATH="${legacy_dir}/FabHome/icons"
        set_env_var "FABHOME_DATA_PATH" "$FABHOME_DATA_PATH"
        set_env_var "FABHOME_ICONS_PATH" "$FABHOME_ICONS_PATH"

        set_env_var "FABTRACK_DATA_PATH" "${legacy_dir}/Fabtrack/docker-data/data"
        set_env_var "FABTRACK_UPLOADS_PATH" "${legacy_dir}/Fabtrack/docker-data/uploads"
        set_env_var "PRETGO_DATA_PATH" "${legacy_dir}/PretGo/docker-data/data"
        set_env_var "PRETGO_UPLOADS_PATH" "${legacy_dir}/PretGo/docker-data/uploads/materiel"
        set_env_var "FABBOARD_DATA_PATH" "${legacy_dir}/FabBoard/docker-data/data"

        echo "[repair-env] MIGRATION: layout legacy détecté dans ${legacy_dir}"
        echo "[repair-env] MIGRATION: INSTALL_DIR basculé vers monorepo ${INSTALL_DIR}"
        echo "[repair-env] MIGRATION: chemins de données conservés vers les dossiers legacy"
        echo "[repair-env] MIGRATION: relance install pour cloner le monorepo et rebuild proprement"
      else
        echo "[repair-env] ERROR: INSTALL_DIR existe mais n'est pas un monorepo git: $INSTALL_DIR"
        echo "[repair-env] Le mode legacy multi-repos n'est plus supporté pour install/update."
        echo "[repair-env] Action recommandée:"
        echo "[repair-env]   1) définir INSTALL_DIR vers un dossier vide (ex: \$HOME/fablab-suite)"
        echo "[repair-env]   2) relancer install (clone monorepo + rebuild complet)"
        echo "[repair-env]   3) conserver les données via les variables *_DATA_PATH si besoin"
        exit 1
      fi
    fi
  fi

  auto_fix_data_paths_from_running_containers
  redemarrer_apres_migration_proxies

  local app
  local -a app_list
  read -r -a app_list <<< "$APPS"
  for app in "${app_list[@]}"; do
    if [[ -f "${INSTALL_DIR}/${app}/docker-compose.yml" ]]; then
      echo "[repair-env] [OK] ${app} trouvé dans ${INSTALL_DIR}/${app}"
    else
      echo "[repair-env] [INFO] ${app} absent localement (normal avant un premier install)."
    fi
  done
}

# Un conteneur deja lance garde l'ancienne valeur de TRUSTED_PROXIES : le
# fichier corrige ne suffit pas. On redemarre les conteneurs qui tournent,
# sans reconstruire ni demarrer une application arretee.
redemarrer_apres_migration_proxies() {
  [[ "${TRUSTED_PROXIES_MIGRE:-0}" == "1" ]] || return 0
  if ! command -v docker >/dev/null 2>&1 || ! docker compose version >/dev/null 2>&1; then
    echo "[repair-env] ACTION: Docker indisponible ici. Apres le demarrage du serveur, lance ./fabsuite-ubuntu.sh update"
    echo "[repair-env]         pour redemarrer les conteneurs avec TRUSTED_PROXIES=${TRUSTED_PROXIES_DEFAULT}."
    return 0
  fi

  local app service
  local -a app_list
  read -r -a app_list <<< "$APPS"
  for app in "${app_list[@]}"; do
    service="$(service_name_for_app "$app")"
    if docker ps --format '{{.Names}}' 2>/dev/null | grep -qx "$service"; then
      echo "[repair-env] redemarrage de ${app} pour appliquer TRUSTED_PROXIES..."
      with_repo "$app" up -d >/dev/null 2>&1 \
        || echo "[repair-env] ATTENTION: ${app} n'a pas redemarre. Lance ./fabsuite-ubuntu.sh update."
    fi
  done
  return 0
}

auto_fix_data_paths_from_running_containers() {
  # Best effort: if docker is unavailable, keep repair-env usable before prepare-host.
  if ! command -v docker >/dev/null 2>&1; then
    echo "[repair-env] [INFO] Docker absent: auto-fix des DATA_PATH ignore."
    return 0
  fi
  if ! docker compose version >/dev/null 2>&1; then
    echo "[repair-env] [INFO] docker compose indisponible: auto-fix des DATA_PATH ignore."
    return 0
  fi

  local -a specs
  specs=(
    "FabHome|fabhome|core-data|/app/data|FABHOME_DATA_PATH|./data"
    "FabHome|fabhome|icons|/app/static/icons|FABHOME_ICONS_PATH|./icons"
    "Fabtrack|fabtrack|core-data|/app/data|FABTRACK_DATA_PATH|./docker-data/data"
    "PretGo|pretgo|core-data|/app/data|PRETGO_DATA_PATH|./docker-data/data"
    "FabBoard|fabboard|core-data|/app/data|FABBOARD_DATA_PATH|./docker-data/data"
    "FabInventory|fabinventory|core-data|/data|FABINVENTORY_DATA_PATH|./docker-data/data"
    "FabSuite|fabtrack|comptoir|/app/comptoir|FABSUITE_COMPTOIR_PATH|./comptoir"
  )

  local changed=0
  local spec app container label dest var_name default_rel raw_path expected current current_norm cur_state next_state

  for spec in "${specs[@]}"; do
    IFS='|' read -r app container label dest var_name default_rel <<< "$spec"

    raw_path="${!var_name:-$default_rel}"
    if [[ "$app" == "FabSuite" ]]; then
      expected="$(resolve_comptoir_source_path "$raw_path")"
    else
      expected="$(resolve_bind_source_path "$app" "$raw_path")"
    fi
    current="$(container_bind_source_for_dest "$container" "$dest")"

    if [[ -z "$current" ]]; then
      continue
    fi

    if command -v readlink >/dev/null 2>&1; then
      current_norm="$(readlink -m "$current")"
    else
      current_norm="$current"
    fi

    if [[ "$current_norm" == "$expected" ]]; then
      continue
    fi

    cur_state="$(path_state_label "$current_norm")"
    next_state="$(path_state_label "$expected")"

    # Auto-fix only when currently mounted path clearly contains data and
    # configured next path does not. This prevents accidental data detachment.
    if [[ "$cur_state" == "has-data" && "$next_state" != "has-data" ]]; then
      set_env_var "$var_name" "$current_norm"
      printf -v "$var_name" '%s' "$current_norm"
      changed=$((changed + 1))
      echo "[repair-env] AUTO-FIX ${var_name}: ${raw_path} -> ${current_norm} (preserve ${app} ${label})"
    fi
  done

  if (( changed > 0 )); then
    echo "[repair-env] AUTO-FIX: ${changed} variable(s) DATA_PATH ajustee(s) pour eviter un decrochage de donnees."
  else
    echo "[repair-env] AUTO-FIX: aucun changement necessaire."
  fi
}

run_check_data_safety() {
  require_docker_compose
  require_cmd python3

  echo "===== Data safety precheck ====="

  local -a specs
  specs=(
    "FabHome|fabhome|core-data|/app/data|FABHOME_DATA_PATH|./data"
    "FabHome|fabhome|icons|/app/static/icons|FABHOME_ICONS_PATH|./icons"
    "Fabtrack|fabtrack|core-data|/app/data|FABTRACK_DATA_PATH|./docker-data/data"
    "PretGo|pretgo|core-data|/app/data|PRETGO_DATA_PATH|./docker-data/data"
    "FabBoard|fabboard|core-data|/app/data|FABBOARD_DATA_PATH|./docker-data/data"
    "FabInventory|fabinventory|core-data|/data|FABINVENTORY_DATA_PATH|./docker-data/data"
    "FabSuite|fabtrack|comptoir|/app/comptoir|FABSUITE_COMPTOIR_PATH|./comptoir"
  )

  local risk_count=0
  local spec app container label dest var_name default_rel raw_path expected current current_norm cur_state next_state

  for spec in "${specs[@]}"; do
    IFS='|' read -r app container label dest var_name default_rel <<< "$spec"

    raw_path="${!var_name:-$default_rel}"

    if [[ "$app" == "FabSuite" ]]; then
      expected="$(resolve_comptoir_source_path "$raw_path")"
    else
      expected="$(resolve_bind_source_path "$app" "$raw_path")"
    fi
    current="$(container_bind_source_for_dest "$container" "$dest")"

    if [[ -n "$current" ]]; then
      if command -v readlink >/dev/null 2>&1; then
        current_norm="$(readlink -m "$current")"
      else
        current_norm="$current"
      fi

      if [[ "$current_norm" == "$expected" ]]; then
        echo "[OK] ${app} ${label}: path stable (${expected})"
      else
        cur_state="$(path_state_label "$current_norm")"
        next_state="$(path_state_label "$expected")"
        if [[ "$cur_state" == "has-data" && "$next_state" != "has-data" ]]; then
          echo "[RISK] ${app} ${label}: path actuel='${current_norm}' -> prochain='${expected}' (actuel:${cur_state}, prochain:${next_state})"
          risk_count=$((risk_count + 1))
        elif [[ "$cur_state" != "has-data" && "$next_state" == "has-data" ]]; then
          echo "[INFO] ${app} ${label}: path actuel='${current_norm}' -> prochain='${expected}' (actuel:${cur_state}, prochain:${next_state}, bascule vers un chemin avec donnees)"
        else
          echo "[WARN] ${app} ${label}: path actuel='${current_norm}' -> prochain='${expected}' (actuel:${cur_state}, prochain:${next_state})"
        fi
      fi
    else
      if path_has_data "$expected"; then
        echo "[OK] ${app} ${label}: conteneur absent, chemin attendu contient déjà des données (${expected})"
      elif [[ -e "$expected" ]]; then
        echo "[INFO] ${app} ${label}: conteneur absent, chemin attendu existe mais est vide (${expected})"
      else
        echo "[INFO] ${app} ${label}: conteneur absent, chemin attendu non trouvé (${expected})"
      fi
    fi
  done

  echo ""
  if (( risk_count > 0 )); then
    echo "[ALERT] RISK_COUNT=${risk_count}"
    echo "[ALERT] Risque détecté: une ou plusieurs apps vont utiliser un chemin data différent du chemin actuel."
    echo "[ALERT] Vérifie INSTALL_DIR et les variables *_DATA_PATH avant install/update."
    return 2
  fi

  echo "[SAFE] AUCUN_ECRASEMENT_DETECTE"
  return 0
}

resolve_suite_backup_module() {
  if [[ -f "${INSTALL_DIR}/suite_backup.py" ]]; then
    printf '%s' "${INSTALL_DIR}/suite_backup.py"
  elif [[ -f "${SCRIPT_DIR}/suite_backup.py" ]]; then
    printf '%s' "${SCRIPT_DIR}/suite_backup.py"
  fi
}

backup_marker_failed() {
  local root="$1"
  local code="$2"
  local detail="${3:-snapshot}"
  local marker="${root}/backup-failed"
  if mkdir -p "$root" 2>/dev/null &&
     printf 'ECHEC %s code %s - %s\n' "$(date -Is)" "$code" "$detail" >"$marker" 2>/dev/null; then
    echo "[backup] echec marque: $marker"
  else
    echo "[backup] ATTENTION: impossible d'ecrire le marqueur d'echec ${marker}."
  fi
}

backup_marker_clear() {
  rm -f "${1}/backup-failed" 2>/dev/null || true
}

# Le dossier annonce par FABSUITE_BACKUP_DIR doit exister, sinon aucune
# sauvegarde n'est possible. Il est cree ici et la reussite est dite ; un
# echec donne la variable et le dossier parent a verifier.
ensure_backup_dir() {
  local root="${FABSUITE_BACKUP_DIR:-$HOME/backup-fabsuite}"
  local erreur=""
  if ! mkdir -p "$root" 2>/dev/null; then
    erreur="$(mkdir -p "$root" 2>&1 | tail -n 1)"
    [[ -n "$erreur" ]] || erreur="creation impossible"
  elif [[ ! -w "$root" ]]; then
    erreur="Permission denied"
  fi
  if [[ -n "$erreur" ]]; then
    echo "[backup] ECHEC: destination non inscriptible: ${root} (${erreur})" >&2
    echo "[backup] Verifie FABSUITE_BACKUP_DIR dans ${ENV_FILE:-fabsuite-ubuntu.env} et les droits du dossier parent." >&2
    return 2
  fi
  echo "[backup] dossier pret: ${root}"
  return 0
}

# Le registre des postes de comptoir doit exister avant le premier `docker
# compose up` : Docker creerait le dossier en root et l'operateur ne pourrait
# plus y ecrire. Il appartient a l'operateur, en 0700 : le fichier porte les
# secrets des postes, et chaque conteneur en tient une copie privee (voir
# comptoir_admin.py et les points d'entree Fabtrack / PretGo).
ensure_comptoir_dir() {
  local dossier
  dossier="$(resolve_comptoir_source_path)"
  if ! mkdir -p "$dossier" 2>/dev/null; then
    echo "[comptoir] ATTENTION: dossier non creable: ${dossier}" >&2
    return 1
  fi
  chmod 700 "$dossier" 2>/dev/null || true
  if [[ ! -w "$dossier" ]]; then
    echo "[comptoir] ATTENTION: dossier non inscriptible par $(id -un): ${dossier}" >&2
    echo "[comptoir] ACTION: sudo chown $(id -un) ${dossier}" >&2
    return 1
  fi
  return 0
}

# Ping Healthchecks optionnel pour la tache de sauvegarde planifiee.
# L'URL vient de l'environnement (aucune adresse en dur) ; un ping en echec
# ne change jamais le code de sortie du backup.
healthchecks_backup_ping() {
  local url="${FABSUITE_HEALTHCHECKS_BACKUP_URL:-}" suffixe="${1:-}"
  [[ -n "$url" ]] || return 0
  command -v curl >/dev/null 2>&1 || return 0
  curl -fsS -m 10 --retry 3 -o /dev/null "${url}${suffixe}" >/dev/null 2>&1 || true
}

OUTILS_BACKUP_STAGING=""
OUTILS_BACKUP_SOURCES=()

outils_backup_desarmer_pieges() {
  trap - EXIT INT TERM HUP
}

nettoyer_outils_backup() {
  if [[ -n "${OUTILS_BACKUP_STAGING:-}" && -d "${OUTILS_BACKUP_STAGING}" ]]; then
    rm -rf "${OUTILS_BACKUP_STAGING}" || true
  fi
  OUTILS_BACKUP_STAGING=""
  OUTILS_BACKUP_SOURCES=()
  outils_backup_desarmer_pieges
}

outils_backup_armer_pieges() {
  trap 'nettoyer_outils_backup' EXIT
  trap 'nettoyer_outils_backup; exit 130' INT
  trap 'nettoyer_outils_backup; exit 143' TERM
  trap 'nettoyer_outils_backup; exit 129' HUP
}

outils_backup_conteneur_present() {
  local nom="$1"
  command -v docker >/dev/null 2>&1 || return 1
  docker ps -a --format '{{.Names}}' 2>/dev/null | grep -qx "$nom"
}

outils_backup_conteneur_actif() {
  local nom="$1" etat=""
  command -v docker >/dev/null 2>&1 || return 1
  etat="$(docker inspect --format '{{.State.Running}}' "$nom" 2>/dev/null || true)"
  [[ "$etat" == "true" ]]
}

# Prepare la sauvegarde des donnees des outils de diagnostic : PostgreSQL
# GlitchTip (dump dans un dossier temporaire), SQLite Healthchecks (chemin
# hote) et volumes Beszel (copie des conteneurs). Le staging reste en 0700 et
# est supprime apres le snapshot, qu'il reussisse ou non.
outils_backup_preparer() {
  OUTILS_BACKUP_STAGING=""
  OUTILS_BACKUP_SOURCES=()
  local hc_data=""
  local glitchtip_present=0 beszel_present=0 agent_present=0
  hc_data="${FABSUITE_HEALTHCHECKS_DIR:-$HOME/healthchecks}/data"
  if [[ -d "$hc_data" ]]; then
    OUTILS_BACKUP_SOURCES+=(--source "Healthchecks|data|${hc_data}|healthchecks|/data")
  fi
  if outils_backup_conteneur_present "glitchtip-postgres" && outils_backup_conteneur_actif "glitchtip-postgres"; then
    glitchtip_present=1
  elif outils_backup_conteneur_present "glitchtip-postgres"; then
    echo "[backup] ERROR: conteneur glitchtip-postgres arrete; donnees GlitchTip non sauvegardees, snapshot annule (demarrer GlitchTip puis relancer)."
    return 2
  fi
  if outils_backup_conteneur_present "beszel"; then beszel_present=1; fi
  if outils_backup_conteneur_present "beszel-agent"; then agent_present=1; fi
  if [[ "$glitchtip_present" == 1 || "$beszel_present" == 1 || "$agent_present" == 1 ]]; then
    if ! OUTILS_BACKUP_STAGING="$(mktemp -d "${TMPDIR:-/tmp}/fabsuite-outils-backup-XXXXXX")"; then
      echo "[backup] ERROR: dossier temporaire de sauvegarde des outils impossible."
      return 2
    fi
    outils_backup_armer_pieges
    chmod 700 "$OUTILS_BACKUP_STAGING" 2>/dev/null || true
  fi
  if [[ "$glitchtip_present" == 1 ]]; then
    mkdir -p "${OUTILS_BACKUP_STAGING}/glitchtip"
    if ! docker exec glitchtip-postgres pg_dump -U "${FABSUITE_GLITCHTIP_DB_USER:-glitchtip}" -d "${FABSUITE_GLITCHTIP_DB_NAME:-glitchtip}" >"${OUTILS_BACKUP_STAGING}/glitchtip/glitchtip.sql" 2>/dev/null || [[ ! -s "${OUTILS_BACKUP_STAGING}/glitchtip/glitchtip.sql" ]]; then
      echo "[backup] ERROR: dump PostgreSQL GlitchTip impossible; snapshot annule."
      nettoyer_outils_backup
      return 2
    fi
    OUTILS_BACKUP_SOURCES+=(--source "GlitchTip|postgres|${OUTILS_BACKUP_STAGING}/glitchtip")
  fi
  if [[ "$beszel_present" == 1 ]]; then
    mkdir -p "${OUTILS_BACKUP_STAGING}/beszel-data"
    if ! docker cp "beszel:/beszel_data/." "${OUTILS_BACKUP_STAGING}/beszel-data/" >/dev/null 2>&1; then
      echo "[backup] ERROR: copie du volume Beszel data impossible; snapshot annule."
      nettoyer_outils_backup
      return 2
    fi
    OUTILS_BACKUP_SOURCES+=(--source "Beszel|data|${OUTILS_BACKUP_STAGING}/beszel-data")
  fi
  if [[ "$agent_present" == 1 ]]; then
    mkdir -p "${OUTILS_BACKUP_STAGING}/beszel-agent-data"
    if ! docker cp "beszel-agent:/var/lib/beszel-agent/." "${OUTILS_BACKUP_STAGING}/beszel-agent-data/" >/dev/null 2>&1; then
      echo "[backup] ERROR: copie du volume Beszel agent-data impossible; snapshot annule."
      nettoyer_outils_backup
      return 2
    fi
    OUTILS_BACKUP_SOURCES+=(--source "Beszel|agent-data|${OUTILS_BACKUP_STAGING}/beszel-agent-data")
  fi
  return 0
}

run_suite_backup() {
  require_cmd python3

  echo "===== Suite backup snapshot ====="
  local backup_root="${FABSUITE_BACKUP_DIR:-$HOME/backup-fabsuite}"

  if ! ensure_backup_dir; then
    backup_marker_failed "$backup_root" 2 "dossier de sauvegarde"
    return 2
  fi

  # Meme garde-fou que install/update : on ne fige pas des chemins qui vont
  # changer au prochain deploiement.
  if ! run_check_data_safety; then
    echo "[backup] ERROR: precheck data safety a detecte un risque; snapshot annule."
    backup_marker_failed "$backup_root" 2 "precheck data safety"
    return 2
  fi

  local backup_module
  backup_module="$(resolve_suite_backup_module)"
  if [[ -z "$backup_module" ]]; then
    echo "[backup] ERROR: suite_backup.py introuvable (${INSTALL_DIR} ou ${SCRIPT_DIR})."
    echo "[backup] Lance './fabsuite-ubuntu.sh update' pour recuperer le monorepo courant."
    backup_marker_failed "$backup_root" 2 "suite_backup.py introuvable"
    return 2
  fi
  # Chaque source porte aussi son conteneur et le chemin monte dans ce
  # conteneur : si les fichiers app:app 0600 sont illisibles par l'operateur,
  # suite_backup.py les relit via `docker exec --user 0:0` (identite
  # privilegiee du conteneur, lecture seule), sans chmod, sans chown, sans
  # sudo et sans elargir les permissions sur l'hote.
  local -a specs
  specs=(
    "FabHome|data|${FABHOME_DATA_PATH:-./data}|fabhome|/app/data"
    "FabHome|icons|${FABHOME_ICONS_PATH:-./icons}|fabhome|/app/static/icons"
    "Fabtrack|data|${FABTRACK_DATA_PATH:-./docker-data/data}|fabtrack|/app/data"
    "Fabtrack|uploads|${FABTRACK_UPLOADS_PATH:-./docker-data/uploads}|fabtrack|/app/static/uploads"
    "PretGo|data|${PRETGO_DATA_PATH:-./docker-data/data}|pretgo|/app/data"
    "PretGo|uploads|${PRETGO_UPLOADS_PATH:-./docker-data/uploads/materiel}|pretgo|/app/static/uploads/materiel"
    "FabBoard|data|${FABBOARD_DATA_PATH:-./docker-data/data}|fabboard|/app/data"
    "FabBoard|uploads|${FABBOARD_UPLOADS_PATH:-./docker-data/uploads}|fabboard|/app/static/uploads"
    "FabInventory|data|${FABINVENTORY_DATA_PATH:-./docker-data/data}|fabinventory|/data"
    "FabSuite|comptoir|${FABSUITE_COMPTOIR_PATH:-./comptoir}|fabtrack|/app/comptoir"
  )

  # Meme resolution que check-data-safety : un chemin relatif part de
  # INSTALL_DIR/<App>, un chemin absolu est conserve.
  local -a args=()
  local spec app role raw container container_path path
  for spec in "${specs[@]}"; do
    IFS='|' read -r app role raw container container_path <<< "$spec"
    if [[ "$app" == "FabSuite" ]]; then
      path="$(resolve_comptoir_source_path "$raw")"
    else
      path="$(resolve_bind_source_path "$app" "$raw")"
    fi
    args+=(--source "${app}|${role}|${path}|${container}|${container_path}")
  done

  # Keycloak : dump PostgreSQL + export du realm avant le snapshot, pour que
  # la sauvegarde contienne la base et le realm (pas seulement les volumes).
  run_keycloak_backup_export "$backup_module"
  local keycloak_path="${FABSUITE_KEYCLOAK_DIR:-$(keycloak_install_dir)/keycloak}"
  args+=(--source "FabSuite|keycloak|${keycloak_path}|keycloak|/opt/keycloak/data")

  # Outils de diagnostic : GlitchTip (PostgreSQL), Healthchecks (SQLite) et
  # volumes Beszel. Un outil absent est ignore ; un outil present dont la
  # sauvegarde echoue annule le snapshot avec un message explicite.
  local outils_code=0
  if outils_backup_preparer; then
    outils_code=0
  else
    outils_code=$?
  fi
  if [[ "$outils_code" -ne 0 ]]; then
    nettoyer_outils_backup
    backup_marker_failed "$backup_root" "$outils_code" "sauvegarde outils"
    return "$outils_code"
  fi
  if ((${#OUTILS_BACKUP_SOURCES[@]})); then
    args+=("${OUTILS_BACKUP_SOURCES[@]}")
  fi

  echo "[backup] destination: ${backup_root}"
  local code=0
  python3 "$backup_module" snapshot --dest "$backup_root" "${args[@]}" || code=$?
  nettoyer_outils_backup
  if [[ "$code" -ne 0 ]]; then
    backup_marker_failed "$backup_root" "$code" "snapshot invalide"
    return "$code"
  fi

  # Copie hors-site facultative : le snapshot local est deja valide, un echec
  # de la copie (disque absent, plein) est signale sans invalider le backup.
  # FABSUITE_BACKUP_SKIP_COPY=1 la retire du chemin : update s'en sert pour que
  # la mise a jour ne depende jamais d'un disque hors-site.
  if [[ "${FABSUITE_BACKUP_SKIP_COPY:-0}" == "1" ]]; then
    if [[ -n "${FABSUITE_BACKUP_COPY_DIR:-}" ]]; then
      echo "[copy] Copie hors-site ignoree pour cette operation (snapshot local valide)."
    fi
  elif [[ -n "${FABSUITE_BACKUP_COPY_DIR:-}" ]]; then
    echo "[copy] copie hors-site vers ${FABSUITE_BACKUP_COPY_DIR}"
    if ! run_suite_copy_offsite; then
      echo "[copy] ATTENTION: snapshot local valide, copie hors-site en echec."
    fi
  fi
  backup_marker_clear "$backup_root"
  return 0
}

run_suite_restore() {
  require_cmd python3
  echo "===== Suite restore snapshot ====="

  if [[ -z "$RESTORE_SNAPSHOT" ]]; then
    echo "[restore] ERROR: --snapshot <dossier> requis."
    echo "[restore] Exemple: ./fabsuite-ubuntu.sh restore --snapshot ~/backup-fabsuite/suite-2026-11-19-120000"
    return 2
  fi

  local backup_module
  backup_module="$(resolve_suite_backup_module)"
  if [[ -z "$backup_module" ]]; then
    echo "[restore] ERROR: suite_backup.py introuvable (${INSTALL_DIR} ou ${SCRIPT_DIR})."
    echo "[restore] Lance './fabsuite-ubuntu.sh update' pour recuperer le monorepo courant."
    return 2
  fi

  # Par defaut, restauration dans un dossier de staging : l'operateur verifie
  # puis copie vers les chemins de donnees, applicatifs arretes.
  local destination="$RESTORE_DEST"
  if [[ -z "$destination" ]]; then
    destination="${FABSUITE_RESTORE_DIR:-$HOME/restore-fabsuite}/$(basename "${RESTORE_SNAPSHOT%/}")"
  fi

  echo "[restore] snapshot: ${RESTORE_SNAPSHOT}"
  echo "[restore] destination: ${destination}"

  local -a args=(--snapshot "$RESTORE_SNAPSHOT" --dest "$destination")
  if [[ ${#RESTORE_SOURCES[@]} -gt 0 ]]; then
    local source
    for source in "${RESTORE_SOURCES[@]}"; do
      args+=(--source "$source")
    done
    echo "[restore] volumes demandes: ${RESTORE_SOURCES[*]}"
  fi
  python3 "$backup_module" restore "${args[@]}"
}

run_suite_list_snapshots() {
  require_cmd python3

  local backup_module
  backup_module="$(resolve_suite_backup_module)"
  if [[ -z "$backup_module" ]]; then
    echo "[snapshots] ERROR: suite_backup.py introuvable (${INSTALL_DIR} ou ${SCRIPT_DIR})." >&2
    return 2
  fi

  # Meme garde-fou que `volumes` : un module sans commande `list` doit
  # produire une invite a mettre a jour, pas une erreur argparse. Le GUI
  # reconnait ce marqueur.
  if ! grep -q '^def lister_snapshots' "$backup_module"; then
    echo "[snapshots] MISE A JOUR REQUISE: ${backup_module} ne connait pas la commande list (version ancienne)." >&2
    echo "[snapshots] Lance './fabsuite-ubuntu.sh update' puis rouvre le modal de restauration." >&2
    return 2
  fi

  local backup_root="${FABSUITE_BACKUP_DIR:-$HOME/backup-fabsuite}"
  python3 "$backup_module" list --dest "$backup_root"
}

run_suite_list_volumes() {
  require_cmd python3

  if [[ -z "$RESTORE_SNAPSHOT" ]]; then
    echo "[volumes] ERROR: --snapshot <dossier> requis." >&2
    return 2
  fi

  local backup_module
  backup_module="$(resolve_suite_backup_module)"
  if [[ -z "$backup_module" ]]; then
    echo "[volumes] ERROR: suite_backup.py introuvable (${INSTALL_DIR} ou ${SCRIPT_DIR})." >&2
    return 2
  fi

  # Un module installe avant la restauration ciblee n'a pas la commande
  # `volumes` : le signaler explicitement plutot que de laisser argparse
  # echouer avec un message technique. Le GUI reconnait ce marqueur.
  if ! grep -q '^def lister_volumes' "$backup_module"; then
    echo "[volumes] MISE A JOUR REQUISE: ${backup_module} ne connait pas la commande volumes (version ancienne)." >&2
    echo "[volumes] Lance './fabsuite-ubuntu.sh update' puis rouvre le modal de restauration." >&2
    return 2
  fi

  python3 "$backup_module" volumes --snapshot "$RESTORE_SNAPSHOT"
}

run_suite_verify() {
  require_cmd python3

  local backup_module
  backup_module="$(resolve_suite_backup_module)"
  if [[ -z "$backup_module" ]]; then
    echo "[verify] ERROR: suite_backup.py introuvable (${INSTALL_DIR} ou ${SCRIPT_DIR})." >&2
    return 2
  fi

  # Meme garde-fou que `volumes`/`snapshots` : un module ancien doit inviter a
  # mettre a jour plutot que laisser argparse echouer.
  if ! grep -q '^def verifier_snapshot' "$backup_module"; then
    echo "[verify] MISE A JOUR REQUISE: ${backup_module} ne connait pas la commande verify (version ancienne)." >&2
    echo "[verify] Lance './fabsuite-ubuntu.sh update' puis relance la verification." >&2
    return 2
  fi

  local -a args=()
  local racine=""
  if [[ -n "$RESTORE_SNAPSHOT" ]]; then
    args+=(--snapshot "$RESTORE_SNAPSHOT")
  fi
  if [[ "$VERIFY_ALL" == "1" ]]; then
    racine="${RESTORE_DEST:-${FABSUITE_BACKUP_DIR:-$HOME/backup-fabsuite}}"
    args+=(--dest "$racine" --all)
  fi
  if [[ ${#args[@]} -eq 0 ]]; then
    echo "[verify] ERROR: --snapshot <dossier> ou --all requis." >&2
    echo "[verify] Exemple: ./fabsuite-ubuntu.sh verify --snapshot ~/backup-fabsuite/suite-2026-11-19-120000" >&2
    return 2
  fi

  local code=0 resultat=""
  resultat="$(python3 "$backup_module" verify "${args[@]}" 2>&1)" || code=$?
  printf '%s\n' "$resultat"

  if [[ "$VERIFY_ALL" == "1" ]]; then
    local marker="${racine}/verify-degrade"
    local bilan
    bilan="$(printf '%s\n' "$resultat" | sed -n 's/^\[verify\] bilan: //p' | tail -n 1)"
    if [[ "$code" -eq 0 ]]; then
      # Preuve de sante complete : le marqueur ne doit plus rester jaune.
      if [[ ! -L "$marker" ]]; then
        rm -f -- "$marker"
      fi
    elif [[ "$code" -eq 3 && ! -L "$marker" ]]; then
      mkdir -p "$(dirname "$marker")" 2>/dev/null || true
      printf 'DEGRADE %s - %s\n' "$(date -Is)" "${bilan:-snapshots degrades}" >"$marker" 2>/dev/null || true
    fi

    # Le bilan manuel est date separement du dernier passage du minuteur.
    if [[ "$VERIFY_MANUAL" == "1" ]]; then
      local etat="impossible"
      [[ "$code" -eq 0 ]] && etat="ok"
      [[ "$code" -eq 3 ]] && etat="degrade"
      local state="${racine}/verify-manual.state"
      if [[ ! -L "$state" ]]; then
        mkdir -p "$racine" 2>/dev/null || true
        {
          printf 'date=%s\n' "$(date -Is)"
          printf 'result=%s\n' "$etat"
          printf 'code=%s\n' "$code"
          printf 'bilan=%s\n' "${bilan:-code $code}"
        } >"${state}.tmp" 2>/dev/null && mv -f -- "${state}.tmp" "$state" 2>/dev/null || true
      fi
    fi
  fi

  return "$code"
}

run_suite_quarantine() {
  require_cmd python3

  local backup_module
  backup_module="$(resolve_suite_backup_module)"
  if [[ -z "$backup_module" ]]; then
    echo "[quarantine] ERROR: suite_backup.py introuvable (${INSTALL_DIR} ou ${SCRIPT_DIR})." >&2
    return 2
  fi
  if ! grep -q '^def deplacer_snapshots_invalides' "$backup_module"; then
    echo "[quarantine] MISE A JOUR REQUISE: ${backup_module} ne connait pas la commande quarantine (version ancienne)." >&2
    echo "[quarantine] Lance './fabsuite-ubuntu.sh update' puis relance l'action." >&2
    return 2
  fi

  local backup_root="${RESTORE_DEST:-${FABSUITE_BACKUP_DIR:-$HOME/backup-fabsuite}}"
  local -a args=(--dest "$backup_root")
  if [[ "$QUARANTINE_INVENTORY" == "1" ]]; then
    args+=(--inventory)
  elif [[ "$CLEANUP_CONFIRM" == "1" ]]; then
    args+=(--confirm)
    local nom
    for nom in "${QUARANTINE_NAMES[@]}"; do
      [[ -n "$nom" ]] && args+=(--name "$nom")
    done
  else
    echo "[quarantine] ERROR: --inventory ou --confirm requis." >&2
    return 2
  fi
  python3 "$backup_module" quarantine "${args[@]}"
}

run_suite_copy_offsite() {
  require_cmd python3

  echo "===== Suite copy offsite ====="

  local backup_module
  backup_module="$(resolve_suite_backup_module)"
  if [[ -z "$backup_module" ]]; then
    echo "[copy] ERROR: suite_backup.py introuvable (${INSTALL_DIR} ou ${SCRIPT_DIR})." >&2
    return 2
  fi

  # Un module installe avant cette commande doit inviter a mettre a jour plutot
  # que laisser argparse echouer avec un message technique.
  if ! grep -q '^def copier_snapshot' "$backup_module"; then
    echo "[copy] MISE A JOUR REQUISE: ${backup_module} ne connait pas la commande copy (version ancienne)." >&2
    echo "[copy] Lance './fabsuite-ubuntu.sh update' puis relance la copie." >&2
    return 2
  fi

  local backup_root="${FABSUITE_BACKUP_DIR:-$HOME/backup-fabsuite}"
  local target="${RESTORE_DEST:-${FABSUITE_BACKUP_COPY_DIR:-}}"
  if [[ -z "$target" ]]; then
    echo "[copy] ERROR: aucune cible hors-site (--dest ou FABSUITE_BACKUP_COPY_DIR)." >&2
    echo "[copy] Exemple: ./fabsuite-ubuntu.sh copy-offsite --dest /media/sauvegardes" >&2
    return 2
  fi

  local -a args=(--dest "$backup_root" --target "$target")
  if [[ -n "$RESTORE_SNAPSHOT" ]]; then
    args+=(--snapshot "$RESTORE_SNAPSHOT")
  fi

  echo "[copy] source: ${backup_root}"
  echo "[copy] cible: ${target}"
  python3 "$backup_module" copy "${args[@]}"
}

run_suite_drill() {
  require_cmd python3

  echo "===== Suite restore drill ====="

  local backup_module
  backup_module="$(resolve_suite_backup_module)"
  if [[ -z "$backup_module" ]]; then
    echo "[drill] ERROR: suite_backup.py introuvable (${INSTALL_DIR} ou ${SCRIPT_DIR})." >&2
    return 2
  fi

  if ! grep -q '^def drill_snapshot' "$backup_module"; then
    echo "[drill] MISE A JOUR REQUISE: ${backup_module} ne connait pas la commande drill (version ancienne)." >&2
    echo "[drill] Lance './fabsuite-ubuntu.sh update' puis relance l'exercice." >&2
    return 2
  fi

  # Le GUI affiche les volumes restaures et le nombre de bases controlees :
  # un module qui ne les imprime pas est remplace avant la relance.
  if ! grep -q '^DRILL_DETAIL_VERSION = 1' "$backup_module"; then
    echo "[drill] MISE A JOUR REQUISE: ${backup_module} ne fournit pas le detail du test de restauration (version ancienne)." >&2
    echo "[drill] Lance './fabsuite-ubuntu.sh update' puis relance l'exercice." >&2
    return 2
  fi

  local backup_root="${FABSUITE_BACKUP_DIR:-$HOME/backup-fabsuite}"
  local -a args=(--dest "$backup_root")
  if [[ -n "$RESTORE_SNAPSHOT" ]]; then
    args+=(--snapshot "$RESTORE_SNAPSHOT")
  fi
  # --dest designe ici le dossier parent du staging d'essai (jamais un
  # dossier de donnees : le staging est cree puis supprime).
  if [[ -n "$RESTORE_DEST" ]]; then
    args+=(--workdir "$RESTORE_DEST")
  fi

  echo "[drill] racine: ${backup_root}"
  python3 "$backup_module" drill "${args[@]}"
}

run_suite_report() {
  require_cmd python3

  echo "===== Suite backup report ====="

  local backup_module
  backup_module="$(resolve_suite_backup_module)"
  if [[ -z "$backup_module" ]]; then
    echo "[report] ERROR: suite_backup.py introuvable (${INSTALL_DIR} ou ${SCRIPT_DIR})." >&2
    return 2
  fi

  if ! grep -q '^def rapport_sauvegardes' "$backup_module"; then
    echo "[report] MISE A JOUR REQUISE: ${backup_module} ne connait pas la commande report (version ancienne)." >&2
    echo "[report] Lance './fabsuite-ubuntu.sh update' puis relance le rapport." >&2
    return 2
  fi

  local backup_root="${RESTORE_DEST:-${FABSUITE_BACKUP_DIR:-$HOME/backup-fabsuite}}"
  local target="${COPY_TARGET:-${FABSUITE_BACKUP_COPY_DIR:-}}"
  local -a args=(--dest "$backup_root")
  if [[ -n "$target" ]]; then
    args+=(--target "$target")
  fi
  if [[ -n "$MAX_AGE_DAYS" ]]; then
    args+=(--max-age-days "$MAX_AGE_DAYS")
  fi

  echo "[report] racine: ${backup_root}"
  python3 "$backup_module" report "${args[@]}"
}

run_suite_stale() {
  require_cmd python3

  echo "===== Suite backup staleness ====="

  local backup_module
  backup_module="$(resolve_suite_backup_module)"
  if [[ -z "$backup_module" ]]; then
    echo "[stale] ERROR: suite_backup.py introuvable (${INSTALL_DIR} ou ${SCRIPT_DIR})." >&2
    return 2
  fi

  if ! grep -q '^def marqueur_sauvegarde_perimee' "$backup_module"; then
    echo "[stale] MISE A JOUR REQUISE: ${backup_module} ne connait pas la commande stale (version ancienne)." >&2
    echo "[stale] Lance './fabsuite-ubuntu.sh update' puis relance le controle." >&2
    return 2
  fi

  local backup_root="${RESTORE_DEST:-${FABSUITE_BACKUP_DIR:-$HOME/backup-fabsuite}}"
  local -a args=(--dest "$backup_root")
  if [[ -n "$MAX_AGE_DAYS" ]]; then
    args+=(--max-age-days "$MAX_AGE_DAYS")
  fi

  python3 "$backup_module" stale "${args[@]}"
}

systemd_unit_dir() {
  # Dossier des unites systemd, surchargeable pour une installation non-root ou
  # des tests : l'installation et la lecture d'etat doivent viser le meme
  # dossier, sinon `*-timer-status` ne voit jamais le timer installe.
  local dossier="${FABSUITE_SYSTEMD_UNIT_DIR:-/etc/systemd/system}"
  # Un chemin relatif installerait les unites ailleurs que dans le dossier lu
  # par systemd (et par `*-timer-status`) : refus explicite.
  if [[ "$dossier" != /* ]]; then
    echo "[systemd] ERROR: FABSUITE_SYSTEMD_UNIT_DIR doit etre un chemin absolu (recu: ${dossier})." >&2
    return 2
  fi
  printf '%s\n' "${dossier%/}"
}

print_systemd_timer_status() {
  local nom="$1"
  local prefix="$2"
  local dossier timer_unit
  dossier="$(systemd_unit_dir)" || return 2
  timer_unit="${dossier}/${nom}.timer"

  if [[ ! -f "$timer_unit" ]]; then
    echo "${prefix} installed=0"
    echo "${prefix} hint=Timer non installe : lance './fabsuite-ubuntu.sh install-${nom#fabsuite-}-timer'."
    return 1
  fi
  echo "${prefix} installed=1"
  # Le calendrier reellement installe et le delai aleatoire expliquent une
  # heure differente de celle du fichier d'environnement : le GUI les affiche
  # au lieu de laisser croire que 03:30 n'est pas respecte.
  echo "${prefix} calendar=$(sed -n 's/^OnCalendar=//p' "$timer_unit" 2>/dev/null | tail -n 1)"
  echo "${prefix} randomized=$(sed -n 's/^RandomizedDelaySec=//p' "$timer_unit" 2>/dev/null | tail -n 1)"

  if command -v systemctl >/dev/null 2>&1; then
    echo "${prefix} active=$(systemctl is-active "${nom}.timer" 2>/dev/null || true)"
    echo "${prefix} enabled=$(systemctl is-enabled "${nom}.timer" 2>/dev/null || true)"
    echo "${prefix} next=$(systemctl show "${nom}.timer" -p NextElapseUSecRealtime --value 2>/dev/null || true)"
    echo "${prefix} last_trigger=$(systemctl show "${nom}.timer" -p LastTriggerUSec --value 2>/dev/null || true)"
    echo "${prefix} result=$(systemctl show "${nom}.service" -p Result --value 2>/dev/null || true)"
    echo "${prefix} result_code=$(systemctl show "${nom}.service" -p ExecMainStatus --value 2>/dev/null || true)"
    echo "${prefix} result_at=$(systemctl show "${nom}.service" -p ExecMainExitTimestamp --value 2>/dev/null || true)"
  else
    echo "${prefix} systemctl=absent"
  fi
  return 0
}

run_install_verify_timer() {
  require_cmd systemctl

  echo "===== Suite verify timer ====="

  local run_user="${SUDO_USER:-$(id -un)}"
  local backup_root="${FABSUITE_BACKUP_DIR:-$HOME/backup-fabsuite}"
  local calendar="${FABSUITE_VERIFY_ON_CALENDAR:-daily}"
  local marker="${backup_root}/verify-degrade"
  local marker_dir
  marker_dir="$(dirname "$marker")"
  local unit_dir
  unit_dir="$(systemd_unit_dir)" || return 2
  # Meme fichier que celui lu par le GUI et par cette installation : les
  # executions planifiees ne dependent pas d'un env auto-cree dans INSTALL_DIR.
  local env_file
  env_file="$(readlink -f -- "$ENV_FILE" 2>/dev/null || printf '%s' "$ENV_FILE")"

  local tmpdir
  tmpdir="$(mktemp -d)"
  trap 'rm -rf "$tmpdir"' RETURN

  # Service + timer systeme : la verification tourne sous l'utilisateur
  # operateur (pas root) pour retrouver le bon HOME et les bons snapshots.
  # Un code 2 (snapshot degrade) fait echouer l'unite et pose un marqueur.
  cat >"${tmpdir}/fabsuite-verify.service" <<EOF
[Unit]
Description=FabLab Suite - verification des snapshots
After=network-online.target

[Service]
Type=oneshot
User=${run_user}
WorkingDirectory=${INSTALL_DIR}
SyslogIdentifier=fabsuite-verify
ExecStart=/bin/bash -c 'NON_INTERACTIVE=1 bash ./fabsuite-ubuntu.sh verify --all --env-file "${env_file}"'
ExecStopPost=/bin/bash -c 'if [ "\$EXIT_STATUS" = "3" ]; then mkdir -p "${marker_dir}"; echo "DEGRADE \$(date -Is) - voir journalctl -u fabsuite-verify" > "${marker}"; echo "ATTENTION: snapshot(s) degrade(s) - ${marker}"; elif [ "\$EXIT_STATUS" = "0" ]; then rm -f "${marker}"; NON_INTERACTIVE=1 bash ./fabsuite-ubuntu.sh notify-reset --notify-service verify --env-file "${env_file}" || true; else echo "Verification impossible (code \$EXIT_STATUS), aucun snapshot degrade signale - voir journalctl -u fabsuite-verify"; fi; if [ "\$EXIT_STATUS" != "0" ]; then NON_INTERACTIVE=1 bash ./fabsuite-ubuntu.sh notify-failure --notify-service verify --notify-code "\$EXIT_STATUS" --env-file "${env_file}" || true; fi'
EOF

  cat >"${tmpdir}/fabsuite-verify.timer" <<EOF
[Unit]
Description=Verification periodique des snapshots FabLab Suite

[Timer]
OnCalendar=${calendar}
Persistent=true
RandomizedDelaySec=30min
Unit=fabsuite-verify.service

[Install]
WantedBy=timers.target
EOF

  echo "[verify-timer] utilisateur: ${run_user}"
  echo "[verify-timer] calendrier: ${calendar}"
  echo "[verify-timer] signal degrade: ${marker}"
  echo "[verify-timer] env file: ${env_file}"
  echo "[verify-timer] dossier unites: ${unit_dir}"

  run_privileged install -m 0644 "${tmpdir}/fabsuite-verify.service" "${unit_dir}/fabsuite-verify.service"
  run_privileged install -m 0644 "${tmpdir}/fabsuite-verify.timer" "${unit_dir}/fabsuite-verify.timer"
  run_privileged systemctl daemon-reload
  run_privileged systemctl enable --now fabsuite-verify.timer

  echo "[verify-timer] installe et active."
  echo "[verify-timer] etat: systemctl list-timers fabsuite-verify.timer"
  echo "[verify-timer] journal: journalctl -u fabsuite-verify.service"
}

run_verify_timer_status() {
  echo "===== Suite verify timer status ====="

  local backup_root="${FABSUITE_BACKUP_DIR:-$HOME/backup-fabsuite}"
  local marker="${backup_root}/verify-degrade"

  echo "[verify-timer] backup_dir=${backup_root}"

  # Pas de timer installe : signaler clairement l'action a faire, sans erreur.
  # Une configuration invalide (dossier non absolu) doit en revanche echouer.
  local statut=0
  print_systemd_timer_status "fabsuite-verify" "[verify-timer]" || statut=$?
  if [[ "$statut" -eq 1 ]]; then
    return 0
  elif [[ "$statut" -ne 0 ]]; then
    return "$statut"
  fi

  if [[ -f "$marker" ]]; then
    echo "[verify-timer] marker=${marker}"
    echo "[verify-timer] marker_at=$(stat -c '%y' "$marker" 2>/dev/null || true)"
    echo "[verify-timer] marker_content=$(tr '\n' ' ' < "$marker" 2>/dev/null | cut -c1-200)"
  else
    echo "[verify-timer] marker="
  fi

  # Dernier bilan lance a la main, distinct du dernier passage du minuteur.
  local manual="${backup_root}/verify-manual.state"
  local manual_date="" manual_result="" manual_code="" manual_bilan=""
  if [[ -f "$manual" && ! -L "$manual" ]]; then
    while IFS='=' read -r cle valeur; do
      case "$cle" in
        date) manual_date="$valeur" ;;
        result) manual_result="$valeur" ;;
        code) manual_code="$valeur" ;;
        bilan) manual_bilan="$valeur" ;;
      esac
    done < "$manual"
  fi
  echo "[verify-timer] manual_at=${manual_date}"
  echo "[verify-timer] manual_result=${manual_result}"
  echo "[verify-timer] manual_code=${manual_code}"
  echo "[verify-timer] manual_bilan=${manual_bilan}"
}

run_install_backup_timer() {
  require_cmd systemctl

  echo "===== Suite backup timer ====="

  local run_user="${SUDO_USER:-$(id -un)}"
  local calendar="${FABSUITE_BACKUP_ON_CALENDAR:-*-*-* 03:30:00}"
  local backup_root="${FABSUITE_BACKUP_DIR:-$HOME/backup-fabsuite}"
  local marker="${backup_root}/backup-failed"
  local marker_dir
  marker_dir="$(dirname "$marker")"
  # Le timer ecrit ses marqueurs dans ce dossier : le creer tout de suite
  # evite un dossier annonce mais absent, donc une sauvegarde qui n'existe pas.
  ensure_backup_dir || return 2
  local unit_dir
  unit_dir="$(systemd_unit_dir)" || return 2
  # Meme fichier que celui lu par le GUI et par cette installation : les
  # executions planifiees ne dependent pas d'un env auto-cree dans INSTALL_DIR.
  local env_file
  env_file="$(readlink -f -- "$ENV_FILE" 2>/dev/null || printf '%s' "$ENV_FILE")"

  local tmpdir
  tmpdir="$(mktemp -d)"
  trap 'rm -rf "$tmpdir"' RETURN

  # Reutilise l'action `backup` : pre-check data-safety, snapshot verifie et
  # rotation deja appliquee par le module. Service sous l'utilisateur
  # operateur pour retrouver le bon HOME et le bon dossier de snapshots.
  cat >"${tmpdir}/fabsuite-backup.service" <<EOF
[Unit]
Description=FabLab Suite - snapshot de sauvegarde
After=network-online.target

[Service]
Type=oneshot
User=${run_user}
WorkingDirectory=${INSTALL_DIR}
SyslogIdentifier=fabsuite-backup
ExecStart=/bin/bash -c 'NON_INTERACTIVE=1 bash ./fabsuite-ubuntu.sh backup --env-file "${env_file}"'
ExecStopPost=/bin/bash -c 'if [ "\$EXIT_STATUS" = "0" ]; then rm -f "${marker}"; NON_INTERACTIVE=1 bash ./fabsuite-ubuntu.sh notify-reset --notify-service backup --env-file "${env_file}" || true; else mkdir -p "${marker_dir}"; echo "ECHEC \$(date -Is) code \$EXIT_STATUS - voir journalctl -u fabsuite-backup" > "${marker}"; echo "ATTENTION: snapshot periodique en echec (code \$EXIT_STATUS) - ${marker}"; fi; if [ "\$EXIT_STATUS" != "0" ]; then NON_INTERACTIVE=1 bash ./fabsuite-ubuntu.sh notify-failure --notify-service backup --notify-code "\$EXIT_STATUS" --env-file "${env_file}" || true; fi'
EOF

  cat >"${tmpdir}/fabsuite-backup.timer" <<EOF
[Unit]
Description=Snapshot periodique de la FabLab Suite

[Timer]
OnCalendar=${calendar}
Persistent=true
RandomizedDelaySec=30min
Unit=fabsuite-backup.service

[Install]
WantedBy=timers.target
EOF

  echo "[backup-timer] utilisateur: ${run_user}"
  echo "[backup-timer] calendrier: ${calendar}"
  echo "[backup-timer] destination: ${backup_root}"
  echo "[backup-timer] signal echec: ${marker}"
  echo "[backup-timer] env file: ${env_file}"
  echo "[backup-timer] dossier unites: ${unit_dir}"

  run_privileged install -m 0644 "${tmpdir}/fabsuite-backup.service" "${unit_dir}/fabsuite-backup.service"
  run_privileged install -m 0644 "${tmpdir}/fabsuite-backup.timer" "${unit_dir}/fabsuite-backup.timer"
  run_privileged systemctl daemon-reload
  run_privileged systemctl enable --now fabsuite-backup.timer

  echo "[backup-timer] installe et active (rotation appliquee apres chaque snapshot valide)."
  echo "[backup-timer] etat: systemctl list-timers fabsuite-backup.timer"
  echo "[backup-timer] journal: journalctl -u fabsuite-backup.service"
}

run_backup_timer_status() {
  echo "===== Suite backup timer status ====="

  local backup_root="${FABSUITE_BACKUP_DIR:-$HOME/backup-fabsuite}"
  local marker="${backup_root}/backup-failed"
  echo "[backup-timer] backup_dir=${backup_root}"

  local statut=0
  print_systemd_timer_status "fabsuite-backup" "[backup-timer]" || statut=$?
  if [[ "$statut" -eq 1 ]]; then
    return 0
  elif [[ "$statut" -ne 0 ]]; then
    return "$statut"
  fi

  if [[ -f "$marker" ]]; then
    echo "[backup-timer] marker=${marker}"
    echo "[backup-timer] marker_at=$(stat -c '%y' "$marker" 2>/dev/null || true)"
    echo "[backup-timer] marker_content=$(tr '\n' ' ' < "$marker" 2>/dev/null | cut -c1-200)"
  else
    echo "[backup-timer] marker="
  fi
}

# ─── Entretien hebdomadaire : analyse, menage, timer ───
#
# Le module `suite_entretien.py` ne supprime jamais un snapshot valide. Les
# etapes qui demandent les droits root (journaux systemd, services en echec)
# sont refusees proprement quand root manque : aucun sudo n'est tente ici.

resolve_suite_entretien_module() {
  if [[ -f "${INSTALL_DIR}/suite_entretien.py" ]]; then
    printf '%s' "${INSTALL_DIR}/suite_entretien.py"
  elif [[ -f "${SCRIPT_DIR}/suite_entretien.py" ]]; then
    printf '%s' "${SCRIPT_DIR}/suite_entretien.py"
  fi
}

run_suite_entretien() {
  local mode="${1:-analyse}"
  local backup_root="${FABSUITE_BACKUP_DIR:-$HOME/backup-fabsuite}"
  local age="${FABSUITE_MAINTENANCE_INVALID_AGE_DAYS:-14}"
  local journal_max="${FABSUITE_MAINTENANCE_JOURNAL_MAX:-300M}"
  local until="${FABSUITE_MAINTENANCE_DOCKER_UNTIL:-168h}"

  echo "===== Suite entretien (${mode}) ====="

  local module
  module="$(resolve_suite_entretien_module)"
  if [[ -z "$module" ]]; then
    echo "[entretien] ERROR: suite_entretien.py introuvable (${INSTALL_DIR} ou ${SCRIPT_DIR})." >&2
    return 2
  fi
  require_cmd python3
  ensure_backup_dir || return 2

  echo "[entretien] module: ${module}"
  echo "[entretien] dossier: ${backup_root}"
  echo "[entretien] age des snapshots invalides: ${age} jour(s)"
  echo "[entretien] taille max des journaux: ${journal_max}"
  echo "[entretien] filtre images: ${until}"

  local code=0
  python3 "$module" "$mode" \
    --backup-dir "$backup_root" \
    --invalid-age-days "$age" \
    --journal-max "$journal_max" \
    --docker-until "$until" \
    --json || code=$?
  echo "[entretien] mode=${mode} code=${code}"
  return "$code"
}

run_entretien_analyse() {
  run_suite_entretien analyse
}

run_entretien_appliquer() {
  run_suite_entretien appliquer
}

run_install_maintenance_timer() {
  require_cmd systemctl

  echo "===== Suite entretien timer ====="

  local calendar="${FABSUITE_MAINTENANCE_ON_CALENDAR:-Sun *-*-* 04:00:00}"
  local backup_root="${FABSUITE_BACKUP_DIR:-$HOME/backup-fabsuite}"
  ensure_backup_dir || return 2
  local unit_dir
  unit_dir="$(systemd_unit_dir)" || return 2
  local env_file
  env_file="$(readlink -f -- "$ENV_FILE" 2>/dev/null || printf '%s' "$ENV_FILE")"

  local tmpdir
  tmpdir="$(mktemp -d)"
  trap 'rm -rf "$tmpdir"' RETURN

  # Le service tourne en root : `journalctl --vacuum-size` et
  # `systemctl reset-failed` en ont besoin. Aucun conteneur n'est arrete ni
  # recree par cette action.
  cat >"${tmpdir}/fabsuite-maintenance.service" <<EOF
[Unit]
Description=FabLab Suite - entretien hebdomadaire
After=network-online.target

[Service]
Type=oneshot
WorkingDirectory=${INSTALL_DIR}
SyslogIdentifier=fabsuite-maintenance
Environment=FABSUITE_BACKUP_DIR=${backup_root}
ExecStart=/bin/bash -c 'NON_INTERACTIVE=1 bash ./fabsuite-ubuntu.sh entretien-appliquer --env-file "${env_file}"'
EOF

  cat >"${tmpdir}/fabsuite-maintenance.timer" <<EOF
[Unit]
Description=Entretien hebdomadaire de la FabLab Suite

[Timer]
OnCalendar=${calendar}
Persistent=true
RandomizedDelaySec=15min
Unit=fabsuite-maintenance.service

[Install]
WantedBy=timers.target
EOF

  echo "[maintenance-timer] calendrier: ${calendar}"
  echo "[maintenance-timer] env file: ${env_file}"
  echo "[maintenance-timer] dossier unites: ${unit_dir}"

  run_privileged install -m 0644 "${tmpdir}/fabsuite-maintenance.service" "${unit_dir}/fabsuite-maintenance.service"
  run_privileged install -m 0644 "${tmpdir}/fabsuite-maintenance.timer" "${unit_dir}/fabsuite-maintenance.timer"
  run_privileged systemctl daemon-reload
  run_privileged systemctl enable --now fabsuite-maintenance.timer

  echo "[maintenance-timer] installe et active (aucun snapshot valide supprime)."
  echo "[maintenance-timer] etat: systemctl list-timers fabsuite-maintenance.timer"
}

run_maintenance_timer_status() {
  echo "===== Suite entretien timer status ====="

  local backup_root="${FABSUITE_BACKUP_DIR:-$HOME/backup-fabsuite}"
  echo "[maintenance-timer] backup_dir=${backup_root}"
  echo "[maintenance-timer] invalid_age_days=${FABSUITE_MAINTENANCE_INVALID_AGE_DAYS:-14}"
  echo "[maintenance-timer] journal_max=${FABSUITE_MAINTENANCE_JOURNAL_MAX:-300M}"
  echo "[maintenance-timer] calendar=${FABSUITE_MAINTENANCE_ON_CALENDAR:-Sun *-*-* 04:00:00}"

  local statut=0
  print_systemd_timer_status "fabsuite-maintenance" "[maintenance-timer]" || statut=$?
  if [[ "$statut" -eq 1 ]]; then
    return 0
  elif [[ "$statut" -ne 0 ]]; then
    return "$statut"
  fi

  local state="${backup_root}/entretien.state"
  if [[ -f "$state" && ! -L "$state" ]]; then
    echo "[maintenance-timer] state=${state}"
    echo "[maintenance-timer] state_content=$(tr '\n' ' ' < "$state" 2>/dev/null | cut -c1-600)"
  else
    echo "[maintenance-timer] state="
  fi
}

run_disable_timer() {
  local nom="$1"
  local prefix="$2"

  require_cmd systemctl

  echo "===== Suite ${nom} timer disable ====="

  local dossier timer_unit
  dossier="$(systemd_unit_dir)" || return 2
  timer_unit="${dossier}/${nom}.timer"

  echo "${prefix} dossier unites: ${dossier}"

  # Un timer absent n'a rien a desactiver : etat final deja atteint, sans
  # erreur pour le GUI. Ce cas evite aussi un echec systemctl peu lisible.
  if [[ ! -f "$timer_unit" ]]; then
    echo "${prefix} desactive=1"
    echo "${prefix} message=Timer non installe : aucune execution planifiee."
    return 0
  fi

  if run_privileged systemctl disable --now "${nom}.timer"; then
    echo "${prefix} desactive=1"
    echo "${prefix} message=Timer desactive (unites conservees, reactivation via install-*-timer)."
    return 0
  fi

  echo "${prefix} desactive=0"
  echo "${prefix} ERROR: desactivation impossible (${nom}.timer)." >&2
  return 1
}

run_disable_verify_timer() {
  run_disable_timer "fabsuite-verify" "[verify-timer]"
}

run_disable_backup_timer() {
  run_disable_timer "fabsuite-backup" "[backup-timer]"
}

# ─── HTTPS local automatique : certificat, Caddy, renouvellement ───
#
# Le certificat est fabriqué par fabsuite_tls.py sur le serveur. Une seule
# base couvre localhost, les adresses IP et le nom d'hôte. La clé privée
# reste dans deploy/caddy/local (ou custom) et n'est jamais affichée.

tls_module() {
  local candidat
  for candidat in "${INSTALL_DIR}/fabsuite_tls.py" "${SCRIPT_DIR}/fabsuite_tls.py"; do
    if [[ -f "$candidat" && -r "$candidat" ]]; then
      printf '%s\n' "$candidat"
      return 0
    fi
  done
  echo "[https-local] ERROR: fabsuite_tls.py introuvable. Clique sur « Upload fichiers » puis réessaie." >&2
  return 2
}

tls_dossier_local() {
  printf '%s\n' "${INSTALL_DIR}/deploy/caddy/local"
}

tls_dossier_custom() {
  printf '%s\n' "${INSTALL_DIR}/deploy/caddy/custom"
}

tls_chemin_hote() {
  # Un chemin écrit dans le fichier d'environnement est vu par Caddy dans son
  # conteneur. Le même fichier est monté depuis deploy/caddy sur l'hôte.
  local chemin="$1"
  case "$chemin" in
    /etc/caddy/*) printf '%s/deploy/caddy/%s\n' "$INSTALL_DIR" "${chemin#/etc/caddy/}" ;;
    *) printf '%s\n' "$chemin" ;;
  esac
}

tls_mode_actif() {
  local cert key
  cert="${TLS_CERT_FILE:-}"
  key="${TLS_KEY_FILE:-}"
  if [[ -n "$cert" && -n "$key" ]]; then
    if [[ -f "$(tls_chemin_hote "$cert")" && -f "$(tls_chemin_hote "$key")" ]]; then
      printf 'custom\n'
      return 0
    fi
    printf 'custom-missing\n'
    return 0
  fi
  printf 'auto\n'
}

tls_dossier_actif() {
  case "$(tls_mode_actif)" in
    custom|custom-missing) tls_dossier_custom ;;
    *) tls_dossier_local ;;
  esac
}

tls_arguments_noms() {
  local court complet ip
  local -a args=()
  court="$(hostname -s 2>/dev/null || hostname 2>/dev/null || true)"
  complet="$(hostname -f 2>/dev/null || true)"
  if [[ -n "$court" ]]; then
    args+=(--name "$court")
    if [[ "$court" != *.* ]]; then
      args+=(--name "${court}.local")
    fi
  fi
  if [[ -n "$complet" && "$complet" != "$court" ]]; then
    args+=(--name "$complet")
  fi
  for ip in $(hostname -I 2>/dev/null || true); do
    args+=(--ip "$ip")
  done
  if [[ -n "$TLS_HOST_ARG" ]]; then
    if [[ "$TLS_HOST_ARG" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ || "$TLS_HOST_ARG" == *:* ]]; then
      args+=(--ip "$TLS_HOST_ARG")
    else
      args+=(--name "$TLS_HOST_ARG")
    fi
  elif [[ -n "${TLS_HOST:-}" ]]; then
    if [[ "$TLS_HOST" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ || "$TLS_HOST" == *:* ]]; then
      args+=(--ip "$TLS_HOST")
    else
      args+=(--name "$TLS_HOST")
    fi
  fi
  if [[ ${#args[@]} -gt 0 ]]; then
    printf '%s\n' "${args[@]}"
  fi
}

tls_lire_json() {
  local fichier="$1" cle="$2"
  python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); v=d.get(sys.argv[2], ""); print(str(v).lower() if isinstance(v,bool) else v)' "$fichier" "$cle"
}

tls_afficher_etat() {
  local fichier="$1" mode="$2" enabled="$3" timer="$4"
  if ! python3 -c 'import json,sys; json.load(open(sys.argv[1]))' "$fichier" 2>/dev/null; then
    echo "[https-local] configured=0"
    echo "[https-local] error=Le certificat local n'a pas pu être lu."
    echo "[https-local] mode=${mode}"
    echo "[https-local] enabled=${enabled}"
    echo "[https-local] timer=${timer}"
    return 0
  fi
  python3 - "$fichier" "$mode" "$enabled" "$timer" <<'PY'
import json
import sys

donnees = json.load(open(sys.argv[1], encoding="utf-8"))
prefixe = "[https-local] "

def ligne(cle, valeur):
    print(f"{prefixe}{cle}={valeur}")

ligne("configured", "1" if donnees.get("configured") else "0")
ligne("error", donnees.get("error") or "")
ligne("mode", sys.argv[2])
ligne("enabled", sys.argv[3])
ligne("timer", sys.argv[4])
ligne("fingerprint", donnees.get("fingerprint_sha256") or "")
ligne("names", ",".join(donnees.get("names") or []))
ligne("end_date", donnees.get("end_date_label") or "")
ligne("days_left", donnees.get("days_left") or "")
ligne("renew_before", donnees.get("renew_before_days") or "")
ligne("renew_now", "1" if donnees.get("renew_now") else "0")
ligne("key_present", "1" if donnees.get("key_present") else "0")
PY
}

tls_timer_actif() {
  local dossier
  dossier="$(systemd_unit_dir)" || { printf '0\n'; return 0; }
  if [[ -f "${dossier}/fabsuite-tls.timer" ]] && \
     systemctl is-active fabsuite-tls.timer >/dev/null 2>&1; then
    printf '1\n'
  else
    printf '0\n'
  fi
}

run_https_local_status() {
  echo "===== Suite HTTPS local status ====="
  local module dossier mode timer
  module="$(tls_module)" || return 2
  mode="$(tls_mode_actif)"
  dossier="$(tls_dossier_actif)"
  timer="$(tls_timer_actif)"
  local fichier
  fichier="$(mktemp)"
  trap 'rm -f "$fichier"' RETURN
  if ! python3 "$module" status --dir "$dossier" --renew-before 30 >"$fichier" 2>/dev/null; then
    echo "[https-local] configured=0"
    echo "[https-local] error=Le certificat local n'a pas pu être lu."
    echo "[https-local] mode=${mode}"
    echo "[https-local] enabled=0"
    echo "[https-local] timer=${timer}"
    return 1
  fi
  local actif=0
  if [[ "${FABSUITE_EXPOSITION:-}" == "https-local" ]] && \
     docker ps --filter name=fabsuite-caddy --format '{{.State}}' 2>/dev/null | grep -q running; then
    actif=1
  fi
  tls_afficher_etat "$fichier" "$mode" "$actif" "$timer"
}

run_import_tls_certificate() {
  echo "===== Suite import certificat ====="
  require_cmd openssl
  if [[ -z "$TLS_CERT_SOURCE" || -z "$TLS_KEY_SOURCE" ]]; then
    echo "[https-local] ERROR: indique --cert-source et --key-source." >&2
    return 2
  fi
  local cert key dossier
  cert="$(readlink -f -- "$TLS_CERT_SOURCE" 2>/dev/null || true)"
  key="$(readlink -f -- "$TLS_KEY_SOURCE" 2>/dev/null || true)"
  if [[ -z "$cert" || ! -f "$cert" || ! -r "$cert" ]]; then
    echo "[https-local] ERROR: le certificat fourni est introuvable ou illisible." >&2
    return 1
  fi
  if [[ -z "$key" || ! -f "$key" || ! -r "$key" ]]; then
    echo "[https-local] ERROR: la clé privée fournie est introuvable ou illisible." >&2
    return 1
  fi
  if [[ "$(stat -c '%s' "$cert")" -gt 1048576 || "$(stat -c '%s' "$key")" -gt 1048576 ]]; then
    echo "[https-local] ERROR: un fichier dépasse 1 Mo. Vérifie qu'il s'agit bien du certificat et de sa clé." >&2
    return 1
  fi
  if ! openssl x509 -in "$cert" -noout >/dev/null 2>&1; then
    echo "[https-local] ERROR: le fichier certificat n'est pas au format PEM." >&2
    return 1
  fi
  if ! openssl pkey -in "$key" -noout >/dev/null 2>&1; then
    echo "[https-local] ERROR: le fichier clé n'est pas une clé privée PEM lisible." >&2
    return 1
  fi
  local cert_pub key_pub
  cert_pub="$(openssl x509 -in "$cert" -noout -pubkey 2>/dev/null)" || cert_pub=""
  key_pub="$(openssl pkey -in "$key" -pubout 2>/dev/null)" || key_pub=""
  if [[ -z "$cert_pub" || "$cert_pub" != "$key_pub" ]]; then
    echo "[https-local] ERROR: la clé privée ne correspond pas au certificat." >&2
    return 1
  fi

  dossier="$(tls_dossier_custom)"
  mkdir -p "$dossier" || {
    echo "[https-local] ERROR: le dossier deploy/caddy/custom n'a pas pu être créé." >&2
    return 1
  }
  chmod 700 "$dossier" 2>/dev/null || true
  if [[ -f "${dossier}/cert.pem" ]]; then
    cp -p "${dossier}/cert.pem" "${dossier}/cert.pem.bak-$(date +%Y%m%d-%H%M%S)" 2>/dev/null || true
  fi
  if ! install -m 0600 "$cert" "${dossier}/cert.pem"; then
    echo "[https-local] ERROR: le certificat n'a pas pu être installé dans deploy/caddy/custom." >&2
    return 1
  fi
  if ! install -m 0600 "$key" "${dossier}/key.pem"; then
    echo "[https-local] ERROR: la clé n'a pas pu être installée dans deploy/caddy/custom." >&2
    return 1
  fi
  local empreinte noms
  empreinte="$(openssl x509 -in "${dossier}/cert.pem" -noout -sha256 -fingerprint 2>/dev/null | sed 's/^.*=//')" || empreinte=""
  noms="$(openssl x509 -in "${dossier}/cert.pem" -noout -ext subjectAltName 2>/dev/null | tr '\n' ' ' | sed 's/^.*subjectAltName: *//; s/  */ /g')" || noms=""
  echo "[https-local] imported=1"
  echo "[https-local] role=custom"
  echo "[https-local] fingerprint=${empreinte}"
  echo "[https-local] names=${noms}"
  echo "[https-local] message=Le certificat fourni est installé. Enregistre les chemins puis applique le choix HTTPS pour démarrer Caddy."
}

run_enable_https_local() {
  require_docker_compose
  echo "===== Suite HTTPS local ====="
  local module dossier mode fichier
  module="$(tls_module)" || return 2
  mode="$(tls_mode_actif)"
  if [[ "$mode" == "custom-missing" ]]; then
    echo "[https-local] ERROR: le certificat fourni ou sa clé est introuvable. Vérifie les deux fichiers dans le mode avancé." >&2
    return 1
  fi
  dossier="$(tls_dossier_actif)"
  fichier="$(mktemp)"
  trap 'rm -f "$fichier"' RETURN

  if [[ "$mode" == "custom" ]]; then
    echo "[https-local] certificat fourni par l'établissement : aucune fabrication."
  else
    local -a noms=()
    mapfile -t noms < <(tls_arguments_noms)
    if ! python3 "$module" ensure --dir "$dossier" "${noms[@]}" >"$fichier" 2>/dev/null; then
      echo "[https-local] ERROR: le certificat local n'a pas pu être fabriqué. Vérifie openssl et les droits du dossier deploy/caddy/local." >&2
      return 1
    fi
    echo "[https-local] certificat local fabriqué ou vérifié."
  fi

  echo "[https-local] démarrage de Caddy sur les ports 3443 à 3447..."
  if ! compose_root -f docker-compose.yml -f docker-compose.tls-interne.yml --profile tls up -d caddy >/dev/null 2>&1; then
    echo "[https-local] ERROR: Caddy n'a pas pu démarrer. Vérifie que les ports 3443 à 3447 sont libres, puis réessaie." >&2
    return 1
  fi

  local i=0
  while [[ $i -lt 30 ]]; do
    if curl -sk --max-time 3 https://127.0.0.1:3443/ >/dev/null 2>&1; then
      break
    fi
    sleep 2
    i=$((i+1))
  done
  if [[ $i -ge 30 ]]; then
    echo "[https-local] ERROR: Caddy tourne, mais le port 3443 ne répond pas encore. Ouvre le mode avancé, onglet Journal, puis réessaie." >&2
    return 1
  fi

  # `up -d` ne recrée pas un conteneur déjà lancé : sans ce rechargement, un
  # certificat fraîchement importé resterait ignoré jusqu'au prochain
  # redémarrage. `caddy reload` ne coupe pas les connexions.
  if ! compose_root -f docker-compose.yml -f docker-compose.tls-interne.yml --profile tls exec -T caddy caddy reload --config /etc/caddy/Caddyfile.interne --adapter caddyfile >/dev/null 2>&1; then
    echo "[https-local] ERROR: Caddy n'a pas rechargé le certificat. Ouvre le mode avancé, onglet Journal, puis réessaie." >&2
    return 1
  fi

  local timer=0
  local fichier_timer="${fichier}.timer"
  trap 'rm -f "$fichier" "$fichier_timer"' RETURN
  if ( set -e; run_install_tls_timer ) >"$fichier_timer" 2>&1; then
    timer=1
    # Le message de succes sudo eventuel reste visible par le lanceur.
    cat "$fichier_timer"
  else
    # Conserver le message clair de refus sudo (ou l'erreur technique) au lieu
    # de le perdre dans /dev/null ; le HTTPS lui-meme reste actif.
    cat "$fichier_timer" >&2
    echo "[https-local] timer=0"
    if grep -q "champ « Sudo » de la section Avancé" "$fichier_timer" 2>/dev/null; then
      echo "[https-local] timer_hint=Le HTTPS fonctionne, mais le renouvellement automatique n'a pas pu être armé : le mot de passe administrateur n'a pas été accepté."
    else
      echo "[https-local] timer_hint=Le HTTPS fonctionne, mais le renouvellement automatique n'a pas pu être armé. Ajoute le mot de passe administrateur dans le mode avancé, puis réessaie."
    fi
  fi

  python3 "$module" status --dir "$dossier" --renew-before 30 >"$fichier" 2>/dev/null || true
  tls_afficher_etat "$fichier" "$mode" "1" "$timer"
  echo "[https-local] enabled=1"
  echo "[https-local] message=Le HTTPS local est prêt. Accepte l'avertissement du navigateur une fois par poste."
}

run_renew_https_local() {
  echo "===== Suite HTTPS local renewal ====="
  if [[ "${FABSUITE_EXPOSITION:-}" != "https-local" ]]; then
    echo "[https-local] renewed=0"
    echo "[https-local] message=Le mode HTTPS local n'est pas actif : rien à renouveler."
    return 0
  fi
  local mode module dossier fichier changed
  mode="$(tls_mode_actif)"
  if [[ "$mode" == "custom" ]]; then
    echo "[https-local] renewed=0"
    echo "[https-local] message=Le certificat est fourni par l'établissement : son renouvellement reste à sa charge."
    return 0
  fi
  if [[ "$mode" == "custom-missing" ]]; then
    echo "[https-local] ERROR: le certificat fourni est introuvable." >&2
    return 1
  fi
  module="$(tls_module)" || return 2
  dossier="$(tls_dossier_local)"
  fichier="$(mktemp)"
  trap 'rm -f "$fichier"' RETURN
  local -a noms=()
  mapfile -t noms < <(tls_arguments_noms)
  if ! python3 "$module" ensure --dir "$dossier" "${noms[@]}" >"$fichier" 2>/dev/null; then
    echo "[https-local] ERROR: le renouvellement du certificat local a échoué." >&2
    return 1
  fi
  changed="$(tls_lire_json "$fichier" changed)"
  if [[ "$changed" == "True" || "$changed" == "true" || "$changed" == "1" ]]; then
    if ! compose_root -f docker-compose.yml -f docker-compose.tls-interne.yml --profile tls exec -T caddy caddy reload --config /etc/caddy/Caddyfile.interne --adapter caddyfile >/dev/null 2>&1; then
      echo "[https-local] ERROR: le certificat a été renouvelé, mais Caddy n'a pas rechargé. Relance l'action depuis le centre de contrôle." >&2
      return 1
    fi
    echo "[https-local] renewed=1"
    echo "[https-local] message=Le certificat local a été renouvelé et Caddy l'a rechargé sans redémarrer."
  else
    echo "[https-local] renewed=0"
    echo "[https-local] message=Le certificat local est encore valable : rien à renouveler."
  fi
  python3 "$module" status --dir "$dossier" --renew-before 30 >"$fichier" 2>/dev/null || true
  tls_afficher_etat "$fichier" "auto" "1" "$(tls_timer_actif)"
}

run_disable_https_local() {
  require_docker_compose
  echo "===== Suite HTTPS local disable ====="
  if compose_root -f docker-compose.yml -f docker-compose.tls-interne.yml --profile tls stop caddy >/dev/null 2>&1; then
    echo "[https-local] enabled=0"
    echo "[https-local] message=Le HTTPS local est arrêté. Les adresses HTTP restent disponibles."
    return 0
  fi
  echo "[https-local] ERROR: Caddy n'a pas pu être arrêté. Ouvre le mode avancé pour voir son état." >&2
  return 1
}

run_install_tls_timer() {
  require_cmd systemctl
  echo "===== Suite TLS timer ====="
  local run_user="${SUDO_USER:-$(id -un)}"
  local calendar="${FABSUITE_TLS_ON_CALENDAR:-*-*-* 04:00:00}"
  local unit_dir env_file
  unit_dir="$(systemd_unit_dir)" || return 2
  env_file="$(readlink -f -- "$ENV_FILE" 2>/dev/null || printf '%s' "$ENV_FILE")"
  local tmpdir
  tmpdir="$(mktemp -d)"
  trap 'rm -rf "$tmpdir"' RETURN

  cat >"${tmpdir}/fabsuite-tls.service" <<EOF
[Unit]
Description=FabLab Suite - renouvellement du certificat HTTPS local
After=network-online.target docker.service

[Service]
Type=oneshot
User=${run_user}
WorkingDirectory=${INSTALL_DIR}
SyslogIdentifier=fabsuite-tls
ExecStart=/bin/bash -c 'NON_INTERACTIVE=1 bash ./fabsuite-ubuntu.sh renew-https-local --env-file "${env_file}"'
EOF

  cat >"${tmpdir}/fabsuite-tls.timer" <<EOF
[Unit]
Description=Renouvellement quotidien du certificat HTTPS local FabLab Suite

[Timer]
OnCalendar=${calendar}
Persistent=true
RandomizedDelaySec=30min
Unit=fabsuite-tls.service

[Install]
WantedBy=timers.target
EOF

  echo "[tls-timer] utilisateur: ${run_user}"
  echo "[tls-timer] calendrier: ${calendar}"
  echo "[tls-timer] env file: ${env_file}"
  echo "[tls-timer] dossier unites: ${unit_dir}"

  run_privileged install -m 0644 "${tmpdir}/fabsuite-tls.service" "${unit_dir}/fabsuite-tls.service"
  run_privileged install -m 0644 "${tmpdir}/fabsuite-tls.timer" "${unit_dir}/fabsuite-tls.timer"
  run_privileged systemctl daemon-reload
  run_privileged systemctl enable --now fabsuite-tls.timer
  echo "[tls-timer] installe et active."
  echo "[tls-timer] etat: systemctl list-timers fabsuite-tls.timer"
}

run_tls_timer_status() {
  echo "===== Suite TLS timer status ====="
  local statut=0
  print_systemd_timer_status "fabsuite-tls" "[tls-timer]" || statut=$?
  if [[ "$statut" -eq 1 ]]; then
    return 0
  fi
  return "$statut"
}

run_disable_tls_timer() {
  run_disable_timer "fabsuite-tls" "[tls-timer]"
}

notify_state_file() {
  local service="$1"
  local backup_root="${FABSUITE_BACKUP_DIR:-$HOME/backup-fabsuite}"
  printf '%s\n' "${backup_root}/notify-${service}.state"
}

notify_validate_service() {
  local service="$1"
  if [[ -z "$service" ]]; then
    echo "[notify] ERROR: --notify-service requis." >&2
    return 2
  fi
  case "$service" in
    backup|verify) return 0 ;;
    *)
      echo "[notify] ERROR: --notify-service doit valoir backup ou verify." >&2
      return 2
      ;;
  esac
}

notify_send_email() {
  local sujet="$1" message="$2" destinataire="$3"
  local envoye=0 manquant=0

  if command -v mail >/dev/null 2>&1; then
    printf '%s\n' "$message" | mail -s "$sujet" "$destinataire" && envoye=1
  elif command -v sendmail >/dev/null 2>&1; then
    printf 'Subject: %s\nTo: %s\n\n%s\n' "$sujet" "$destinataire" "$message" | sendmail "$destinataire" && envoye=1
  else
    manquant=1
  fi

  if [[ "$envoye" -eq 1 ]]; then
    echo "[notify] email envoye"
    return 0
  fi
  if [[ "$manquant" -eq 1 ]]; then
    echo "[notify] ERROR email: ni mail ni sendmail disponible" >&2
  else
    echo "[notify] ERROR email: envoi impossible" >&2
  fi
  return 1
}

run_notify_status() {
  echo "===== Suite notify status ====="

  # Lecture seule : le GUI SSH consomme ces lignes telles quelles, sans
  # reimplementer la resolution du dossier ou des fichiers d'etat.
  local backup_root="${FABSUITE_BACKUP_DIR:-$HOME/backup-fabsuite}"
  local webhook="absent" email="absent"
  if [[ -n "${FABSUITE_NOTIFY_WEBHOOK_URL:-}" ]]; then
    webhook="configured"
  fi
  if [[ -n "${FABSUITE_NOTIFY_EMAIL:-}" ]]; then
    email="configured"
  fi

  local webhook_kind="generic" notify_hote notify_chemin
  notify_hote="$(printf '%s' "${FABSUITE_NOTIFY_WEBHOOK_URL:-}" | sed -E 's#^[A-Za-z]+://([^/]+).*#\1#' | tr '[:upper:]' '[:lower:]')"
  notify_chemin="$(printf '%s' "${FABSUITE_NOTIFY_WEBHOOK_URL:-}" | sed -E 's#^[A-Za-z]+://[^/]+##')"
  case "$notify_hote" in
    discord.com|discordapp.com)
      [[ "$notify_chemin" == /api/webhooks* ]] && webhook_kind="discord"
      ;;
    hooks.slack.com) webhook_kind="slack" ;;
  esac

  echo "[notify-status] backup_dir=${backup_root}"
  echo "[notify-status] webhook=${webhook}"
  echo "[notify-status] email=${email}"
  echo "[notify-status] format=$(notify_format)"
  echo "[notify-status] webhook_kind=${webhook_kind}"
  echo "[notify-status] mention=$(notify_mention)"
  echo "[notify-status] prefix=${FABSUITE_NOTIFY_PREFIX:-}"
  echo "[notify-status] suffix=${FABSUITE_NOTIFY_SUFFIX:-}"

  local test_state test_at="" test_ok=0 test_code="" test_detail=""
  test_state="$(notify_test_state_file)"
  if [[ -L "$test_state" ]]; then
    test_detail="lien symbolique refuse"
  elif [[ -f "$test_state" ]]; then
    test_at="$(sed -n 's/^at=//p' "$test_state" 2>/dev/null | tail -n 1)"
    test_ok="$(sed -n 's/^ok=//p' "$test_state" 2>/dev/null | tail -n 1)"
    test_code="$(sed -n 's/^http=//p' "$test_state" 2>/dev/null | tail -n 1)"
    test_detail="$(sed -n 's/^detail=//p' "$test_state" 2>/dev/null | tail -n 1)"
    [[ "$test_ok" == "1" ]] || test_ok=0
  fi
  echo "[notify-status] test_state=${test_state}"
  echo "[notify-status] test_at=${test_at}"
  echo "[notify-status] test_ok=${test_ok}"
  echo "[notify-status] test_code=${test_code}"
  echo "[notify-status] test_detail=${test_detail}"

  local service state present at
  for service in backup verify; do
    state="$(notify_state_file "$service")"
    # Un fichier d'etat en lien symbolique n'est jamais suivi ; sa presence est
    # signalee pour que l'operateur sache qu'aucune alerte n'est possible.
    present=0
    at=""
    if [[ -L "$state" ]]; then
      present="lien symbolique"
    elif [[ -f "$state" ]]; then
      present=1
      at="$(stat -c '%y' "$state" 2>/dev/null || true)"
    fi
    echo "[notify-status] ${service}_state=${state}"
    echo "[notify-status] ${service}_state_present=${present}"
    echo "[notify-status] ${service}_alert_at=${at}"
  done
}

run_notify_reset() {
  local service="${NOTIFY_SERVICE:-}"
  local state

  notify_validate_service "$service" || return 2

  state="$(notify_state_file "$service")"
  echo "===== Suite notify reset ====="

  # Retire l'etat d'anti-rebond apres une execution reussie : la prochaine
  # panne consecutive sera de nouveau notifiee. rm -f ne suit pas un lien.
  if [[ -e "$state" || -L "$state" ]]; then
    if rm -f -- "$state"; then
      echo "[notify] anti-rebond reinitialise (${state}) - la prochaine alerte sera envoyee"
    else
      echo "[notify] ERROR: anti-rebond non reinitialise (${state})" >&2
      return 1
    fi
  else
    echo "[notify] anti-rebond deja inactif (${state})"
  fi
  return 0
}

notify_format() {
  # $1 facultatif : la selection en cours prime sur le fichier.
  local valeur="${1-${FABSUITE_NOTIFY_FORMAT:-generic}}"
  case "$valeur" in
    discord|slack) printf '%s' "$valeur" ;;
    *) printf 'generic' ;;
  esac
}

notify_mention() {
  local valeur="${1-${FABSUITE_NOTIFY_MENTION:-none}}"
  case "$(printf '%s' "$valeur" | tr '[:upper:]' '[:lower:]' | sed 's/^@//')" in
    everyone) printf 'everyone' ;;
    here) printf 'here' ;;
    *) printf 'none' ;;
  esac
}

notify_validate_selection() {
  # Memes regles que l'ecriture du fichier cote GUI : un apercu ne doit jamais
  # accepter une valeur que l'enregistrement refuserait.
  local texte
  if [[ "$NOTIFY_FORMAT_SET" -eq 1 ]]; then
    case "$NOTIFY_FORMAT_ARG" in
      generic|discord|slack) ;;
      *)
        echo "[notify] ERROR: format invalide: ${NOTIFY_FORMAT_ARG:-vide} (choisis generic, discord ou slack)" >&2
        return 2
        ;;
    esac
  fi
  if [[ "$NOTIFY_MENTION_SET" -eq 1 ]]; then
    texte="$(printf '%s' "$NOTIFY_MENTION_ARG" | tr '[:upper:]' '[:lower:]' | sed 's/^@//')"
    case "$texte" in
      none|everyone|here) NOTIFY_MENTION_ARG="$texte" ;;
      *)
        echo "[notify] ERROR: mention invalide: ${NOTIFY_MENTION_ARG:-vide} (choisis none, everyone ou here)" >&2
        return 2
        ;;
    esac
  fi
  if [[ "$NOTIFY_PREFIX_SET" -eq 1 && "${#NOTIFY_PREFIX_ARG}" -gt 200 ]]; then
    echo "[notify] ERROR: prefixe limite a 200 caracteres" >&2
    return 2
  fi
  if [[ "$NOTIFY_SUFFIX_SET" -eq 1 && "${#NOTIFY_SUFFIX_ARG}" -gt 200 ]]; then
    echo "[notify] ERROR: suffixe limite a 200 caracteres" >&2
    return 2
  fi
  for texte in "$NOTIFY_PREFIX_ARG" "$NOTIFY_SUFFIX_ARG"; do
    if [[ "$texte" == *[[:cntrl:]]* ]]; then
      echo "[notify] ERROR: prefixe ou suffixe contient un caractere de controle" >&2
      return 2
    fi
  done
  return 0
}

notify_selection_format() {
  if [[ "$NOTIFY_FORMAT_SET" -eq 1 ]]; then
    notify_format "$NOTIFY_FORMAT_ARG"
  else
    notify_format
  fi
}

notify_selection_mention() {
  if [[ "$NOTIFY_MENTION_SET" -eq 1 ]]; then
    notify_mention "$NOTIFY_MENTION_ARG"
  else
    notify_mention
  fi
}

notify_selection_prefix() {
  if [[ "$NOTIFY_PREFIX_SET" -eq 1 ]]; then
    printf '%s' "$NOTIFY_PREFIX_ARG"
  else
    printf '%s' "${FABSUITE_NOTIFY_PREFIX:-}"
  fi
}

notify_selection_suffix() {
  if [[ "$NOTIFY_SUFFIX_SET" -eq 1 ]]; then
    printf '%s' "$NOTIFY_SUFFIX_ARG"
  else
    printf '%s' "${FABSUITE_NOTIFY_SUFFIX:-}"
  fi
}

notify_escape_json() {
  # Une chaine JSON sur une seule ligne : backslash, guillemet, tabulation,
  # retours chariot et sauts de ligne sont neutralises. Aucune dependance.
  printf '%s' "$1" \
    | sed -e 's/\\/\\\\/g' -e 's/"/\\"/g' \
    | tr -d '\r' | tr '\n\t' '  '
}

notify_compose_message() {
  # Prefixe et suffixe libres autour du message automatique, sans template.
  local corps="$1" prefixe="${FABSUITE_NOTIFY_PREFIX:-}" suffixe="${FABSUITE_NOTIFY_SUFFIX:-}"
  printf '%s' "${prefixe:+${prefixe} }${corps}${suffixe:+ ${suffixe}}"
}

notify_build_payload() {
  # $1 service, $2 statut, $3 code, $4 hote, $5 message, $6 mention (none|everyone|here)
  local service="$1" statut="$2" code="$3" host="$4" message="$5" mention="$6"
  local contenu
  case "$mention" in
    everyone)
      if [[ "$(notify_format)" == "slack" ]]; then contenu="<!channel> ${message}"; else contenu="@everyone ${message}"; fi
      ;;
    here)
      if [[ "$(notify_format)" == "slack" ]]; then contenu="<!here> ${message}"; else contenu="@here ${message}"; fi
      ;;
    *) contenu="$message" ;;
  esac
  case "$(notify_format)" in
    discord)
      printf '{"content":"%s"}' "$(notify_escape_json "$contenu")"
      ;;
    slack)
      printf '{"text":"%s"}' "$(notify_escape_json "$contenu")"
      ;;
    *)
      # Corps historique conserve pour ceux qui consomment deja ce JSON.
      printf '{"service":"%s","status":"%s","code":%s,"host":"%s","message":"%s"}' \
        "$(notify_escape_json "$service")" "$(notify_escape_json "$statut")" \
        "$code" "$(notify_escape_json "$host")" "$(notify_escape_json "$contenu")"
      ;;
  esac
}

notify_test_state_file() {
  local backup_root="${FABSUITE_BACKUP_DIR:-$HOME/backup-fabsuite}"
  printf '%s\n' "${backup_root}/notify-test.state"
}

run_notify_preview() {
  echo "===== Suite notify preview ====="
  notify_validate_selection || return 2

  local saved_format saved_mention saved_prefix saved_suffix source="saved"
  saved_format="$(notify_format)"
  saved_mention="$(notify_mention)"
  saved_prefix="${FABSUITE_NOTIFY_PREFIX:-}"
  saved_suffix="${FABSUITE_NOTIFY_SUFFIX:-}"
  if [[ "$NOTIFY_SELECTION_SET" -eq 1 ]]; then
    source="selection"
  fi

  # La selection affichee dans la modale prime : l'apercu et le test doivent
  # montrer exactement ce que l'operateur a sous les yeux, enregistre ou non.
  # Les valeurs sont resolues AVANT de masquer celles du fichier, sinon la
  # resolution lirait la locale vide (les fonctions bash sont portee dynamique).
  local format mention prefixe suffixe
  format="$(notify_selection_format)"
  mention="$(notify_selection_mention)"
  prefixe="$(notify_selection_prefix)"
  suffixe="$(notify_selection_suffix)"
  # Les variables locales masquent celles du fichier pour compose/payload.
  local FABSUITE_NOTIFY_FORMAT="$format" FABSUITE_NOTIFY_MENTION="$mention"
  local FABSUITE_NOTIFY_PREFIX="$prefixe" FABSUITE_NOTIFY_SUFFIX="$suffixe"

  local host message
  host="$(hostname 2>/dev/null || echo serveur)"
  format="$FABSUITE_NOTIFY_FORMAT"
  mention="$FABSUITE_NOTIFY_MENTION"
  message="$(notify_compose_message "FabLab Suite : la sauvegarde planifiee a echoue (code 1) sur ${host}. Consulte le journal : journalctl -u fabsuite-backup.service")"

  echo "[notify-preview] source=${source}"
  echo "[notify-preview] format=${format}"
  echo "[notify-preview] mention=${mention}"
  echo "[notify-preview] prefix=${FABSUITE_NOTIFY_PREFIX}"
  echo "[notify-preview] suffix=${FABSUITE_NOTIFY_SUFFIX}"
  echo "[notify-preview] saved_format=${saved_format}"
  echo "[notify-preview] saved_mention=${saved_mention}"
  echo "[notify-preview] saved_prefix=${saved_prefix}"
  echo "[notify-preview] saved_suffix=${saved_suffix}"
  echo "[notify-preview] begin"
  # Apercu : jamais envoye. La mention y figure en clair pour que l'operateur
  # voie exactement ce qui partirait un jour de panne.
  case "$mention" in
    everyone) printf '@everyone %s\n' "$message" ;;
    here) printf '@here %s\n' "$message" ;;
    *) printf '%s\n' "$message" ;;
  esac
  echo "[notify-preview] end"
  return 0
}

run_notify_test() {
  local webhook="${FABSUITE_NOTIFY_WEBHOOK_URL:-}"
  local email="${FABSUITE_NOTIFY_EMAIL:-}"
  local host format mention message payload http="" rc=0 envoye=0 detail=""
  local source="saved" saved_format

  echo "===== Suite notify test ====="
  notify_validate_selection || return 2

  saved_format="$(notify_format)"
  if [[ "$NOTIFY_SELECTION_SET" -eq 1 ]]; then
    source="selection"
  fi

  # La selection de la modale prime sur le fichier, sans l'ecrire. Resolution
  # avant le masquage des variables du fichier (portee dynamique bash).
  local sel_format sel_mention sel_prefixe sel_suffixe
  sel_format="$(notify_selection_format)"
  sel_mention="$(notify_selection_mention)"
  sel_prefixe="$(notify_selection_prefix)"
  sel_suffixe="$(notify_selection_suffix)"
  local FABSUITE_NOTIFY_FORMAT="$sel_format" FABSUITE_NOTIFY_MENTION="$sel_mention"
  local FABSUITE_NOTIFY_PREFIX="$sel_prefixe" FABSUITE_NOTIFY_SUFFIX="$sel_suffixe"

  if [[ "$NOTIFY_WEBHOOK_STDIN" -eq 1 ]]; then
    # URL hors ligne de commande : jamais visible dans `ps`.
    IFS= read -r webhook || true
    case "$webhook" in
      http://?*|https://?*) ;;
      *)
        echo "[notify-test] ok=0"
        echo "[notify-test] http_code="
        echo "[notify-test] format=${FABSUITE_NOTIFY_FORMAT}"
        echo "[notify-test] source=${source}"
        echo "[notify-test] detail=URL de webhook invalide : elle doit commencer par https:// (ou http:// sur un reseau local)."
        return 0
        ;;
    esac
    if [[ "$webhook" == *[[:space:][:cntrl:]]* ]]; then
      echo "[notify-test] ok=0"
      echo "[notify-test] http_code="
      echo "[notify-test] format=${FABSUITE_NOTIFY_FORMAT}"
      echo "[notify-test] source=${source}"
      echo "[notify-test] detail=URL de webhook invalide : elle contient un espace ou un caractere de controle."
      return 0
    fi
  fi

  if [[ -z "$webhook" && -z "$email" ]]; then
    echo "[notify-test] ok=0"
    echo "[notify-test] http_code="
    echo "[notify-test] detail=Aucune cible configuree : renseigne un webhook ou un e-mail dans la configuration des notifications."
    return 0
  fi

  host="$(hostname 2>/dev/null || echo serveur)"
  format="$FABSUITE_NOTIFY_FORMAT"
  mention="$FABSUITE_NOTIFY_MENTION"
  message="Test d'alerte FabLab Suite depuis ${host}. Ceci est un message de test : aucune panne n'est signalee."
  if [[ "$mention" != "none" ]]; then
    # Pas de jeton pingable dans un test, meme configure : la mention est
    # affichee avec un arobase pleine chasse, illisible par Discord/Slack.
    message="${message} (mention ＠${mention} volontairement non envoyee pour ce test)"
  fi
  message="$(notify_compose_message "$message")"

  if [[ -n "$webhook" ]]; then
    if command -v curl >/dev/null 2>&1; then
      # Le test ne touche jamais notify-<service>.state : l'anti-rebond des
      # vraies alertes reste intact.
      http="$(curl -sS --max-time 10 -X POST -H 'Content-Type: application/json' \
        --data "$(notify_build_payload test test 0 "$host" "$message" none)" \
        -o /dev/null -w '%{http_code}' "$webhook" 2>/dev/null)" || rc=$?
      if [[ "$rc" -eq 0 && "$http" =~ ^2[0-9][0-9]$ ]]; then
        envoye=1
        detail="Le webhook ${format} a accepte le message de test (HTTP ${http})."
      elif [[ "$rc" -ne 0 ]]; then
        detail="Impossible de joindre le webhook (curl code ${rc}). Verifie l'URL, le format et l'acces reseau du serveur."
      else
        detail="Le webhook a repondu HTTP ${http} : verifie l'URL et le format du webhook."
        if [[ "$format" == "generic" && "$http" == "400" ]]; then
          detail="${detail} Un webhook Discord refuse le JSON generique (« Cannot send an empty message ») : choisis le format Discord."
        fi
      fi
    else
      detail="curl absent sur le serveur : impossible d'envoyer le test webhook."
    fi
  fi

  if [[ -n "$email" ]]; then
    if notify_send_email "[FabLab Suite] test d'alerte - ${host}" "$message" "$email"; then
      envoye=1
      detail="${detail:+${detail} }E-mail de test accepte par le serveur mail."
    else
      detail="${detail:+${detail} }E-mail de test non envoye : ni mail ni sendmail utilisable sur le serveur."
    fi
  fi

  if [[ "$envoye" -eq 1 ]]; then
    echo "[notify-test] ok=1"
  else
    echo "[notify-test] ok=0"
  fi
  echo "[notify-test] http_code=${http}"
  echo "[notify-test] format=${format}"
  echo "[notify-test] source=${source}"
  echo "[notify-test] saved_format=${saved_format}"
  echo "[notify-test] detail=$(notify_escape_json "$detail")"

  # Trace du dernier test, lue par notify-status : un canal en echec ne doit
  # jamais etre affiche en vert dans le centre de controle.
  local state
  state="$(notify_test_state_file)"
  if { mkdir -p "$(dirname "$state")" \
      && printf 'TEST\nat=%s\nok=%s\nhttp=%s\ndetail=%s\n' \
        "$(date -Is)" "$([[ "$envoye" -eq 1 ]] && echo 1 || echo 0)" "$http" "$detail" >"${state}.tmp" \
      && mv -f -- "${state}.tmp" "$state"; } 2>/dev/null; then
    echo "[notify-test] state=${state}"
  else
    echo "[notify-test] state_error=impossible d'enregistrer le resultat du test (${state})"
  fi
  return 0
}


run_notify_failure() {
  local service="${NOTIFY_SERVICE:-}"
  local code="${NOTIFY_CODE:-}"
  local webhook="${FABSUITE_NOTIFY_WEBHOOK_URL:-}"
  local email="${FABSUITE_NOTIFY_EMAIL:-}"
  local host
  host="$(hostname 2>/dev/null || echo serveur)"

  if [[ -z "$service" || -z "$code" ]]; then
    echo "[notify] ERROR: --notify-service et --notify-code requis." >&2
    return 2
  fi
  notify_validate_service "$service" || return 2
  if [[ ! "$code" =~ ^[0-9]+$ ]]; then
    echo "[notify] ERROR: --notify-code doit etre numerique." >&2
    return 2
  fi

  echo "===== Suite notify failure ====="
  echo "[notify] service=${service} code=${code}"

  if [[ -z "$webhook" && -z "$email" ]]; then
    echo "[notify] aucune cible configuree (FABSUITE_NOTIFY_WEBHOOK_URL / FABSUITE_NOTIFY_EMAIL)"
    return 0
  fi

  # Anti-rebond : un seul envoi par serie d'echecs consecutifs. L'etat n'est
  # retire qu'apres une execution reussie (`notify-reset`, appele par les
  # ExecStopPost des unites), ce qui reautorise une alerte pour la panne
  # suivante.
  local state
  state="$(notify_state_file "$service")"
  if [[ -L "$state" ]]; then
    echo "[notify] ERROR: ${state} est un lien symbolique, anti-rebond refuse" >&2
    return 2
  fi
  if [[ -f "$state" ]]; then
    echo "[notify] anti-rebond: alerte deja envoyee pour cet echec (${state}) - pas de nouvel envoi"
    return 0
  fi

  local message
  message="$(notify_compose_message "FabLab Suite: ${service} planifie en echec (code ${code}) sur ${host}. Voir journalctl -u fabsuite-${service}.service")"
  local envoye=0

  # Une notification qui echoue ne doit jamais changer le resultat de l'unite.
  if [[ -n "$webhook" ]]; then
    if command -v curl >/dev/null 2>&1; then
      local payload
      payload="$(notify_build_payload "$service" failed "$code" "$host" "$message" "$(notify_mention)")"
      if curl -fsS --max-time 10 -X POST -H 'Content-Type: application/json' --data "$payload" "$webhook" >/dev/null 2>&1; then
        echo "[notify] webhook envoye"
        envoye=1
      else
        echo "[notify] ERROR webhook: envoi impossible (verifier FABSUITE_NOTIFY_WEBHOOK_URL)" >&2
      fi
    else
      echo "[notify] ERROR webhook: curl absent" >&2
    fi
  fi

  if [[ -n "$email" ]]; then
    local sujet="[FabLab Suite] ${service} en echec (code ${code}) - ${host}"
    if notify_send_email "$sujet" "$message" "$email"; then
      envoye=1
    fi
  fi

  # L'anti-rebond n'est arme que si au moins un envoi a reussi : un webhook
  # injoignable ou un mail absent est donc retente a l'execution suivante.
  if [[ "$envoye" -eq 1 ]]; then
    rm -f -- "${state}.tmp" 2>/dev/null || true
    if { mkdir -p "$(dirname "$state")" \
        && printf 'ECHEC %s service=%s code=%s\n' "$(date -Is)" "$service" "$code" >"${state}.tmp" \
        && mv -f -- "${state}.tmp" "$state"; } 2>/dev/null; then
      echo "[notify] anti-rebond arme (${state})"
    else
      echo "[notify] ERROR: anti-rebond non enregistre (${state})" >&2
    fi
  else
    echo "[notify] anti-rebond non arme: aucun envoi reussi, nouvelle tentative a la prochaine execution" >&2
  fi

  return 0
}

run_clear_markers() {
  echo "===== Suite clear markers ====="

  # Acquittement explicite, sous condition : verify-degrade n'est retire
  # qu'apres un `verify --all` sain, backup-failed qu'apres un snapshot valide
  # plus recent que l'echec. Un lien symbolique n'est jamais suivi.
  local backup_root="${FABSUITE_BACKUP_DIR:-$HOME/backup-fabsuite}"
  local backup_module=""
  backup_module="$(resolve_suite_backup_module || true)"

  local recent_snapshot=""
  if [[ -f "${backup_root}/backup-failed" && ! -L "${backup_root}/backup-failed" ]]; then
    if [[ -n "$backup_module" ]] && grep -q '^def lister_snapshots' "$backup_module"; then
      local derniere
      derniere="$(python3 "$backup_module" list --dest "$backup_root" 2>/dev/null | awk -F'|' '$2=="ok" {print $1; exit}')"
      if [[ -n "$derniere" && -f "${derniere%/}/manifest.json" && "${derniere%/}/manifest.json" -nt "${backup_root}/backup-failed" ]]; then
        recent_snapshot="$derniere"
      fi
    fi
  fi

  local verify_ok=0 verify_state="inconnu" verify_bilan=""
  if [[ -f "${backup_root}/verify-degrade" && ! -L "${backup_root}/verify-degrade" ]]; then
    if [[ -n "$backup_module" ]] && grep -q '^def verifier_snapshot' "$backup_module"; then
      local verify_code=0 verify_sortie=""
      verify_sortie="$(python3 "$backup_module" verify --dest "$backup_root" --all 2>&1)" || verify_code=$?
      verify_bilan="$(printf '%s\n' "$verify_sortie" | sed -n 's/^\[verify\] bilan: //p' | tail -n 1)"
      if [[ "$verify_code" -eq 0 ]]; then
        verify_ok=1
      elif [[ "$verify_code" -eq 3 ]]; then
        verify_state="code 3, ${verify_bilan:-snapshots invalides}; utilise « Mettre de cote les snapshots invalides » dans le GUI"
      else
        verify_state="code ${verify_code}, verification impossible; corrige la cause puis relance la verification"
      fi
    else
      verify_state="module sans verify"
    fi
  fi

  local nom marker
  local supprimes=0 absents=0 refuses=0 conserves=0 erreurs=0

  for nom in backup-failed verify-degrade; do
    marker="${backup_root}/${nom}"

    if [[ -L "$marker" ]]; then
      echo "[markers] refuse=${marker} (lien symbolique)"
      refuses=$((refuses + 1))
      continue
    fi
    if [[ ! -f "$marker" ]]; then
      echo "[markers] absent=${marker}"
      absents=$((absents + 1))
      continue
    fi
    if [[ "$nom" == "backup-failed" && -z "$recent_snapshot" ]]; then
      echo "[markers] conserve=${marker} (aucun backup reussi depuis l'echec; clique sur « Sauvegarder »)"
      conserves=$((conserves + 1))
      continue
    fi
    if [[ "$nom" == "verify-degrade" && "$verify_ok" -ne 1 ]]; then
      echo "[markers] conserve=${marker} (verify --all non sain: ${verify_state})"
      conserves=$((conserves + 1))
      continue
    fi

    if rm -f -- "$marker"; then
      echo "[markers] supprime=${marker}"
      supprimes=$((supprimes + 1))
    else
      echo "[markers] ERROR=${marker} (suppression impossible)" >&2
      erreurs=$((erreurs + 1))
    fi
  done

  echo "[markers] bilan=${supprimes} supprime(s), ${absents} absent(s), ${refuses} refuse(s), ${conserves} conserve(s)"
  [[ $((refuses + conserves + erreurs)) -eq 0 ]] || return 2
}

repo_exists() {
  local app="$1"
  [[ -d "${INSTALL_DIR}/${app}" && -f "${INSTALL_DIR}/${app}/docker-compose.yml" ]]
}

service_name_for_app() {
  local app="$1"
  case "$app" in
    FabHome) echo "fabhome" ;;
    Fabtrack) echo "fabtrack" ;;
    PretGo) echo "pretgo" ;;
    FabBoard) echo "fabboard" ;;
    FabInventory) echo "fabinventory" ;;
    *)
      echo ""
      ;;
  esac
}

attendre_sante_app() {
  # Attend que le conteneur de l'application soit sain.
  # Une app qui demarre mais reste « starting » ou « unhealthy » est un echec.
  local app="$1"
  local service delai etat i
  service="$(service_name_for_app "$app")"
  [[ -n "$service" ]] || return 1
  delai="${FABSUITE_HEALTH_TIMEOUT:-120}"
  for ((i = 0; i < delai; i += 2)); do
    etat="$(docker inspect "$service" --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' 2>/dev/null || true)"
    case "$etat" in
      healthy|running) return 0 ;;
      unhealthy|exited|dead) return 1 ;;
    esac
    sleep 2
  done
  return 1
}

port_for_app() {
  local app="$1"
  case "$app" in
    FabHome) echo "$FABHOME_PORT" ;;
    Fabtrack) echo "$FABTRACK_PORT" ;;
    PretGo) echo "$PRETGO_PORT" ;;
    FabBoard) echo "$FABBOARD_PORT" ;;
    FabInventory) echo "$FABINVENTORY_PORT" ;;
    *)
      echo ""
      ;;
  esac
}

with_repo() {
  local app="$1"
  shift
  (
    cd "${INSTALL_DIR}/${app}"
    docker compose --env-file "$ENV_FILE" "$@"
  )
}

compose_root() {
  (
    cd "${INSTALL_DIR}"
    docker compose --env-file "$ENV_FILE" "$@"
  )
}

bootstrap_repo() {
  local url="$GIT_REPO_URL"
  local target="${INSTALL_DIR}"

  if [[ -d "$target/.git" ]]; then
    echo "[suite] exists -> git fetch/reset"
    git -C "$target" fetch origin "$GIT_BRANCH"
    git -C "$target" reset --hard "origin/$GIT_BRANCH"
    # Rattrapage du bit executable : un fichier deja present sur le serveur
    # peut l'avoir perdu (upload, copie). Le mode du depot reste 100755.
    [[ -f "$target/fabsuite-ubuntu.sh" ]] && chmod +x "$target/fabsuite-ubuntu.sh"
    [[ -f "$target/fabsuite_beta.sh" ]] && chmod +x "$target/fabsuite_beta.sh"
    return 0
  fi

  if [[ -d "$target" ]]; then
    # Allow empty target dir created by install workflow.
    if [[ -z "$(find "$target" -mindepth 1 -maxdepth 1 -print -quit 2>/dev/null)" ]]; then
      require_valid_repo_url "$url" || exit 1
      rmdir "$target"
      echo "[suite] cloning from $url"
      git clone --branch "$GIT_BRANCH" "$url" "$target"
      return 0
    fi

    echo "ERROR: $target exists but is not a FabLab Suite repository"
    echo "Fix: set INSTALL_DIR to an empty folder, or clone the monorepo manually in INSTALL_DIR."
    exit 1
  fi

  require_valid_repo_url "$url" || exit 1
  echo "[suite] cloning from $url"
  git clone --branch "$GIT_BRANCH" "$url" "$target"
  [[ -f "$target/fabsuite-ubuntu.sh" ]] && chmod +x "$target/fabsuite-ubuntu.sh"
  [[ -f "$target/fabsuite_beta.sh" ]] && chmod +x "$target/fabsuite_beta.sh"
}

check_port_free() {
  local app="$1"
  local port
  port="$(port_for_app "$app")"
  [[ -z "$port" ]] && return 0

  # Un moteur injoignable rend `docker ps` muet : chaque port passerait pour un
  # occupant inconnu. Nommer la cause avant de parler des ports.
  if ! moteur_docker_repond; then
    echo "ERROR: [$app] moteur Docker injoignable ($(socket_docker_vise)) : les ports ne sont pas en cause. Fix: FABSUITE_DOCKER_HOST=unix:///run/snap.docker/docker.sock ./fabsuite-ubuntu.sh install"
    return 1
  fi

  # Check if the port is already in use by something other than this app's container.
  local service cible hote occupants nom
  service="$(service_name_for_app "$app")"
  cible="$(normaliser_socket_docker "$(socket_docker_vise)")"

  # Un port tenu par un conteneur d'un autre moteur n'est jamais le bon :
  # il servirait une ancienne image (doublon apt/snap).
  for hote in $(sockets_docker_autres); do
    occupants="$(conteneurs_public_port "$hote" "$port")"
    if [[ -n "$occupants" ]]; then
      echo "[garde-fou] ERROR: [$app] le port ${port} est tenu par le conteneur $(printf '%s' "$occupants" | tr '\n' ' ') sur l'autre moteur ${hote}."
      echo "[garde-fou] ACTION: demarrage refuse pour ne pas servir une ancienne image. Retire ce conteneur de ${hote}, puis relance install ou update."
      return 1
    fi
  done

  # Sur le moteur de la suite, seul le conteneur de cette application peut
  # publier le port attendu.
  occupants="$(conteneurs_public_port "$cible" "$port")"
  for nom in $occupants; do
    if [[ "$nom" != "$service" ]]; then
      echo "[garde-fou] ERROR: [$app] le port ${port} est tenu par le conteneur ${nom} sur ${cible}, pas par ${service}."
      echo "[garde-fou] ACTION: demarrage refuse. Arrete ou retire ce conteneur etranger, puis relance install ou update."
      return 1
    fi
  done

  local cid
  cid="$(docker ps -q -f "name=^/${service}$" 2>/dev/null || true)"

  if [[ -n "$cid" ]]; then
    # Our own container is running — that's fine, docker compose will handle it.
    return 0
  fi

  # Is the port occupied?
  if ss -ltn 2>/dev/null | grep -qE ":${port}\b"; then
    echo "ERROR: [$app] port $port is already in use."
    local pid_info
    pid_info="$(run_privileged ss -ltnp 2>/dev/null | grep -E ":${port}\b" | head -1 || true)"
    [[ -n "$pid_info" ]] && echo "  -> $pid_info"
    echo "  Fix: stop the process on port $port manually, or run cleanup-safe --confirm for named FabSuite containers"
    return 1
  fi
  return 0
}

start_app() {
  local app="$1"
  local service
  service="$(service_name_for_app "$app")"

  if ! check_port_free "$app"; then
    return 1
  fi

  echo "[$app] docker compose up -d --build"

  if with_repo "$app" up -d --build; then
    return 0
  fi

  # Common failure in mixed/legacy states: container name already reserved
  # by an old container not tracked by the current compose project.
  local cid
  cid="$(docker ps -aq -f "name=^/${service}$" 2>/dev/null || true)"
  if [[ -n "$cid" ]]; then
    echo "[WARN] [$app] container name '/${service}' already exists (cid=${cid}). Removing and retrying once..."
    if docker rm -f "$service" >/dev/null 2>&1; then
      with_repo "$app" up -d --build
      return $?
    fi
    echo "[WARN] [$app] failed to remove conflicting container '/${service}'."
  fi

  return 1
}

stop_app() {
  local app="$1"
  echo "[$app] docker compose down"
  with_repo "$app" down
}

update_app() {
  local app="$1"
  start_app "$app"
}

print_status() {
  printf '%-10s %-10s %-10s %-12s %s\n' "App" "Service" "State" "Health" "URL"
  printf '%-10s %-10s %-10s %-12s %s\n' "----------" "----------" "----------" "------------" "---------------------------"

  local app service cid state health port url
  read -r -a app_list <<< "$APPS"

  for app in "${app_list[@]}"; do
    service="$(service_name_for_app "$app")"
    port="$(port_for_app "$app")"
    url="http://localhost:${port}"

    if [[ -z "$service" ]]; then
      printf '%-10s %-10s %-10s %-12s %s\n' "$app" "?" "unknown" "-" "-"
      continue
    fi

    cid="$(docker ps -aq -f "name=^/${service}$")"
    if [[ -z "$cid" ]]; then
      printf '%-10s %-10s %-10s %-12s %s\n' "$app" "$service" "not-found" "-" "$url"
      continue
    fi

    state="$(docker inspect -f '{{.State.Status}}' "$cid" 2>/dev/null || echo "unknown")"
    health="$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}n/a{{end}}' "$cid" 2>/dev/null || echo "n/a")"

    printf '%-10s %-10s %-10s %-12s %s\n' "$app" "$service" "$state" "$health" "$url"
  done
}

regenerer_fiche_etat() {
  # Fiche d'etat de l'installation : ecrite par l'installateur et chaque
  # bascule, jamais editee a la main. Seule source des ports et conteneurs.
  local canal="${1:-${FABSUITE_CHANNEL:-stable}}"
  local marqueur="${HOME}/fabsuite-active-channel"
  local fiche="${FABSUITE_FICHE_FILE:-${HOME}/fabsuite-install-state.json}"
  local script="${SCRIPT_DIR}/fabsuite_fiche.py"
  if [[ ! -f "$script" ]]; then
    script="${INSTALL_DIR}/fabsuite_fiche.py"
  fi
  if [[ ! -f "$script" ]]; then
    echo "[fiche] ATTENTION: fabsuite_fiche.py introuvable, fiche d'etat non ecrite."
    return 0
  fi
  if ! command -v python3 >/dev/null 2>&1; then
    echo "[fiche] ATTENTION: python3 absent, fiche d'etat non ecrite."
    return 0
  fi
  local hote_docker=""
  hote_docker="$(valeur_env_fichier DOCKER_HOST 2>/dev/null || true)"
  if [[ -z "$hote_docker" ]]; then
    hote_docker="$(fiche_moteur_docker)"
  fi
  local args_docker=()
  if [[ -n "$hote_docker" ]]; then
    args_docker=(--docker-host "$hote_docker")
  fi
  if python3 "$script" regenerer --env-file "$ENV_FILE" --channel "$canal" \
    --install-dir "${INSTALL_DIR:-}" --marqueur "$marqueur" --fiche "$fiche" \
    "${args_docker[@]}" >/dev/null; then
    echo "[fiche] Fiche d'etat de l'installation ecrite: $fiche"
  else
    echo "[fiche] ATTENTION: fiche d'etat non ecrite."
  fi
  return 0
}

fiche_valeur_app() {
  local fiche="${FABSUITE_FICHE_FILE:-${HOME}/fabsuite-install-state.json}"
  local app="$1" cle="$2"
  [[ -f "$fiche" ]] || return 0
  command -v python3 >/dev/null 2>&1 || return 0
  python3 - "$fiche" "$app" "$cle" <<'PY'
try:
    import json
    import sys

    with open(sys.argv[1], encoding='utf-8', errors='replace') as flux:
        fiche = json.load(flux)
    valeur = (fiche.get('apps') or {}).get(sys.argv[2], {}).get(sys.argv[3], '')
    if valeur is not None:
        print(valeur)
except Exception:
    pass
PY
}

fiche_moteur_docker() {
  local fiche="${FABSUITE_FICHE_FILE:-${HOME}/fabsuite-install-state.json}"
  [[ -f "$fiche" ]] || return 0
  command -v python3 >/dev/null 2>&1 || return 0
  python3 - "$fiche" <<'PY'
try:
    import json
    import sys

    with open(sys.argv[1], encoding='utf-8', errors='replace') as flux:
        fiche = json.load(flux)
    valeur = fiche.get('docker_host') or ''
    if isinstance(valeur, str):
        print(valeur.strip())
except Exception:
    pass
PY
}

autoregister_suite_apps() {
  # Auto-registers Fabtrack, PretGo, FabBoard and FabInventory in FabHome via its REST API.
  # Safe to call multiple times (skips already-registered URLs).
  # $1=1 (strict) : retourne 1 si FabHome est injoignable ou si un POST echoue,
  # pour que le bouton « Reenregistrer les sources » ne mente jamais.
  local strict="${1:-0}" rc=0
  local fabhome_url="http://localhost:${FABHOME_PORT:-3001}"
  local register_host register_scheme

  # Optional browser/public host override for links stored in FabHome.
  # Useful when the helper runs remotely over SSH and localhost links would be wrong.
  register_host="${FABHOME_REGISTER_HOST:-}"
  register_scheme="${FABHOME_REGISTER_SCHEME:-http}"
  register_host="${register_host#http://}"
  register_host="${register_host#https://}"
  register_host="${register_host%%/*}"

  if [[ -z "$register_host" ]]; then
    register_host="$(ip route get 1.1.1.1 2>/dev/null | awk '{for(i=1;i<=NF;i++) if ($i=="src") {print $(i+1); exit}}')"
    if [[ -z "$register_host" ]]; then
      register_host="$(hostname -I 2>/dev/null | awk '{print $1}')"
    fi
    if [[ -n "$register_host" ]]; then
      echo "Auto-registration host detected: $register_host"
    fi
  else
    echo "Auto-registration host override: $register_host"
  fi

  echo "Auto-registration: waiting for FabHome at $fabhome_url ..."
  local i
  for i in $(seq 1 30); do
    if curl -sf -o /dev/null "${fabhome_url}/api/suite/apps" 2>/dev/null; then
      break
    fi
    sleep 2
  done

  if ! curl -sf -o /dev/null "${fabhome_url}/api/suite/apps" 2>/dev/null; then
    echo "WARNING: FabHome not reachable — skipping auto-registration"
    if [[ "$strict" == "1" ]]; then
      return 1
    fi
    return 0
  fi

  local existing
  existing="$(curl -sf "${fabhome_url}/api/suite/apps" 2>/dev/null || echo '[]')"

  echo "Registering suite apps in FabHome..."
  local can_parse_existing
  can_parse_existing=0
  if command -v python3 >/dev/null 2>&1; then
    can_parse_existing=1
  else
    echo "  [INFO] python3 absent: migration auto des URLs existantes (par app_id) ignorée"
  fi

  local entry app rest expected_app_id url local_port local_url result j app_existing_id app_existing_url register_http register_tmp sonde
  for entry in \
    "Fabtrack|fabtrack|${FABTRACK_URL:-http://host.docker.internal:${FABTRACK_PORT:-5555}}|${FABTRACK_PORT:-5555}" \
    "PretGo|pretgo|${PRETGO_URL:-http://host.docker.internal:${PRETGO_PORT:-5000}}|${PRETGO_PORT:-5000}" \
    "FabBoard|fabboard|${FABBOARD_URL:-http://host.docker.internal:${FABBOARD_PORT:-5580}}|${FABBOARD_PORT:-5580}" \
    "FabInventory|fabinventory|${FABINVENTORY_URL:-http://host.docker.internal:${FABINVENTORY_PORT:-5590}}|${FABINVENTORY_PORT:-5590}"; do
    app="${entry%%|*}"
    rest="${entry#*|}"
    expected_app_id="${rest%%|*}"
    rest="${rest#*|}"
    url="${rest%%|*}"
    local_port="${rest##*|}"
    url="${url%/}"

    local fiche_port fiche_url fiche_health
    fiche_port="$(fiche_valeur_app "$expected_app_id" port)"
    fiche_url="$(fiche_valeur_app "$expected_app_id" public_url)"
    fiche_health="$(fiche_valeur_app "$expected_app_id" health_url)"
    if [[ -n "$fiche_port" ]]; then
      local_port="$fiche_port"
    fi
    if [[ -n "$fiche_url" ]]; then
      url="${fiche_url%/}"
    elif [[ -n "$register_host" ]]; then
      # Force a browser/network-friendly URL in FabHome registrations.
      url="${register_scheme}://${register_host}:${local_port}"
    fi

    sonde="/api/fabsuite/health"
    if [[ "$expected_app_id" == "fabinventory" ]]; then
      sonde="/admin/login"
    fi
    if [[ -n "$fiche_health" ]]; then
      local_url="$fiche_health"
    else
      local_url="http://localhost:${local_port}${sonde}"
    fi

    if echo "$existing" | grep -qF "$url"; then
      echo "  [$app] already registered"
      continue
    fi

    app_existing_id=""
    app_existing_url=""
    if [[ "$can_parse_existing" -eq 1 ]]; then
      app_existing_id="$(python3 - "$existing" "$expected_app_id" <<'PY'
import json
import sys

try:
    rows = json.loads(sys.argv[1] if len(sys.argv) > 1 else '[]')
except Exception:
    rows = []
target = (sys.argv[2] if len(sys.argv) > 2 else '').strip().lower()
for row in rows:
    rid = row.get('id')
    app_id = str(row.get('app_id', '')).strip().lower()
    if target and app_id == target and rid is not None:
        print(str(rid))
        break
PY
  )"

      app_existing_url="$(python3 - "$existing" "$expected_app_id" <<'PY'
import json
import sys

try:
    rows = json.loads(sys.argv[1] if len(sys.argv) > 1 else '[]')
except Exception:
    rows = []
target = (sys.argv[2] if len(sys.argv) > 2 else '').strip().lower()
for row in rows:
    app_id = str(row.get('app_id', '')).strip().lower()
    if target and app_id == target:
        print(str(row.get('url', '')).rstrip('/'))
        break
PY
   )"
    fi

    if [[ -n "$app_existing_id" && "$app_existing_url" != "$url" ]]; then
      if curl -sf -X DELETE "${fabhome_url}/api/suite/apps/${app_existing_id}" >/dev/null 2>&1; then
        echo "  [$app] updating URL ${app_existing_url} -> ${url}"
        existing="$(curl -sf "${fabhome_url}/api/suite/apps" 2>/dev/null || echo '[]')"
      else
        echo "  WARNING: [$app] impossible de supprimer l'ancienne entrée id=${app_existing_id}"
      fi
    fi

    # Wait up to 30s for the app itself to be ready before registering.
    for j in $(seq 1 15); do
      if curl -sf -o /dev/null "$local_url" 2>/dev/null; then break; fi
      sleep 2
    done

    if ! curl -sf -o /dev/null "$local_url" 2>/dev/null; then
      echo "  WARNING: [$app] endpoint santé indisponible (${local_url}) — enregistrement reporté"
      rc=1
      continue
    fi

    register_tmp="$(mktemp)"
    register_http="$(curl -sS -o "$register_tmp" -w '%{http_code}' -X POST "${fabhome_url}/api/suite/apps" \
      -H 'Content-Type: application/json' \
      -d "{\"url\": \"$url\"}" 2>/dev/null || echo '000')"
    result="$(cat "$register_tmp" 2>/dev/null || true)"
    rm -f "$register_tmp"

    if [[ "$register_http" =~ ^20[0-9]$ ]] && echo "$result" | grep -q '"ok":true'; then
      echo "  [$app] registered OK -> $url"
    else
      if [[ -z "$result" ]]; then
        result='{"error":"curl failed"}'
      fi
      echo "  WARNING: [$app] registration failed (HTTP ${register_http}): $result"
      rc=1
    fi
  done
  return "$rc"
}

run_reset_password() {
  require_cmd python3

  if [[ -z "${CLEANUP_CONFIRM:-}" ]]; then
    echo "ERREUR: réinitialisation refusée sans confirmation explicite."
    echo "Relancez avec --confirm : ./fabsuite-ubuntu.sh reset-password --confirm"
    return 1
  fi

  local admin_script="${INSTALL_DIR}/suite_admin.py"
  if [[ ! -f "$admin_script" ]]; then
    admin_script="${SCRIPT_DIR}/suite_admin.py"
  fi
  if [[ ! -f "$admin_script" ]]; then
    echo "ERREUR: suite_admin.py introuvable. Lancez update puis réessayez."
    return 1
  fi

  local data_dir
  local data_path="${PRETGO_DATA_PATH:-./docker-data/data}"
  data_dir="$(resolve_bind_source_path "PretGo" "$data_path")"
  # Le compose racine accepte aussi un chemin relatif a la racine du monorepo
  # (ex. ./PretGo/docker-data/data). On ne l'utilise que si le chemin relatif
  # a l'application n'existe pas, pour ne jamais changer le volume par erreur.
  if [[ ! -d "$data_dir" && "$data_path" != /* ]]; then
    local root_candidate="${INSTALL_DIR}/${data_path#./}"
    if [[ -d "$root_candidate" ]]; then
      data_dir="$root_candidate"
    fi
  fi
  if [[ ! -d "$data_dir" ]]; then
    echo "ERREUR: dossier de données PretGo introuvable : $data_dir"
    echo "Vérifiez PRETGO_DATA_PATH dans $ENV_FILE ou lancez d'abord install."
    return 1
  fi
  if [[ ! -f "${data_dir}/admin_auth.json" ]]; then
    echo "ERREUR: compte administrateur introuvable : ${data_dir}/admin_auth.json"
    echo "Restaurez une sauvegarde avant de réinitialiser le mot de passe."
    return 1
  fi

  echo "[reset-password] Compte admin PretGo"
  echo "[reset-password] Données : $data_dir"
  echo "[reset-password] L'application peut rester démarrée ou arrêtée."

  if [[ -n "${RESET_GENERATE:-}" && -n "${RESET_PASSWORD_STDIN:-}" ]]; then
    echo "ERREUR: choisissez --generate ou --password-stdin, pas les deux."
    return 1
  fi

  if [[ -n "${RESET_GENERATE:-}" ]]; then
    if ! python3 "$admin_script" auth reset --app pretgo \
      --data-dir "$data_dir" --yes --generate; then
      echo "ERREUR: réinitialisation impossible. Vérifie les droits du dossier de données PretGo, puis réessaie."
      return 1
    fi
    return 0
  fi

  local mot_de_passe confirmation
  if [[ -n "${RESET_PASSWORD_STDIN:-}" ]]; then
    IFS= read -r mot_de_passe || true
    confirmation="$mot_de_passe"
  else
    if [[ ! -t 0 ]]; then
      echo "ERREUR: aucun terminal interactif pour saisir le mot de passe."
      echo "Utilisez --generate ou --password-stdin."
      return 1
    fi
    read -rsp "Nouveau mot de passe admin PretGo : " mot_de_passe
    echo
    read -rsp "Confirmer le nouveau mot de passe : " confirmation
    echo
  fi
  if [[ -z "$mot_de_passe" ]]; then
    echo "ERREUR: mot de passe vide, aucune modification."
    unset mot_de_passe confirmation
    return 1
  fi
  if [[ "$mot_de_passe" != "$confirmation" ]]; then
    echo "ERREUR: les deux saisies ne correspondent pas, aucune modification."
    unset mot_de_passe confirmation
    return 1
  fi

  if ! printf '%s\n' "$mot_de_passe" | python3 "$admin_script" auth reset \
    --app pretgo --data-dir "$data_dir" --yes --password-stdin; then
    unset mot_de_passe confirmation
    echo "ERREUR: réinitialisation impossible. Vérifie les droits du dossier de données PretGo, puis réessaie."
    return 1
  fi
  unset mot_de_passe confirmation
  echo "[reset-password] Terminé. Les sessions admin ouvertes seront refusées."
}


# ── Réinitialisation admin : hôte, ou Docker en root ────────────────────────
# Le compte SSH peut ne pas avoir sudo (serveur tenu par quelqu'un d'autre).
# Les fichiers de données sont alors écrits par les conteneurs, donc par root :
# l'hôte refuse l'écriture. Docker reste utilisable sans sudo : un conteneur
# jetable en root fait le même travail, avec le même module et les mêmes
# arguments. Le JSON préfixé `[suite-admin] ` ne change pas.

suite_admin_hote_inscriptible() {
  # Un dossier doit être inscriptible ; un fichier existant doit être lisible
  # et inscriptible. Un seul refus suffit à passer par Docker.
  local cible
  for cible in "$@"; do
    if [[ -d "$cible" ]]; then
      # Un dossier « inscriptible » mais sans +x ne permet pas de creer un
      # fichier temporaire : c'est Docker qu'il faut.
      [[ -w "$cible" && -x "$cible" ]] || return 1
    else
      [[ -r "$cible" && -w "$cible" ]] || return 1
    fi
  done
  return 0
}

suite_admin_image_docker() {
  # Image qui contient déjà python3 : celle d'une application de la suite.
  # Rien n'est téléchargé, le serveur peut être hors ligne.
  local service image=""
  if [[ -n "${FABSUITE_ADMIN_IMAGE:-}" ]]; then
    printf '%s' "$FABSUITE_ADMIN_IMAGE"
    return 0
  fi
  for service in fabhome fabtrack pretgo fabboard fabinventory; do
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

suite_admin_proprietaire() {
  stat -c '%U:%G (uid %u, gid %g)' "$1" 2>/dev/null || echo "propriétaire inconnu"
}

keycloak_install_dir() {
  printf '%s' "${INSTALL_DIR:-$SCRIPT_DIR}"
}

keycloak_script_path() {
  # Le module envoye par le GUI dans le dossier du helper (SCRIPT_DIR) gagne :
  # il porte le compose Keycloak autonome, meme si le depot installe n'a pas
  # encore ete mis a jour.
  if [[ -f "${SCRIPT_DIR}/fabsuite_keycloak.py" ]]; then
    printf '%s' "${SCRIPT_DIR}/fabsuite_keycloak.py"
    return 0
  fi
  printf '%s' "$(keycloak_install_dir)/fabsuite_keycloak.py"
}

keycloak_base_dir() {
  printf '%s' "${FABSUITE_KEYCLOAK_DIR:-$(keycloak_install_dir)/keycloak}"
}

run_keycloak() {
  require_cmd python3
  local script base sous code=0
  script="$(keycloak_script_path)"
  base="$(keycloak_base_dir)"
  if [[ ! -f "$script" ]]; then
    echo "[keycloak] ERREUR: fabsuite_keycloak.py introuvable. Lance une mise a jour de la suite."
    return 2
  fi
  sous="${ACTION#keycloak-}"
  local -a args=(--base "$base")
  if [[ -n "${ENV_FILE:-}" && -f "$ENV_FILE" ]]; then
    args+=(--env-file "$ENV_FILE")
  fi

  if [[ "$sous" == "restore" ]]; then
    local backup_module backup_root snapshot staging
    backup_module="$(resolve_suite_backup_module || true)"
    if [[ -z "$backup_module" ]]; then
      echo "[keycloak] ERREUR: suite_backup.py introuvable. Lance une mise a jour de la suite."
      return 2
    fi
    backup_root="${FABSUITE_BACKUP_DIR:-$HOME/backup-fabsuite}"
    snapshot="${RESTORE_SNAPSHOT:-}"
    if [[ -z "$snapshot" ]]; then
      snapshot="$(python3 "$backup_module" list --dest "$backup_root" 2>/dev/null | awk -F'|' '$2=="valide"{p=$1} END{print p}')"
      if [[ -z "$snapshot" ]]; then
        echo "[keycloak] ERREUR: aucun snapshot valide dans ${backup_root}. Lance une sauvegarde puis reessaie."
        return 2
      fi
    fi
    staging="$(mktemp -d "${TMPDIR:-/tmp}/fabsuite-kc-restore.XXXXXX")"
    if ! python3 "$backup_module" restore --snapshot "$snapshot" --dest "$staging" --source "FabSuite/keycloak" >/dev/null; then
      rm -rf "$staging"
      echo "[keycloak] ERREUR: la sauvegarde Keycloak n'a pas pu etre extraite de ${snapshot}."
      return 2
    fi
    echo "[keycloak] restauration depuis ${snapshot} (base et realm)"
    python3 "$script" "${args[@]}" restore --from "${staging}/FabSuite/keycloak" || code=$?
    rm -rf "$staging"
    return "$code"
  fi

  if [[ "$sous" == "external" ]]; then
    if [[ "$KEYCLOAK_SECRET_STDIN" == "1" ]]; then
      local secret=""
      IFS= read -r secret || true
      printf '%s
' "$secret" | python3 "$script" "${args[@]}" external         --url "$KEYCLOAK_URL" --realm "$KEYCLOAK_REALM"         --client-id "$KEYCLOAK_CLIENT_ID" --secret-stdin || code=$?
    else
      python3 "$script" "${args[@]}" external         --url "$KEYCLOAK_URL" --realm "$KEYCLOAK_REALM"         --client-id "$KEYCLOAK_CLIENT_ID" || code=$?
    fi
    return "$code"
  fi

  if [[ "$sous" == "install" || "$sous" == "reinstall" ]]; then
    if [[ "$KEYCLOAK_ADMIN_PASSWORD_STDIN" == "1" ]]; then
      local admin_password=""
      IFS= read -r admin_password || true
      printf '%s\n' "$admin_password" | python3 "$script" "${args[@]}" "$sous" --admin-password-stdin || code=$?
      return "$code"
    fi
  fi
  if [[ "$sous" == "update" && -n "$KEYCLOAK_VERSION_ARG" ]]; then
    args+=(--version "$KEYCLOAK_VERSION_ARG")
  fi
  if [[ "$sous" == "app-env" ]]; then
    args+=(--issuer "$KEYCLOAK_ISSUER_ARG")
    if [[ -n "$KEYCLOAK_REDIRECT_URL_ARG" ]]; then
      args+=(--redirect-url "$KEYCLOAK_REDIRECT_URL_ARG")
    fi
    if [[ -n "$KEYCLOAK_APPS_ARG" ]]; then
      args+=(--apps "$KEYCLOAK_APPS_ARG")
    fi
  fi
  if [[ "$sous" == "logs" ]]; then
    args+=(--lines 100)
  fi
  python3 "$script" "${args[@]}" "$sous" || code=$?
  return "$code"
}

# Exporte base + realm dans keycloak/backup avant le snapshot de la suite.
# Best effort : Keycloak absent ou arrete est un simple avertissement, la
# sauvegarde des cinq applications continue.
run_keycloak_backup_export() {
  local script base
  local -a args
  script="$(keycloak_script_path)"
  base="$(keycloak_base_dir)"
  [[ -f "$script" ]] || return 0
  [[ -f "${base}/config.json" ]] || return 0
  if grep -q '"external"' "${base}/config.json" 2>/dev/null; then
    return 0
  fi
  args=(--base "$base")
  if [[ -n "${ENV_FILE:-}" && -f "$ENV_FILE" ]]; then
    args+=(--env-file "$ENV_FILE")
  fi
  if ! python3 "$script" "${args[@]}" backup-export --dest "${base}/backup" >/tmp/fabsuite-keycloak-export.log 2>&1; then
    echo "[backup] ATTENTION: export Keycloak incomplet (base ou realm) : $(tail -n 1 /tmp/fabsuite-keycloak-export.log 2>/dev/null || true)"
  fi
  rm -f /tmp/fabsuite-keycloak-export.log
}

suite_admin_prepare_dirs() {
  # Résout les cinq dossiers de données du canal stable. Les variables
  # globales SUITE_ADMIN_* sont ensuite partagées par l'état et le reset.
  SUITE_ADMIN_SCRIPT="${INSTALL_DIR}/suite_admin.py"
  if [[ ! -f "$SUITE_ADMIN_SCRIPT" ]]; then
    SUITE_ADMIN_SCRIPT="${SCRIPT_DIR}/suite_admin.py"
  fi
  if [[ ! -f "$SUITE_ADMIN_SCRIPT" ]]; then
    echo "[suite-admin] ERREUR: suite_admin.py introuvable. Lancez update puis réessayez."
    return 1
  fi

  local entree app_name var_name raw_path valeur dossier dirs="" absents=""
  SUITE_ADMIN_DOSSIERS=()
  SUITE_ADMIN_CIBLES=()
  for entree in \
    "FabHome|FABHOME_DATA_PATH|./data" \
    "Fabtrack|FABTRACK_DATA_PATH|./docker-data/data" \
    "PretGo|PRETGO_DATA_PATH|./docker-data/data" \
    "FabBoard|FABBOARD_DATA_PATH|./docker-data/data"; do
    app_name="${entree%%|*}"
    var_name="${entree#*|}"
    var_name="${var_name%%|*}"
    raw_path="${entree##*|}"
    valeur="${!var_name:-$raw_path}"
    dossier="$(resolve_bind_source_path "$app_name" "$valeur")"
    if [[ -d "$dossier" ]]; then
      dirs="${dirs}${app_name,,}=${dossier},"
      SUITE_ADMIN_DOSSIERS+=("$dossier")
    else
      absents="${absents}${app_name}, "
    fi
  done
  dirs="${dirs%,}"

  # FabInventory est une base SQLite : suite_admin la localise avec cette
  # variable, même application arrêtée. Aucun autre moyen n'est deviné ici.
  local inv_data=""
  inv_data="$(resolve_bind_source_path "FabInventory" "${FABINVENTORY_DATA_PATH:-./docker-data/data}")"
  if [[ ! -d "$inv_data" ]]; then
    absents="${absents}FabInventory, "
  fi

  SUITE_ADMIN_DIRS="$dirs"
  SUITE_ADMIN_ABSENTS="$absents"
  SUITE_ADMIN_INV_DB="${inv_data}/fabinventory.db"
  if [[ -n "$absents" || -z "$dirs" ]]; then
    absents="${absents%, }"
    echo "[suite-admin] ERREUR: dossier de données absent pour ${absents:-aucune application}."
    echo "[suite-admin] Rien n'a été modifié. Lancez d'abord install, puis réessayez."
    return 1
  fi
  export FABINVENTORY_DB_PATH="$SUITE_ADMIN_INV_DB"
  for dossier in "${SUITE_ADMIN_DOSSIERS[@]}"; do
    SUITE_ADMIN_CIBLES+=("$dossier")
    if [[ -f "${dossier}/admin_auth.json" ]]; then
      SUITE_ADMIN_CIBLES+=("${dossier}/admin_auth.json")
    fi
  done
  SUITE_ADMIN_CIBLES+=("$inv_data")
  if [[ -f "$SUITE_ADMIN_INV_DB" ]]; then
    SUITE_ADMIN_CIBLES+=("$SUITE_ADMIN_INV_DB")
  fi
  return 0
}

suite_admin_hote_lisible() {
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

suite_admin_docker_image_ou_erreur() {
  local image=""
  SUITE_ADMIN_IMAGE=""
  image="$(suite_admin_image_docker || true)"
  if [[ -z "$image" ]]; then
    echo "[suite-admin] ERREUR: docker répond, mais aucune image de la suite n'est disponible pour lancer python3 en root (images attendues : fabhome, fabtrack, pretgo, fabboard, fabinventory)."
    echo "[suite-admin] ACTION: lance « ./fabsuite-ubuntu.sh install » (ou update) pour construire les images, puis réessaie. Rien n'a été modifié."
    return 1
  fi
  SUITE_ADMIN_IMAGE="$image"
}

suite_admin_docker_montages() {
  local dossier
  SUITE_ADMIN_MONTAGES=()
  for dossier in "${SUITE_ADMIN_DOSSIERS[@]}"; do
    SUITE_ADMIN_MONTAGES+=(-v "${dossier}:${dossier}")
  done
  local inv_data="${SUITE_ADMIN_INV_DB%/*}"
  SUITE_ADMIN_MONTAGES+=(-v "${inv_data}:${inv_data}")
  # Le module vient de l'hôte, en lecture seule : une seule version du code.
  SUITE_ADMIN_MONTAGES+=(-v "${SUITE_ADMIN_SCRIPT}:/opt/fabsuite/suite_admin.py:ro")
}

run_suite_admin_state() {
  require_cmd python3
  suite_admin_prepare_dirs || return 1
  local admin_script="$SUITE_ADMIN_SCRIPT"
  local dirs="$SUITE_ADMIN_DIRS"
  local sortie code=0
  if suite_admin_hote_lisible "${SUITE_ADMIN_CIBLES[@]}"; then
    sortie="$(python3 "$admin_script" auth state --app all \
      --data-dirs "$dirs" --json 2>&1)" || code=$?
  else
    if ! command -v docker >/dev/null 2>&1; then
      echo "[suite-admin] ERREUR: les dossiers de données ne sont pas lisibles par le compte SSH, et docker est absent."
      echo "[suite-admin] ACTION: un administrateur doit rendre ces dossiers lisibles à $(id -un), ou installer docker et ajouter ton compte au groupe docker."
      return 1
    fi
    if ! moteur_docker_repond; then
      echo "[suite-admin] ERREUR: le moteur Docker ne répond pas ($(socket_docker_vise 2>/dev/null || echo 'socket docker'))."
      echo "[suite-admin] ACTION: démarre Docker sur le serveur (« sudo systemctl start docker »), puis réessaie."
      return 1
    fi
    suite_admin_docker_image_ou_erreur || return 1
    local image="$SUITE_ADMIN_IMAGE"
    suite_admin_docker_montages
    sortie="$(docker run --rm -u 0 --network none -w / \
      -e "FABINVENTORY_DB_PATH=$SUITE_ADMIN_INV_DB" \
      "${SUITE_ADMIN_MONTAGES[@]}" \
      --entrypoint python3 "$image" /opt/fabsuite/suite_admin.py \
      auth state --app all --data-dirs "$dirs" --json 2>&1)" || code=$?
  fi
  printf '%s\n' "$sortie" | sed 's/^/[suite-admin] /'
  if [[ $code -ne 0 ]]; then
    echo "[suite-admin] ERREUR: l'état des comptes de secours n'a pas pu être lu (code $code)."
  fi
  return "$code"
}

run_reset_suite_admin() {
  require_cmd python3

  if [[ -z "${CLEANUP_CONFIRM:-}" ]]; then
    echo "[suite-admin] ERREUR: réinitialisation refusée sans confirmation explicite."
    echo "[suite-admin] Relancez avec --confirm : ./fabsuite-ubuntu.sh reset-suite-admin --confirm"
    return 1
  fi
  if [[ "${RESET_GENERATE:-}" == "1" && "${RESET_PASSWORD_STDIN:-}" == "1" ]]; then
    echo "[suite-admin] ERREUR: choisir --generate ou --password-stdin, pas les deux."
    return 1
  fi
  if [[ "${RESET_GENERATE:-}" != "1" && "${RESET_PASSWORD_STDIN:-}" != "1" ]]; then
    echo "[suite-admin] ERREUR: indique --password-stdin (mot de passe fourni par stdin) ou --generate."
    return 1
  fi

  suite_admin_prepare_dirs || return 1
  local admin_script="$SUITE_ADMIN_SCRIPT"
  local dirs="$SUITE_ADMIN_DIRS"
  local inv_data="${SUITE_ADMIN_INV_DB%/*}"
  local -a args=(auth reset --app all --data-dirs "$dirs" --json --yes)
  if [[ -n "${SUITE_ADMIN_USERNAME:-}" ]]; then
    args+=(--username "$SUITE_ADMIN_USERNAME")
  fi
  if [[ "${RESET_PASSWORD_STDIN:-}" == "1" ]]; then
    args+=(--password-stdin --no-force-change --i-know)
  else
    args+=(--generate --show-password)
  fi

  local sortie code=0
  if suite_admin_hote_inscriptible "${SUITE_ADMIN_CIBLES[@]}"; then
    echo "[suite-admin] Compte admin partagé des cinq applications"
    echo "[suite-admin] Les applications peuvent rester démarrées ou arrêtées."
    # `|| code=$?` est indispensable : sans lui, set -e coupe le script et le
    # JSON déjà écrit ne serait jamais affiché.
    sortie="$(python3 "$admin_script" "${args[@]}" 2>&1)" || code=$?
  else
    # Le compte SSH ne peut pas écrire : Docker, en root, avec le même module.
    if ! command -v docker >/dev/null 2>&1; then
      echo "[suite-admin] ERREUR: le compte SSH ne peut pas écrire dans les dossiers de données, et docker est absent."
      local cible
      for cible in "${SUITE_ADMIN_CIBLES[@]}"; do
        echo "[suite-admin]   $cible, propriétaire $(suite_admin_proprietaire "$cible")"
      done
      echo "[suite-admin] ACTION: un administrateur doit lancer « sudo chown -R $(id -un):$(id -gn) <dossier> » sur ces dossiers, ou installer docker et ajouter ton compte au groupe docker. Rien n'a été modifié."
      return 1
    fi
    local docker_erreur=""
    if ! moteur_docker_repond; then
      docker_erreur="$(docker info 2>&1 || true)"
      case "$docker_erreur" in
        *[Pp]ermission\ denied*)
          echo "[suite-admin] ERREUR: docker est installé mais ton compte ne peut pas le lancer sans sudo."
          echo "[suite-admin] ACTION: demande à un administrateur d'ajouter ton compte au groupe docker (« sudo usermod -aG docker $(id -un) »), puis reconnecte-toi. Rien n'a été modifié."
          ;;
        *)
          echo "[suite-admin] ERREUR: le moteur Docker ne répond pas ($(socket_docker_vise 2>/dev/null || echo 'socket docker'))."
          echo "[suite-admin] ACTION: démarre Docker sur le serveur (« sudo systemctl start docker »), puis réessaie. Rien n'a été modifié."
          ;;
      esac
      return 1
    fi
    suite_admin_docker_image_ou_erreur || return 1
    local image="$SUITE_ADMIN_IMAGE"
    suite_admin_docker_montages
    echo "[suite-admin] Méthode : Docker (conteneur root jetable, image ${image}), car le compte SSH ne peut pas écrire dans les dossiers de données."
    echo "[suite-admin] Compte admin partagé des cinq applications"
    echo "[suite-admin] Les applications peuvent rester démarrées ou arrêtées."
    sortie="$(docker run --rm -i -u 0 --network none -w / \
      -e "FABINVENTORY_DB_PATH=$SUITE_ADMIN_INV_DB" \
      "${SUITE_ADMIN_MONTAGES[@]}" \
      --entrypoint python3 "$image" /opt/fabsuite/suite_admin.py \
      "${args[@]}" 2>&1)" || code=$?
  fi
  printf '%s\n' "$sortie" | sed 's/^/[suite-admin] /'
  if [[ $code -ne 0 ]]; then
    if printf '%s' "$sortie" | grep -q '"results"'; then
      # Erreurs app par app : l'action dépend de la cause nommée.
      echo "[suite-admin] ACTION: si une erreur parle de droits ou de base en lecture seule, un administrateur doit rendre ces fichiers au compte qui fait tourner les applications ; sinon corrige le fichier nommé, puis réessaie."
    else
      echo "[suite-admin] ERREUR: la réinitialisation n'a pas pu démarrer (code $code)."
      echo "[suite-admin] ACTION: vérifie que « docker run --rm alpine true » marche sans sudo, puis relance « install » pour reconstruire l'image FabHome."
    fi
    echo "[suite-admin] Réinitialisation incomplète : certaines applications ont échoué."
  fi
  return "$code"
}

operation_lock_file() {
  if [[ -n "${FABSUITE_OPERATION_LOCK_FILE:-}" ]]; then
    printf '%s' "$FABSUITE_OPERATION_LOCK_FILE"
    return 0
  fi
  printf '%s/.fabsuite-operation-%s.lock' "${TMPDIR:-/tmp}" "$(id -u)"
}

# Un seul install/update a la fois sur le serveur. Deux GUI ou deux personnes
# peuvent lancer la meme operation : le verrou serveur est la seule garantie
# commune aux deux postes. Il est libere automatiquement si le shell meurt.
acquire_operation_lock() {
  local lock
  lock="$(operation_lock_file)"
  if ! command -v flock >/dev/null 2>&1; then
    echo "[suite] ERROR: le verrou d'installation (flock) est indisponible."
    echo "[suite] ACTION: installe util-linux (sudo apt install util-linux), puis relance. Rien n'a ete modifie."
    return 2
  fi
  if ! { : >>"$lock"; } 2>/dev/null; then
    echo "[suite] ERROR: le fichier de verrou n'est pas accessible: $lock"
    echo "[suite] ACTION: verifie les droits du dossier temporaire, puis relance. Rien n'a ete modifie."
    return 2
  fi
  exec 9>"$lock"
  if ! flock -n 9; then
    echo "[suite] OPERATION_LOCK_BUSY"
    echo "[suite] ERROR: une autre installation ou mise a jour est deja en cours sur ce serveur."
    echo "[suite] ACTION: attends qu'elle se termine, puis relance. Rien n'a ete modifie."
    return 2
  fi
  echo "[suite] verrou d'installation acquis: $lock"
}

run_install() {
  require_cmd git
  require_docker_compose
  # Un moteur injoignable ne doit pas produire cinq erreurs de ports.
  verifier_moteur_docker || exit 1
  acquire_operation_lock || exit 2
  nettoyer_homonymes_autres_moteurs
  mkdir -p "$INSTALL_DIR"

  local failed=""
  bootstrap_repo || { echo "ERROR: suite bootstrap failed"; exit 1; }
  if [[ ! -d "${INSTALL_DIR}/.git" ]]; then
    echo "ERROR: INSTALL_DIR n'est pas un monorepo git: $INSTALL_DIR"
    exit 1
  fi

  local suite_remote suite_head
  suite_remote="$(git -C "$INSTALL_DIR" remote get-url origin 2>/dev/null || echo "unknown")"
  suite_head="$(git -C "$INSTALL_DIR" rev-parse --short HEAD 2>/dev/null || echo "unknown")"
  echo "[suite] mode: monorepo"
  echo "[suite] source: $suite_remote"
  echo "[suite] commit: $suite_head"

  run_suite_preflight || { echo "ERROR: preflight failed"; exit 1; }

  # Une installation neuve doit deja avoir son dossier de sauvegarde : le
  # fichier d'environnement peut annoncer un chemin qui n'existe pas encore.
  ensure_backup_dir || echo "[suite] ATTENTION: sans dossier de sauvegarde, aucun snapshot ne sera possible."
  ensure_comptoir_dir || echo "[suite] ATTENTION: sans dossier comptoir, aucun poste de comptoir ne pourra etre declare."

  read -r -a app_list <<< "$APPS"
  for app in "${app_list[@]}"; do
    if ! start_app "$app"; then
      echo "ECHEC: [$app] demarrage impossible (port, nom de conteneur ou compose)."
      failed="$failed $app"
      continue
    fi
    if ! attendre_sante_app "$app"; then
      echo "ECHEC: [$app] conteneur demarre mais pas sain (lire: ./fabsuite-ubuntu.sh logs $app)."
      failed="$failed $app"
    fi
  done

  echo
  echo "Container status:"
  print_status

  if [[ -n "$failed" ]]; then
    echo
    echo "ECHEC: installation incomplete. Applications non saines :${failed}"
    echo "ACTION: lire les journaux (./fabsuite-ubuntu.sh logs <App>), corriger, puis relancer install."
    exit 1
  fi

  ensure_admin_agent
  echo
  echo "Installation terminee : ${#app_list[@]} applications saines."
  regenerer_fiche_etat stable
  autoregister_suite_apps
}

run_bootstrap() {
  require_cmd git
  acquire_operation_lock || exit 2
  mkdir -p "$INSTALL_DIR"
  bootstrap_repo
}

# Agent des mots de passe : conteneur root dedie, socket Unix locale.
# Il installe le pont « un changement, cinq applications » sans donner a une
# application le pouvoir de lancer des conteneurs. Un echec de l'agent ne
# casse pas la suite : l'ecran de mot de passe dit la cause et l'action.
ensure_admin_agent() {
  if ! command -v docker >/dev/null 2>&1; then
    echo "[suite-admin] AVERTISSEMENT: docker absent, l'agent des mots de passe n'a pas demarre."
    echo "[suite-admin] ACTION: installe docker, puis relance install."
    return 0
  fi
  if ! moteur_docker_repond; then
    echo "[suite-admin] AVERTISSEMENT: le moteur Docker ne repond pas, l'agent des mots de passe n'a pas demarre."
    echo "[suite-admin] ACTION: demarre Docker (sudo systemctl start docker), puis relance install ou update."
    return 0
  fi
  # Docker cree ${INSTALL_DIR}/suite-admin en root:root au premier demarrage :
  # le mkdir du compte SSH echoue alors sans consequence, car l'agent root
  # cree lui-meme run/ et le jeton. Le dire, au lieu de le cacher.
  if ! mkdir -p "${INSTALL_DIR}/suite-admin/run" 2>/dev/null; then
    if [[ -d "${INSTALL_DIR}/suite-admin" ]]; then
      echo "[suite-admin] Le dossier suite-admin existe en root (cree par Docker) : l'agent root y cree run et le jeton. Rien a faire."
    else
      echo "[suite-admin] AVERTISSEMENT: impossible de creer ${INSTALL_DIR}/suite-admin."
      echo "[suite-admin] CAUSE: le compte $(id -un) ne peut pas ecrire dans ${INSTALL_DIR}."
      echo "[suite-admin] ACTION: un administrateur doit lancer « sudo mkdir -p ${INSTALL_DIR}/suite-admin && sudo chown $(id -un):$(id -gn) ${INSTALL_DIR}/suite-admin », puis relancer."
    fi
  fi
  # Les variables de donnees du fichier d'environnement sont relatives au
  # dossier de l'application (with_repo y entre avant compose). Ici,
  # compose_root tourne depuis la racine : sans chemins absolus, le service
  # suite-admin montait des dossiers vides root:root (ex. ./data) et l'agent
  # creait une socket root illisible par les cinq applications.
  local fabhome_data fabtrack_data pretgo_data fabboard_data fabinventory_data
  fabhome_data="$(resolve_bind_source_path FabHome "${FABHOME_DATA_PATH:-./data}")"
  fabtrack_data="$(resolve_bind_source_path Fabtrack "${FABTRACK_DATA_PATH:-./docker-data/data}")"
  pretgo_data="$(resolve_bind_source_path PretGo "${PRETGO_DATA_PATH:-./docker-data/data}")"
  fabboard_data="$(resolve_bind_source_path FabBoard "${FABBOARD_DATA_PATH:-./docker-data/data}")"
  fabinventory_data="$(resolve_bind_source_path FabInventory "${FABINVENTORY_DATA_PATH:-./docker-data/data}")"
  echo "[suite-admin] Agent des mots de passe (socket locale ${INSTALL_DIR}/suite-admin/run/admin.sock)"
  local journal="${TMPDIR:-/tmp}/fabsuite-admin-agent.log"
  if (
    export FABHOME_DATA_PATH="$fabhome_data"
    export FABTRACK_DATA_PATH="$fabtrack_data"
    export PRETGO_DATA_PATH="$pretgo_data"
    export FABBOARD_DATA_PATH="$fabboard_data"
    export FABINVENTORY_DATA_PATH="$fabinventory_data"
    compose_root -f docker-compose.yml up -d suite-admin
  ) >"$journal" 2>&1; then
    echo "[suite-admin] Agent demarre : un changement de mot de passe s'applique aux cinq applications."
    return 0
  fi
  echo "[suite-admin] AVERTISSEMENT: l'agent des mots de passe n'a pas demarre."
  echo "[suite-admin] CAUSE: $(tail -n 3 "$journal" 2>/dev/null | tr '\n' ' ')"
  echo "[suite-admin] ACTION: relance « Mettre a jour la suite » depuis le centre de controle. Si l'echec revient, verifie l'espace disque et les journaux Docker."
  return 0
}

run_admin_agent() {
  require_docker_compose
  ensure_admin_agent
}

run_start() {
  require_docker_compose
  verifier_moteur_docker || exit 1
  nettoyer_homonymes_autres_moteurs
  local failed=""
  read -r -a app_list <<< "$APPS"
  for app in "${app_list[@]}"; do
    if repo_exists "$app"; then
      start_app "$app" || { echo "WARNING: [$app] start failed"; failed="$failed $app"; }
    else
      echo "[$app] skipped (missing repo at ${INSTALL_DIR}/${app})"
    fi
  done
  ensure_admin_agent
  regenerer_fiche_etat
  if [[ -n "$failed" ]]; then
    echo "WARNING: some apps had errors:$failed"
  fi
}

run_stop() {
  require_docker_compose
  read -r -a app_list <<< "$APPS"
  for app in "${app_list[@]}"; do
    if repo_exists "$app"; then
      stop_app "$app" || echo "WARNING: [$app] stop failed"
    else
      echo "[$app] skipped (missing repo at ${INSTALL_DIR}/${app})"
    fi
  done
}

run_restart() {
  require_docker_compose
  verifier_moteur_docker || exit 1
  nettoyer_homonymes_autres_moteurs
  local failed=""
  read -r -a app_list <<< "$APPS"
  for app in "${app_list[@]}"; do
    if repo_exists "$app"; then
      # `up -d` recreates a container whose environment changed ; `restart`
      # would keep the values of the first creation. C'est ce qui applique
      # FABSUITE_DOMAINE et les variables SSO apres une modification du fichier.
      echo "[$app] docker compose up -d (reprend la configuration)"
      with_repo "$app" up -d || { echo "WARNING: [$app] restart failed"; failed="$failed $app"; }
    else
      echo "[$app] skipped (missing repo at ${INSTALL_DIR}/${app})"
    fi
  done
  # L'agent survit a un redemarrage des applications : on le relance aussi,
  # pour qu'un conteneur arrete ou recree revienne avec la meme socket.
  ensure_admin_agent
  regenerer_fiche_etat
  if [[ -n "$failed" ]]; then
    echo "WARNING: some apps had errors:$failed"
  fi
}

run_update_prebackup() {
  if [[ "${FABSUITE_UPDATE_SKIP_BACKUP:-0}" == "1" ]]; then
    echo "[update] Snapshot de sauvegarde ignore (FABSUITE_UPDATE_SKIP_BACKUP=1)."
    return 0
  fi

  if [[ ! -d "${INSTALL_DIR}/.git" ]]; then
    echo "[update] Snapshot non applicable: pas de checkout git existant (premier deploiement)."
    return 0
  fi

  echo "[update] Snapshot de sauvegarde verifie avant mise a jour..."
  # La copie hors-site ne fait jamais partie de la mise a jour : elle peut
  # echouer ou durer longtemps sans retarder ni arreter update. Elle reste
  # assuree par la sauvegarde planifiee et par le bouton du GUI.
  local copie_skip_avant="${FABSUITE_BACKUP_SKIP_COPY:-}"
  export FABSUITE_BACKUP_SKIP_COPY=1
  local prebackup_code=0
  # `if` desactive `set -e` : un snapshot invalide doit etre traite plus bas
  # par le message bloquant, pas faire sortir le script sans explication.
  if run_suite_backup; then
    prebackup_code=0
  else
    prebackup_code=$?
  fi
  if [[ -n "$copie_skip_avant" ]]; then
    export FABSUITE_BACKUP_SKIP_COPY="$copie_skip_avant"
  else
    unset FABSUITE_BACKUP_SKIP_COPY
  fi
  if [[ "$prebackup_code" -eq 0 ]]; then
    echo "[update] Snapshot valide: la mise a jour peut continuer."
    if [[ -n "${FABSUITE_BACKUP_COPY_DIR:-}" ]]; then
      echo "[update] ATTENTION: copie hors-site non incluse dans la mise a jour"
      echo "[update]         (avertissement seulement, aucun blocage). Elle reste"
      echo "[update]         faite par la sauvegarde planifiee ou le bouton du GUI."
    fi
    return 0
  fi

  echo ""
  echo "[update] ERREUR BLOQUANTE: aucun snapshot de sauvegarde valide n'a pu etre produit."
  echo "[update] CAUSE: le snapshot de sauvegarde n'a pas pu etre verifie."
  echo "[update] Les donnees ne sont PAS sauvegardees par cette mise a jour."
  echo "[update] ACTION: dans le GUI FabSuite > Sante de la suite, clique"
  echo "[update]         'Relancer la sauvegarde', puis relance la mise a jour."
  echo "[update] ACTION (sans GUI): ./fabsuite-ubuntu.sh backup, puis ./fabsuite-ubuntu.sh update"
  echo "[update] Detail des erreurs: lignes [backup] ci-dessus et ./fabsuite-ubuntu.sh report"

  if [[ "${FABSUITE_UPDATE_REQUIRE_VERIFIED_BACKUP:-0}" == "1" ]]; then
    echo "[update] Mise a jour annulee (FABSUITE_UPDATE_REQUIRE_VERIFIED_BACKUP=1)."
    return 1
  fi

  if [[ "${FABSUITE_UPDATE_ALLOW_UNVERIFIED_BACKUP:-0}" == "1" ]]; then
    echo "[update] DEROGATION EXPLICITE: FABSUITE_UPDATE_ALLOW_UNVERIFIED_BACKUP=1."
    echo "[update] Poursuite SANS snapshot valide, sous la responsabilite de l'operateur."
    return 0
  fi

  # Terminal interactif: l'operateur peut assumer explicitement le risque.
  # GUI/automatisation (NON_INTERACTIVE=1): arret par defaut. Une derogation
  # doit etre nommee explicitement, jamais deduite du mode non interactif.
  if [[ "${NON_INTERACTIVE:-0}" != "1" && -t 0 ]]; then
    local reponse=""
    read -r -p "[update] Continuer SANS snapshot valide ? [y/N] " reponse || true
    if [[ ! "$reponse" =~ ^[yY]$ ]]; then
      echo "[update] Mise a jour annulee."
      return 1
    fi
    echo "[update] DEROGATION EXPLICITE de l'operateur: poursuite sans snapshot valide."
    return 0
  fi

  echo "[update] Mise a jour annulee: aucun snapshot valide."
  echo "[update] ACTION: corrige la sauvegarde (GUI: Sante de la suite >"
  echo "[update]         Relancer la sauvegarde, ou sans GUI: ./fabsuite-ubuntu.sh backup),"
  echo "[update]         puis relance la mise a jour."
  echo "[update] DEROGATION (risque assume): GUI > 'Mettre a jour sans sauvegarde"
  echo "[update]         verifiee', ou FABSUITE_UPDATE_ALLOW_UNVERIFIED_BACKUP=1."
  return 1
}

run_update() {
  require_cmd git
  require_docker_compose
  verifier_moteur_docker || exit 1
  acquire_operation_lock || exit 2
  nettoyer_homonymes_autres_moteurs
  mkdir -p "$INSTALL_DIR"
  ensure_comptoir_dir || echo "[update] ATTENTION: dossier comptoir non pret; la carte des postes restera vide."

  if ! run_update_prebackup; then
    echo "[suite] UPDATE_BACKUP_UNVERIFIED"
    echo "ERROR: mise a jour annulee : aucun snapshot de sauvegarde valide."
    echo "ACTION: relance la sauvegarde depuis le GUI FabSuite (Sante de la suite),"
    echo "        puis relance la mise a jour."
    exit 2
  fi

  bootstrap_repo || { echo "ERROR: suite update (git fetch/reset) failed"; exit 1; }
  if [[ ! -d "${INSTALL_DIR}/.git" ]]; then
    echo "ERROR: INSTALL_DIR n'est pas un monorepo git: $INSTALL_DIR"
    echo "Le mode legacy multi-repos n'est plus supporté pour update."
    exit 1
  fi

  # Meme migration que `repair-env`, automatiquement : une mise a jour ne doit
  # pas laisser un ancien TRUSTED_PROXIES (cookie sans Secure) en place.
  echo "[update] repair-env: migration de l'environnement avant redemarrage..."
  run_repair_env

  local suite_remote suite_head
  suite_remote="$(git -C "$INSTALL_DIR" remote get-url origin 2>/dev/null || echo "unknown")"
  suite_head="$(git -C "$INSTALL_DIR" rev-parse --short HEAD 2>/dev/null || echo "unknown")"
  echo "[suite] mode: monorepo"
  echo "[suite] source: $suite_remote"
  echo "[suite] commit: $suite_head"

  run_suite_preflight || { echo "ERROR: preflight failed"; exit 1; }

  local failed=""
  read -r -a app_list <<< "$APPS"
  for app in "${app_list[@]}"; do
    update_app "$app" || { echo "WARNING: [$app] update failed"; failed="$failed $app"; }
  done
  # Le helper qui tourne vient du dossier des scripts, cree avant le git pull.
  # Si le depot vient de livrer une version plus recente (par exemple v43 pour
  # les chemins de l'agent), c'est elle qui relance l'agent : l'ancienne
  # version ne doit pas remettre le mauvais montage.
  local helper_repo="${INSTALL_DIR}/fabsuite-ubuntu.sh"
  local version_repo=""
  if [[ -f "$helper_repo" ]]; then
    version_repo="$(grep -m1 '^HELPER_VERSION=' "$helper_repo" 2>/dev/null | cut -d'"' -f2 || true)"
  fi
  if [[ -n "$version_repo" && "$version_repo" != "$HELPER_VERSION" ]]; then
    echo "[update] Helper du depot ${version_repo} (lance: ${HELPER_VERSION}) : relance de l'agent par cette version."
    if ! bash "$helper_repo" admin-agent --env-file "$ENV_FILE"; then
      echo "WARNING: [suite-admin] l'agent n'a pas pu etre relance par le helper ${version_repo}."
    fi
  else
    ensure_admin_agent
  fi
  regenerer_fiche_etat
  if [[ -n "$failed" ]]; then
    echo "WARNING: some apps had errors:$failed"
  fi
}

run_logs() {
  require_docker_compose

  if [[ -n "$LOG_APP" ]]; then
    if repo_exists "$LOG_APP"; then
      with_repo "$LOG_APP" logs --tail 150
    else
      echo "ERROR: application inconnue ou non clonee: $LOG_APP"
      echo "Applications valides: ${APPS:-FabHome Fabtrack PretGo FabBoard FabInventory}"
      echo "Pour les unites systemd, ouvrir « Journaux recents » -> onglet « Timers » (journalctl -u fabsuite-backup.service -u fabsuite-verify.service)."
      exit 2
    fi
    return
  fi

  read -r -a app_list <<< "$APPS"
  for app in "${app_list[@]}"; do
    if repo_exists "$app"; then
      echo
      echo "===== ${app} ====="
      with_repo "$app" logs --tail 80
    fi
  done
}

# prepare-host, audit and repair-env do not require pre-loading env.
# cleanup-safe en a besoin : son snapshot vérifié résout les chemins de données.
# Refus beta avant toute ecriture : create_env_from_example ajoute des cles,
# et un refus au milieu laisserait le fichier a moitie modifie.
if [[ "$ACTION" != "prepare-host" && "$ACTION" != "audit" ]]; then
  refuser_canal_beta_fichier
fi

if [[ "$ACTION" != "prepare-host" && "$ACTION" != "audit" && "$ACTION" != "repair-env" ]]; then
  case "$ACTION" in
    report|snapshots|logs)
      # Commandes de lecture : aucun env cree, normalise ou reecrit.
      load_env_readonly
      ;;
    *)
      # Initialize env file only for commands that actually run actions.
      create_env_from_example
      load_env
      ;;
  esac
  # Refus avant toute action : un environnement beta n'est jamais pilote par
  # ce helper (voir refuser_canal_beta). repair-env se garde lui-meme.
  refuser_canal_beta
fi

case "$ACTION" in
  prepare-host)
    run_prepare_host
    ;;
  audit)
    run_audit
    ;;
  cleanup-safe)
    run_cleanup_safe
    ;;
  repair-env)
    run_repair_env
    ;;
  register-apps)
    # Redeclare les applications aupres de FabHome : aucune reinstallation,
    # aucun redemarrage, uniquement les sources manquantes. Mode strict :
    # code non nul si FabHome est injoignable ou si un POST echoue.
    regenerer_fiche_etat
    autoregister_suite_apps 1
    ;;
  check-data-safety)
    run_check_data_safety
    ;;
  backup)
    backup_exit_code=0
    run_suite_backup || backup_exit_code=$?
    if [[ "$backup_exit_code" -eq 0 ]]; then
      healthchecks_backup_ping ""
      exit 0
    fi
    healthchecks_backup_ping "/fail"
    exit "$backup_exit_code"
    ;;
  restore)
    run_suite_restore
    ;;
  snapshots)
    run_suite_list_snapshots
    ;;
  volumes)
    run_suite_list_volumes
    ;;
  verify)
    run_suite_verify
    ;;
  copy-offsite)
    run_suite_copy_offsite
    ;;
  drill)
    run_suite_drill
    ;;
  report)
    run_suite_report
    ;;
  quarantine)
    run_suite_quarantine
    ;;
  stale)
    run_suite_stale
    ;;
  install-verify-timer)
    run_install_verify_timer
    ;;
  verify-timer-status)
    run_verify_timer_status
    ;;
  disable-verify-timer)
    run_disable_verify_timer
    ;;
  install-backup-timer)
    run_install_backup_timer
    ;;
  backup-timer-status)
    run_backup_timer_status
    ;;
  disable-backup-timer)
    run_disable_backup_timer
    ;;
  entretien-analyse)
    run_entretien_analyse
    ;;
  entretien-appliquer)
    run_entretien_appliquer
    ;;
  install-maintenance-timer)
    run_install_maintenance_timer
    ;;
  maintenance-timer-status)
    run_maintenance_timer_status
    ;;
  enable-https-local)
    run_enable_https_local
    ;;
  import-tls-certificate)
    run_import_tls_certificate
    ;;
  https-local-status)
    run_https_local_status
    ;;
  renew-https-local)
    run_renew_https_local
    ;;
  disable-https-local)
    run_disable_https_local
    ;;
  install-tls-timer)
    run_install_tls_timer
    ;;
  tls-timer-status)
    run_tls_timer_status
    ;;
  disable-tls-timer)
    run_disable_tls_timer
    ;;
  clear-markers)
    run_clear_markers
    ;;
  notify-failure)
    run_notify_failure
    ;;
  notify-reset)
    run_notify_reset
    ;;
  notify-status)
    run_notify_status
    ;;
  notify-test)
    run_notify_test
    ;;
  notify-preview)
    run_notify_preview
    ;;
  reset-password)
    run_reset_password
    ;;
  reset-suite-admin)
    run_reset_suite_admin
    ;;
  suite-admin-state)
    run_suite_admin_state
    ;;
  keycloak-status|keycloak-install|keycloak-reinstall|keycloak-start|keycloak-stop|keycloak-repair|keycloak-reset-password|keycloak-console-password|keycloak-console-reset-password|keycloak-backup|keycloak-restore|keycloak-update|keycloak-logs|keycloak-external|keycloak-app-env)
    run_keycloak
    ;;
  admin-agent)
    run_admin_agent
    ;;
  install)
    run_install
    ;;
  bootstrap)
    run_bootstrap
    ;;
  update)
    run_update
    ;;
  start)
    run_start
    ;;
  stop)
    run_stop
    ;;
  restart)
    run_restart
    ;;
  status)
    require_docker_compose
    choisir_demon_suite
    print_status
    ;;
  logs)
    run_logs
    ;;
  *)
    usage
    exit 1
    ;;
esac
