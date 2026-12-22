# Canvas Guard 0.3

A local pre-publication check for archives migrating IIIF Presentation manifests.
Replacing a manifest can silently change a canvas URL (the identifier for a
page, image, or other view). An annotation can still point at the old URL
even when the new manifest opens normally. Check the old manifest, the proposed
replacement, and any exported annotation pages together before switching.

## Try it (Python 3.9+, standard library only)

```sh
python canvas_guard.py examples/before.json examples/after.json --annotations examples/annotations.json
python canvas_guard.py examples/before.json examples/fixed.json --annotations examples/annotations.json
python canvas_guard.py examples/ranges-before.json examples/ranges-after.json --strict
python canvas_guard.py examples/opening-before.json examples/opening-after.json --strict
python -m unittest -v
```

The first comparison exits 1 and identifies the missing canvas ID and the
annotation that points at it. The second uses the retained ID and exits 0.
The third comparison exits 1 under `--strict`: the canvas still exists, but
its named chapter no longer links to it. Without `--strict` it flags the
same issue for review and exits 0. The fourth comparison flags a lost opening
page preference: both canvases and their order survive, but the replacement
starts from blank front matter by the manifest default.
Use `--annotations` repeatedly for multiple local pages, `--json` for scripts,
and `--strict` to make review findings fail the check as well. Exit 2 means
an input could not be read or is outside the accepted structure.

Checks: missing and new canvas IDs; change in relative order, width, height
or duration of retained canvases; changed manifest ID; missing references to
attached annotation pages; and dangling supplied targets that were valid in
the old manifest. Also checks whether named local table-of-contents Ranges lose direct links to
retained canvases, including nested inline Ranges and v2/v3 source forms.
Recognized annotation and Range fragment targets are compared by canvas identity,
not coordinates. Also compares the opening canvas when either manifest declares
a plain local target via v2 sequence `startCanvas` or v3 manifest `start`. An
absent setting means the first canvas; unsupported targets (including selectors,
external canvases and unresolved IDs) are not guessed. This check does not
predict individual viewers’ behavior.
Supports Presentation 3 and a single-sequence Presentation
2 manifest. URI fragments do not hide a target change. No URLs are fetched,
no inputs rewritten, and no fuzzy mapping is guessed.

Not a full spec validator, URL reachability test, or coverage guarantee. It
does not discover unpublished annotation pages or compare image bytes or
evaluate selector coordinates. It does not fetch external Ranges, compare
Range order or detect a missing parent-to-subrange edge when the subrange
still appears inline elsewhere. Supply every relevant external page. A clean
result only means these specific checks did not flag a difference; manually
review rights, content and viewer behavior. Initial tests use synthetic data
on the reserved archive.example domain; no real collection was audited.

## Context and related tools

- [IIIF cookbook: load a manifest at a specific canvas](https://iiif.io/api/cookbook/recipe/0202-start-canvas/)
- [IIIF Presentation 3 Range definition](https://iiif.io/api/presentation/3/#range)
- [IIIF external annotations recipe](https://iiif.io/api/cookbook/recipe/0306-linking-annotations-to-manifests/)
- [IIIF v2 and v3 manifest publishing](https://iiif.io/api/cookbook/recipe/0057-publishing-v2-and-v3/)
- [Dutch Digital Heritage Network FAQ source](https://github.com/netwerk-digitaal-erfgoed/faq-for-iiif-and-lod/blob/master/index.bs)
- [IIIF tools directory](https://iiif.io/get-started/tools/). A manifest validator
  checks an individual file; Canvas Guard complements it by checking continuity
  between two releases. It is not a replacement for conversion or validation.

All example JSON and notes were generated for this project, not copied from
collection records. Original project source and examples are MIT licensed.
