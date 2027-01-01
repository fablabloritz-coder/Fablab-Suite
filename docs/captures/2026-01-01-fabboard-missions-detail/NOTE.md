# FabBoard 3.49.3 — volet détails du widget Missions

Captures Playwright du widget Missions dans le skin unique de la refonte (clair,
fond neutre), rendu réel du template par FabBoard avec des données de mission
simulées (14 missions, notes, dernières étapes, auteurs, dates, épingles).

- `01-volet-details-initial.png` : widget 980 × 564 px, deux panneaux. À gauche
  la liste (Service, Mission, État, Retard), à droite le volet détails avec le
  compteur `1 / 13`, le titre, les pastilles, la note, la dernière étape,
  l'auteur, la date et la barre de progression.
- `02-rotation-et-defilement.png` : environ 9 secondes plus tard. Le compteur
  est passé à `4 / 13` (rotation du détail : autre mission mise en avant), la
  liste a défilé (transform vertical non nul) et la barre de progression a
  repris son cycle.

Vérifié aussi par script dans le navigateur :

- classes `missions-avec-detail rotation-active avec-defilement` posées sur le
  widget ; volet `display: flex` ;
- `translate3d(0, -242.47px, 0)` sur la piste après quelques secondes, puis
  `-668px` plus tard : le défilement automatique tourne ;
- rotation : `1 / 13` → `4 / 13` → `9 / 13` sur deux cycles de 8 s.

Limites honnêtes : les données FabTrack sont simulées (le serveur FabTrack n'est
pas joignable ici) ; le parcours réel sur la bêta de servlefchr, un widget
réellement placé dans une slide et le thème sombre n'ont pas été rejoués. En
dessous de 900 × 520 px le volet reste masqué, comme avant la refonte (la liste
seule s'affiche).
