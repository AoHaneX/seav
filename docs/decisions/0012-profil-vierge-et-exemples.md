# 0012 — Profil vierge, démonstration séparée et nettoyage sûr des exemples

Date : 2026-12-19 (V3, étape E1). Statut : adoptée. Elle **n'ajoute aucun champ** à `profil.yaml` ni à `cvs/`
(`format_version: 2`) ; elle ajoute un petit fichier de préférence hors des données (voir plus bas).

## Contexte

Au premier lancement, le dossier de travail recevait les données fictives (« Prénom NOM », trois expériences, quatre CV).
Importer son propre profil avec « Ajouter » les **mélangeait** avec les exemples : les CV montraient des expériences
d'exemple à côté des vraies. La démonstration et le profil de départ partageaient les mêmes fichiers.

## Décisions

### 1. Deux jeux de fichiers de départ, jamais confondus

- `blank/` : un profil réellement vide (aucun nom, aucun contact, aucune liste, `a_confirmer` vide) et **un** CV vide
  « Mon CV » (identifiant `mon-cv`, rubriques par défaut, rien de sélectionné), valides pour `model.validate` et le rendu.
  `workspace.ensure_workspace(root, seed=BLANK)` le sème dans tout dossier neuf (ni `profil.yaml` ni `cvs/`).
- `demo/` (l'ancien `starter/`, inchangé octet pour octet : les empreintes de `test_render_golden.py` ne bougent pas) :
  semé **seulement** par `workspace.prepare_demo` (dossier jetable) et par les tests et outils qui veulent des données
  d'exemple (`ensure_workspace(root, DEMO)`, `progress.starter_example`, l'autotest du paquet).
- `styles/theme.css` est le même fichier dans les deux (un test le vérifie). Le paquet Windows embarque tout `atelier_cv/`
  (`collect_data_files`) : aucun changement de spécification de paquet.

### 2. Un profil vide marche partout

Accueil à 0 % (« Commençons par vous »), étapes, éditeurs, éditeur de CV, enregistrement, brouillon, historique, export de
données et contrôles de qualité fonctionnent sur le profil vierge. Deux règles ont dû changer :
- **Aucune langue** n'empêche plus l'enregistrement (`ProfileEditor._check`, `languages.validate_languages`) : sinon le
  profil vierge ne pouvait pas être enregistré. Une langue sans niveau reste refusée ; l'étape « Mes langues » de l'Accueil
  dit ce qui manque.
- Un CV **complètement vide** (`document.is_empty` : ni identité, ni élément, ni titre, ni accroche) n'est pas imprimé :
  l'aperçu dit « Votre CV est encore vide » dans la page, et l'export (PDF ou navigateur) est refusé avec la raison.

### 3. Détection : empreinte exacte d'un élément entier, jamais une ressemblance

`example_cleanup.py` (sans Qt) calcule, pour chaque **élément entier** (expérience avec ses missions, formation, groupe de
compétences avec ses pastilles, projet, lien, langue, certification, centre d'intérêt, compétence transversale,
complément, recommandation, point à confirmer) et chaque **CV**, le SHA-256 de son contenu complet normalisé, sans
identifiants ni clés internes. La normalisation ne fait que : NFKC, casse, espaces, apostrophes, guillemets, tirets et
points de suspension typographiques. Un texte qui ressemble, un champ de plus, une mission modifiée, une pastille
ajoutée : ce n'est **pas** une correspondance. Les champs d'identité sont comparés à l'identique (nom, ville, e-mail,
téléphone, disponibilité, GitHub, méthode). Le résultat est « peut-être des exemples » (`Candidate`), jamais une
certitude, et **rien n'est supprimé automatiquement** nulle part.

