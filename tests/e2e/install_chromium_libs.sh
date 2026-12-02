#!/usr/bin/env bash
# Installe les bibliotheques systeme de Chromium sans root.
#
# Utile dans un conteneur ou `playwright install-deps chromium` ne peut pas
# utiliser sudo : les paquets .deb sont telecharges puis extraits dans un
# prefixe local, sans toucher au systeme. Le chemin a exporter dans
# LD_LIBRARY_PATH est ecrit sur la sortie standard ; les journaux vont sur la
# sortie d'erreur.
set -euo pipefail

if [ "$(uname -s)" != "Linux" ]; then
    echo "Ce script cible Linux." >&2
    exit 1
fi
if [ "$(id -u)" -eq 0 ]; then
    echo "Lancer plutot : .venv/bin/playwright install-deps chromium" >&2
    echo "(ou ce script sans root, pour un prefixe local)" >&2
    exit 1
fi
for outil in apt-get apt-cache dpkg-deb curl sha256sum; do
    if ! command -v "$outil" >/dev/null 2>&1; then
        echo "$outil est requis." >&2
        exit 1
    fi
done

. /etc/os-release
case "${VERSION_ID:-}" in
    22.04|24.04|24.10|25.04|25.10|26.04) ;;
    *)
        echo "Ubuntu 22.04 ou plus recent attendu (detecte : ${VERSION_ID:-inconnu})." >&2
        exit 1
        ;;
esac

target=${FABSUITE_CHROMIUM_LIBS:-${XDG_CACHE_HOME:-$HOME/.cache}/fabsuite-playwright-libs}
work="$target/.apt"
mkdir -p "$target" "$work/lists/partial" "$work/cache/archives/partial"

apt_opts=(
    -o "Dir::State::lists=$work/lists"
    -o "Dir::Cache=$work/cache"
    -o "Dir::Cache::archives=$work/cache/archives"
    -o "APT::Get::List-Cleanup=0"
    -o "APT::Sandbox::User=$(id -un)"
)
if [ -f /etc/apt/sources.list.d/ubuntu.sources ]; then
    apt_opts+=(
        -o "Dir::Etc::sourcelist=/etc/apt/sources.list.d/ubuntu.sources"
        -o "Dir::Etc::sourceparts=-"
    )
else
    apt_opts+=(
        -o "Dir::Etc::sourcelist=/etc/apt/sources.list"
        -o "Dir::Etc::sourceparts=-"
    )
fi

echo "Mise a jour de l'index apt local..." >&2
apt-get "${apt_opts[@]}" update >&2

# Ubuntu 24.04 a renomme plusieurs bibliotheques avec le suffixe t64.
t64=""
if apt-cache "${apt_opts[@]}" show libasound2t64 >/dev/null 2>&1; then
    t64="t64"
fi
packages=(
    "libasound2${t64}"
    "libatk-bridge2.0-0${t64}"
    "libatk1.0-0${t64}"
    "libatspi2.0-0${t64}"
    "libcairo2"
    "libcups2${t64}"
    "libdbus-1-3"
    "libdrm2"
    "libgbm1"
    "libglib2.0-0${t64}"
    "libnspr4"
    "libnss3"
    "libpango-1.0-0"
    "libx11-6"
    "libxcomposite1"
    "libxdamage1"
    "libxext6"
    "libxfixes3"
    "libxkbcommon0"
    "libxrandr2"
    "libxshmfence1"
)

fingerprint=$(printf '%s\n' "${packages[@]}" | sha256sum | cut -d' ' -f1)
lib_dir="$target/root/usr/lib/x86_64-linux-gnu"

# Sans fontconfig configure, Chromium ne voit pas les polices extraites : le
# texte devient invisible et la saisie Playwright peut echouer silencieusement.
write_env() {
    mkdir -p "$target/fontconfig-cache"
    cat > "$target/fonts.conf" <<EOF
<?xml version="1.0"?>
<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">
<fontconfig>
  <include ignore_missing="yes">/etc/fonts/fonts.conf</include>
  <dir>$target/root/usr/share/fonts</dir>
  <cachedir>$target/fontconfig-cache</cachedir>
</fontconfig>
EOF
    {
        printf 'export LD_LIBRARY_PATH=%q\n' \
            "$lib_dir:$target/root/lib/x86_64-linux-gnu"
        printf 'export FONTCONFIG_FILE=%q\n' "$target/fonts.conf"
        printf 'export FONTCONFIG_PATH=%q\n' "/etc/fonts"
    } > "$target/env.sh"
}

if [ -f "$target/.installed" ] &&
   [ "$(cat "$target/.installed")" = "$fingerprint" ] &&
   [ -d "$lib_dir" ]; then
    write_env
    echo "$target/env.sh"
    exit 0
fi

echo "Resolution des paquets Chromium..." >&2
apt-get "${apt_opts[@]}" --print-uris --yes --no-install-recommends \
    install "${packages[@]}" > "$work/uris.txt"

urls=()
while IFS= read -r url; do
    urls+=("$url")
done < <(grep -o "'http[^']*'" "$work/uris.txt" | tr -d "'")
if [ "${#urls[@]}" -eq 0 ]; then
    echo "Aucun paquet a telecharger : verifier les depots apt." >&2
    exit 1
fi

mkdir -p "$work/debs"
echo "Telechargement de ${#urls[@]} paquets..." >&2
for url in "${urls[@]}"; do
    name=$(basename "$url")
    if [ ! -s "$work/debs/$name" ]; then
        curl -fsSL --retry 3 -o "$work/debs/$name" "$url"
    fi
done

echo "Extraction dans $target/root..." >&2
rm -rf "$target/root"
mkdir -p "$target/root"
for deb in "$work/debs"/*.deb; do
    dpkg-deb -x "$deb" "$target/root"
done
rm -rf "$work"
printf '%s' "$fingerprint" > "$target/.installed"
write_env

echo "Bibliotheques installees (sans modification du systeme)." >&2
echo "$target/env.sh"
