#!/bin/sh
set -e

# Assurer les permissions sur les volumes Docker montes
for dir in /app/data /app/static/icons; do
  if [ -d "$dir" ]; then
    chown -R app:app "$dir" 2>/dev/null || true
  fi
done

# Copie en memoire du config.json Keycloak (monte 0600 cote hote) pour
# l'utilisateur app. Aucun secret n'est ecrit sur disque ni journalise.
if [ -f /keycloak/config.json ]; then
  mkdir -p /tmp/fabhome-keycloak
  cp /keycloak/config.json /tmp/fabhome-keycloak/config.json
  chown app:app /tmp/fabhome-keycloak /tmp/fabhome-keycloak/config.json
  chmod 700 /tmp/fabhome-keycloak
  chmod 600 /tmp/fabhome-keycloak/config.json
  export FABSUITE_KEYCLOAK_CONFIG=/tmp/fabhome-keycloak/config.json
fi

# Demarrer en tant qu'utilisateur app
exec gosu app "$@"
