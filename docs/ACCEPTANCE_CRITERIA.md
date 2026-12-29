# V1 acceptance

These checks were fixed before the V1 corrections. Use [delivery status](DELIVERY_STATUS.md) for results. A blocked external check cannot be recorded as a pass.

| Priority | Test | Pass condition |
| --- | --- | --- |
| P0 | A1 · R1 | Supplied examples validate offline. Missing metadata, duplicate IDs or copy, unsafe aliases, impossible timing, invalid profiles and broken sources fail with useful errors before generation. |
| P0 | A2 · R2 | Zero and insufficient budgets make no paid requests. Every attempt including retry is reserved first. Invalid rates, credentials or ledger rows fail closed. Neither provider usage nor a failed retry can reduce reservations. The job ledger remains readable without voice credentials. |
| P0 | A3 · R2–3 | A fake transport exercises request settings, PCM, errors, truncation and timeouts without leaking credentials. A failed batch resumes from verified takes. A selected redo changes one take. Mismatched cache entries block reuse and silent repurchase. A failed preflight preserves the previous build. |
| P0 | A4 · R6 | Actual recordings require complete independent evidence and human assessment, current QA, distinct roles and valid, build-specific permissions. Negative tests cover stale decisions, changed inputs, rejection, unsigned forms and interrupted writes. Mocks never obtain live approval. |
| P0 | A5 · R7 | A synthetic test double can export and sync a permitted package. Only reviewed public metadata and checksummed assets transfer. A duplicate, changed file or unapproved entry stops delivery before any transfer. Withdrawal works after a concern. Identical re-export is safe. |
| P1 | A6 · R4–5 | Test tones exercise independent stems, fades, silence, clipping, level and duration gates. Verify the inserted gap in frames and each bounded rest to the documented audible-edge tolerance. Detect missing, repeated or corrupt material. Reopen and meter both final encodings. |
| P1 | A7 · R3, R8 | Repeat renders with fixed inputs produce the same WAV master, MP3 and transcript. Report phrase rate independently of programme rate and surface unusual pacing for listening. Keep intentional pauses separate from the rate calculation. |
| P1 | A8 · R1, R9 | A clean wheel installs and the documented CLI reaches a sandbox export in a fresh workspace. Full tests, lint, formatting, dependency checks and secret scan pass. Verify CI for the delivered code. |
| P1 | A9 · R5, R8–9 | Compare a small controlled set of auditions. Deliver five different original private practices, with different timings. Each has a structured source, technical and cost record, approved or pending status, and a playable listening file when permitted. Run local alignment where feasible. |
| Conditional | A10 · R2, R8 | Under an explicit allowance, make a minimal live synthesis, check returned audio, cache and usage against the account. Otherwise give a costed, reproducible validation procedure. |
| Human | A11 · R6–9 | Human listening, script and safeguarding decisions, commercial evidence and explicit release authority remain separate for each real production. A private review pack is allowed to have zero approvals. |

P0 protects people, content and spend. P1 is mandatory for technical completion. Future platform work and optional enhancements belong outside this list.
