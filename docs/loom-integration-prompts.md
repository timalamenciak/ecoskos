# Prompts: ecoskos prototype-term support in Loom

Staged prompts for a coding agent working in the Loom repo. Run them in order, review the diff and commit between stages. Stage 0 is read-only and shapes the rest, so read its report before you continue.

**The workflow these prompts build:** gaps are flagged during annotation and minted later. In the interstitial-sentence workflow, a gap appears at grounding, when a phrase in the interstitial sentence can't be matched to a term for a statement slot. The annotator flags it in one click and carries on. Curators review the flags in batches: clustered, counted across sources, and checked for decomposition before anything is minted.

Paste the **context block** into Loom's `AGENTS.md` / `CLAUDE.md` (or at the top of the first prompt) so every stage shares it.

---

## Context block

```markdown
## ecoskos (EcoWeaver prototype vocabulary) and term gaps

ecoskos is EcoWeaver's SKOS vocabulary of prototype terms: concepts we need that
don't yet exist in an ontology. It lives in its own repo (ecoskos) and is the
single source of truth. CURIE prefix `ecoskos:` expands to
`https://w3id.org/ecoskos/ECOSKOS_` (OBO-style: ecoskos:0000003 <->
https://w3id.org/ecoskos/ECOSKOS_0000003). Each release publishes `loom.json`:

{ "scheme": IRI, "version": "0.3.0", "generated": ISO datetime,
  "concepts": [ {
    "id": "ecoskos:0000003", "iri": "https://w3id.org/ecoskos/ECOSKOS_0000003",
    "label": str, "alt_labels": [str], "definition": str, "scope_note": str|null,
    "status": "proposed"|"submitted"|"accepted"|"deprecated"|"rejected",
    "deprecated": bool, "replaced_by": IRI|null,
    "broader": [IRI], "exact_match": [IRI], "close_match": [IRI], "broad_match": [IRI],
    "target_ontology": str|null,
    "linked_issues": [URL],   # vocab-repo term request and/or upstream request
    "created": date, "modified": date|null, "source": str|null } ] }

Lifecycle: proposed -> submitted -> accepted (replaced_by = upstream IRI),
or deprecated (replaced_by = another ecoskos term), or rejected (no replacement).
replaced_by can chain (ecoskos -> ecoskos -> upstream); always resolve to the end.

Interstitial-sentence workflow (where term gaps arise):
source passage -> interstitial sentence (standalone: site, conditions, dose
pulled in) -> controlled-language form -> structured statement whose slots
are filled through node templates (e.g. taxon / quality / process / change).
A gap is a phrase in the interstitial sentence that can't be grounded to a
term for a specific node-template slot.

Invariants for Loom:
- Annotators FLAG gaps; curators MINT. Loom never mints ecoskos IRIs. It imports
  ecoskos releases and sends batched term requests; minting happens in the
  ecoskos repo.
- A gap flag is anchored to (statement, slot, phrase span in the interstitial
  sentence). The interstitial sentence is the context a curator reads, so it
  is stored with the flag (snapshot, not only a reference).
- Flags come from people or from the LLM grounding step. Both use the same
  record, with `origin` set. LLM output never creates terms or proposals
  silently.
- Loom pins an ecoskos version (settings) and records which version each
  statement was grounded against.
- Concepts are never deleted. A concept missing from a newer release is an
  import error.
- Statements are never silently rewritten. Resolving a gap or replacing a
  deprecated term is a logged, reversible action that keeps the original
  value.
- Annotators are undergraduates. Flagging must be one click with no form and
  no SKOS jargon. Detailed modelling decisions belong to curators and node
  templates, not annotators.
- Existing ontology-term behaviour must keep working unchanged.
```

---

## Stage 0: Reconnaissance (read-only)

```text
Read the context block in AGENTS.md. Do not change any code in this stage.

Map the current state and report back:
1. Interstitial sentences: how they are modelled and created (by annotator,
   by LLM, or both), how they link to source spans and to structured
   statements, and whether the controlled-language form exists as data or is
   generated. If the code differs from the workflow in the context block, say
   exactly how.
2. Grounding: how statement slots and node templates are filled, which picker
   or endpoint does the search (local DB, cached ontology, OLS or another
   API), how results are ranked, and what happens today when nothing fits
   (free text? blank? blocked?).
3. The LLM grounding step, if any: where its output lands, and how ungrounded
   phrases are represented.
4. How statements store chosen terms (IRI strings, FKs, JSONB), and how
   exports serialize them.
5. Existing import or management commands for ontology data, and the test
   setup (framework, fixtures, coverage gate).
