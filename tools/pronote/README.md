# Diagnostic Pronote — mode d'emploi

Ce dossier contient un **test de faisabilité**, pas une application de la FabLab Suite.
Il sert à répondre à une seule question :

> Est-ce que `pronotepy` arrive à se connecter directement à notre Pronote,
> et à voir assez de choses pour savoir où se trouve un élève en retard de prêt ?

Le script est en **lecture seule** : il ne modifie aucune note, aucun emploi du temps,
aucune donnée scolaire. Il se contente de lire ce que le compte a le droit de voir.

> **Important** : ce test n'est pas mergé dans `main`, ne crée pas de tag et ne change
> aucune version. Il vit sur la branche locale `diagnostic/pronote-faisabilite`.

---

## 1. Ce que le script affiche

1. Le type de compte réellement reconnu par Pronote (élève, parent, vie scolaire,
   professeur/personnel, ou profil non géré).
2. Les périodes de l'année.
3. Les classes accessibles (si le compte a le droit de les voir).
4. L'emploi du temps du compte pour le jour demandé.
5. Pour un élève précis : son emploi du temps du jour, si le compte a le droit
   de le consulter.

Il affiche aussi la version de Pronote et l'espace utilisé, ce qui aide à comprendre
les refus.

---

## 2. Ce qu'il faut installer

### Python

Il faut **Python 3.10 ou plus récent**, en 64 bits.

1. Va sur <https://www.python.org/downloads/windows/>.
2. Télécharge l'installateur Windows.
3. Au premier écran, coche **« Add python.exe to PATH »**.
4. Clique sur « Install Now ».

Vérifie ensuite dans PowerShell ou dans Git Bash :

```powershell
python --version
```

Tu dois voir quelque chose comme `Python 3.12.x`. Si Windows ouvre le Microsoft Store
à la place, utilise `py -3 --version`.

### La dépendance `pronotepy`

Ouvre un terminal **dans le dossier du dépôt** (le dossier qui contient `README.md`,
`FabBoard`, `PretGo`, etc.) et lance :

```powershell
python -m pip install -r tools\pronote\requirements.txt
```

Si `python` n'est pas reconnu, essaie :

```powershell
py -3 -m pip install -r tools\pronote\requirements.txt
```

> `pronotepy` est en **mode maintenance** : il corrige les bugs et suit les changements
> de Pronote, mais n'ajoute plus de nouvelles fonctionnalités. C'est suffisant pour ce test.

---

## 3. Mettre les identifiants

Les identifiants ne sont **jamais** dans le code. Ils vont dans un fichier `.env`
local, ignoré par git.

Dans le dossier du dépôt :

```powershell
cd tools\pronote
copy .env.example .env
notepad .env
```

Remplis au minimum :

```dotenv
PRONOTE_URL=https://0123456a.index-education.net/pronote/eleve.html?login=true
PRONOTE_USERNAME=ton_identifiant_pronote
PRONOTE_PASSWORD=ton_mot_de_passe_pronote
```

Ce sont les identifiants **Pronote**, pas ceux de Mon Bureau Numérique.

### Trouver la bonne URL

L'URL doit pointer **directement vers Pronote**, sans passer par l'ENT :

- `https://<id>.index-education.net/pronote/eleve.html`
- `https://<id>.index-education.net/pronote/parent.html`
- `https://<id>.index-education.net/pronote/viescolaire.html`

Le script ajoute `?login=true` pour éviter que Pronote renvoie vers l'ENT.

Si tu ne connais pas la page : ouvre Pronote dans ton navigateur **sans passer par
Mon Bureau Numérique**, connecte-toi, et copie l'adresse de la page de connexion.
Elle finit souvent par `eleve.html`, `parent.html` ou `viescolaire.html`.

Pour un compte **administrateur** ou **vie scolaire**, essaie d'abord :

```dotenv
PRONOTE_SPACE=viescolaire
PRONOTE_URL=https://<id>.index-education.net/pronote/viescolaire.html?login=true
```

> `pronotepy` ne gère **pas** les pages `professeur.html`, `administratif.html`
> ou `administration.html`. Si ton compte n'existe que sur ces pages, le script
> s'arrêtera avec un message explicite : c'est déjà une réponse au diagnostic.

---

## 4. Lancer le diagnostic

Depuis la racine du dépôt :

```powershell
python tools\pronote\probe.py
```

Le script charge automatiquement `tools\pronote\.env`, même si tu le lances depuis
un autre dossier.

### Tester un élève précis

