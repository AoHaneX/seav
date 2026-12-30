# 0001 — Porter l'éditeur de Tkinter vers PySide6

Date : 2026-12-18. Statut : adoptée.

## Question

L'éditeur d'origine (`CV_BlueShrimp/app.py`) est en Tkinter. Atelier CV doit devenir une application ReefKit
distribuable, plus belle et plus joyeuse, dans la charte BlueShrimp, sans perdre une seule fonction.

## Options

| Option | Pour | Contre |
| --- | --- | --- |
| Garder Tkinter, le styler | Aucun portage, code déjà éprouvé | Rendu daté (`clam`), peu de contrôle sur les arrondis, les ombres, le fond illustré, les icônes ; polices et DPI approximatifs ; l'écart avec le reste de la suite resterait visible |
| PySide6 Widgets | Même technologie que CoralPick et ReefKit Launcher : charte déjà adaptée en feuille de style Qt (`theme.py`), icônes, fond marin, polices embarquées ; fils de travail et signaux propres ; DPI correct | Dépendance plus lourde (Qt, LGPL), portage de l'interface |
| Application web locale | Rendu libre | Serveur local, navigateur à gérer, sécurité à traiter, hors des conventions de la suite |

## Décision

PySide6 Widgets (paquet `PySide6-Essentials`), comme CoralPick. Le portage ne change aucune règle :

- le moteur (`build.py` devenu `engine.py`) est copié avec une sortie HTML identique octet pour octet ;
- la logique pure de `app.py` (libellés, identifiants, validation, sauvegarde) passe dans `document.py`, sans Qt, et
  garde ses tests ;
- seule l'interface est réécrite (`window.py`, `theme.py`).

## Conséquences

- Qt est sous LGPL v3 : liaison dynamique et textes de licence à livrer (`THIRD_PARTY_NOTICES.md`).
- Tkinter n'est plus nécessaire ; l'installation n'exige plus de Tcl/Tk.
- La parité fonctionnelle se suit dans `docs/specification.md` ; l'interface est validée par une recette manuelle.
