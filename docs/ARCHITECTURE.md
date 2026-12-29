# Architecture and private integration

## Production and publication

![Production flow from the private script through speech, mixing, technical checks and human approval to the application catalogue](architecture.svg)

Read the diagram from the brief at the top left. The two amber steps require a decision from the creator. The first limits generation spend. The second controls release. If a check fails, correct the affected input or take, render again and repeat the checks before approval.

The hosted path is optional. A change to the bed or pauses can reuse verified speech. The CLI retains the master and source tracks locally. Consumer apps play the approved MP3 without calling a speech provider.

## Decision record

**001 · Local, sequential Python CLI.** One writer takes a non-blocking POSIX file lock per workspace. Commands emit JSON lines. Pydantic validates contracts, NumPy and SciPy process samples, libsndfile handles files and FFmpeg masters and verifies both encodings. No server, queue or database is required. Measure real creator friction before adding a studio. Native Windows needs a lock implementation and codec validation.

**002 · Independent sources and immutable approvals.** A production is identified by slug, version and a SHA-256 of the validated script, workspace settings scoped to the chosen voice and bed, voice fingerprint, engine version and file-layer hashes. Edits open another draft. Reusing an exact snapshot reopens its prior state. The input includes profile names, model identifiers, briefing, prompt version, safety, asset licences and direction. Voice IDs stay in the environment. Preserve private records linking fingerprints to licences.

**003 · Authorise before spend.** Take keys bind provider identity, synthesis inputs and any explicit retake token. ElevenLabs binds the actual request body, including the pronounced text, model, voice settings, configured dictionary versions and requested neighbouring context. Local direction, pace estimates, the mix, rate card and pauses stay out of that request. A provider without a specialised cache contract uses the full line. Only uncached speech is estimated. For each paid attempt the engine checks the approved cumulative ID/version cap, workspace job ceiling and UTC calendar-month ceiling. It atomically records a pending reservation before the request. A successful return adds reported usage. There is no automatic refund for ambiguous failures. Bounded retries use a new reservation with exponential backoff. A crash after a remote call and before cache persistence can still cause a second charge. Reconcile first.

**004 · Technical and human gates.** Draft → script reviewed → approved for generation → generated → quality checked → human reviewed → approved → published → retired. A failed check blocks listening sign-off. Rerendering before approval clears the current build and requires another review. Approving requires successful QA and unchanged output hashes. Publishing verifies again and stages only the permitted assets. It persists a private proof and state before switching the catalogue index. Retry an interrupted publication against the same build. A repeated export is idempotent for an identical version. A conflict requires a new version. Retirement leaves old files intact for audit. Mock publications use a separate sandbox.

## Disk layout

| Location | Purpose |
| --- | --- |
| `workspace.json`, `<id>.json`, optional beds | Private versioned inputs. No secrets. |
| `.factory/usage/*.json` | One immutable reservation amount per attempt with pending or completed status. Shared across revisions. |
| `.factory/proofs/` | Private export receipts linking published items to current approvals. |
| `private/takes/` | Checksum-verified mono PCM cache and provider usage. |
| `private/<id>/v<n>/<revision>/` | Inputs, state, events and per-build stems, master, MP3, transcript, quality and cost reports. |
| `sandbox/` | Test catalogue, kept away from applications. |
| `published/` | Local approved packages and live index. |

Configure the private and published directory names through `storage` and `publication`. Keep them distinct. Use a trusted local filesystem. Never repurpose an old private directory as public. Back up the whole tree securely. The monthly ledger is local to one workspace and scans one JSON file per paid attempt. Use vendor limits across workspaces. Benchmark or index the ledger before large-scale concurrent deployment.

## Extension points

Use installed Python code in a private launcher. Configuration cannot dynamically import arbitrary code.