```powershell
python tools\pronote\probe.py --student "DUPONT Marie"
```

Avec un compte vie scolaire, indique l'espace :

```powershell
python tools\pronote\probe.py --space viescolaire --student "DUPONT Marie"
```

Le script cherche l'élève dans les classes accessibles, puis tente de lire son emploi
du temps du jour. **Attention** : `pronotepy` n'a pas d'API officielle pour l'emploi du
temps d'un autre élève. Le script fait une tentative interne, en lecture seule, et te
dit clairement si elle fonctionne ou non. C'est justement le cœur du diagnostic.

### Changer de date

```powershell
python tools\pronote\probe.py --date 2026-12-05
```

---

## 5. Si le mot de passe direct est refusé : QR code ou jeton

C'est une solution de repli. Le mode mot de passe suffit pour le premier test.

### Option A — QR code du client desktop

1. Dans le client desktop Pronote, génère un QR code de connexion mobile.
2. Scanne-le avec un lecteur de QR code sur ton téléphone : tu obtiens un JSON
   avec `login`, `jeton` et `url`.
3. Colle ce JSON **sur une seule ligne** dans `.env`, entre apostrophes :

```dotenv
PRONOTE_QR_JSON='{"login":"...","jeton":"...","url":"https://.../pronote/eleve.html"}'
PRONOTE_PIN=1234
PRONOTE_UUID=fabsuite-diagnostic-001
```

Le PIN est le code à **4 chiffres** défini lors de la création du QR code.
Le QR code expire en **10 minutes** : fais l'opération rapidement.

Puis :

```powershell
python tools\pronote\probe.py --mode qrcode --save-credentials tools\pronote\credentials.json
```

Le script ne les affiche pas, mais écrit les identifiants de session dans
`tools\pronote\credentials.json`. Ce fichier est ignoré par git et ne doit jamais
être partagé.

### Option B — réutiliser le jeton

Après un premier login QR, le script peut sauvegarder un jeton dans
`tools\pronote\credentials.json`. Pour les essais suivants, ajoute dans `.env` :

```dotenv
PRONOTE_CREDENTIALS_FILE=credentials.json
```

Un chemin relatif est résolu depuis `tools\pronote\`. Le fichier produit par
`--save-credentials tools\pronote\credentials.json` convient.

Puis relance simplement :

```powershell
python tools\pronote\probe.py
```

Le jeton **change à chaque connexion** : le script met le fichier à jour tout seul.
Sans ce fichier, un ancien jeton ne fonctionnera plus.

Si tu préfères mettre le jeton directement dans `.env` :

```dotenv
PRONOTE_URL=https://<id>.index-education.net/pronote/eleve.html
PRONOTE_TOKEN_LOGIN=le_champ_username_exporte
PRONOTE_TOKEN=le_champ_password_exporte
PRONOTE_UUID=fabsuite-diagnostic-001
```

`PRONOTE_TOKEN_LOGIN` n'est **pas** ton identifiant habituel : c'est la valeur
`username` du JSON exporté par `qrcode_login`.

---

## 6. Ce que je dois recevoir en retour

Copie **toute la sortie du terminal**, de :

```text
=== Diagnostic Pronote / pronotepy ===
```

jusqu'à :

```text
=== Fin du diagnostic ===
```

Tu peux masquer :

- les noms et prénoms des élèves ;
- le nom de l'établissement si tu préfères ;
- toute donnée personnelle inutile.

Ne m'envoie **jamais** :

- le contenu de `.env` ;
- ton mot de passe ou ton jeton ;
- le fichier `credentials.json`.

Le script n'affiche jamais ces secrets. Si une erreur parle de mot de passe, donne
seulement le **type d'erreur** et le message, pas la valeur.

### À quoi ressemble une sortie utile

Exemple fictif :

```text
=== Diagnostic Pronote / pronotepy ===
pronotepy : 2.15.7
Mode de connexion : mot de passe direct
Espace vise : espace vie scolaire
URL : https://0123456a.index-education.net/pronote/viescolaire.html
Date du diagnostic : 05/12/2026

Connexion en cours...

[OK] Connexion etablie.

--- 1. Compte reconnu ---
  Espace utilise : espace vie scolaire (VieScolaireClient)
  Nom : ...
  Etablissement : ...
  Classe : (non fourni)
  Type de ressource Pronote (G) : 3 (professeur/personnel)
  Version Pronote : 2026.x
...
--- 3. Classes / eleves accessibles ---
  12 classe(s) accessible(s) :
  - 2nde A
  - 2nde B