6. Any plain-text values already sitting in slots that should become gap
   flags. Give a count if feasible.

Then propose a plan for five stages: ecoskos import, picker, gap flags, curator
review, and release sync. For each, list the files you'd touch, the
models/migrations and the risks. Say whether ecoskos concepts should extend an
existing term model (preferred if statement storage stays unchanged) or live
in a parallel table, and why.

Output a concise Markdown report. Stop there.
```

---

## Stage 1: Data model and release importer

```text
Implement the import stage from the agreed plan (adjust to Stage 0 findings).

- Models: VocabRelease (version, source URL or path, sha256, imported_at,
  is_active) and ecoskos concepts carrying every loom.json field, with the release
  each concept was last seen in. Extend the existing term model if Stage 0
  recommended it; otherwise use a PrototypeConcept model keyed by unique IRI.
- Setting ECOSKOS_VERSION pins the active release.
- Management command: `import_ecoskos --source <path-or-URL> [--activate] [--dry-run]`
  - validates the file against the contract and fails with clear messages
  - upserts by IRI in one transaction; idempotent on re-import
  - fails if a previously imported IRI is missing (no deletes)
  - prints a summary: new, status changed, newly deprecated or accepted
- Admin: read-only views of releases and concepts, filterable by status and
  target ontology.
- Tests with a fixture loom.json covering proposed, submitted, accepted, a
  deprecated ecoskos->ecoskos->upstream chain, and a rejected term. Also cover
  re-import idempotence, a missing-IRI failure, and a malformed file.

No UI changes yet.
```

---

## Stage 2: Prototype terms in the grounding picker

```text
Make ecoskos concepts available wherever statement slots are grounded, without
changing how ontology terms behave.

