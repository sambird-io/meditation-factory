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

## Post-V1

Native Windows locking, distributed writers, account-wide ledger integration, catalogue scale benchmarks and wider multi-speaker calibration remain outside V1. Retain the [historical record](plan.md) for prior observations.
