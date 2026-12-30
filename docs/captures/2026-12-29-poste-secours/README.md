# Captures — page de secours locale des postes kiosque (29 décembre 2026)

Captures Playwright (Chromium, 1920 × 1080) de la page de secours locale
de `scripts/poste_secours.py`. Tout est local et synthétique : aucun serveur du
lycée, aucune donnée réelle, aucun compte.

| Fichier | Ce que montre la capture |
|---|---|
| `avant-navigateur-injoignable.png` | **Avant** : serveur injoignable, le navigateur kiosque ne montre qu'une page blanche (`chrome-error://chromewebdata/`) |
| `apres-fabboard.png` | **Après** (écran mural) : page de secours FabBoard, symbole 📺 et violet d'identité, « Serveur injoignable. Nouvel essai… », compteur d'essais |
| `apres-pretgo.png` | **Après** (comptoir) : page de secours PretGo, symbole 📦 et bleu d'identité |
| `apres-fabtrack.png` | **Après** (autre application, pour vérifier la charte) : page de secours FabTrack, symbole 🛠️ et vert d'identité |
| `retour-automatique-fabboard.png` | **Retour** : le serveur simulé répond de nouveau, la page de secours est revenue seule dans l'application simulée, sans clic ni touche |

## Reproduction

```bash
pip install playwright && playwright install chromium
. "$(bash tests/e2e/install_chromium_libs.sh)"   # bibliothèques Chromium sans root
python tools/gui_capture/capture_poste_secours.py
```

Le script démarre le petit serveur local sur `127.0.0.1` (port libre), ouvre la
page hors ligne, puis un serveur d'application simulé sur un autre port pour
vérifier le retour automatique (l'URL de la page devient celle de
l'application sans aucune interaction). La police Noto Color Emoji a été
ajoutée aux polices locales extraites pour l'affichage des symboles ; sous
Windows, c'est Segoe UI Emoji qui les affiche.

## Limites

- La panne et le retour sont simulés par des ports locaux, pas par une vraie
  coupure réseau ni par un vrai serveur du lycée.
- Le lancement réel d'Edge/Chrome en `--kiosk` et l'arrêt ciblé du navigateur
  kiosque sur un poste Windows n'ont pas été exécutés ici.
- `retour-automatique-fabboard.png` montre une page d'application simulée, pas
  l'écran réel FabBoard.