- Implement `scripts.DraftProvider` or supply a validated manifest. Use `scripts.ContentCheck` functions in `Production(checks=(review, your_check), ...)`. Include the standard review. Models with external spend need their own explicit pre-authorisation and accounting.
- Pass `providers={"custom": YourVoice}` to `Production`. A factory accepts `Profile` and returns a `Voice`. Provide a stable non-secret identity, pure USD estimate per line, preflight and mono WAV synthesis. An optional `cache_input(line)` must include every parameter that can affect the synthesised samples. Return non-secret usage only. Set `paid` truthfully, use `TransientError` only for retryable failures and version the identity when behaviour changes.
- Supply a licensed generator output as a file layer. For different processing inject an `engine.Renderer`. It accepts ordered speech and gaps, layer specs, mastering settings, output directory, workspace and title. If used, also accept `trims_db` and `arrival_s` as keywords. Preserve the master, MP3, stems and QA contract. Pin the launcher version and revise content when swapping custom code.
- Implement `delivery.Destination` for storage and publication. `sync` verifies live asset paths and hashes before calling `put`. Publish the catalogue last and keep previous assets available until consumers switch. An example using `Directory` is below. Call integrations under a single writer. Python entry points do not acquire the CLI lock for you.

## Private application recipe

Use a separate, access-controlled repository or directory. Install this engine at a tested immutable Git commit with `python -m pip install "git+https://github.com/sambird-io/meditation-factory.git@${ENGINE_COMMIT}"` after that commit is available. A locally built wheel also works. Lock resolved dependencies privately and record `ffmpeg -version`. Initialise the workspace with `meditate -w /path/to/private-studio init`. Keep brand, audience policies, custom passages, licensed beds, voice environment references and terms there. Use the [creator workflow](creator.md). Only the delivery directory should cross into the application.

```python
from pathlib import Path
from meditation_factory.workspace import Store
from meditation_factory.delivery import Directory, sync

sync(Store(Path("private-studio")), Directory(Path("app-assets")))
```

### Catalogue v1

Read UTF-8 `catalogue.json` as an object with integer `schema_version: 1` and `items`. Each item has `id`, positive integer `version`, `title`, `description`, `language`, `category`, `audience`, `tags`, `duration_s`, `safety`, nullable `artwork`, `accessibility` (transcript and synthetic voice flags), `status` and `assets`. Each asset has a relative path and lowercase SHA-256. The local export also includes per-version `item.json`. Optional artwork references need separate hosting. Multiple versions may coexist. Choose the highest published version per ID unless the client pins a release. Refresh the whole list to honour withdrawals.

The V1 writer adds four required fields. `meditate schema catalogue` prints the structural schema. Use a freshly verified live directory and reject unexpected, duplicate or malformed items before updating a client.

| Field | Meaning |
| --- | --- |
| `narrator` | Public `credit`, `language` and `kind` (human, synthetic or timing-tone). An imported recording can be synthetic. |
| `approval` | `approved` for published material. A sandbox item has `test_only`. |
| `licensing` | A public `notice`, ordered `attribution` list and `valid_through`. Live items use the earliest inclusive UTC date or `perpetual`. Test items carry no permission date. |
| `provenance` | `engine_version`, `build` and `source` (recording, synthesis or mock). |

This reader selects current versions from a trusted directory after a full sync. Production clients should use the same checks on refresh and stop playing withdrawn or expired releases.

```python
import hashlib
import json
from datetime import UTC, date, datetime
from pathlib import Path

root = Path("app-assets").resolve()
catalogue = json.loads((root / "catalogue.json").read_text(encoding="utf8"))
if catalogue["schema_version"] != 1:
    raise ValueError("Unsupported catalogue")
latest = {}
seen = set()
today = datetime.now(UTC).date()
for item in catalogue["items"]:
    key = item["id"], item["version"]
    if key in seen or item["status"] != "published" or item["approval"] != "approved":
        raise ValueError("Invalid live entry")
    seen.add(key)
    end = item["licensing"]["valid_through"]
    if end != "perpetual" and date.fromisoformat(end) < today:
        raise ValueError("Expired permission")
    if item["version"] > latest.get(item["id"], {}).get("version", 0):
        latest[item["id"]] = item
for item in latest.values():
    for name in ("mobile.mp3", "transcript.txt"):
        asset = item["assets"][name]
        path = (root / asset["path"]).resolve()
        if (
            not path.is_relative_to(root)
            or hashlib.sha256(path.read_bytes()).hexdigest() != asset["sha256"]
        ):
            raise ValueError("Invalid media")
        print(item["title"], name, path)
```

