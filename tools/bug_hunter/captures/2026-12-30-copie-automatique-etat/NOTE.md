# Copie automatique — affichage de l'état de la tâche

Captures du rendu réel de `web/index.html` + `web/js/app.js` (vue Sauvegardes, carte
« Copie hors-site (ce poste) »), avec un faux `eel.js` et l'état produit par
`fabsuite_ssh_gui._offsite_task_state()` :

- `copie-automatique-jamais-executee.png` : tâche `Ready`, `last=11/30/1999 00:00:00`,
  `next=12/31/2026 05:00:00`, `result=267011` → « Copie automatique : Prête — jamais
  exécutée pour l'instant, prochaine exécution 31/12/2026 05:00. » (une ligne, gris neutre).
- `copie-automatique-echec.png` : même tâche avec `result=1` → « Copie automatique :
  Prête — dernière exécution 30/12/2026 05:00 : a échoué (code 1), prochaine exécution
  31/12/2026 05:00. » (rouge, code entre parenthèses).

## Limites

- Le bac à sable n'est pas Windows : `schtasks` / PowerShell ne sont pas exécutés.
  Le JSON est simulé et passé dans la même mise en forme que `_offsite_task_state()`.
- Le script PowerShell de lecture demande maintenant des dates ISO invariantes
  (`yyyy-MM-ddTHH:mm:ss`) pour éviter l'ambiguïté jour/mois des formats Windows.
- Navigateur cloud en viewport 1024 × 660 ; pas de test sur le poste Windows de Steven.
