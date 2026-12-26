#!/bin/sh
# Demon Docker qui fait deja tourner la suite FabLab.
#
# Deux demons Docker peuvent coexister sur un serveur Ubuntu : celui du snap et
# celui des paquets apt. Le 11 decembre 2026, apt a pris /var/run/docker.sock et
# le demon du snap, qui servait deja la suite, n'etait plus joignable par ce
# chemin. Le controle des ports de la beta prenait alors ses propres conteneurs
# pour un occupant inconnu, et refusait l'installation.
#
# Le demon qui heberge Keycloak (`fabsuite-keycloak`) est prefere : Keycloak est
# partage par la stable et la beta, et il reste visible quand tous les
# conteneurs de la suite sont arretes (arret complet, redemarrage serveur).
# C'est donc toujours le meme demon que celui de Keycloak qui est vise.
# Sans Keycloak visible, un demon qui montre un conteneur de la suite suffit.
#
# Sortie : un DOCKER_HOST (par exemple unix:///run/snap.docker/docker.sock)
# quand un demon local est trouve. Rien sinon (code 1) : l'appelant garde alors
# le demon par defaut.
#
# $FABSUITE_DOCKER_HOST est prioritaire : l'operateur peut nommer son demon.
#
# Argument : --beta. Le demon doit alors montrer un conteneur de la beta
# (`fabhome-beta`...) avant de retomber sur Keycloak puis sur un demon qui
# montre n'importe quel conteneur de la suite : une premiere installation de la
# beta n'a encore aucun conteneur `-beta`.

noms_toute='^(fabhome|fabtrack|pretgo|fabboard|fabinventory)(-beta)?$'
noms_beta='^(fabhome|fabtrack|pretgo|fabboard|fabinventory)-beta$'
nom_keycloak='fabsuite-keycloak'

preferer_beta=0
[ "${1:-}" = "--beta" ] && preferer_beta=1

command -v docker >/dev/null 2>&1 || exit 1

candidats="${FABSUITE_DOCKER_HOST:-}"
if [ -n "${DOCKER_HOST:-}" ]; then
  candidats="$candidats $DOCKER_HOST"
fi
sockets="${FABSUITE_DOCKER_SOCKETS:-unix:///run/snap.docker/docker.sock unix:///var/snap/docker/current/run/docker.sock unix:///var/run/docker.sock unix:///run/docker.sock}"
candidats="$candidats $sockets"

# Un DOCKER_HOST TCP injoignable ne doit pas bloquer le preflight : chaque
# essai est borne. Sans `timeout`, la commande garde son comportement normal.
borner() {
  if command -v timeout >/dev/null 2>&1; then
    timeout 5 "$@"
  else
    "$@"
  fi
}

noms_du_demon() {
  hote="$1"
  case "$hote" in
    unix://*) [ -S "${hote#unix://}" ] || return 1 ;;
  esac
  borner env DOCKER_HOST="$hote" docker ps --format '{{.Names}}' 2>/dev/null
}

essayer_motif() {
  motif="$1"
  for hote in $candidats; do
    if noms_du_demon "$hote" | grep -qE "$motif"; then
      printf '%s\n' "$hote"
      exit 0
    fi
  done
}

essayer_nom_exact() {
  nom="$1"
  for hote in $candidats; do
    if noms_du_demon "$hote" | grep -qx "$nom"; then
      printf '%s\n' "$hote"
      exit 0
    fi
  done
}

# 1. Le demon de Keycloak : celui que toute la suite doit viser, meme quand
#    ses cinq conteneurs sont arretes.
essayer_nom_exact "$nom_keycloak"

# 2. En mode beta, un demon qui montre deja la beta.
if [ "$preferer_beta" = "1" ]; then
  essayer_motif "$noms_beta"
fi

# 3. Sinon, un demon qui montre la suite (stable ou beta).
essayer_motif "$noms_toute"

exit 1
