#!/usr/bin/env bash
# Lance les cinq scenarios Playwright avec les bibliotheques Chromium locales.
#
# Sur un poste sans sudo (conteneur), install_chromium_libs.sh extrait les .deb
# dans un prefixe utilisateur. Le serveur Flask ne recoit pas LD_LIBRARY_PATH :
# support.py le retire de son environnement.
set -euo pipefail

root=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
python=${PYTHON:-"$root/.venv/bin/python"}

if [ ! -x "$python" ]; then
    echo "Python introuvable : $python (definir PYTHON=...)." >&2
    exit 1
fi

env_file=$("$root/tests/e2e/install_chromium_libs.sh")
# shellcheck disable=SC1090
. "$env_file"
cd "$root"
"$python" tests/e2e/run_smoke.py "$@"