...
--- 4. Emploi du temps du compte (jour demande) ---
  Non expose par pronotepy pour cet espace.
...
--- 5. Eleve demande ---
  Trouve : ELEVE Exemple (2nde A)
  Source : viescolaire

  [!] Emploi du temps d'un AUTRE eleve : tentative experimentale.
  ...
```

Une sortie qui s'arrête sur `[ECHEC]` est **aussi utile** : elle dit exactement ce qui
bloque.

---

## 7. Erreurs fréquentes

| Message | Ce que ça veut dire | Quoi faire |
|---|---|---|
| `PRONOTE_PASSWORD est absent ou vide` | Le `.env` n'est pas rempli ou n'est pas au bon endroit. | Vérifie `tools\pronote\.env`, pas un autre fichier. |
| `CryptoError` | Mot de passe refusé, ou mot de passe ENT utilisé à la place. | Utilise le mot de passe Pronote direct. |
| `ENTLoginError` | Pronote renvoie vers Mon Bureau Numérique. | Utilise l'URL directe avec `?login=true`, ou le mode QR. |
| `Espace Pronote non gere` | L'URL pointe vers `professeur.html` ou `administratif.html`. | C'est la limite de `pronotepy` ; essaie `viescolaire.html`. |
| `ParsingError` | La page ou la version de Pronote n'est pas gérée. | Envoie la sortie : c'est une information de diagnostic. |
| `ModuleNotFoundError: pronotepy` | La dépendance n'est pas installée. | Relance `python -m pip install -r tools\pronote\requirements.txt`. |
| `Aucun eleve trouve` | Nom mal orthographié, ou classes non accessibles. | Vérifie l'orthographe ; sinon le compte n'a pas les droits. |
| `pycryptodome` ne s'installe pas | Souci de compilation sous Windows. | Utilise Python 3.12/3.13 64 bits, puis réessaie. |

---

## 8. Limites connues

- `pronotepy` est en **maintenance** : les comptes élève sont bien couverts, les
  comptes parent et vie scolaire partiellement, les comptes professeur très
  partiellement. Les comptes **administrateur** peuvent ne pas être supportés.
  C'est précisément ce que ce test doit révéler.
- L'emploi du temps d'un **autre élève** n'est pas une fonction officielle de
  `pronotepy`. Le script tente une requête interne ; elle peut être refusée selon
  les droits. Si elle échoue, il faudra passer par une autre bibliothèque ou une
  autre approche.
- Le script ne gère pas l'ENT. Si Pronote exige l'ENT, le mode QR/jeton est la
  solution de repli.
- Le script ne fait pas de cache et ne tourne pas en permanence : c'est un test
  ponctuel.

### Alternatives si `pronotepy` ne suffit pas

- **Pawnote** (TypeScript/JavaScript) : <https://github.com/LiterateInk/Pawnote>
- **Blocksnote** (TypeScript/JavaScript) : <https://github.com/BlocksHub/Blocksnote>
- **Papillon** (application open source) : <https://github.com/PapillonApp/Papillon>
- `pronotepy` : <https://github.com/bain3/pronotepy>

Ces projets sont non officiels et ne sont pas affiliés à Index Éducation.

---

## 9. Sécurité

- `.env` est ignoré par git (règle globale du dépôt) ; `tools/pronote/.gitignore`
  ignore aussi les fichiers de credentials.
- Le script ne lit jamais les identifiants depuis le code : uniquement depuis
  l'environnement ou `.env`.
- Le script ne les affiche pas et ne les envoie nulle part.
- Le mode QR peut enregistrer un appareil et faire tourner le jeton : c'est le
  fonctionnement normal de l'authentification Pronote, pas une modification de
  données scolaires.
- Après le test, tu peux supprimer `tools\pronote\.env` et
  `tools\pronote\credentials.json`.

---

## 10. Résumé des commandes

```powershell
# 1. Installation
python -m pip install -r tools\pronote\requirements.txt

# 2. Configuration
cd tools\pronote
copy .env.example .env
notepad .env
cd ..\..

# 3. Diagnostic simple
python tools\pronote\probe.py

# 4. Avec un élève
python tools\pronote\probe.py --student "DUPONT Marie"

# 5. Avec un compte vie scolaire
python tools\pronote\probe.py --space viescolaire --student "DUPONT Marie"

# 6. Repli QR code (puis réutilisation du jeton)
python tools\pronote\probe.py --mode qrcode --save-credentials tools\pronote\credentials.json
python tools\pronote\probe.py
```
