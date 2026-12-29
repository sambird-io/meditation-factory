# Delivery status

## Baseline · 29 December 2026

- The only remote branch was main at [85213f0](https://github.com/sambird-io/meditation-factory/commit/85213f0f219db309591ccae2570ddc678af4bd9a), version 0.7.0. No open PRs, open issues or release tags were found. [Its push CI](https://github.com/sambird-io/meditation-factory/actions/runs/50867477006) passed.
- Fresh Python 3.14.2 development installation on Intel macOS with FFmpeg 9.0.2. Main passed 184 tests, lint, formatting and pip check. The README morning exercise rendered 130.0114 seconds at −16.0 LUFS master and −16.4 LUFS MP3. The sandbox index was created and the live index remained absent.
- A separate uncommitted 0.8 source tree contained 38 changed paths. It matched the saved generic source, including the new files. The guided and review checkpoint passed 301 tests. The complete checkpoint passed 321 tests, lint and formatting. Its two-minute score rendered 120.000 seconds at −16.0 and −16.5 LUFS. These are timing tones. No live speech, human approval or provider spend occurred.
- Independent checks found missing cache-key binding, unsafe merging of usage into reservations, insufficient error redaction, partial transport acceptance, stale approval paths, private metadata escaping through catalogue extensions and an index write preceding state persistence. Technical passes did not guarantee correct publication.

## Frozen backlog

Work in this order. The [acceptance matrix](ACCEPTANCE_CRITERIA.md) defines the pass criteria.

1. A1–A3. Protect paid attempts, credentials, interrupted runs and cache identity.
2. A4–A5. Verify independent approval, delivery state, public metadata and provenance.
3. A6–A7. Verify measured pauses, repeatability, progress and calibration.
4. A8–A9. Exercise installation, CI and independent private listening materials.
5. A10–A11. Separate conditional live validation and human release decisions.

## Generation and cost controls

The first set of new offline regressions reproduced 29 failures in 32 cases. Following corrections and a second independent review, 179 focused tests passed across generation, workflow, continuity and word review. Coverage includes reserved and reported costs, failed audio with reported charges, invalid responses, a missing paid pair, swapped receipts, budget-rejected retakes and editing notes without new ElevenLabs requests. Transport was simulated.

## Approval and catalogue

The publication baseline failed 23 of 25 new regression cases. The corrected tree passed the 391-test suite, lint and formatting after restoring a missing annotation import caught on the first full run. Synthetic fixtures verified the exact public asset list, stale-object rejection, review and permissions checks, the earliest licence date, an interrupted index write, safe retry, withdrawal and transfer ordering. No real candidate was approved.

## Timing, calibration and lifecycle

All 11 initial regression tests failed before implementation. Independent review then reproduced five more failures, including a one-second internal hold that turned an approximately 120 wpm read into an apparent 89 wpm. The corrected engine passed 409 tests. It reopens the narration stem, checks every gap in frames, detects repeated samples, excludes preparation holds from measured speech, and preserves playback times. Review checks now bind decoded audio identity to the production manifest. Tests cover unreadable review history and withdrawal without a source manifest or provider credentials.

## Independent operator and release checks · 29 December 2026

A new operator copied only tracked source and current documentation and used a fresh environment. The README commands reached a sandbox catalogue. The transferred workspace reopened, the checksums matched, an identical export was safe, a changed transcript blocked delivery, and the ten-minute creator example could be retired. One prepared recording was replaced without changing the others. An interrupted fake metered request retained its reservation and resumed with the missing take.

The same review found that two different three-word prompts could have identical timing tones, a missing encoder on a cache hit could clear the selected build, a revised cap produced an undocumented lifecycle, and damaged journals could escape as raw exceptions. A natural-length job exposed different cost denominators. The operator rechecked these corrections independently. Two further tests show that an unsupported cap cannot be saved even for free speech.

### Frozen acceptance results

[Engine eb5521d](https://github.com/sambird-io/meditation-factory/commit/eb5521d8f1e11e8b4c8d0af122946bd9f248d1a2) passed [both CI jobs](https://github.com/sambird-io/meditation-factory/actions/runs/52546278330) on Linux with Python 3.11 and 3.14. Locally all 448 tests passed on Python 3.14.2. Ruff lint and formatting passed, as did pip check, the advisory scan of 44 third-party distributions and the tracked secret scan. The project itself is verified from source. The scan is a point-in-time check of known Python advisories. See [security and native dependencies](../SECURITY.md).

| Gate | Result | Evidence |
| --- | --- | --- |
| A1 | Pass | Six example jobs validated. Negative script, schema, score, pronunciation, profile and placement cases are covered by automated tests. |
| A2 | Pass | Zero, insufficient and malformed limits, retries, unconfirmed calls, overspend, ledger corruption and reconciliation without credentials are covered by `test_generation.py` and `test_pipeline.py`. |
| A3 | Pass | Simulated PCM responses, errors, interruption, cache edits, single retakes, missing codecs and rejected requests were exercised. The standard renderer preflights even a free or cached job. |
| A4 | Pass for software | Independent listening and clearance, changed evidence, stale roles and interrupted writes have positive and negative synthetic tests. No real approval was manufactured. |
| A5 | Pass | Package and catalogue tests include private field exclusion, changed bytes, conflicts, idempotence, interrupted publication, withdrawal and preflight of every item before sync. |
| A6 | Pass | Both encodings were decoded. Synthetic corruptions and shifted joins failed. Each fresh example run verified 48 programmed gaps independently of the duration check. |
| A7 | Pass | Six jobs rendered twice from a clean wheel in separate directories, 1,030.0115 s per pass. All 18 pairs of delivery files (WAV master, MP3 and transcript) matched byte for byte with pinned inputs. Calibration and internal hold tests also passed. |
| A8 | Pass | Clean wheel with the optional bundled FFmpeg 9.0.2, fresh source install by an independent operator, Linux CI, dependency and repository checks. All new public blobs and the wheel were checked against the private source lines and asset identifiers. |
| A9 | Pass for review readiness | Three controlled voice trials and five separate private practices. 26 minutes, 67 passages, full-length dual offline transcription, technical, cost and review records. The primary alignment matched 967 of 972 words. The worksheets retain disagreements for human attention. No private media is part of this checkout. |
| A10 | Conditional | No authorised live allowance. The live account, service response and invoice were not verified. A network-disabled rehearsal exercised the exact adapter and cache. For a 100-character Multilingual v2 sample, the [planning rate](research.md) gives $0.008 before premiums. See the [licensed reference procedure](creator.md#first-licensed-reference). |
| A11 | Pending by design | Zero of the five private drafts approved or published. The owner must commission independent listening and obtain effective editorial, safeguarding and usage permissions, then explicitly authorise release. |

V1 meets the technical gates under the stated offline condition. No open P0 or P1 implementation finding remains from these checks. The production and rights decisions remain with people.

## Post-V1

Native Windows locking, distributed writers, account-wide ledger integration, catalogue scale benchmarks and wider multi-speaker calibration remain outside V1. Retain the [historical record](plan.md) for prior observations.
