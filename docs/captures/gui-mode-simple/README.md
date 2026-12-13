# Captures — centre de contrôle (GUI 2.48)

Captures Playwright du dossier `web/`, régénérées par
`tools/gui_capture/capture_gui.py`. Le script sert la page en local avec un faux
`/eel.js`, simule un serveur connecté (`run_mode: ssh`, actions actives) et
injecte un journal de santé réel (`build_health_report`) : aucune connexion SSH
n'est utilisée. Les versions des deux canaux viennent d'une réponse
`beta_status` figée (mêmes champs que la lecture serveur réelle). Pour le
premier écran, `get_state` et `test_ssh_connection` reçoivent aussi des réponses
figées, avec les mêmes textes que le backend.

| Fichier | Ce qu'il montre |
|---|---|
| `avant-interface-avancee-1440.png` | L'interface avant le chantier (GUI 2.25, code du commit précédent). |
| `avant/premier-ecran-tutoriel-1440.png` | Avant la mission « utilisateur naïf » : guide sans lien Ubuntu ni commandes SSH. |
| `avant/premier-ecran-tutoriel-etapes-1440.png` | Avant : les étapes 3 et 4, sans le détail du terminal. |
| `avant/mise-en-route-installer-1440.png` | Avant : « Installer la suite », sans conseil de chiffrement. |
| `avant/mise-en-route-https-1440.png` | Avant : HTTPS local sans badge « recommandé » ni phrase « rien à fabriquer ». |
| `avant/adresses-local-1440.png` | Avant : les cinq adresses, sans changement de mise en page. |
| `avant/premier-compte-admin-1440.png` | Avant : première connexion sans dire le mot de passe de départ ni ce qu'attend chaque champ. |
| `apres-premier-compte-admin-1440.png` | Après : mot de passe de départ, phrase à retenir, confirmation expliquée. |
| `apres-mode-simple-1440.png` | Mode simple, état normal, 1440 px. |
| `apres-mode-simple-domaine-box-1440.png` | Domaine derrière une box (`mawheart.fr` → adresse publique, serveur en 192.168.1.65) : le contrôle reste vert, aucune alerte sur le domaine. Rapport produit par le vrai `build_repair_report`. |
| `apres-mode-simple-1280.png` | Mode simple, état normal, portable 1280 px. |
| `apres-mode-simple-390.png` | Mode simple, état normal, téléphone 390 px. |
| `apres-mode-simple-probleme-1440.png` | Problème simulé : sauvegarde en échec et Fabtrack arrêté. |
| `apres-mode-simple-version-stable-1440.png` | Stable actif, deux changements d'avance sur la bêta. |
| `apres-mode-simple-version-beta-1440.png` | Bêta active, trois nouveautés d'avance sur le stable. |
| `apres-mode-simple-version-identiques-1440.png` | Les deux canaux au même commit : versions identiques. |
| `apres-premier-ecran-choix-1440.png` | Premier écran : les deux choix, aucun serveur enregistré. |
| `avant-connexion-perdue-1440.png` | Avant 2.43 : après relance, l'écran dit « Non lu : connexion SSH requise » alors que le serveur et la clé sont gardés. |
| `avant-connexion-mode-simple-1440.png` | Avant 2.44 : serveur gardé en mode local, aucun bouton de connexion en mode simple ; il faut ouvrir le mode avancé. |
| `apres-connexion-mode-simple-1440.png` | Après 2.44 : carte « Connexion au serveur » avec l'adresse, la clé du poste et « Se connecter ». |
| `avant-connexion-mode-simple-390.png` | La même absence de connexion sur téléphone (390 px). |
| `apres-connexion-mode-simple-390.png` | Après 2.44 sur téléphone : la carte reste lisible et le bouton accessible. |
| `avant-problemes-suite-en-marche-1440.png` | Avant 2.44 : « Le port 3001 est déjà pris par une ancienne installation » et bouton d'arrêt, alors que c'est le stable. |
| `apres-problemes-suite-en-marche-1440.png` | Après 2.44 : « FabLab Suite est déjà en marche sur les ports … », dossier du stable, « Mettre à jour la suite ». |
| `avant-alertes-lecture-ratee-1440.png` | Avant 2.44 : une lecture en échec décoche la case et le canal Discord, comme s'il n'y avait aucune alerte. |
| `apres-alertes-lecture-ratee-1440.png` | Après 2.44 : la case et Discord restent cochés, l'échec est écrit en rouge (« Configuration des alertes non lue »). |
| `avant-version-utilisee-lanceur-1440.png` | Avant 2.45 : « Canal non lu », aucune indication de la copie réellement exécutée. |
| `avant-version-utilisee-lanceur-390.png` | Le même manque sur téléphone (390 px). |
| `apres-version-utilisee-lanceur-1440.png` | Après 2.45 : « Canal bêta (lanceur) », « Interface 2.45 utilisée (cache du lanceur) — copie locale 2.37 ignorée ». |
| `apres-version-utilisee-lanceur-390.png` | Après 2.45 sur téléphone : le canal et la version utilisée restent lisibles. |
| `avant-compte-admin-echec-partiel-1440.png` | Avant 2.46 : une phrase unique, aucune app nommée, l'audit non écrit est invisible. |
| `apres-compte-admin-echec-partiel-1440.png` | Après 2.46 : FabHome et Fabtrack réussies avec leur version, FabBoard nommée avec dossier, propriétaire et action, audit non écrit, mot de passe affiché. |
| `apres-compte-admin-echec-partiel-390.png` | Après 2.46 sur téléphone : les mêmes faits restent lisibles. |
| `avant-compte-admin-code2-1440.png` | Avant 2.47 : un code 2 sans texte donne seulement « La commande a échoué (code 2). ». |
| `avant-compte-admin-code2-390.png` | Le même message nu sur téléphone (390 px). |
| `apres-compte-admin-code2-1440.png` | Après 2.47 : cause probable (suite_admin.py plus ancien), commande, code, 15 dernières lignes, version du helper, et bouton « Afficher la sortie complète ». |
| `apres-compte-admin-code2-390.png` | Après 2.47 sur téléphone : le même détail reste lisible, la zone de copie s'ouvre sous le message. |
| `apres-compte-admin-docker-succes-1440.png` | Après 2.48 : le compte SSH ne peut pas écrire, Docker en root a changé les cinq comptes. Les cinq apps et leur version, « Méthode : Docker (conteneur root jetable, image …) », le mot de passe affiché une fois. |
| `apres-compte-admin-docker-succes-390.png` | Le même succès sur téléphone (390 px). |
| `apres-compte-admin-docker-echec-1440.png` | Après 2.48 : ni écriture hôte ni Docker utilisable. La carte nomme la cause, chaque dossier avec son propriétaire, l'action `sudo chown -R` ou le groupe docker, et ouvre la sortie complète. |
| `apres-compte-admin-docker-echec-390.png` | Le même échec sur téléphone : cause, dossiers et action restent lisibles. |
| `apres-connexion-reprise-1440.png` | Après 2.43 : la session se rouvre seule, « ✓ Connecté à fablab@192.168.1.50. », sans rien retaper. |
| `avant-connexion-perdue-390.png` | La même relance avant 2.43, téléphone 390 px. |
| `apres-connexion-reprise-390.png` | Après 2.43 sur téléphone : la phrase de connexion reste lisible. |
| `avant-webhook-connecte-simple-1440.png` | Avant 2.42 : le webhook est sur le serveur, mais la section reste sur « Connecte-toi au serveur pour régler les alertes. » (la connexion arrive avant la lecture de l'état). |
| `apres-webhook-connecte-simple-1440.png` | Après 2.42 : « ✓ Webhook Discord enregistré sur le serveur. », sans afficher l'adresse. |
| `avant-webhook-connecte-avance-1440.png` | Avant 2.42 : la fenêtre « Canaux d'alerte » ne dit pas ce qui est enregistré. |
| `apres-webhook-connecte-avance-1440.png` | Après 2.42 : la même phrase en vert dans la fenêtre, l'URL restant masquée. |
| `avant-webhook-connecte-simple-390.png` | Les deux états ci-dessus, téléphone 390 px. |
| `apres-webhook-connecte-simple-390.png` | Après 2.42 sur téléphone : la phrase et le placeholder restent lisibles. |
| `avant-webhook-connecte-avance-390.png` | La fenêtre avant 2.42 sur téléphone. |
| `apres-webhook-connecte-avance-390.png` | La fenêtre après 2.42 sur téléphone. |
| `apres-compte-admin-simple-1440.png` | Après 2.41 : carte « Compte admin » en mode simple, après un clic, mot de passe affiché une seule fois dans une zone sélectionnable. |
| `apres-compte-admin-avance-1440.png` | Après 2.41 : la même carte en mode santé, avant le clic. L'avant est `apres-mode-simple-1440.png`, sans la carte. |
| `apres-premier-ecran-choix-390.png` | Les deux choix sur téléphone. |
| `apres-premier-ecran-connexion-1440.png` | Formulaire de connexion, « Mot de passe » coché : la phrase dit qu'il sert une seule fois, puis la clé est créée pour ce poste. |
| `apres-premier-ecran-connexion-cle-1440.png` | Le même écran, « Clé SSH » coché : le champ dit qu'il ne sert que si une clé existe déjà sur ce poste. |
| `apres-premier-ecran-echec-injoignable-1440.png` | Échec : serveur injoignable, avec l'action à faire. |
| `apres-premier-ecran-echec-ssh-ferme-1440.png` | Échec : SSH fermé. |
| `apres-premier-ecran-echec-identifiants-1440.png` | Échec : identifiants refusés. |
| `apres-premier-ecran-echec-droits-1440.png` | Échec : droits insuffisants. |
| `apres-premier-ecran-succes-1440.png` | Connexion réussie en mot de passe : « la prochaine fois, plus de mot de passe : ce poste a maintenant sa clé ». |
| `apres-premier-ecran-cle-echec-1440.png` | Clé impossible : la connexion reste bonne et le mot de passe reste disponible. |
| `apres-premier-ecran-tutoriel-1440.png` | Guide en quatre étapes, pour qui n'a pas encore de serveur. |
| `apres-premier-ecran-tutoriel-etapes-1440.png` | Les étapes 3 et 4 du guide, avec où vérifier. |
| `apres-mise-en-route-a-jour-1440.png` | Mise en route : réseau HTTP, compte admin, bouton « Tout est à jour ». |
| `apres-mise-en-route-installer-1440.png` | Rien n'est installé : le bouton propose « Installer la suite ». |
| `apres-mise-en-route-mise-a-jour-1440.png` | Une version plus récente existe : « Mettre à jour la suite ». |
| `apres-mise-en-route-https-1440.png` | Choix « Chiffré (HTTPS local) », à appliquer, avec l'annonce du certificat. |
| `apres-mise-en-route-domaine-1440.png` | Choix « Nom de domaine (HTTPS) », à appliquer. |
| `apres-https-local-choisi-1440.png` | HTTPS coché, pas encore appliqué : le bloc annonce le certificat à fabriquer. |
| `apres-https-local-certificat-1440.png` | Certificat installé : empreinte, noms couverts, fin de validité, renouvellement. |
| `apres-https-local-avertissement-1440.png` | Avertissement du navigateur expliqué : pourquoi il est normal et la marche à suivre. |
| `apres-https-local-adresses-1440.png` | Les cinq adresses passées en `https://` sur les ports 3443 à 3447. |
| `apres-https-local-retour-http-1440.png` | Retour à HTTP : accord demandé avant de redémarrer les applications. |
| `apres-https-local-mode-avance-1440.png` | Mode avancé : fournir le certificat et la clé de l'établissement. |
| `apres-mise-en-route-en-cours-1440.png` | Action en cours : étapes en français et barre à 32 %. |
| `apres-mise-en-route-echec-1440.png` | Échec : une phrase et l'action à faire. |
| `apres-mise-en-route-390.png` | La mise en route sur téléphone. |
| `apres-adresses-local-1440.png` | Les cinq adresses en réseau : IP du serveur et port, bouton « Ouvrir ». |
| `apres-adresses-domaine-1440.png` | Les cinq adresses en domaine : `fabhome.<domaine>`, etc. |
| `apres-adresses-local-seulement-1440.png` | Mode local : `127.0.0.1` et la phrase qui dit que les autres postes ne joignent plus la suite. |
| `apres-etat-a-jour-1440.png` | Encart vert : « Tout va bien, la suite est à jour. » avec la date de la version active. |
| `apres-etat-mise-a-jour-1440.png` | Encart ambre : mise à jour disponible, ce qu'elle apporte et le lien vers le bouton. |
| `apres-adresses-390.png` | Les cinq adresses sur téléphone : une ligne par app, bouton tapable. |
| `apres-raccourci-propose-1440.png` | Proposition du raccourci du bureau, avec « Plus tard ». |
| `apres-raccourci-existant-1440.png` | Raccourci déjà présent : le bouton propose de le mettre à jour. |
| `apres-raccourci-propose-1280.png` | La proposition du raccourci sur portable 1280 px. |
| `apres-raccourci-propose-390.png` | La proposition du raccourci sur téléphone. |
| `apres-reparation-automatique-1440.png` | Le moteur a relancé le moteur des applications : bandeau vert « Réparé tout seul ». |
| `apres-reparation-decision-1440.png` | Disque presque plein : une phrase, la place restante, et le bouton « Voir le mode avancé ». |
| `apres-reparation-plusieurs-1440.png` | Trois problèmes : Fabtrack en grand, le disque et le port inconnu en une ligne chacun. |
| `apres-reparation-plusieurs-390.png` | Les trois problèmes sur téléphone, un seul en grand. |
| `apres-reparation-moteur-installe-1440.png` | Moteur absent : installation faite, bandeau vert « Réparé tout seul ». |
| `apres-reparation-moteur-sans-droits-1440.png` | Moteur absent sans droits : la ligne exacte à lancer et le bouton « J'ai lancé la ligne, revérifier ». |
| `apres-reparation-port-suite-en-marche-1440.png` | Port tenu par la suite inspectée : « FabLab Suite est déjà installée et en marche », encart vert, bouton « Mettre à jour la suite », aucun arrêt proposé. |
| `avant-reparation-port-suite-en-marche-1440.png` | Avant 2.40 (capture antérieure du même écran) : « déjà pris par une ancienne installation », bouton d'arrêt. |
| `apres-reparation-port-ancienne-1440.png` | Port tenu par une autre installation (autre projet, autre dossier) : le conteneur nommé, l'accord demandé avant l'arrêt. |
| `apres-reparation-port-autre-decision-1440.png` | Port tenu par Apache : le port libre 4001 proposé, l'accord demandé avant le changement. |
| `apres-reparation-port-autre-adresses-1440.png` | Après le changement : FabHome écoute sur 4001 et « Vos adresses » est à jour. |
| `apres-reparation-port-inconnu-1440.png` | Port tenu par un programme inconnu : rien n'est touché, renvoi au mode avancé. |
| `apres-reparation-domaine-non-regle-1440.png` | Domaine non réglé : renvoi au champ du centre de contrôle, et « pas de certificat à surveiller ». |
| `apres-reparation-domaine-autre-adresse-1440.png` | Domaine qui pointe vers 203.0.113.9 au lieu du serveur : l'adresse est écrite, rien n'est touché. |
| `apres-reparation-routeur-arrete-1440.png` | Routeur du domaine arrêté : accord demandé avant la relance. |
| `apres-reparation-certificat-bientot-1440.png` | Certificat bientôt périmé : date, jours restants, renouvellement proposé. |
| `apres-reparation-certificat-expire-1440.png` | Certificat expiré : « ce n'est pas une attaque », renouvellement proposé. |
| `apres-reparation-heure-decalee-1440.png` | Heure décalée de 2 minutes : l'écart, ce que ça casse, resynchronisation proposée. |
| `apres-reparation-heure-resynchronisee-1440.png` | Après accord : heure resynchronisée, nouvel écart de 12 secondes affiché. |
| `apres-reparation-pronote-injoignable-1440.png` | Pronote injoignable : information, pas une panne du serveur, dernier état connu. |
| `apres-sauvegarde-en-echec-1440.png` | Sauvegarde en échec : date, raison simple, relance proposée, rien de supprimé. |
| `apres-sauvegarde-trop-vieille-1440.png` | Sauvegarde trop vieille : date, nombre de jours, seuil de 7 jours et relance proposée. |
| `apres-sauvegarde-absente-1440.png` | Serveur neuf sans sauvegarde : information bleue, pas une panne, première sauvegarde proposée. |
| `apres-alertes-sauvegarde-decochee-1440.png` | Case « Me prévenir » décochée par défaut, trois choix visibles, heures modifiables. |
| `apres-alertes-sauvegarde-discord-apercu-1440.png` | Webhook Discord déjà enregistré, aperçu du message avant envoi, texte personnalisé. |
| `apres-alertes-sauvegarde-essai-reussi-1440.png` | Essai réussi : « Message d'essai envoyé (HTTP 204) », raison lisible. |
| `apres-alertes-sauvegarde-essai-refuse-1440.png` | Essai refusé : HTTP 404 et phrase qui dit de vérifier le webhook, jamais un code seul. |
| `apres-interface-avancee-1440.png` | Interface avancée retrouvée : sept rubriques, tous les boutons, plus la case de bascule au bas du menu. |

## Régénérer

```bash
python3 -m venv .venv
.venv/bin/pip install playwright==1.65.3
.venv/bin/playwright install chromium
.venv/bin/python tools/gui_capture/capture_gui.py
```

Sans sudo pour les bibliothèques système :

```bash
tests/e2e/install_chromium_libs.sh      # écrit env.sh
. ~/.cache/fabsuite-playwright-libs/env.sh
.venv/bin/python tools/gui_capture/capture_gui.py
```

La capture du domaine derrière une box vient du vrai `build_repair_report` :

```bash
.venv/bin/python tools/gui_capture/capture_domaine_box.py
```

La capture de la reprise de connexion au lancement se refait seule (l'« avant »
vient du commit `ff05ac5`, code 2.42) :

```bash
.venv/bin/python tools/gui_capture/capture_connexion_state.py avant
.venv/bin/python tools/gui_capture/capture_connexion_state.py apres
```

La capture des ports de la suite en marche se refait seule, sans relancer les
71 autres :

```bash
.venv/bin/python tools/gui_capture/capture_ports_suite.py
```

La capture « avant » vient du code précédent : elle se régénère en servant une
copie de `web/` extraite du commit d'avant (`git show <commit>:web/...`). Elle
est conservée telle quelle dans ce dossier.

## Ce que les captures ne prouvent pas

- L'état vient de `build_health_report` avec des données figées, pas d'un
  serveur SSH réel.
- Les captures montrent le rendu Chromium. Elles ne remplacent pas un essai sur
  le poste de Steven (Windows, police emoji et zoom système différents).
- La capture « local seulement » montre l'interface et les adresses
  `127.0.0.1`. La preuve que les ports ne sont plus ouverts est le test
  `tests/test_simple_addresses.py` (compose + `FABSUITE_BIND_IP`), pas la
  capture : aucun Docker réel n'est lancé ici.
- La clé SSH est testée avec un faux client et un vrai `bash` local pour le
  script `authorized_keys`. Aucun serveur SSH réel n'est joint.
- Le raccourci est simulé : aucun fichier `.lnk` n'est créé sur un vrai
  Windows. Le script PowerShell est vérifié par lecture et par test.
- Les réparations sont simulées : les captures montrent les réponses du
  moteur, pas un vrai redémarrage Docker ni un vrai disque plein. Les tests
  `tests/test_simple_repairs.py` couvrent la détection, l'ordre et la règle
  « une réparation n'est jamais faite deux fois de suite ».
- Le domaine derrière une box n'est pas testé sur une vraie box : l'adresse
  publique, les résolutions DNS et le NAT sont simulés. Les tests
  `tests/test_simple_repairs.py` couvrent les trois cas (NAT, domaine
  ailleurs, serveur sans Internet) et le détail affiché.
- Le certificat HTTPS local est réellement fabriqué et lu par
  `tests/test_tls_local.py`, et le Caddyfile est validé avec le binaire Caddy.
  Mais aucun conteneur Caddy, timer systemd ni navigateur du réseau local n'est
  lancé ici : l'avertissement et l'acceptation sur un vrai poste restent à
  vérifier côté serveur.
