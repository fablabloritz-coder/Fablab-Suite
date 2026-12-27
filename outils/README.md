# Outils de diagnostic — gabarits rejouables

Les cinq outils de diagnostic sont versionnés ici sous forme de Compose
générés depuis `scripts/modeles/outils/` :

| Outil | Dossier serveur | Port | Gabarit |
| --- | --- | --- | --- |
| GlitchTip | `$HOME/glitchtip` | 5800 | `outils/glitchtip/docker-compose.yml` |
| Dozzle | `$HOME/dozzle` | 5801 | `outils/dozzle/docker-compose.yml` |
| Beszel | `$HOME/beszel` | 5802 | `outils/beszel/docker-compose.yml` |
| Healthchecks | `$HOME/healthchecks` | 5803 | `outils/healthchecks/docker-compose.yml` |
| Diun | `$HOME/diun` | — | `outils/diun/docker-compose.yml` |

Sur le serveur de référence, `$HOME` vaut `/home/steven`. Chaque Compose
plafonne ses journaux (`json-file`, 3 × 10 Mo ou 3 × 20 Mo pour GlitchTip) et
ne contient aucun secret : les mots de passe et clés restent dans un fichier
`.env` local créé à l'installation en `600`, jamais versionné. Les
`.env.example` donnent seulement les noms de variables et des valeurs
factices.

Les Compose sont alignés avec les modèles par
`python scripts/generer_deploiement.py --check` (23 cibles).

## Rejouer une installation

Depuis une copie du dépôt, remplacer `<outil>` et adapter les valeurs entre
`<...>` ; ne jamais coller un secret dans le dépôt ou un ticket.

### Healthchecks

```bash
TOOL_DIR="$HOME/healthchecks"
install -d -m 700 "$TOOL_DIR" "$TOOL_DIR/data"
cp outils/healthchecks/docker-compose.yml "$TOOL_DIR/compose.yml"
install -m 600 outils/healthchecks/.env.example "$TOOL_DIR/.env"
# Éditer "$TOOL_DIR/.env" : SECRET_KEY, SITE_ROOT, PING_ENDPOINT, etc.
# Le dossier data/ doit appartenir à 1000:1000 (utilisateur de l'image).
cd "$TOOL_DIR"
docker compose --env-file .env -f compose.yml up -d
docker compose --env-file .env -f compose.yml exec healthchecks \
  python3 manage.py createsuperuser
```

Créer ensuite les checks dans l'interface (Sauvegarde FabLab Suite, Reboot
hebdo, Espace disque), puis recopier leurs URL de ping dans
`$HOME/healthchecks/ping_urls.env` et la variable
`FABSUITE_HEALTHCHECKS_BACKUP_URL` de l'environnement du lanceur (fichier en
600 sur le serveur uniquement). Le snapshot lit `data/hc.sqlite`.

### GlitchTip

```bash
TOOL_DIR="$HOME/glitchtip"
install -d -m 700 "$TOOL_DIR"
cp outils/glitchtip/docker-compose.yml "$TOOL_DIR/compose.yml"
install -m 600 outils/glitchtip/.env.example "$TOOL_DIR/.env"
# Éditer "$TOOL_DIR/.env" : POSTGRES_PASSWORD, SECRET_KEY,
# GLITCHTIP_DOMAIN et DEFAULT_FROM_EMAIL.
cd "$TOOL_DIR"
docker compose --env-file .env -f compose.yml up -d
docker compose --env-file .env -f compose.yml exec glitchtip-web \
  sh -c 'cd /code && python manage.py createsuperuser'
```

Les volumes nommés `glitchtip_pg_data` et `glitchtip_uploads` sont conservés.
Créer l'organisation et les cinq projets (un par application), puis reporter
chaque DSN dans `$HOME/glitchtip/dsn.json` (600) et dans
`GLITCHTIP_DSN_<APP>` de l'environnement du lanceur, comme décrit dans
[`docs/AUDIT-ETAT-INSTALLATION.md`](../docs/AUDIT-ETAT-INSTALLATION.md). La
fiche `outils.json` déclare le dump PostgreSQL pour le bouton « Sauvegarder »
(7 derniers dumps `.sql` conservés par défaut).

### Dozzle

```bash
TOOL_DIR="$HOME/dozzle"
install -d -m 700 "$TOOL_DIR" "$TOOL_DIR/data"
cp outils/dozzle/docker-compose.yml "$TOOL_DIR/compose.yml"
install -m 600 outils/dozzle/.env.example "$TOOL_DIR/.env"
# Éditer DOZZLE_HOSTNAME et DOZZLE_DOCKER_SOCKET si nécessaire.
docker run --rm -i amir20/dozzle:v11.6.7 generate \
  --name Admin --email admin@example.invalid --password '<mot-de-passe>' admin \
  > "$TOOL_DIR/data/users.yml"
chmod 600 "$TOOL_DIR/data/users.yml"
cd "$TOOL_DIR"
docker compose --env-file .env -f compose.yml up -d
```

Le fichier `data/users.yml` contient les comptes locaux hachés : il reste
hors dépôt et n'est pas sauvegardé par le snapshot.

### Beszel

```bash
TOOL_DIR="$HOME/beszel"
install -d -m 700 "$TOOL_DIR"
cp outils/beszel/docker-compose.yml "$TOOL_DIR/compose.yml"
install -m 600 outils/beszel/.env.example "$TOOL_DIR/.env"
# Éditer BESZEL_APP_URL et BESZEL_FILESYSTEM (disque du serveur).
cd "$TOOL_DIR"
docker compose --env-file .env -f compose.yml up -d
```

Ajouter ensuite le système dans l'interface Beszel, recopier `TOKEN` et `KEY`
dans `$TOOL_DIR/.env`, puis relancer
`docker compose --env-file .env -f compose.yml up -d` pour recréer l'agent.
Les volumes `beszel_data` et `beszel_agent_data` sont sauvegardés ; le socket
`beszel_socket` est un volume d'exécution exclu du snapshot.

### Diun

```bash
TOOL_DIR="$HOME/diun"
install -d -m 700 "$TOOL_DIR"
cp outils/diun/docker-compose.yml "$TOOL_DIR/compose.yml"
install -m 600 outils/diun/.env.example "$TOOL_DIR/.env"
cd "$TOOL_DIR"
docker compose --env-file .env -f compose.yml up -d
```

Aucune clé n'est requise ; le volume `diun_data` garde l'historique des
images. Ce volume n'est pas inclus dans le snapshot.

## Sauvegardes

`./fabsuite-ubuntu.sh backup` ajoute au snapshot les données présentes des
outils : dump PostgreSQL GlitchTip, SQLite Healthchecks, volumes Beszel. Un
outil absent est ignoré ; un outil installé dont la sauvegarde échoue (par
exemple GlitchTip arrêté) annule le snapshot avec un code 2 et un message
explicite. Voir [`docs/AUDIT-ETAT-INSTALLATION.md`](../docs/AUDIT-ETAT-INSTALLATION.md).
