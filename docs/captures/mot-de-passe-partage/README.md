# Captures — un seul mot de passe pour les cinq applications

Écran « Mot de passe administrateur » de FabHome, rendu avec
`tools/gui_capture/render_password_page.py` : l'avant vient du fichier
`fabsuite_core/auth.py` de `beta` au commit `559e9c1`, l'après du fichier courant.
Fenêtre 1440 px et téléphone 390 px.

| Fichier | Ce qu'il montre |
|---|---|
| `avant-1440.png` | Avant : rien ne dit que le mot de passe vaudra pour les cinq applications. |
| `avant-390.png` | Le même écran sur téléphone. |
| `apres-1440.png` | Après : « 🔑 Ce mot de passe sera celui des cinq applications. » |
| `apres-390.png` | La même phrase sur téléphone, sans débordement. |
| `apres-echec-1440.png` | Échec partiel : les applications en échec sont nommées avec leur cause, et le bouton « Réessayer ces applications » est visible. |
| `apres-echec-390.png` | Le même échec partiel sur téléphone. |

L'écran de succès (« ✅ Mot de passe enregistré. Les sessions ouvertes sur les
cinq applications sont fermées. ») est prouvé par
`FabHome/tests/test_password_suite.py`, pas par une capture : il demande un
agent en marche.
