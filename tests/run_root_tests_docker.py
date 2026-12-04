#!/usr/bin/env python3
"""Lance la suite racine dans un conteneur Linux, sans WSL ni bash local.

Le code est copie dans /work et execute par un utilisateur non-root : les
helpers de sauvegarde testent le chemin non privilegie, comme sur le runner
Ubuntu de la CI. Docker Desktop doit etre demarre.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
IMAGE = "python:3.11-slim"
SCRIPT = r"""set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
export LANG=C.UTF-8
apt-get update -qq
apt-get install -y -qq bash git curl nodejs npm sudo sqlite3 rsync >/dev/null
python -m pip install --quiet -r /src/FabHome/requirements.txt -r /src/requirements-dev.txt
useradd --create-home --shell /bin/bash tester
echo 'tester ALL=(ALL) NOPASSWD:ALL' >/etc/sudoers.d/tester
chmod 0440 /etc/sudoers.d/tester
# Le shell de login de Debian reecrit PATH et masquerait le faux docker
# injecte par les tests ; on conserve le PATH herite, comme sur Ubuntu.
sed -i 's|^[[:space:]]*PATH=|# PATH=|' /etc/profile
mkdir -p /work
cp -a /src/. /work
chown -R tester:tester /work
cat >/tmp/root-tests.sh <<'EOS'
#!/usr/bin/env bash
set -euo pipefail
cd /work
python -m py_compile suite_backup.py fabsuite_ssh_gui.py changelog_gen.py release_notes_gen.py release_publish.py
modules=$(cd tests && ls test_*.py | grep -vx 'test_release_versions.py' | sed 's/\.py$//' | sort)
filtre="${ROOT_TEST_FILTER:-}"
if [[ -n "$filtre" ]]; then
  modules="$filtre"
fi
PYTHONPATH="$PWD/tests" python -m unittest $modules -v
EOS
chmod 0755 /tmp/root-tests.sh
su tester --shell /bin/bash --command "bash /tmp/root-tests.sh"
"""


def main() -> int:
    docker = shutil.which("docker")
    if not docker:
        print(
            "Docker est requis pour lancer la suite racine sous Linux.",
            file=sys.stderr,
        )
        return 2

    source = str(RACINE)
    if os.name == "nt":
        source = source.replace("\\", "/")

    commande = [
        docker,
        "run",
        "--rm",
        "-e",
        f"ROOT_TEST_FILTER={' '.join(sys.argv[1:])}",
        "-v",
        f"{source}:/src:ro",
        "-w",
        "/work",
        IMAGE,
        "bash",
        "-c",
        SCRIPT,
    ]
    return subprocess.run(commande, check=False).returncode


if __name__ == "__main__":
    sys.exit(main())
