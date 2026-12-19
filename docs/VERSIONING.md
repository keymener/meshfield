# Versioning (SemVer pragmatique)

Source de vérité du numéro public : fichier `VERSION` à la racine (ex. `1.0.0`).

Les clients **doivent** afficher / empaqueter le **même** triplet `MAJOR.MINOR.PATCH`
que `VERSION`. Aucune CI GitHub n’est obligatoire pour bumper : la bump est manuelle.

## Règles de bump

| Changement | Bump | Exemple |
|---|---|---|
| Nouvelle capacité utilisateur (objet, sync, UX visible, API radio) | **mineur** (`1.0.0` → `1.1.0`) | Commits / PR de type `feat` |
| Correction de bug, durcissement, doc, tests, refacto sans feature | **correctif** (`1.0.0` → `1.0.1`) | `fix`, `docs`, `chore`, `test`, `refactor` |
| Rupture volontaire (protocole incompatible, reset store, retrait API) | **majeur** (`1.0.0` → `2.0.0`) | Rare ; documenter dans `CHANGELOG.md` |

- Le **patch** repart à `0` après un bump mineur ou majeur.
- Le **mineur** repart à `0` après un bump majeur.
- Pré-releases (`1.1.0-rc.1`) sont optionnelles ; en pratique on bump proprement à la livraison.

## Réinitialisation pour une nouvelle application

Une nouvelle identité de produit peut repartir en `1.0.0`, même en réutilisant du code
existant. Dans ce cas, archiver l’ancien `CHANGELOG.md`, créer une entrée initiale et
documenter la reprise du code. Sur Android, la remise du `versionCode` à `1` exige un
nouvel `applicationId` ; pour une mise à jour de l’app existante, il reste monotone.

## Où synchroniser le numéro

Après avoir édité `VERSION` et `CHANGELOG.md` :

### 1. Python (`src/meshfield/__init__.py`)

```python
__version__ = "1.0.0"  # même valeur que VERSION
```

### 2. Android (`android/app/build.gradle.kts`)

```kotlin
defaultConfig {
    versionName = "1.0.0"  // même valeur que VERSION
    versionCode = 1        // +1 par release pour un même applicationId
}
```

- `versionName` = SemVer lisible (égal à `VERSION`).
- `versionCode` = compteur Play / sideload **monotone pour un même `applicationId`** :
  l’incrémenter à chaque APK publié (`1.0.0` → 1, `1.0.1` → 2, `1.1.0` → 3, …).
  La remise à `1` est réservée à une nouvelle app avec un nouvel `applicationId`.

## Checklist release

1. Décider du bump (feat → mineur, fix → correctif), ou documenter une exception « nouvelle app ».
2. Mettre à jour `VERSION`.
3. Ajouter une section dans `CHANGELOG.md` (`Ajouté` / `Corrigé` / `Changé` / `Retiré`).
4. Aligner `__version__` et `versionName` ; incrémenter `versionCode`, ou le fixer à `1`
   uniquement avec un nouvel `applicationId`.
5. Vérifier manuellement PC + Android (pas de pipeline GitHub requis).
