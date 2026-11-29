# Human-evaluation annotator distribution

This implementation note defines the safe handoff from the coordinator-side
human-evaluation packet to annotators. It does not change the frozen rating
rubric, treatment outputs, automated analysis, or human-validation estimands.

## Why a separate distribution bundle exists

The coordinator packet directory contains both annotator-facing files and
coordinator-only provenance, including `blinding_key.csv` and packet metadata.
Sending the directory itself creates an avoidable risk of exposing treatment
identity or other blinding information.

Use `scripts/export_human_eval_annotator_bundle.py` to create a clean,
create-only distribution directory. The exporter first snapshots the complete
coordinator packet, verifies that captured snapshot with
`scripts/verify_human_eval_packet.py`, and only then copies the two
coordinator-generated annotator-facing byte streams plus the independently
frozen treatment-blind guide:

- `packet.jsonl`
- `ratings_template.csv`
- `annotator_instructions.md`

It also writes `annotator_manifest.json`, which contains only fingerprints of
those three files, the treatment-blind content-audit implementation and runtime
contracts, and an explicit declaration that coordinator artifacts are not
included.

## Recommended workflow

For the genuine 40-report study, follow the
[automated-to-human handoff procedure](HUMAN_EVAL_AUTOMATED_HANDOFF_GATE.md#procedure)
first. It distinguishes historical source recovery from first-time prospective
packet preparation and requires independent manifest pins. A standalone
export or local `--verify-only` PASS is not permission to release reports.

Use the [counterbalanced coordinator procedure](HUMAN_EVAL_COUNTERBALANCED_HANDOFF_GATE.md#reproducible-coordinator-procedure)
to prepare canonical and reverse bundles from the **same** verified and
independently pinned packet. After the joint source gate and eligibility/
consent checks pass, verify the actual delivery copy against the approved
digest for its assigned order, and release only that bundle to its assigned
eligible rater. Never distribute the coordinator packet root or both orders
to one rater. This single-bundle exporter remains usable for offline
diagnostics; a single successful export does not establish the intended
counterbalanced human study.

Before a completed CSV is accepted for the multi-rater freeze, either the
annotator or coordinator can run a treatment-blind submission preflight
against the actual assigned bundle (canonical shown here; use the reverse
bundle for its assigned rater):

    python -m scripts.freeze_human_eval_ratings \
      completed-annotator.csv \
      --preflight-bundle outputs/human_eval/annotator-canonical-v1

This read-only mode verifies one captured distribution-bundle revision, then
parses exactly one completed CSV with the same frozen schema, score, note,
identity, duplicate-row, and spreadsheet-safety rules used by the coordinator.
It also requires the submission to cover every blind ID exactly once. The
command writes no freeze or analysis output and never reads `blinding_key.csv`,
another annotator's submission, or treatment metadata. Its receipt contains the
annotator ID, report and missing-dimension counts, the exact submitted-file
fingerprint, and the verified annotator-manifest fingerprint; it contains no
scores, agreement statistic, treatment identity, or research result.

A retained treatment-blind preflight receipt is checked through a bound
file descriptor before it can support a ratings freeze. The independent reader
requires a **single-link regular receipt file**: a hardlink outside the
one-file receipt directory would otherwise permit invisible edits through an
alternate name. During recomputation it also checks inode, size, mode, link
count, mtime, **ctime**, unchanged bytes, and the directory binding. In
particular, rewriting the same receipt bytes and restoring mtime is treated as
a mutation of the verification window, not as unchanged custody. These local
checks strengthen the retained-receipt handoff but do not independently
authenticate any original experimental source, annotation, or human rating.

## Fail-fast receipt validation before replay

The independent blinded submission-receipt verifier treats retained receipts as
untrusted input. In addition to its 64-KiB descriptor-bound capture, it now
limits JSON container nesting to 32 levels and integer tokens to 20 digits,
rejects nonfinite and floating-point JSON numbers, and checks the frozen study,
verification status, allowed presentation order, and mathematically possible
five-dimension missingness count **before** re-reading the annotator bundle or
ratings submission. Invalid metadata cannot trigger a costly replay or end in an
unhandled JSON-recursion/large-integer parser failure. Literal brackets within
JSON strings are not counted as nesting. The exact receipt still must match a
fresh verified blinded preflight; these checks do not prove an annotator's
identity or establish original treatment-artifact custody. No scoring, rubric,
assignment, or human-validation claim changes.

## Integrity properties

The exporter fails closed if the coordinator packet does not pass its existing
source/mapping verifier or if the guide no longer matches its frozen SHA-256.
The coordinator packet verifier and both source-bound distribution paths
now require the private `blinding_key.csv` and `manifest.json` each to have
**exactly one filesystem hard link**, in addition to their existing private
permission modes. A byte-valid, mode-`0600` blinding key may still have an
unexpected second name outside the coordinator directory; a copy of that
alias could expose treatment mappings even though the intended distributor
only selects approved files. The verifier records link count in its file-generation
snapshot and checks it again at the end of verification. The exporter rejects
shared private inodes before copying them into its restricted staging directory.
Synthetic offline tests exercise packet verification, initial export, and
source-bound re-verification for both private artifacts. These checks detect
observable local aliases, not already leaked copies, transient create/remove
attacks that leave no observed trace, or independently authenticated custody.

It snapshots packet artifacts before verification, so a change to the live
coordinator packet after verification cannot silently change the bytes copied
to the annotator bundle. The guide contains the full five-dimension rubric and
scoring procedure without treatment labels, hypotheses, mappings, or results.

The destination must not already exist. Publication writes only the expected
annotator artifacts, snapshots the completed directory, verifies that captured
revision, and requires its packet and template bytes to equal the already
verified coordinator snapshot. The success receipt records this source binding
and the verified coordinator-manifest SHA-256. The verifier rejects extra files,
including a coordinator blinding key copied into the distribution directory
after export.

Standalone verification also enforces the original packet builder's public
identifier contract: opaque blind IDs use the literal `H###` format and
the declared canonical (`H001` through `HNNN`) or complete reverse order;
task IDs belong to the frozen `main-01` through `main-10` set. These two
fields are annotator-visible, and blind IDs also appear in spreadsheet-facing
rating templates. A coherently rehashed bundle cannot use them to insert
treatment identifiers, markup, or spreadsheet-active formulas while still
receiving a local verification receipt. This is *structural consistency*, not
independent authentication: matching IDs do not establish report authenticity
or full historical archival custody. Source-bound checks and independent
retained fingerprints remain necessary.

Publication is built in a descriptor-bound staging directory. The exporter
creates all three files relative to the opened staging inode rather than
repeatedly resolving its path, checks that path-to-inode binding around
snapshot verification, and requires the captured annotator manifest to equal
the exact bytes it generated rather than a semantically equivalent JSON
document. Only after those checks does Linux `renameat2(RENAME_NOREPLACE)`
atomically install the staged directory at the requested output path. A
competing file, directory, or symlink at that path is never replaced. The
exporter then requires the published path to name the opened inode before it
returns the receipt. Persistent staging replacement, a redirected write, a
coherent manifest replacement, or a competing destination thus fails closed
without a success receipt. Platforms without atomic no-replace directory
publication are rejected rather than using a racy check-then-rename fallback.
If publication fails after staging begins, the staging directory is retained:
automatic pathname cleanup could delete data from a concurrent replacement.
An operator may inspect and remove a failed `.annotator-bundle-v1.staging-*`
directory only after confirming no other process owns it.

Independent distribution verification also enforces a plain-text packet contract:
all four packet fields must be nonempty strings, not nested JSON objects,
numbers, or arrays that could conceal coordinator metadata. The manifest's
`n_reports` must be an integer exactly matching the number of packet items,
and the ratings-template blind IDs must appear once each in precisely the
packet's order. A bundle with correctly recomputed local SHA-256 fingerprints
is rejected when any of those semantic checks fail. These checks preserve the
already-frozen protocol; they neither generate ratings nor open treatment IDs.

The standalone verifier also rejects duplicate JSON members at any depth in
the packet or manifest, including names made equivalent by Unicode escapes.
The manifest schema is closed: only the declared distribution fields are
accepted, and the optional distribution note must exactly match the producer's
fixed safety notice. This prevents last-value-wins parsing or added manifest
metadata from concealing treatment information in a bundle declared safe for
annotators.

The standalone verifier requires `annotator_instructions.md` to match the
frozen guide fingerprint even if its local manifest fingerprint has been
recomputed. Source-bound verification additionally requires its bytes to match
the selected frozen guide source file.

The manifest also binds the runtime semantics used to audit annotator-visible
content: Python implementation/version, Unicode database version, exact
`markdown-it-py` and delegated `mdurl` versions, CommonMark preset, and renderer
options. Standalone and source-bound verification fail closed when this contract
is absent or differs from the verification environment. This preserves what
“rendered annotator-visible text” meant when the distribution was created;
source bytes alone do not capture parser behavior.

The same manifest binds the exact `scripts/build_human_eval_packet.py` validator
implementation by repository path, byte length, and SHA-256. Verification fails
closed when the field is absent, altered, or differs from the validator source
loaded by the verifier. The source and runtime contracts are complementary: the
source fingerprint identifies the audit rules, while the runtime contract fixes
the parser and Unicode semantics those rules depended on. The manifest records
only this public repository provenance and does not add a blind seed, treatment
mapping, assignment, rating, or result.

## Limits

This safeguard prevents accidental file-level leakage; it is not a substitute
for procedural blinding. Annotators should still receive no treatment labels,
coordinator metadata, hypotheses, or repository instructions that reveal
treatment identity.

A valid distribution bundle also does not imply that ratings have been
collected, that inter-annotator agreement is adequate, or that any
human-validation conclusion exists. Real blinded annotations remain pending
until they are actually collected and frozen under the existing protocol.


## Coordinator source-bound verification

The ordinary `--verify-only` mode checks that a distribution directory is
internally well formed and that its local fingerprints match its current
contents. That is useful for annotator-side transfer checks, but local
consistency cannot by itself prove origin: someone could change
`packet.jsonl` and recompute `annotator_manifest.json` to match.

The default export command now performs source-bound verification before it
reports success, using the same captured coordinator revision that supplied the
published bytes. The command fails if a coherently replaced packet or template
is present when the completed output is snapshotted.

For a component diagnostic, the coordinator can verify an assigned order
against its source. The CLI requires the explicit presentation order
(canonical shown; use reverse for the reverse bundle):

    python -m scripts.export_human_eval_annotator_bundle \
      --packet-root outputs/human_eval \
      --output-root outputs/human_eval/annotator-canonical-v1 \
      --presentation-order canonical \
      --verify-against-source

This component diagnostic does not replace the joint two-order gate or the
independently pinned actual-delivery verification described above.

This stronger mode captures the coordinator packet and annotator bundle once,
verifies the captured coordinator packet with the existing provenance gate,
verifies the captured annotator bundle locally, and then requires byte-for-byte
identity for `packet.jsonl` and `ratings_template.csv`. The returned
coordinator-only receipt records that source binding and the SHA-256 of the
verified coordinator manifest; those details are not added to the annotator
bundle.

Both sides are snapshotted before verification, so a later change to either
live directory cannot change the bytes that were compared. These snapshot and
identity checks are coordinator-side provenance checks, not filesystem locks:
they cannot detect every transient staging rename/replacement that is restored
between point-in-time checks, or prevent replacement of the published path
after the final check. Retain the verified bundle bytes or distribute them
immediately through the controlled annotation workflow.


## Export-time live-source continuity

The annotator exporter now observes the live coordinator directory, all four
coordinator files, the frozen task manifest, and the frozen annotator guide
**before** taking its temporary verification snapshot. After staging and
source-binding its annotator-safe output, it compares original file generations
and recaptures exact original bytes before atomic publication and again before
returning a success receipt. This reuses the existing bounded, no-follow
original-source checker. Previously, an original coordinator packet modified
after its snapshot could still yield a source-bound export receipt for an
obsolete input generation; that is now rejected. Synthetic regressions exercise
post-snapshot content drift, identical-byte inode replacement, task-manifest
drift, and modification during atomic publication.

An export that fails after atomic publication may leave a directory at the
destination, but it has **not** earned a source-bound verification receipt and
must not be distributed. These observations are not an external provenance
escrow or a filesystem transaction; unobserved transient changes and changes
after the last check remain possible. This safeguard neither restores missing
original study artifacts nor constitutes completed human validation.

## Original-source verification-window custody

The source-bound verification path previously validated temporary copies of the
coordinator packet and annotator distribution. If the originals changed after
their capture but before the receipt was returned, the receipt could describe
an obsolete live source. This is different from standalone bundle verification
and from checking returned rating submissions.

The source-bound verifier now observes the original coordinator and annotator
directory identities, the four original coordinator files, the four original
annotator files, the frozen task manifest, and the frozen annotator guide
before snapshotting. Following verification of the captured copies, it
requires the original path identities to remain stable, independently re-reads
every original through the existing bounded regular-file capture, compares exact
bytes, and rechecks identities. Late edits, source replacements (even when
bytes match), and task/guide changes fail closed. The custody recheck reads original coordinator-only evidence, including
blinding-key bytes, but never discloses those bytes in the receipt or
annotator bundle, creates ratings, or modifies evidence.

Synthetic regression tests in tests/test_human_eval_annotator_export.py exercise
unchanged originals, a late coordinator-manifest edit, same-byte annotator-packet
inode replacement, task-manifest drift, and guide drift. This is an observational
integrity check, not a transaction, external fingerprint escrow, proof of
annotator independence, or historical tamper-proof storage. A transient change
that is restored between observations may escape detection. Frozen automated
confirmatory findings, exploratory diagnostics, and pending human validation
remain distinct.

## Rendered Markdown and encoded display controls

The shared blinding/content validator must audit **what an annotator could see**
after CommonMark rendering, not only the bytes of the original source. For
example, a report containing the literal source text `&#x202E;` can render
as a bidirectional override. Link title metadata may similarly decode numeric
character references, and link destinations may contain percent-encoded
control bytes or direction controls that appear in tooltips or when inspected.
These surfaces are rejected under the same unsafe-control policy that already
governs raw questions and reports. The check covers both fields when building
a packet and when verifying an independently retained or coherently rehashed
standalone annotator bundle.

The check is **fail-closed**, not a sanitizer: original report/question bytes
must be preserved for provenance and any rejection recorded as a protocol
deviation. Literal examples inside Markdown code spans and genuinely escaped
entity text are not interpreted as active direction controls, and ordinary
multilingual prose, citation links, and formatting remain supported. This is
a pre-distribution display-integrity measure, **not** evidence of recovered
historical report authenticity, actual treatment blinding, real human ratings,
or validation of the frozen automated confirmatory findings.
