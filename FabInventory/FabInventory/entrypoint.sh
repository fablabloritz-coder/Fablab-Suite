#!/bin/sh
set -e

# Assurer les permissions sur le volume Docker monte
if [ -d /data ]; then
  chown -R app:app /data 2>/dev/null || true
fi

# Demarrer en tant qu'utilisateur app
exec gosu app "$@"
