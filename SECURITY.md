# Politique de sécurité

## Versions prises en charge

La dernière version publiée de chaque application et la branche `main` reçoivent
les corrections de sécurité. Les versions antérieures ne sont pas maintenues.

## Signaler une vulnérabilité

N'ouvrez **pas** d'issue publique et ne publiez pas de détail exploitable.

Utilisez le signalement privé de GitHub :

1. ouvrir l'onglet **Security** du dépôt `fablabloritz-coder/Fablab-Suite` ;
2. choisir **Report a vulnerability** (GitHub Security Advisories) ;
3. décrire la version concernée, les étapes de reproduction, l'impact et, si
   possible, une proposition de correction.

Le mainteneur accuse réception dès que possible, évalue l'impact et coordonne
la correction et la publication. Merci de laisser un délai raisonnable avant
toute divulgation publique.

## Périmètre

Sont notamment concernés :

- l'authentification, les sessions, les cookies et les clés de signature ;
- les secrets (`FLASK_SECRET_KEY`, `FABHOME_SECRET`, `SECRET_KEY`) ;
- les API inter-applications `/api/fabsuite/*` et les appels sortants ;
- les imports, exports et restaurations de fichiers ;
- les scripts d'installation et de sauvegarde.

## Bonnes pratiques pour les contributeurs

- Ne jamais committer de secret, de jeton, de mot de passe ou de donnée réelle.
- Utiliser des variables d'environnement et les fichiers `.env` ignorés.
- Valider les entrées et conserver les contrôles d'accès existants.
- Signaler toute dépendance vulnérable via une PR dédiée.