Use authenticated transport, access controls and a trusted deployment process. Checksums detect changed bytes. They cannot authenticate an untrusted catalogue.

## 0.2 review boundary

1. The editor chooses a purpose, time policy and voice. The recording adapter can divide an existing performance at editor-selected quiet windows. Text hashes pin each imported take to its original passage. The timing planner schedules silence independently from the spoken clips.
2. The renderer records track measurements, joins, acoustic interventions, source identifiers and costs privately. A technical pass only permits an audit. The offline recogniser or an independent evidence file supplies timed observations bound to the delivery MP3.
3. The audit aligns the original script, checks local speech features, folds in voice findings and writes a versioned sheet, an offline player and evidence. The human assessment must match the full sheet digest, including the build ID. Every reassembly needs a new assessment.
4. Listener, approver, exporter and delivery checks use trusted local records. New matching findings invalidate prior reviews. Rejected waveforms remain blocked. Local export writes a private receipt under `.factory/proofs`. Delivery checks that receipt, the reviewed build and current findings before copying. External copies already distributed still need manual withdrawal.
5. The private `recordings` directory holds imported sources and indexes. The `learning` directory holds content-addressed, per-voice and language findings. Each build has a `production.json` record. Keep the complete workspace together. Trust depends on filesystem access and reviewer honesty. Digests detect changes and do not authenticate an operator.

Old manifests retain target timing. The engine version changes the snapshot. Use the original environment for historic approved releases. New live sync requires the 0.2 approval receipt. Rebuild and reassess before migrating, using a new version for changed releases. The public catalogue schema stays at v1.

## 0.3 audio revisions

Prepared recordings retain source hashes, editor-selected windows, internal holds and lead-in metadata. The recording profile’s explicitly supplied model, speed and stability are distinguished from schema defaults. The history report leaves unknown imported settings empty and records the number of softened clicks and the highest measured mobile rest floor.

The local sample command uses the prepared clips and timing plan for an inclusive range. It writes a separate report, stems and encodings beneath private storage in `samples/<id>/v<n>/<revision>/<sample>/`. It cannot advance production state. The main renderer passes source, transition and rest cues through the existing build-bound word sheet. A configured background limit can fail the technical gate before review.

The new engine version opens a fresh revision for old inputs. Keep the original engine and workspace with an archived build. Reuse cached speech where the synthesis key matches, then rebuild and reassess. Never copy a listening assessment to a new mix. The workspace schema remains at 1 and the public catalogue is unchanged. Earlier clients cannot read new optional input fields.

## 0.4 review status and replay

The render and sample paths share a timing summary. Each passage gets its own measured onset, ending, incoming rest, rate and replay position. The audit adds sentence checks from the encoded file and puts the combined findings on the build-specific worksheet. Retain the recogniser's original times for investigation even when the player uses the expected passage for replay.

The render report describes the instant of rendering. `Production.qa()` checks the current build hashes, verifies any audit against the recording and current voice findings, and validates any real listening assessment. A new audit clears listening and approval. The CLI can require approval for a handoff without modifying state. The existing publication and sync checks still apply.

The engine version advances the input snapshot. Keep archived workspaces with their original engine. Matching speech cache entries remain reusable, but changed processing or timing needs a fresh render, transcript audit, listening assessment and approval. The workspace and public catalogue formats remain at v1.

## 0.5 short noise measurements

