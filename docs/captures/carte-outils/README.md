# Captures de la carte Outils

Générées par `tools/gui_capture/capture_carte_outils.py` sur le vrai dossier `web/` avec un faux `/eel.js` :

- `outils-normal.png` : les six outils prévus, en marche, avec leur description lue dans la fiche (GlitchTip, Dozzle, Beszel, Diun, Healthchecks, Scrutiny). Scrutiny est ajouté au mock pour montrer la ligne prévue pour plus tard ; il n'est pas installé sur le serveur.
- `outils-arrete.png` : Dozzle arrêté (pastille rouge).
- `outils-inconnu.png` : GlitchTip non joignable, sonde en échec (pastille jaune, état inconnu).
- `outils-description-vide.png` : Beszel avec une description vide et Diun sans champ `description` ; aucune phrase n'est affichée et les lignes restent lisibles.
- `outils-fiche-inconnue.png` : fiche absente ou illisible, proposition de la régénérer.

Aucune de ces captures ne prouve le comportement réel du serveur : voir les tests et le test réel `servlefchr`.
