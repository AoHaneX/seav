# Remplir mon profil avec une IA : le modèle à importer

SeaV n'envoie rien sur Internet : c'est vous qui donnez le fichier à votre IA.

## Premier import dans un profil vierge (ADR 0012)

Un dossier neuf contient un profil vide : « Ajouter » y met simplement vos données, sans rien à mélanger. Si le profil contient
encore des exemples de démonstration (ancien dossier), la fenêtre d'import l'écrit avant d'importer, avec un bouton
« Nettoyer les exemples… » ; l'import n'est jamais bloqué. Un élément d'exemple que l'import a modifié (une pastille ajoutée à
un groupe d'exemple, par exemple) n'est plus identique à l'exemple : il n'est pas proposé au nettoyage.

## Les trois étapes

1. **Obtenir le modèle** : menu *Fichier > Obtenir le modèle à remplir avec une IA…* (ou le bouton *Remplir avec une IA*
   de l'Accueil et de Mon profil). Choisissez *Modèle vide* ou *Prérempli avec mon profil* (pour que l'IA complète ou
   nettoie ce que vous avez déjà). Le fichier `Modele-profil-SeaV.md` est écrit à l'endroit choisi, jamais par-dessus
   un fichier existant.
2. **Le donner à votre IA** avec vos informations (CV actuel, notes). Les consignes en tête du fichier lui demandent de
   ne rien inventer, de laisser vide ou d'écrire « à confirmer » ce qu'elle ignore, et de répondre par le fichier complet.
3. **Importer sa réponse** : *Fichier > Importer mon profil depuis un fichier…* puis choisissez le fichier, ou collez le
   texte de la réponse (onglet « Texte collé »). Lisez le rapport et l'aperçu, puis *Importer*.

Rien n'est enregistré tant que vous n'enregistrez pas ; Ctrl+Z annule l'import.

## Ajouter ou remplacer

- **Ajouter à mon profil** (par défaut) : les éléments nouveaux sont ajoutés à la fin ; ceux que vous avez déjà (même
  titre, même organisme, même période…, sans tenir compte des accents ni des majuscules) sont ignorés. Un texte déjà dans
  votre profil n'est jamais modifié.
- **Remplacer mon profil** : dans chaque section que le fichier remplit, ses éléments remplacent les vôtres (ceux qui sont
  encore là gardent leurs réglages). Une section vide dans le fichier est laissée telle quelle. Une confirmation liste ce
  qui sera remplacé.
- **Ne pas importer les éléments à confirmer** : laisse de côté les blocs où l'IA a écrit « à confirmer ». Sinon ils sont
  importés et listés dans « À confirmer » de votre profil.

## Le format

Un modèle de traduction (Fichier > Bibliothèques… > Créer une langue > Modèle de traduction) commence par une ligne
`<!-- seav:traduction version=1 cible=en source=fr -->` : la langue visée et la langue source. Le lecteur
l'ignore comme contenu, avertit si elle est illisible, et la boîte d'import demande confirmation quand la langue visée
n'est pas celle de la bibliothèque cible (toujours affichée : « Bibliothèque cible : … »).

```
## Identité et contacts
Nom : Camille Exemple
Localisation : Ville Exemple
E-mail : camille@example.com
Téléphone : 06 00 00 00 00
Disponibilité : Disponible dès septembre
GitHub : https://github.com/exemple

## Liens
### Portfolio
Adresse : https://example.com/portfolio

## Expériences
### Assistant développeur
Entreprise : Entreprise Exemple
Contrat : Stage
Période : Avril – juin 2026
Missions :
- Écriture de scripts d'automatisation
- Correction d'anomalies simples

## Formations
### BUT Informatique
Organisme : IUT Exemple
Période : 2025 – 2028
Détail : Programmation

## Compétences
### Langages
- Python
- SQL

## Langues
- Anglais : B2

## Projets
### Petit jeu
Type : Projet personnel
Description : Un jeu de cartes en ligne de commande.
Stack : Python
Adresse : https://example.com/jeu

## Certifications
### Certificat Exemple
Organisme : Organisme Exemple
Date : 2026
Adresse : https://example.com

## Centres d'intérêt
- Randonnée

## Compétences transversales
- Travail en équipe

## Informations complémentaires
### Permis
Texte : Permis B
```

Règles :

- `##` ouvre une section, `###` ouvre un élément ; le titre du bloc est son champ principal (le poste, le diplôme, le
  nom du projet, la catégorie…).
- `Champ : valeur` tient sur une ligne ; pour continuer une valeur, décalez la ligne suivante de quatre espaces.
- `- ` ouvre une entrée de liste (missions, compétences, intérêts) ; une langue par ligne : `- Anglais : B2`.
- Les adresses commencent par `https://` ou `http://`. `javascript:`, `data:` et `file:` sont refusés.
- Un champ vide, `[à compléter]`, `...` ou `N/A` veut dire « rien ». `à confirmer` marque ce que vous devez vérifier.
- Les blocs `exemple` et les blocs vides copiés du modèle (`### [Poste]`) sont ignorés. Tout ce qui précède la première
  section est ignoré.
- L'ordre des sections et des champs est libre ; une section absente laisse cette partie de votre profil intacte.

Limites : 1 Mo par fichier, 200 éléments par section, 200 caractères par champ court et 2 000 par texte long (coupés avec
un avertissement). Le rapport de lecture donne le numéro de chaque ligne que le lecteur n'a pas comprise.
