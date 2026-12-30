"""The themes that come with SeaV (ADR 0024): data only, no code, no Qt.

Each one is a complete style (an ``apparence`` block without anything that belongs to a CV). They are written to stand
alone: the colours are pinned here, not read from the workspace's ``styles/theme.css``, so that a theme looks the
same on a fresh installation and on a workspace whose base style was changed. Decorations are drawn in CSS (bubbles,
rings, rules): vectors that stay sharp on paper, no picture to ship.

The blocks are checked by `tests/test_themes.py`: valid, no personal data, readable (no contrast warning), and each
one prints a whole CV on one page with the optimiser.
"""

from __future__ import annotations

from typing import Any

THEMES: dict[str, dict[str, Any]] = {
    "bubble": {
        "name": "Bubble",
        "description": "Bleu marine, trois bulles turquoise et de grands anneaux translucides : l’identité de SeaV.",
        "block": {
            "modele": {"style": "moderne", "colonnes": 2},
            "banniere": {
                "type": "degrade",
                "couleur": "#00192d",
                "couleur2": "#021426",
                "angle": 135,
                "filet": {"actif": False},
                "decorations": {
                    "actif": True,
                    "couleur": "#27e0ff",
                    "taille": "normale",
                    "position": "droite",
                    "opacite": 100,
                },
                "textes": {
                    "nom": "#ffffff",
                    "poste": "#1bc5eb",
                    "contact": "#e8edff",
                    "liens": "#ffffff",
                    "soulignement": "#1bc5eb",
                    "surtitre": "#1bc5eb",
                },
            },
            "couleurs": {
                "paper": "#ffffff",
                "navy": "#00192d",
                "turquoise": "#1bc5eb",
                "copper": "#a33f0e",
                "ice": "#eef7fb",
                "ink": "#102b48",
                "muted": "#526a7b",
                "border": "#b9d3e0",
            },
            # no `police`: the titles are Chakra Petch in the graphic format by default, and the ATS page stays in Arial
            "densite": {"mode": "automatique", "objectif": "auto", "cible": 92},
        },
    },
    "abyss": {
        "name": "Abyss",
        "description": "Bleu profond, filet fin et grands cercles discrets, titres à empattements : élégant et feutré.",
        "block": {
            "modele": {"style": "professionnel", "colonnes": 2},
            "banniere": {
                "type": "degrade",
                "couleur": "#04121f",
                "couleur2": "#0e3a5f",
                "angle": 160,
                "filet": {"actif": True, "epaisseur": 1.2, "couleur": "#5fa8d3"},
                "decorations": {"couleur": "#5fa8d3", "taille": "grande", "opacite": 40, "position": "droite"},
                "textes": {"poste": "#8fc7e8", "contact": "#cfe0ee", "soulignement": "#5fa8d3"},
            },
            "couleurs": {
                "navy": "#0b2a45",
                "turquoise": "#2f78a8",
                "copper": "#5fa8d3",
                "ice": "#f1f5f9",
                "ink": "#14202e",
                "muted": "#55657a",
                "border": "#cdd8e3",
            },
            "police": {"titres": "georgia", "texte": "segoe"},
            "disposition": {"largeur": "etroite"},
            "decor": {"puces": "carre"},
        },
    },
    "coral": {
        "name": "Coral",
        "description": "Corail et orange doux, colonne à gauche, en-tête centré et pastilles : chaleureux.",
        "block": {
            "modele": {"style": "moderne", "colonnes": 2},
            "banniere": {
                "type": "degrade",
                "couleur": "#ff6f61",
                "couleur2": "#ffb27a",
                "angle": 120,
                "decorations": {"couleur": "#ffffff", "taille": "grande", "opacite": 80, "position": "droite"},
                "textes": {
                    "nom": "#2b0d06",
                    "poste": "#4a1608",
                    "contact": "#2b0d06",
                    "liens": "#2b0d06",
                    "soulignement": "#4a1608",
                },
            },
            "couleurs": {
                "navy": "#8c2f20",
                "turquoise": "#c2452d",
                "copper": "#e2603f",
                "ice": "#fff4ee",
                "ink": "#2e211d",
                "muted": "#6b5750",
                "border": "#f0d5c8",
            },
            "police": {"titres": "segoe", "texte": "calibri"},
            "disposition": {"colonne": "gauche"},
            "decor": {"separateurs": "pointille", "competences": "pastilles"},
            "entete": {"alignement": "centre"},
            "photo": {"forme": "rond"},
        },
    },
    "lagoon": {
        "name": "Lagoon",
        "description": "Turquoise et vert d’eau lumineux, bulles blanches, double trait sous les titres.",
        "block": {
            "modele": {"style": "moderne", "colonnes": 2},
            "banniere": {
                "type": "degrade",
                "couleur": "#0fb8c9",
                "couleur2": "#8ae8c8",
                "angle": 120,
                "decorations": {"couleur": "#ffffff", "taille": "normale", "opacite": 90, "position": "droite"},
                "textes": {
                    "nom": "#062a33",
                    "poste": "#06323f",
                    "contact": "#0b3f4a",
                    "liens": "#062a33",
                    "soulignement": "#06323f",
                },
            },
            "couleurs": {
                "navy": "#0b5d6b",
                "turquoise": "#0fb8c9",
                "copper": "#1b9c85",
                "ice": "#eafaf7",
                "ink": "#0d2f36",
                "muted": "#4a6a70",
                "border": "#bfe3df",
            },
            "police": {"titres": "verdana", "texte": "segoe"},
            "decor": {"separateurs": "double", "competences": "pastilles"},
            "entete": {"hauteur": "haute"},
        },
    },
    "minimal": {
        "name": "Minimal",
        "description": "Noir et blanc, sans bandeau ni décor : un en-tête sur la page, des filets gris, rien de plus.",
        "block": {
            "modele": {"style": "sobre", "colonnes": 2},
            "banniere": {"type": "aucune"},
            "couleurs": {
                "paper": "#ffffff",
                "navy": "#111111",
                "turquoise": "#111111",
                "copper": "#9a9a9a",
                "ice": "#f7f7f7",
                "ink": "#1a1a1a",
                "muted": "#5c5c5c",
                "border": "#d9d9d9",
            },
            "police": {"titres": "arial", "texte": "arial"},
            "tailles": {"nom": "grand", "rubriques": "petit"},
            "decor": {"puces": "tiret", "competences": "liste", "fond_colonne": "aucun", "bordure_colonne": "fine"},
            "espacement": {
                "interligne": "serre"
            },  # plain Arial lines are wide: tight leading keeps a full CV on a page
        },
    },
    "corporate": {
        "name": "Corporate",
        "description": "Bleu professionnel, bandeau uni et filet clair, titres sur bandeau et colonne bordée : structuré.",
        "block": {
            "modele": {"style": "professionnel", "colonnes": 2},
            "banniere": {
                "type": "unie",
                "couleur": "#1f4e79",
                "filet": {"actif": True, "epaisseur": 1.5, "couleur": "#9ec5e8"},
                "textes": {"poste": "#cfe3f5", "liens": "#ffffff", "soulignement": "#9ec5e8"},
            },
            "couleurs": {
                "navy": "#1f4e79",
                "turquoise": "#2b6cb0",
                "copper": "#1f4e79",
                "ice": "#f3f6fa",
                "ink": "#1b2733",
                "muted": "#566474",
                "border": "#cbd5e1",
            },
            "police": {"titres": "calibri", "texte": "calibri"},
            "decor": {"bordure_colonne": "marquee"},
        },
    },
    "developer": {
        "name": "Developer",
        "description": "Fond sombre façon éditeur de code, titres à chasse fixe, pastilles et tirets, colonne à gauche.",
        "block": {
            "modele": {"style": "sobre", "colonnes": 2},
            "banniere": {
                "type": "unie",
                "couleur": "#0d1117",
                "textes": {
                    "nom": "#ffffff",
                    "poste": "#3fb950",
                    "contact": "#c9d1d9",
                    "liens": "#58a6ff",
                    "soulignement": "#58a6ff",
                    "surtitre": "#3fb950",
                },
            },
            "couleurs": {
                "navy": "#0d1117",
                "turquoise": "#1f6feb",
                "copper": "#2da44e",
                "ice": "#f6f8fa",
                "ink": "#1f2328",
                "muted": "#59636e",
                "border": "#d0d7de",
            },
            "police": {"titres": "consolas", "texte": "segoe"},
            "disposition": {"colonne": "gauche", "largeur": "etroite"},
            "decor": {
                "separateurs": "pointille",
                "puces": "tiret",
                "competences": "pastilles",
                "fond_colonne": "teinte",
            },
            "tailles": {"rubriques": "petit"},
        },
    },
    "paper": {
        "name": "Paper",
        "description": "Blanc cassé et gris anthracite, en-tête centré en grand, empattements et double filet : éditorial.",
        "block": {
            "modele": {"style": "sobre", "colonnes": 2},
            "banniere": {"type": "aucune"},
            "couleurs": {
                "paper": "#faf7f2",
                "navy": "#2b2b2b",
                "turquoise": "#2b2b2b",
                "copper": "#8a8a8a",
                "ice": "#f1ede6",
                "ink": "#2b2b2b",
                "muted": "#6a6560",
                "border": "#d8d2c7",
            },
            "police": {"titres": "georgia", "texte": "georgia"},
            "tailles": {"nom": "tres_grand"},
            "decor": {"separateurs": "double", "puces": "tiret", "fond_colonne": "teinte"},
            "entete": {"alignement": "centre"},
        },
    },
}
