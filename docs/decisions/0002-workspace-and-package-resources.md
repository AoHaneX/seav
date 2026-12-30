# 0002 — Dossier de travail dans Documents, ressources dans le paquet

Date : 2026-12-18. Statut : adoptée. La limite sur le PDF est levée par [`0003`](0003-qtwebengine-pdf.md).

## Question

L'original travaille dans son propre dossier : données, modèles, styles, sorties et sauvegardes y sont mélangés,
installés en copiant le dossier entier. Une application distribuée doit pouvoir être mise à jour sans perdre les CV
de l'utilisateur, et ne pas dépendre de l'endroit où elle est installée.

## Décision

- **Dossier de travail** : `Documents\Atelier CV` (ou `ATELIER_CV_HOME`) pour tout ce que l'utilisateur écrit ou que
  l'application produit : `profil.yaml`, `cvs/`, `styles/theme.css`, `backups/`, `output/` (depuis l'étape E2 de la V2, ADR 0004 ; la V1
  avait `data/` et `versions/`, convertis au lancement). Il se retrouve, se
  sauvegarde et s'ouvre facilement (bouton « Ouvrir les fichiers »).
- **Ressources du paquet**, en lecture seule : `templates/`, `styles/ats.css` et `visuel.css`, la police, les icônes.
  Une mise à jour les remplace sans toucher aux données. Contrepartie : l'utilisateur ne personnalise plus les
  modèles HTML ou les feuilles d'impression ; seules les couleurs et la taille du texte (`theme.css`) restent à lui.
- **Fichiers de départ** : depuis l'ADR 0012, `blank/` (profil vide, un CV vide) est copié pour les fichiers absents ;
  `demo/` (l'ancien `starter/`, un exemple fictif) ne sert qu'à la démonstration. Un fichier existant n'est jamais écrasé.
- `engine.ROOT` est une variable de module, déplacée par `engine.set_root()` ; les tests l'orientent vers un dossier
  temporaire.
- Documents peut être redirigé vers OneDrive : le chemin est celui de `Path.home() / "Documents"`. À vérifier avant
  la distribution (voir `distribution-windows.md`).

## Limite qui était ouverte : le PDF exigeait Playwright et Chromium (levée par 0003)

`engine.export_pdf` imprimait le HTML avec Chromium piloté par Playwright, dont le paquet pip ne contient pas le
navigateur (`python -m playwright install chromium`, environ 150 Mo, Internet requis) : un bloquant de distribution.
Quatre options avaient été comparées (QtWebEngine, Chromium embarqué, Chromium téléchargé au premier export, Edge
installé). **Option retenue : QtWebEngine `printToPdf`** ; le détail, l'essai et les conséquences sont dans
[`0003-qtwebengine-pdf.md`](0003-qtwebengine-pdf.md). `engine.export_pdf` n'existe plus : `engine.check_pdf` (sans Qt)
valide le PDF, `pdf_engine.PdfRenderer` l'imprime.
