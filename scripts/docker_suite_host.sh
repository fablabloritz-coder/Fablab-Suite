#!/bin/sh
# Demon Docker qui fait deja tourner la suite FabLab.
#
# Deux demons Docker peuvent coexister sur un serveur Ubuntu : celui du snap et
# celui des paquets apt. Le 11 decembre 2026, apt a pris /var/run/docker.sock et
# le demon du snap, qui servait deja la suite, n'etait plus joignable par ce
# chemin. Le controle des ports de la beta prenait alors ses propres conteneurs
# pour un occupant inconnu, et refusait l'installation.
#
# Sortie : un DOCKER_HOST (par exemple unix:///run/snap.docker/docker.sock)
# quand un demon local fait tourner un conteneur de la suite. Rien sinon
# (code 1) : l'appelant garde alors le demon par defaut.
#
# $FABSUITE_DOCKER_HOST est prioritaire : l'operateur peut nommer son demon.
#
# Argument : --beta. Le demon doit alors montrer un conteneur de la beta
# (`fabhome-beta`...). Si aucun ne le fait, le choix retombe sur un demon qui
# montre n'importe quel conteneur de la suite : une premiere installation de la
# beta n'a encore aucun conteneur `-beta`.

noms_toute='^(fabhome|fabtrack|pretgo|fabboard|fabinventory)(-beta)?$'
noms_beta='^(fabhome|fabtrack|pretgo|fabboard|fabinventory)-beta$'

preferer_beta=0
[ "${1:-}" = "--beta" ] && preferer_beta=1

command -v docker >/dev/null 2>&1 || exit 1

candidats="${FABSUITE_DOCKER_HOST:-}"
if [ -n "${DOCKER_HOST:-}" ]; then
  candidats="$candidats $DOCKER_HOST"
fi
candidats="$candidats \
unix:///run/snap.docker/docker.sock \
unix:///var/snap/docker/current/run/docker.sock \
unix:///var/run/docker.sock \
unix:///run/docker.sock"

# Un DOCKER_HOST TCP injoignable ne doit pas bloquer le preflight : chaque
# essai est borne. Sans `timeout`, la commande garde son comportement normal.
borner() {
  if command -v timeout >/dev/null 2>&1; then
    timeout 5 "$@"
  else
    "$@"
  fi
}

essayer() {
  motif="$1"
  for hote in $candidats; do
    case "$hote" in
      unix://*) [ -S "${hote#unix://}" ] || continue ;;
    esac
    if borner env DOCKER_HOST="$hote" docker ps --format '{{.Names}}' \
        2>/dev/null | grep -qE "$motif"; then
      printf '%s\n' "$hote"
      exit 0
    fi
  done
}

if [ "$preferer_beta" = "1" ]; then
  essayer "$noms_beta"
fi
essayer "$noms_toute"

exit 1
