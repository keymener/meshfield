# Versioning (pragmatic SemVer)

Source of truth for the public version number: the `VERSION` file at the root (e.g. `1.0.0`).

Clients **must** display / package the **same** `MAJOR.MINOR.PATCH` triplet
as `VERSION`. No GitHub CI is required to bump: the bump is manual.

## Bump rules

| Change | Bump | Example |
|---|---|---|
| New user-facing capability (object, sync, visible UX, radio API) | **minor** (`1.0.0` → `1.1.0`) | `feat`-type commits / PRs |
| Bug fix, hardening, doc, tests, refactor without feature | **patch** (`1.0.0` → `1.0.1`) | `fix`, `docs`, `chore`, `test`, `refactor` |
| Voluntary breaking change (incompatible protocol, store reset, API removal) | **major** (`1.0.0` → `2.0.0`) | Rare; document in `CHANGELOG.md` |

- The **patch** resets to `0` after a minor or major bump.
- The **minor** resets to `0` after a major bump.
- Pre-releases (`1.1.0-rc.1`) are optional; in practice we bump cleanly at release time.

## Reset for a new application

A new product identity may start over at `1.0.0`, even when reusing existing
code. In that case, archive the old `CHANGELOG.md`, create an initial entry and
document the code takeover. On Android, resetting `versionCode` to `1` requires a
new `applicationId`; for an update of the existing app, it stays monotone.

## Where to sync the number

After editing `VERSION` and `CHANGELOG.md`:

### 1. Python (`src/meshfield/__init__.py`)

```python
__version__ = "1.0.0"  # same value as VERSION
```

### 2. Android (`android/app/build.gradle.kts`)

```kotlin
defaultConfig {
    versionName = "1.0.0"  // same value as VERSION
    versionCode = 1        // +1 per release for the same applicationId
}
```

- `versionName` = human-readable SemVer (equal to `VERSION`).
- `versionCode` = Play / sideload counter **monotone for the same `applicationId`**:
  increment it with each published APK (`1.0.0` → 1, `1.0.1` → 2, `1.1.0` → 3, …).
  Resetting to `1` is reserved for a new app with a new `applicationId`.

## Release checklist

1. Decide the bump (feat → minor, fix → patch), or document a "new app" exception.
2. Update `VERSION`.
3. Add a section to `CHANGELOG.md` (`Added` / `Fixed` / `Changed` / `Removed`).
4. Align `__version__` and `versionName`; increment `versionCode`, or set it to `1`
   only with a new `applicationId`.
5. Manually verify PC + Android (no GitHub pipeline required).