Cas des CV : un CV est comparé par ses textes et par le **contenu** des éléments d'exemple qu'il sélectionne ; ce qu'il
sélectionne parmi les éléments de l'utilisateur est ignoré pour la comparaison (un CV d'exemple à qui un import a ajouté des
éléments reste ce CV) et est listé comme « contient aussi N élément(s) à vous » : un tel CV n'est **pas** pré-coché.
Limite assumée : un élément d'exemple que l'import a modifié (une pastille ajoutée à un groupe existant) n'est plus
identique ; il n'est pas proposé, et les CV qui le sélectionnent non plus.

Les langues sont proposées comme le reste, mais une langue seule (« Français, langue maternelle ») ne déclenche ni l'avis de
l'Accueil ni l'avertissement de l'import (`Findings.significant`) : c'est aussi une vérité très courante.

### 4. Nettoyage guidé (`Fichier > Nettoyer les exemples…`, avis sur l'Accueil, avertissement à l'import)

- Fenêtre : liste groupée à cases à cocher (rien de caché), aperçu exact de ce qui part du profil, des CV supprimés et de ce
  que chaque autre CV ne montrera plus, bouton qui nomme le nombre (« Retirer 31 éléments »), « Ce sont mes données » par
  élément ou groupe, tout au clavier, noms accessibles. Les éléments du profil sont pré-cochés ; les CV qui contiennent aussi
  des éléments de l'utilisateur ne le sont pas.
- Application : **une** modification annulable (Ctrl+Z), appliquée avec `model.propagate` ; si tous les CV partent, un CV vide
  « Mon CV » est créé, comme dans un dossier neuf (jamais zéro CV). Avant, une copie restaurable de l'état **enregistré** est
  faite avec le mécanisme E7 (`data_package.backup_current`) dans `backups/avant-nettoyage-…`, de type « avant nettoyage »
  dans « Restaurer une sauvegarde… » ; la fenêtre dit où. Rien n'est écrit dans `profil.yaml` ni `cvs/` avant
  l'enregistrement normal.
- L'avis de l'Accueil (« Votre profil contient peut-être des exemples de démonstration ») se masque avec « Plus tard » jusqu'au
  prochain lancement. L'import affiche, **avant** d'importer et sans bloquer, « Votre profil contient encore des exemples… »
  avec un bouton qui ouvre le nettoyage par-dessus ; l'aperçu de l'import se met à jour ensuite. En démonstration, ni avis ni
  avertissement (tout est exemple, le bandeau le dit) ; le nettoyage reste possible et ne touche que le dossier jetable.

### 5. « Ce sont mes données »

Les empreintes écartées sont écrites dans `exemples-ecartes.yaml` à la racine du dossier de travail (liste triée
d'empreintes, écriture atomique `model.write_text`, lecture tolérante : tout ce qui n'est pas une empreinte est ignoré).
Ce fichier est une préférence de l'interface propre à ce dossier : il n'est **pas** dans l'export de données, ni dans les
sauvegardes (`data_package.data_files` est une liste blanche). Une restauration ne le touche donc pas ; un import de données
d'un autre dossier ne l'apporte pas.

### 6. Démonstration

Inchangée dans son principe (ADR 0009) : dossier jetable, marqueur, bandeau, « Quitter la démonstration » ; elle sème `demo/`.
Des tests vérifient qu'une session de démonstration (nettoyage, enregistrement compris) ne change aucun octet du dossier réel
et qu'aucune donnée de démonstration n'apparaît dans un dossier réel vierge, même après `prepare_demo`.

## Conséquences

- Un dossier **déjà** rempli d'exemples (ancienne version) n'est modifié ni au lancement ni à la mise à jour : seulement un
  avis et un nettoyage guidé.
- Les tests qui veulent des exemples les sèment explicitement (`ensure_workspace(root, DEMO)`, fixture `workspace`) ; la
  fixture `blank_workspace` donne un dossier neuf.
- Risque assumé : aucune détection n'est parfaite ; un faux négatif laisse un exemple en place (visible dans Mon profil), un
  faux positif est impossible à appliquer sans cocher et se corrige par Ctrl+Z ou la copie `avant-nettoyage`.
