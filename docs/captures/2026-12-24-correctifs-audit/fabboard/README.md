# Captures — correctifs audit naïf/chaos FabBoard

Captures Playwright du 24 décembre 2026, sur un serveur local temporaire avec
une base **100 % synthétique** (une slide « Missions atelier », une mission
fictive, une photo de préparateur fictive « Ada Lovelace »). Aucune donnée
réelle n'est utilisée.

- `avant-dashboard-avatar-dark.png` et `avant-dashboard-avatar-light.png` :
  dashboard TV avant correctif. La source FabTrack est configurée avec
  `http://host.docker.internal:5655` ; le navigateur ne peut pas charger la
  photo du préparateur (`ERR_CONNECTION_REFUSED`) et seules les initiales
  restent visibles.
- `apres-dashboard-avatar-dark.png` et `apres-dashboard-avatar-light.png` :
  dashboard après correctif. L'URL FabTrack est convertie en URL publique
  (`FABSUITE_LOCAL_IP` ou hôte courant de la page) ; la photo du préparateur
  est chargée, sans aucune requête `host.docker.internal`.
- `avant-dashboard-avatar-dark-erreur.png` : dashboard avant correctif quand
  `/api/dashboard/data` échoue. Le widget reste sur « Chargement… » et aucun
  message d'erreur explicite n'est affiché dans la zone des widgets.
- `apres-dashboard-avatar-dark-erreur.png` : dashboard après correctif dans le
  même scénario. Le bandeau « Données indisponibles » et le bouton
  « Réessayer » restent visibles, et le widget affiche un message d'erreur
  français explicite au lieu de « Chargement… ».

Le thème clair et le thème sombre du dashboard sont couverts. Les captures
reflètent le serveur local temporaire, pas la bêta redéployée.
