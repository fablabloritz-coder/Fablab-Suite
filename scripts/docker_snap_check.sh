#!/bin/sh
# Détecte Docker installé par snap (Ubuntu snapd).
#
# Le profil AppArmor du snap refuse l'option no-new-privileges : les
# conteneurs bouclent sur « exec /entrypoint.sh: operation not permitted »
# (snapd LP#1908448). L'installateur lit cette réponse et écrit
# FABSUITE_NO_NEW_PRIVILEGES=false dans son fichier d'environnement.
#
# Sortie : « snap » ou « apt ». Code de sortie toujours 0.
if [ -d /snap/docker ] || [ -d /var/snap/docker ]; then
    echo snap
    exit 0
fi

bin="$(command -v docker 2>/dev/null || true)"
case "$bin" in
    /snap/*) echo snap; exit 0 ;;
esac

# Dernier recours : Docker lui-même annonce le snap dans `docker info`.
if [ -n "$bin" ] && docker info 2>/dev/null | grep -qi 'snap'; then
    echo snap
    exit 0
fi

echo apt
