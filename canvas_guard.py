"""Compare local IIIF Presentation manifests before a migration."""
import argparse
import json
import sys
from pathlib import Path

def objects(value):
    return [x for x in value if isinstance(x, dict)] if isinstance(value, list) else []

def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))

def identity(obj):
    return obj.get("id", obj.get("@id"))

def canvases(manifest):
    if not isinstance(manifest, dict):
        raise ValueError("expected a manifest object")
    kind = manifest.get("type", manifest.get("@type"))
    if kind not in ("Manifest", "sc:Manifest"):
        raise ValueError("expected a IIIF Presentation Manifest")
    if kind == "Manifest":
        rows = manifest.get("items")
    else:
        sequences = objects(manifest.get("sequences"))
        if len(sequences) != 1:
            raise ValueError("v2 requires exactly one sequence for unambiguous comparison")
        rows = sequences[0].get("canvases")
    if not isinstance(rows, list) or not rows:
        raise ValueError("manifest must have a nonempty canvas list")
    result = {}
    for row in rows:
        if not isinstance(row, dict) or row.get("type", row.get("@type")) not in ("Canvas", "sc:Canvas"):
            raise ValueError("unexpected entry in canvas list")
        cid = identity(row)
        if not isinstance(cid, str) or not cid or cid in result:
            raise ValueError("missing or duplicate canvas ID")
        result[cid] = row
    return result

def target_ids(value):
    if isinstance(value, str):
        yield value.split("#", 1)[0]
    elif isinstance(value, list):
        for entry in value:
            yield from target_ids(entry)
    elif isinstance(value, dict):
        yield from target_ids(value.get("source", value.get("full", identity(value))))

def range_links(manifest, known_canvases):
    """Map identified inline Ranges to direct references to local Canvases."""
    by_range = {}
    structures = manifest.get("structures")
    pending = list(structures) if isinstance(structures, list) else []
    while pending:
        row = pending.pop()
        if not isinstance(row, dict) or row.get("type", row.get("@type")) not in ("Range", "sc:Range"):
            continue
        rid = identity(row)
        if not isinstance(rid, str) or not rid:
            continue
        found = by_range.setdefault(rid, set())
        for field in ("items", "members", "canvases", "ranges"):
            members = row.get(field)
            if not isinstance(members, list):
                continue
            for member in members:
                kind = member.get("type", member.get("@type")) if isinstance(member, dict) else None
                if kind in ("Range", "sc:Range"):
                    pending.append(member)
                elif field != "ranges" and kind in (None, "Canvas", "sc:Canvas", "SpecificResource"):
                    found.update(key for key in target_ids(member) if key in known_canvases)
    return by_range

def opening_canvas(manifest, known_canvases):
    """Return (canvas ID, explicit) or (None, True) for an unsupported start."""
    if manifest.get("type", manifest.get("@type")) == "Manifest":
        owner, field = manifest, "start"
    else:
        # canvases() already required a single sequence.
        owner, field = objects(manifest.get("sequences"))[0], "startCanvas"
    if field not in owner:
        return next(iter(known_canvases)), False
    value = owner[field]
    if field == "start":
        if not isinstance(value, dict) or value.get("type") != "Canvas" or "selector" in value:
            return None, True
        value = value.get("id")
    if not isinstance(value, str) or "#" in value or value not in known_canvases:
        return None, True
    return value, True

def audit(before, after, pages=()):
    old, new = canvases(before), canvases(after)
    findings = []
    def add(severity, code, **values):
        findings.append(dict(severity=severity, code=code, **values))
    if identity(before) != identity(after):
        add("review", "manifest_id_changed", before=identity(before), after=identity(after))
    old_only = [key for key in old if key not in new]
    for key in old_only:
        add("error", "canvas_id_missing", canvas=key)
    if [k for k in old if k in new] != [k for k in new if k in old]:
        add("review", "retained_canvases_reordered")
    old_open, old_explicit = opening_canvas(before, old)
    new_open, new_explicit = opening_canvas(after, new)
    if ((old_explicit or new_explicit) and old_open is not None
            and new_open is not None and old_open != new_open):
        add("review", "opening_canvas_changed", before=old_open, after=new_open)
    old_ranges, new_ranges = range_links(before, old), range_links(after, new)
    for rid, links in old_ranges.items():
        for key in sorted(links - new_ranges.get(rid, set())):
            if key in new:
                add("review", "range_canvas_link_lost", range=rid, canvas=key)
    for key in old.keys() & new.keys():
        for field in ("width", "height", "duration"):
            a, b = old[key].get(field), new[key].get(field)
            if a != b:
                add("review", "canvas_coordinate_space_changed", canvas=key, field=field, before=a, after=b)
        def refs(row):
            return {identity(o) for field in ("annotations", "otherContent")
                    for o in objects(row.get(field)) if isinstance(identity(o), str)}
        for ref in sorted(refs(old[key]) - refs(new[key])):
            add("review", "annotation_page_reference_changed", canvas=key, reference=ref)
    for label, page in pages:
        if not isinstance(page, dict):
            raise ValueError("expected an annotation page object")
        entries = page.get("items", page.get("resources"))
        if not isinstance(entries, list):
            raise ValueError("annotation page needs items (v3) or resources (v2)")
        for idx, annotation in enumerate(entries, 1):
            if not isinstance(annotation, dict):
                raise ValueError("invalid annotation")
            target = annotation.get("target", annotation.get("on"))
            ids = list(dict.fromkeys(target_ids(target)))
            if not ids:
                add("review", "annotation_target_unreadable", page=label, position=idx)
            for key in ids:
                if key in old and key not in new:
                    add("error", "annotation_target_lost", page=label, position=idx, canvas=key,
                        annotation=identity(annotation))
    return {"old_canvases": len(old), "new_canvases": len(new),
            "added": [k for k in new if k not in old],
            "pages_checked": len(pages), "findings": sorted(findings, key=lambda f: json.dumps(f, sort_keys=True))}

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before")
    parser.add_argument("after")
    parser.add_argument("--annotations", action="append", default=[], metavar="PAGE")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--strict", action="store_true", help="fail on review findings too")
    args = parser.parse_args(argv)
    try:
        report = audit(load(args.before), load(args.after),
                       [(p, load(p)) for p in args.annotations])
    except (OSError, ValueError) as exc:
        print(f"Input error: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=True))
    else:
        print(f"Canvases: {report['old_canvases']} → {report['new_canvases']}; external pages reviewed: {report['pages_checked']}")
        for finding in report["findings"]:
            detail = ", ".join(f"{key}={json.dumps(value, ensure_ascii=True)}" for key, value in finding.items()
                               if key not in ("severity", "code"))
            print(f"{finding['severity'].upper()} {finding['code']}" + (f": {detail}" if detail else ""))
        if not report["findings"]:
            print("No findings in the checks performed.")
    return int(any(f["severity"] == "error" or args.strict for f in report["findings"]))

if __name__ == "__main__":
    sys.exit(main())
