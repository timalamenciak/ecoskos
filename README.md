# ecoskos

**ecoskos** (CURIE prefix `ecoskos:`) is EcoWeaver's SKOS staging vocabulary for terms EcoWeaver needs that don't yet exist in a suitable ontology. Terms are minted here, used in annotation (Loom) and schemas (WARP, CAMO, ELMO), and submitted upstream. When upstream accepts a term, the prototype is deprecated in favour of the upstream IRI. Terms are never deleted.

**This is a waiting room, not an ontology.** No logical axioms, no class hierarchy beyond `skos:broader` where it helps annotators. If a term needs OWL modelling, it belongs in an ontology.

## Namespace

```
https://w3id.org/ecoskos/ECOSKOS_0000001
```

CURIEs follow the OBO convention: `ecoskos:0000001` expands to `https://w3id.org/ecoskos/ECOSKOS_0000001` (prefix `ecoskos:` → `https://w3id.org/ecoskos/ECOSKOS_`), the same way `ENVO:0000001` expands to `…/obo/ENVO_0000001`. IDs are opaque, 7-digit, and never reused. The namespace is independent of WARP, so the files can move repos without breaking IRIs. The scheme itself is `https://w3id.org/ecoskos/scheme`.

> **TODO before first release:** register `w3id.org/ecoskos/` with w3id (PR to `perma-id/w3id.org`; the name was free as of 2026-12-05) and point it at the release artifacts.

## What belongs here

| Belongs here | Doesn't |
|---|---|
| Domain concepts with an obvious upstream home (ENVO, PATO, RO, ELMO…) that don't exist yet | Value sets that only make sense inside WARP (put those in WARP as LinkML enums) |
| Practitioner or TEK/LEK concepts you need now while modelling is debated | Terms that exist upstream with a slightly different label: use the upstream term and add a synonym request instead |

Before minting, search OLS / BioPortal. If something is close, record it as `skos:closeMatch` or `skos:broadMatch`. That's what upstream reviewers will want to see.

## Term record

| Field | Required | Notes |
|---|---|---|
| `skos:prefLabel` | ✓ | lowercase unless a proper noun; one per language |
| `skos:definition` | ✓ | genus–differentia: *"A ⟨parent⟩ that ⟨differentia⟩."* |
| `dct:created`, `dct:creator` | ✓ | creator is an ORCID IRI |
| `adms:status` | ✓ | see lifecycle |
| `ecoskos-meta:targetOntology` | expected | prefix where it should go upstream; drives staging reports |
| `skos:altLabel`, `skos:scopeNote` | | synonyms, usage notes for annotators |
| `skos:broader` | | parent **inside ecoskos** |
| `skos:broadMatch` / `skos:closeMatch` | | nearest upstream parent / near-equivalent |
| `dct:source` | | where the gap was found (DOI, Loom document id) |
| `rdfs:seeAlso` | when submitted | term-request issue in this repo and/or the upstream request (Loom matches proposals on these) |

## Lifecycle

```
proposed ──► submitted ──► accepted (exactMatch + deprecated + isReplacedBy upstream)
    │            │
    │            └──► rejected (deprecated + changeNote)
    └──► deprecated (merged: isReplacedBy another ecoskos term)
```

SHACL enforces the fields each status needs. Every transition adds a dated `skos:changeNote`.

## Working with it

```bash
pip install -r requirements.txt

# mint
python scripts/ecoskos.py new \
  --label "garlic mustard invasion front" \
  --definition "A boundary zone where Alliaria petiolata is actively expanding into uninvaded understory." \
  --creator https://orcid.org/0000-0000-0000-0000 \
  --target ENVO --broad-match ENVO:NNNNNNN --source "<DOI of the paper where you hit the gap>"

# lifecycle
python scripts/ecoskos.py status ecoskos:0000003 submitted --issue https://github.com/EnvironmentOntology/envo/issues/NNNN
python scripts/ecoskos.py status ecoskos:0000003 accepted  --upstream ENVO:NNNNNNN
python scripts/ecoskos.py status ecoskos:0000004 deprecated --replaced-by ecoskos:0000003 --note "duplicate"
python scripts/ecoskos.py status ecoskos:0000005 rejected  --note "ENVO prefers to model as a process"

make validate   # SHACL + label clashes + ID pattern + dangling replacements
make release VERSION=0.2.0
```

The vocab file is rewritten in sorted Turtle by every command. Don't hand-edit comments into it; run `make fmt` after any hand edit.

## Release artifacts (`build/`)

| File | Consumer |
|---|---|
| `ecoskos.ttl` / `.jsonld` | anyone; vocab + lifecycle metadata merged |
| `loom.json` | Loom importer: flat concept list with status and replacements |
| `ecoskos.yaml` | WARP: LinkML module with `EcoskosTermEnum`, pinned per release |
| `mappings.sssom.tsv` | mappings to upstream terms (exact/close/broad) |
| `staging/<ONTOLOGY>.md` | ready-to-paste new-term requests, one file per target ontology |

Tagging `vX.Y.Z` runs the release workflow and attaches these to a GitHub release.

### Using it from WARP

Pin a release, don't track `main`:

```yaml
# warp.yaml
imports:
  - linkml:types
  - ecoskos               # ecoskos.yaml vendored from release vX.Y.Z

slots:
  object_quality:
    any_of:
      - range: PATOTermEnum        # dynamic enum over PATO
      - range: EcoskosTermEnum     # fallback for gaps
```

## Contributing

- **Request a term:** open an issue with the *New term request* form. A curator mints it with `ecoskos.py new`, adds `--issue <url>` and links the PR.
- **Annotators in Loom:** flag ungroundable phrases in one click while annotating. Curators review the flags in batches (clustered, counted across sources, checked for decomposition) and request only the terms that recur. See [docs/loom-integration-prompts.md](docs/loom-integration-prompts.md).
- Curators review for duplicates, upstream near-matches and definition quality before merging.

## Licence

CC0 1.0. Upstream ontologies need to be able to take the terms without friction.
- **Loom integration:** staged coding-agent prompts in [docs/loom-integration-prompts.md](docs/loom-integration-prompts.md).