`hiss.prepare` finds quiet intervals on each levelled clip before optional reduction. This keeps the bypass and treatment comparable. `hiss.verify` maps the same frame offsets onto the assembled bed, master and decoded MP3. It runs in both the sample and full render paths. Long inserted rests still have a separate test. The audit includes ambiguous consonants and treatment decisions. Production history records the peak measured result, number of intervals and requested reduction.

The engine revision and new mastering fields change the snapshot. Defaults preserve the bypass waveform. Earlier workspaces can be opened without specifying the new controls. Keep older releases with their original tooling. Reuse matching speech, render a new build and repeat the listening review. The public catalogue stays at v1.

## 0.6 narration distance

The shared sample and render path calls `proximity.process` on each mono take after `hiss.prepare` and before assembling the narration and mixing the bed. The processor has no access to the background audio or adjacent takes. Both controls default to zero. The renderer checks each treated take, records the result in `takes[].source.proximity` and adds a listening cue. Final noise checks still use the original probe positions. Production history retains both settings.

The engine revision and mastering settings participate in the build snapshot. Older workspaces load with the controls disabled. Reuse matching speech, make a fresh build and repeat the audit, listening review and approval. Keep existing releases with their original tooling. The public catalogue stays at v1.

## 0.7 finished speech and audit evidence

The renderer keeps the bed reference stable. The optional balancing pass reads each take from the private float stem, computes a median from the eligible takes and writes back only the treated spans. Memory use follows individual takes and the compact frame measurements. It remeasures the treated take before checking transitions. Both samples and full builds decode the delivery files again and measure dynamics, local drift and level spread. The read-only `benchmark` command uses the same frame measurements and loudness meter on local files.

Build history includes the requested controls and decoded MP3 summary. Optional additional evidence goes into private `cross-checks.json`. Each pass must refer to the same MP3. Its digest as part of the evidence set is bound to the worksheet and checked before listening or approval. Reference recordings and this evidence stay out of public packages.

New controls default to bypass. The engine snapshot changes, so reuse matching cached speech and repeat rendering, audit and review. Strong differences in the finished files can now fail an existing spread limit. Preserve older releases with the tooling used for their approval. The public catalogue remains at v1.

## 0.8 guided sessions and private evidence

A [score](guided.md) compiles into the existing manifest. `plan` checks the script, pronounced text, bounds and configured layers before any voice request. `inspect` checks local performances at their measured rate and the resulting timeline. Both leave the production stage alone. Changes to an unrelated voice or bed leave the selected revision intact. A change to a selected recording, licensing declaration, action, mix, budget, or script will normally open a new revision. Only parameters that affect speech belong in take keys. A mix trim can reuse its recording. Incomplete cache pairs stop the job before a new charge.

Approval of real media requires a build-bound assessment and a separate clearance. The assessment uses the canonical sheet digest. Clearance binds the actual sheet file hash, rendered inputs, exact performance sources, script, layers, artwork reference when present, and delivery audio. Keep dated documents privately. Permission expiry, rejection, changed evidence or a new finding can invalidate an old handoff. The synthetic voice label defaults to true for all sources, including imported speech. A documented human reading through the recorded adapter can opt into human disclosure.

The review writer stages new evidence in the revision directory. On replacing an audit it first saves the previous state and superseded records in `review-history/<build>/<event>/`. The current state is replaced last. A normal write failure restores the originals. A killed job may leave an incomplete move. Stop the workspace, retain both directories and compare the current state and files against the last complete validated state. Restore only files matching their recorded SHA-256. If the evidence cannot be recovered, rebuild and re-audit in a new revision. Retain the original and the spend ledger. A repeated identical audit on an unsigned candidate is idempotent. Re-auditing a reviewed or approved recording always clears the current human decisions.

The catalogue remains at schema 1. Verify every private receipt, asset and permission before a transfer. Preserve older builds with the matching engine. Earlier approvals cannot be carried over by copying JSON. Rebuild and repeat the whole review before migrating. A local receipt records a decision. It cannot prove that someone listened, was independent or held the rights claimed.