- Search label, alt_labels and definition of active-release concepts, scoped
  to the slot being filled the same way ontology search is scoped (a quality
  slot shouldn't offer taxa). Use target_ontology and broad_match to decide
  which slots a prototype term fits; if a term has neither, show it in all
  slots but rank it last.
- Ranking: exact label matches first regardless of source; otherwise upstream
  terms rank above prototype terms at equal relevance.
- Show prototype results with a distinct "Prototype term" badge. On hover or
  focus, show the definition and scope note. No SKOS words in the UI.
- proposed and submitted terms can be selected. accepted, deprecated and
  rejected terms are hidden by default. If a search hits one by label, show
  "Use <replacement> instead" and select the fully resolved replacement
  (resolve chains; get upstream labels through the existing lookup).
  Rejected terms show nothing selectable.
- Record the ecoskos release version on the statement when it is saved.
- If the controlled-language form is generated from term labels, regenerate it
  after grounding so it reads the prototype term's label.
- Keyboard and screen-reader accessible, following existing picker patterns.
- Tests: slot scoping, ranking, badge, replacement redirect through a chain,
  version recorded, and no regression in ontology-only search.
```

---

## Stage 3: Gap flags in the interstitial-sentence workflow

```text
Let annotators mark a phrase they can't ground, in one click, without
blocking their work. No proposal form.

Annotator side:
- In the grounding step, when the picker has no good result for a slot, add a
  single action: "Can't find a term, flag it". It flags the phrase currently
  selected in the interstitial sentence (default: the picker's search text,
  matched back to the sentence). One optional free-text box, "anything the
  reviewer should know?", collapsed by default.
- Flag at the most specific node-template slot. If the template splits
  "garlic mustard performance" into taxon + quality, and only the quality is
  missing, the taxon gets grounded normally and only the quality is flagged.
  Never flag a whole node when one sub-slot would do.
- Saving creates a GapFlag:
  - statement, slot path (node template + sub-slot) and slot type
  - phrase text and its character span in the interstitial sentence
  - a snapshot of the interstitial sentence and a link to the source span
  - document, annotator, timestamp, origin = "annotator"
  - the search terms tried and the top picker results the annotator saw
    (helps curators spot near misses)
  - status: open | resolved | decomposed | kept_as_text | requested | minted
- The slot holds an "unresolved" placeholder pointing at the flag (not an IRI
  and not loose free text). The statement saves as "partially grounded" and
  stays editable. Unresolved slots are visible but not alarming in the UI.

LLM grounding step:
- Where the pipeline fails to ground a phrase, create the same GapFlag with
  origin = "model", the model's best candidates and scores. It must never
  propose definitions or new terms.

Migration:
- Convert existing plain-text slot values found in Stage 0 into GapFlags
  (origin = "legacy"), keeping the original text. Dry-run first and report
  counts.

Tests: one-click flag creation and the data it captures, sub-slot anchoring,
saving a partially grounded statement, the model-origin path, and the legacy
migration as both a dry run and a real run.
```

---

## Stage 4: Curator review queue

```text
Build the batch review where gaps become terms, or don't.

Queue:
- Cluster open flags by slot type plus normalized phrase (lowercase,
  lemmatized, whitespace and punctuation stripped). Let curators merge and
  split clusters manually.
- Each cluster shows: the phrase variants, the slot type, the number of
  distinct source documents, and every interstitial sentence with the phrase
  highlighted. The sentences are standalone, so curators shouldn't need to
  open the papers. Also show the top picker or model candidates the
  annotators saw.
- Setting ECOSKOS_MINT_THRESHOLD (default 2 distinct source documents): clusters
  at or above it are marked "ready". A curator can override any cluster.
- A "priority" tag that bypasses the threshold for vertical-slice work.
- Filters: slot type, origin, document set, ready/priority.

Curator actions on a cluster (all logged and reversible):
- Map to existing term: grounds every flagged slot with an ontology or
  ecoskos term. This is the most common outcome, so make it the fastest.
- Decompose: the phrase is a combination of existing terms (e.g. a process +
  quality + change). The curator fills the node-template sub-slots once in a
  form, and it applies to every statement in the cluster, showing a preview
  of each changed statement first.
- Keep as text: a one-off that doesn't justify a term. Requires a short note.
  The slot stays unresolved with status kept_as_text and is excluded from
  graph export.
- Request term: the curator writes the label and definition ("A ___ that
  ___."), picks the nearest upstream term and target ontology (prefilled from
  the slot type), and adds synonyms from the phrase variants.
  - Batch "send" opens one issue per cluster in the ecoskos repo
    through the GitHub API, using the fields of
    .github/ISSUE_TEMPLATE/new-term.yml, and stores the issue URL. The token
    comes from settings.
  - Fallback when no token is set: export the batch as Markdown plus a shell
    file of `python scripts/ecoskos.py new ... --issue <url>` commands for a
    curator to run.
- Loom must not mint IRIs at any point.

Tests: clustering and manual merge/split, threshold and priority, each action
applied across a multi-statement cluster, decompose preview and apply, the
issue payload shape (mock the API), the export fallback, and revert.
```

---

## Stage 5: Release sync and statement migration

```text
Close the loop when a new ecoskos release is imported.

- Resolve requested clusters: when a cluster's issue URL appears in a
  concept's linked_issues, mark it "minted" and ground every flagged slot in
  that cluster with the concept's IRI. Regenerate controlled-language forms
  and log each change.
- Migration report: after import, list statements whose terms are now
  accepted, deprecated or rejected, grouped by term, with the resolved
  replacement.
- Curator bulk action "apply replacements" (dry run by default): writes the
  replacement IRI, keeps the original IRI and ecoskos version in history, and
  can be reverted. Statements using rejected terms are reopened as GapFlags
  (origin = "rejected_term") rather than changed automatically.
- Management command equivalents for both, for scripting after a release.
- Tests: issue-to-minted resolution, chained replacement, dry run makes no
  writes, revert, and rejected terms reopening as flags.
```

---

## Stage 6: Exports and annotator docs

```text
- Statement exports: emit ecoskos IRIs as stored, add the `ecoskos:` prefix
  (-> https://w3id.org/ecoskos/ECOSKOS_) to any JSON-LD context or prefix
  map, and include the ecoskos version. Statements
  with unresolved slots are excluded from graph exports by default, with a
  count in the export log and a flag to include them with their placeholders
  for review.
- Add an option to emit resolved replacements instead of stored IRIs, keeping
  the original in a provenance field.
- Annotator help page in plain language, no more than one screen: what to do
  when you can't find a term (flag it and move on), what the "Prototype term"
  badge means, and why some terms say "use X instead".
- Curator guide: the queue, the threshold, when to decompose rather than
  request, and the release-sync commands.
- Update the developer docs: ECOSKOS_VERSION, ECOSKOS_MINT_THRESHOLD and the
  import, sync and migration commands.
```

---

## Notes for reviewing the agent's work

- No code path should create an `https://w3id.org/ecoskos/` IRI except the importer.
- Ontology-only search results should be unchanged (Stage 2 regression test).
- The flag should stay one click. If the agent adds required fields for annotators, push back. Curators write definitions.
- Check that flags anchor to sub-slots. Whole-node flags will make clustering noisy and hide decomposition opportunities.
- Decompose is the curator action most likely to be built half-way. Make sure it previews and applies across the whole cluster, not one statement at a time.
