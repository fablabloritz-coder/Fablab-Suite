# Outils de diagnostic — gabarits rejouables

Les cinq outils de diagnostic sont versionnés ici sous forme de Compose
générés depuis `scripts/modeles/outils/` :

| Outil | Dossier serveur | Port | Gabarit |
| --- | --- | --- | --- |
| GlitchTip | `/home/steven/glitchtip` | 5800 | `outils/glitchtip/docker-compose.yml` |
| Dozzle | `/home/steven/dozzle` | 5801 | `outils/dozzle/docker-compose.yml` |
| Beszel | `/home/steven/beszel` | 5802 | `outils/beszel/docker-compose.yml` |
| Healthchecks | `/home/steven/healthchecks` | 5803 | `outils/healthchecks/docker-compose.yml` |
| Diun | `/home/steven/diun` | — | `outils/diun/docker-compose.yml` |

Chaque Compose plafonne ses journaux (`json-file`, 3 × 10 Mo ou 3 × 20 Mo
pour GlitchTip) et ne contient aucun secret : les mots de passe et clés
restent dans un fichier `.env` créé localement à l'installation
(`chmod 600`, non versionné). Les `.env.example` donnent seulement les noms
de variables et des valeurs factices.

## Rejouer une installation

Depuis une copie du dépôt :

```bash
# Exemple pour Healthchecks ; adapter le dossier et le fichier Compose.
install -d -m 700 /home/steven/healthchecks
cp outils/healthchecks/docker-compose.yml /home/steven/healthchecks/compose.yml
cp outils/healthchecks/.env.example /home/steven/healthchecks/.env
chmod 600 /home/steven/healthchecks/.env
# Remplacer les valeurs <...> du .env (SECRET_KEY, adresses, etc.).
# Creer les donnees attendues : /home/steven/healthchecks/data (1000:1000).
cd /home/steven/healthchecks
docker compose --env-file .env -f compose.yml up -d
```

- **GlitchTip** : le fichier serveur s'appelle `compose.yml` ; renseigner
  `POSTGRES_PASSWORD`, `SECRET_KEY`, `GLITCHTIP_DOMAIN`, `DEFAULT_FROM_EMAIL`
  dans `.env`. Les volumes nommés `glitchtip_pg_data` et `glitchtip_uploads`
  sont conservés. Créer le compte admin via l'interface ou le module outils.
- **Dozzle** : créer `data/users.yml` (comptes locaux, `chmod 600`) avec la
  commande `dozzle generate` de l'image avant le démarrage ; ne pas versionner
  ce fichier.
- **Healthchecks** : renseigner `SECRET_KEY` et les adresses dans `.env` ;
  les URL de ping (`ping_urls.env`) sont générées dans l'interface puis
  recopiées dans l'environnement de sauvegarde.
- **Beszel** : renseigner `BESZEL_APP_URL` et `BESZEL_FILESYSTEM` dans `.env`,
  démarrer, puis ajouter le système dans l'interface et recopier `TOKEN` et
  `KEY` dans `.env` avant de recréer `beszel-agent`.
- **Diun** : aucune clé requise ; le volume `diun_data` garde l'historique.

Ces gabarits sont alignés par `python scripts/generer_deploiement.py --check`.
Les sauvegardes périodiques des données utiles (PostgreSQL GlitchTip, SQLite
Healthchecks, volumes Beszel) sont prises par le snapshot FabLab Suite
(`./fabsuite-ubuntu.sh backup`).
