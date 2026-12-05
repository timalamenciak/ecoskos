#!/usr/bin/env python3
"""ecoskos: EcoWeaver prototype vocabulary tool.

Subcommands
  validate                 SHACL + consistency checks (run in CI)
  new                      mint the next ecoskos id and add a concept
  status                   move a concept through its lifecycle
  fmt                      rewrite the vocab file in canonical sorted form
  export                   build release artifacts into build/

The vocabulary file is always rewritten in rdflib's sorted Turtle, so diffs
stay stable. Do not keep comments in vocab/ecoskos.ttl; put notes in
skos:scopeNote / skos:changeNote instead.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

from rdflib import BNode, Graph, Literal, Namespace, URIRef
from rdflib.namespace import DCTERMS, OWL, RDF, RDFS, SKOS, XSD

ROOT = Path(__file__).resolve().parent.parent
VOCAB = ROOT / "vocab" / "ecoskos.ttl"
META = ROOT / "vocab" / "meta.ttl"
SHAPES = ROOT / "shapes" / "ecoskos-shapes.ttl"
BUILD = ROOT / "build"

BASE = "https://w3id.org/ecoskos/"
# OBO-style: CURIE ecoskos:0000001 <-> IRI https://w3id.org/ecoskos/ECOSKOS_0000001
ECOSKOS = Namespace(BASE + "ECOSKOS_")
META_NS = Namespace(BASE + "meta#")
ADMS = Namespace("http://www.w3.org/ns/adms#")
SCHEME = URIRef(BASE + "scheme")
ID_RE = re.compile(r"^(\d{7})$")  # local part after the ECOSKOS_ namespace
STATUSES = ["proposed", "submitted", "accepted", "deprecated", "rejected"]
ACTIVE = {META_NS.proposed, META_NS.submitted}

# IRI bases -> CURIE prefixes for SSSOM / reports. Extend as needed.
PREFIX_MAP = {
    "http://purl.obolibrary.org/obo/": "obo",  # handled specially: obo/ENVO_123 -> ENVO:123
    str(ECOSKOS): "ecoskos",
}


# --------------------------------------------------------------------------- io

def load(path: Path = VOCAB) -> Graph:
    g = Graph()
    g.parse(path, format="turtle")
    bind(g)
    return g


def bind(g: Graph) -> None:
    for p, ns in [("ecoskos", ECOSKOS), ("ecoskos-meta", META_NS), ("skos", SKOS), ("dct", DCTERMS),
                  ("adms", ADMS), ("owl", OWL), ("rdfs", RDFS), ("xsd", XSD)]:
        g.bind(p, ns, override=True)


def save(g: Graph, path: Path = VOCAB) -> None:
    """Canonical form: prefixes, the scheme, then concepts in ID order.

    Each subject is serialized on its own so new terms append at the bottom
    and diffs stay small. The vocab holds no blank nodes, so this is lossless.
    """
    if any(isinstance(s, BNode) for s in g.subjects()):
        raise SystemExit("Blank nodes are not allowed in the vocabulary file")
    subjects = sorted(set(g.subjects()), key=lambda s: (s != SCHEME, str(s)))
    header = g.serialize(format="turtle").split("\n\n", 1)[0]
    blocks = [header]
    for s in subjects:
        sub = Graph()
        bind(sub)
        for t in g.triples((s, None, None)):
            sub.add(t)
        body = sub.serialize(format="turtle").split("\n\n", 1)[1].strip()
        blocks.append(body)
    path.write_text("\n\n".join(blocks) + "\n", encoding="utf-8")


def curie(iri: URIRef | str) -> str:
    s = str(iri)
    obo = "http://purl.obolibrary.org/obo/"
    if s.startswith(obo):
        local = s[len(obo):]
        if "_" in local:
            pfx, num = local.split("_", 1)
            return f"{pfx}:{num}"
    for base, pfx in PREFIX_MAP.items():
        if pfx != "obo" and s.startswith(base):
            return f"{pfx}:{s[len(base):]}"
    return s


def expand(value: str) -> URIRef:
    """Accept a full IRI, ecoskos:0000001, ECOSKOS_0000001, or an OBO CURIE (ENVO:0000001)."""
    if value.startswith(("http://", "https://")):
        return URIRef(value)
    if value.lower().startswith("ecoskos:"):
        return ECOSKOS[value.split(":", 1)[1]]
    if value.upper().startswith("ECOSKOS_"):
        return ECOSKOS[value.split("_", 1)[1]]
    if ID_RE.match(value):
        return ECOSKOS[value]
    if ":" in value:
        pfx, local = value.split(":", 1)
        return URIRef(f"http://purl.obolibrary.org/obo/{pfx}_{local}")
    raise SystemExit(f"Cannot interpret {value!r} as an IRI or CURIE")


def concepts(g: Graph):
    return sorted(s for s in g.subjects(RDF.type, SKOS.Concept) if str(s).startswith(str(ECOSKOS)))


def label(g: Graph, c, lang: str = "en") -> str:
    for o in g.objects(c, SKOS.prefLabel):
        if getattr(o, "language", None) == lang:
            return str(o)
    o = g.value(c, SKOS.prefLabel)
    return str(o) if o else ""


def text(g: Graph, c, p, lang: str = "en") -> str:
    vals = list(g.objects(c, p))
    for o in vals:
        if getattr(o, "language", None) == lang:
            return str(o)
    return str(vals[0]) if vals else ""


def status_of(g: Graph, c) -> str:
    s = g.value(c, ADMS.status)
    return str(s).split("#")[-1] if s else ""


# --------------------------------------------------------------------- validate

def cmd_validate(_args) -> int:
    from pyshacl import validate

    errors: list[str] = []
    warnings: list[str] = []
    try:
        g = load()
    except Exception as e:  # noqa: BLE001
        print(f"PARSE ERROR: {e}")
        return 1

    shapes = Graph().parse(SHAPES, format="turtle")
    meta = Graph().parse(META, format="turtle")
    conforms, _, report = validate(g, shacl_graph=shapes, ont_graph=meta, advanced=True,
                                   inference="none", allow_warnings=True)
    if not conforms:
        errors.append("SHACL:\n" + report)

    if (SCHEME, RDF.type, SKOS.ConceptScheme) not in g:
        errors.append("Missing the ecoskos ConceptScheme (https://w3id.org/ecoskos/scheme)")

    seen_labels: dict[str, list[str]] = defaultdict(list)
    for c in concepts(g):
        local = str(c)[len(str(ECOSKOS)):]
        if not ID_RE.match(local):
            errors.append(f"{curie(c)}: IRI must be ECOSKOS_ + 7 digits")
        st = g.value(c, ADMS.status)
        if st in ACTIVE:
            for p in (SKOS.prefLabel, SKOS.altLabel):
                for lab in g.objects(c, p):
                    seen_labels[str(lab).strip().lower()].append(local)
        # replacements must resolve, and should not point at another dead term
        for r in g.objects(c, DCTERMS.isReplacedBy):
            if str(r).startswith(str(ECOSKOS)):
                if (r, RDF.type, SKOS.Concept) not in g:
                    errors.append(f"{local}: isReplacedBy {curie(r)} does not exist")
                elif g.value(r, OWL.deprecated) == Literal(True):
                    warnings.append(f"{local}: replaced by {curie(r)}, which is itself deprecated (chain)")
        for b in g.objects(c, SKOS.broader):
            if str(b).startswith(str(ECOSKOS)) and (b, RDF.type, SKOS.Concept) not in g:
                errors.append(f"{local}: skos:broader {curie(b)} does not exist")
        if st in ACTIVE and g.value(c, META_NS.targetOntology) is None:
            warnings.append(f"{local}: no targetOntology — where should this go upstream?")

    for lab, ids in seen_labels.items():
        if len(set(ids)) > 1:
            errors.append(f"Label clash among active terms {sorted(set(ids))}: {lab!r}")

    for w in warnings:
        print(f"WARN  {w}")
    for e in errors:
        print(f"ERROR {e}")
    n = len(concepts(g))
    print(f"{n} concepts checked: {len(errors)} errors, {len(warnings)} warnings")
    return 1 if errors else 0


# -------------------------------------------------------------------------- new

def next_id(g: Graph) -> str:
    nums = [int(m.group(1)) for c in concepts(g)
            if (m := ID_RE.match(str(c)[len(str(ECOSKOS)):]))]
    return f"{(max(nums) + 1 if nums else 1):07d}"


def cmd_new(args) -> int:
    g = load()
    for c in concepts(g):
        if g.value(c, ADMS.status) in ACTIVE and label(g, c).lower() == args.label.strip().lower():
            print(f"An active term already uses this label: {curie(c)}")
            return 1
    cid = next_id(g)
    c = ECOSKOS[cid]
    g.add((c, RDF.type, SKOS.Concept))
    g.add((c, SKOS.inScheme, SCHEME))
    g.add((c, SKOS.prefLabel, Literal(args.label.strip(), lang="en")))
    g.add((c, SKOS.definition, Literal(args.definition.strip(), lang="en")))
    g.add((c, DCTERMS.created, Literal(dt.date.today().isoformat(), datatype=XSD.date)))
    g.add((c, DCTERMS.creator, URIRef(args.creator)))
    g.add((c, ADMS.status, META_NS.proposed))
    for alt in args.alt or []:
        g.add((c, SKOS.altLabel, Literal(alt, lang="en")))
    if args.source:
        g.add((c, DCTERMS.source, Literal(args.source)))
    if args.target:
        g.add((c, META_NS.targetOntology, Literal(args.target)))
    if args.scope_note:
        g.add((c, SKOS.scopeNote, Literal(args.scope_note, lang="en")))
    for b in args.broader or []:
        g.add((c, SKOS.broader, expand(b)))
    for b in args.broad_match or []:
        g.add((c, SKOS.broadMatch, expand(b)))
    for b in args.close_match or []:
        g.add((c, SKOS.closeMatch, expand(b)))
    if args.issue:
        g.add((c, RDFS.seeAlso, URIRef(args.issue)))
    save(g)
    print(f"ecoskos:{cid}")
    return 0


# ----------------------------------------------------------------------- status

def cmd_status(args) -> int:
    g = load()
    c = expand(args.id)
    if (c, RDF.type, SKOS.Concept) not in g:
        print(f"No such concept: {args.id}")
        return 1
    new = args.status
    note = None
    today = dt.date.today().isoformat()

    if new == "submitted":
        if not args.issue:
            raise SystemExit("--issue <upstream issue URL> is required")
        g.add((c, RDFS.seeAlso, URIRef(args.issue)))
        note = f"{today}: submitted upstream ({args.issue})"
    elif new == "accepted":
        if not args.upstream:
            raise SystemExit("--upstream <IRI or CURIE> is required")
        up = expand(args.upstream)
        g.add((c, SKOS.exactMatch, up))
        g.set((c, OWL.deprecated, Literal(True)))
        g.set((c, DCTERMS.isReplacedBy, up))
        note = f"{today}: accepted upstream as {curie(up)}"
    elif new == "deprecated":
        if not args.replaced_by:
            raise SystemExit("--replaced-by <IRI, CURIE or ecoskos id> is required")
        r = expand(args.replaced_by)
        g.set((c, OWL.deprecated, Literal(True)))
        g.set((c, DCTERMS.isReplacedBy, r))
        note = f"{today}: deprecated, replaced by {curie(r)}"
    elif new == "rejected":
        if not args.note:
            raise SystemExit("--note is required to explain the rejection")
        g.set((c, OWL.deprecated, Literal(True)))
        note = f"{today}: rejected"
    elif new == "proposed":
        note = f"{today}: returned to proposed"

    g.set((c, ADMS.status, META_NS[new]))
    g.set((c, DCTERMS.modified, Literal(today, datatype=XSD.date)))
    msg = f"{note}. {args.note}" if args.note and note else (note or args.note)
    if msg:
        g.add((c, SKOS.changeNote, Literal(msg, lang="en")))
    save(g)
    print(f"{curie(c)} -> {new}")
    return 0


def cmd_fmt(_args) -> int:
    save(load())
    return 0


# ----------------------------------------------------------------------- export

def concept_record(g: Graph, c) -> dict:
    def iris(p):
        return sorted(str(o) for o in g.objects(c, p))

    return {
        "id": curie(c),
        "iri": str(c),
        "label": label(g, c),
        "alt_labels": sorted(str(o) for o in g.objects(c, SKOS.altLabel)),
        "definition": text(g, c, SKOS.definition),
        "scope_note": text(g, c, SKOS.scopeNote) or None,
        "status": status_of(g, c),
        "deprecated": g.value(c, OWL.deprecated) == Literal(True),
        "replaced_by": str(g.value(c, DCTERMS.isReplacedBy)) if g.value(c, DCTERMS.isReplacedBy) else None,
        "broader": iris(SKOS.broader),
        "exact_match": iris(SKOS.exactMatch),
        "close_match": iris(SKOS.closeMatch),
        "broad_match": iris(SKOS.broadMatch),
        "target_ontology": str(g.value(c, META_NS.targetOntology) or "") or None,
        "linked_issues": iris(RDFS.seeAlso),
        "created": str(g.value(c, DCTERMS.created) or ""),
        "modified": str(g.value(c, DCTERMS.modified) or "") or None,
        "source": str(g.value(c, DCTERMS.source) or "") or None,
    }


def write_sssom(g: Graph, version: str, out: Path) -> None:
    preds = [(SKOS.exactMatch, "skos:exactMatch"), (SKOS.closeMatch, "skos:closeMatch"),
             (SKOS.broadMatch, "skos:broadMatch")]
    rows = []
    prefixes = {"ecoskos": str(ECOSKOS), "skos": str(SKOS),
                "semapv": "https://w3id.org/semapv/vocab/"}
    for c in concepts(g):
        for p, pc in preds:
            for o in g.objects(c, p):
                oc = curie(o)
                if oc.startswith("http"):
                    print(f"WARN  SSSOM: no prefix for {o}; add it to PREFIX_MAP", file=sys.stderr)
                    continue
                pfx = oc.split(":", 1)[0]
                if pfx not in prefixes:
                    prefixes[pfx] = f"http://purl.obolibrary.org/obo/{pfx}_"
                rows.append([curie(c), label(g, c), pc, oc, "semapv:ManualMappingCuration"])
    head = ["#curie_map:"] + [f"#  {k}: {v}" for k, v in sorted(prefixes.items())] + [
        f"#mapping_set_id: {BASE}releases/{version}/mappings.sssom.tsv",
        f"#mapping_set_version: {version}",
        "#license: https://creativecommons.org/publicdomain/zero/1.0/",
    ]
    cols = ["subject_id", "subject_label", "predicate_id", "object_id", "mapping_justification"]
    lines = head + ["\t".join(cols)] + ["\t".join(r) for r in rows]
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_linkml_enum(g: Graph, version: str, out: Path) -> None:
    """A LinkML schema module WARP can import (pinned per release)."""
    import yaml

    pvs = {}
    for c in concepts(g):
        rec = concept_record(g, c)
        pv = {"title": rec["label"], "description": rec["definition"], "meaning": rec["id"]}
        if rec["deprecated"]:
            pv["deprecated"] = (f"Replaced by {curie(rec['replaced_by'])}"
                                if rec["replaced_by"] else "Rejected")
        pvs[c.split("/")[-1]] = pv
    schema = {
        "id": BASE + "linkml",
        "name": "ecoskos",
        "version": version,
        "prefixes": {"linkml": "https://w3id.org/linkml/", "ecoskos": str(ECOSKOS)},
        "default_prefix": "ecoskos",
        "imports": ["linkml:types"],
        "enums": {"EcoskosTermEnum": {
            "description": "ecoskos prototype terms. Prefer the upstream term where one exists.",
            "permissible_values": pvs}},
    }
    out.write_text(yaml.safe_dump(schema, sort_keys=False, allow_unicode=True), encoding="utf-8")


def write_staging(g: Graph, outdir: Path) -> None:
    """One Markdown file per target ontology listing proposed terms ready to submit."""
    outdir.mkdir(parents=True, exist_ok=True)
    by_target: dict[str, list[dict]] = defaultdict(list)
    for c in concepts(g):
        if g.value(c, ADMS.status) == META_NS.proposed:
            rec = concept_record(g, c)
            by_target[rec["target_ontology"] or "UNASSIGNED"].append(rec)
    for target, recs in sorted(by_target.items()):
        lines = [f"# New term requests for {target}", "",
                 f"{len(recs)} proposed term(s) staged from ecoskos, the EcoWeaver prototype vocabulary.", ""]
        for r in recs:
            lines += [f"## {r['label']}", "",
                      f"- ecoskos ID: `{r['id']}` (<{r['iri']}>)",
                      f"- Definition: {r['definition']}"]
            if r["alt_labels"]:
                lines.append(f"- Synonyms: {', '.join(r['alt_labels'])}")
            for key, name in [("broader", "Parent (ecoskos)"), ("broad_match", "Suggested parent"),
                              ("close_match", "Close match")]:
                if r[key]:
                    lines.append(f"- {name}: {', '.join(curie(x) for x in r[key])}")
            if r["scope_note"]:
                lines.append(f"- Notes: {r['scope_note']}")
            if r["source"]:
                lines.append(f"- Source of need: {r['source']}")
            lines.append("")
        (outdir / f"{target}.md").write_text("\n".join(lines), encoding="utf-8")


def cmd_export(args) -> int:
    if cmd_validate(args) != 0:
        print("Refusing to export an invalid vocabulary.")
        return 1
    g = load()
    version = args.version or str(g.value(SCHEME, OWL.versionInfo) or "dev")
    g.set((SCHEME, OWL.versionInfo, Literal(version)))
    g.set((SCHEME, OWL.versionIRI, URIRef(f"{BASE}releases/{version}/ecoskos.ttl")))
    BUILD.mkdir(exist_ok=True)

    full = g + Graph().parse(META, format="turtle")
    bind(full)
    full.serialize(BUILD / "ecoskos.ttl", format="turtle")
    full.serialize(BUILD / "ecoskos.jsonld", format="json-ld", auto_compact=True)

    records = [concept_record(g, c) for c in concepts(g)]
    loom = {"scheme": str(SCHEME), "version": version,
            "generated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "concepts": records}
    (BUILD / "loom.json").write_text(json.dumps(loom, indent=2, ensure_ascii=False), encoding="utf-8")

    write_sssom(g, version, BUILD / "mappings.sssom.tsv")
    write_linkml_enum(g, version, BUILD / "ecoskos.yaml")
    write_staging(g, BUILD / "staging")
    print(f"Exported version {version} to {BUILD.relative_to(ROOT)}/")
    return 0


# -------------------------------------------------------------------------- cli

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("validate").set_defaults(func=cmd_validate)
    sub.add_parser("fmt").set_defaults(func=cmd_fmt)

    n = sub.add_parser("new", help="mint a new prototype term")
    n.add_argument("--label", required=True)
    n.add_argument("--definition", required=True, help="Genus-differentia: 'A <parent> that <differentia>.'")
    n.add_argument("--creator", required=True, help="ORCID IRI")
    n.add_argument("--target", help="Target ontology prefix, e.g. ENVO")
    n.add_argument("--source", help="Where the gap was found (DOI, Loom doc id)")
    n.add_argument("--alt", action="append", help="Synonym (repeatable)")
    n.add_argument("--scope-note")
    n.add_argument("--broader", action="append", help="Parent within ecoskos (ecoskos:0000001)")
    n.add_argument("--broad-match", action="append", help="Nearest upstream parent (CURIE or IRI)")
    n.add_argument("--close-match", action="append", help="Upstream near-equivalent (CURIE or IRI)")
    n.add_argument("--issue", help="Term-request issue URL in this repo")
    n.set_defaults(func=cmd_new)

    s = sub.add_parser("status", help="move a term through its lifecycle")
    s.add_argument("id", help="ecoskos:0000001, ECOSKOS_0000001 or full IRI")
    s.add_argument("status", choices=STATUSES)
    s.add_argument("--issue", help="Upstream issue URL (submitted)")
    s.add_argument("--upstream", help="Upstream IRI or CURIE (accepted)")
    s.add_argument("--replaced-by", help="Replacement (deprecated)")
    s.add_argument("--note", help="Free-text change note (required for rejected)")
    s.set_defaults(func=cmd_status)

    e = sub.add_parser("export", help="build release artifacts")
    e.add_argument("--version", help="Release version, e.g. 0.2.0 (defaults to owl:versionInfo)")
    e.set_defaults(func=cmd_export)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
