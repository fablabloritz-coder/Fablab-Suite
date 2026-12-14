#!/bin/sh
set -e

# Assurer les permissions sur les volumes Docker montés
for dir in /app/data /app/static/uploads/materiel; do
  if [ -d "$dir" ]; then
    chown -R app:app "$dir" 2>/dev/null || true
  fi
done

# Registre des postes de comptoir : l'operateur l'ecrit en 0600 (il contient
# les secrets des postes), donc le processus `app` ne peut pas le lire. On en
# tient une copie privee en memoire (tmpfs, 0600, proprietaire `app`),
# rafraichie des que le fichier source change : la revocation d'un poste reste
# effective en une seconde, sans redemarrage. Le fichier du serveur reste
# lisible par le seul operateur. Les tests de `tests/test_comptoir_install.py`
# verifient ce bloc.
if [ -d /app/comptoir ]; then
  mkdir -p /tmp/comptoir
  chown app:app /tmp/comptoir 2>/dev/null || true
  chmod 700 /tmp/comptoir 2>/dev/null || true
  export FABSUITE_COMPTOIR_DIR=/tmp/comptoir
  (
    derniere=""
    while :; do
      if [ -r /app/comptoir/postes.json ]; then
        somme="$(md5sum /app/comptoir/postes.json 2>/dev/null | cut -d' ' -f1)"
        if [ -n "$somme" ] && [ "$somme" != "$derniere" ]; then
          if cp /app/comptoir/postes.json /tmp/comptoir/.postes.tmp 2>/dev/null; then
            chown app:app /tmp/comptoir/.postes.tmp 2>/dev/null || true
            chmod 600 /tmp/comptoir/.postes.tmp 2>/dev/null || true
            if mv -f /tmp/comptoir/.postes.tmp /tmp/comptoir/postes.json 2>/dev/null; then
              derniere="$somme"
            fi
          fi
        fi
      else
        rm -f /tmp/comptoir/postes.json 2>/dev/null || true
        derniere=""
      fi
      sleep 1
    done
  ) &
fi

# Démarrer en tant qu'utilisateur app
exec gosu app "$@"
