# Historical delivery plan

These checkpoints record earlier decisions and results. Use [delivery status](DELIVERY_STATUS.md) for V1, [acceptance criteria](ACCEPTANCE_CRITERIA.md) for the current gates and the [creator guide](creator.md) for operating instructions.

Use a single installable Python CLI. Keep narrative, direction and mix decisions in validated JSON. Start with a local draft, timing mock and deterministic mix, take the same contract through a metered speech adapter, then verify the boundary between private work and public packages.

1. Connect manifest, editorial checks, mock, measured pauses, render, QA, review and file export. Require an offline end-to-end test.
2. Exercise stems, layers, mastering, timing and QA with synthetic signals. Contract-test ElevenLabs with fake transport. Stop before any paid synthesis.
3. Exercise cache, interrupted renders, bounded retries and budget reservations. Batch sequentially to bound memory and exposure.
4. Prove revision isolation and catalogue integrity. Document consumer integration and provider seams.
5. Run the demo collection, tests, packaging, dependency and repository checks. Document operational limits and release gates.

## Design review

- Expression and pacing dominate quality. Preserve individual takes, avoid synthesised breath cues and use human comparison before committing to a voice. Objective meters cannot choose a narrator.
- Transparent text and JSON are cheap to maintain and review. A studio could simplify auditioning but would add a second control surface before listening tests identify friction.
- A single writer and local disk suit a solo operator producing hundreds of recordings sequentially. Remote workers and account-wide budgets need coordination outside this design.
- Distribution should be cheap and repeatable. Keep private inputs separate, publish a small allowlist, pin the engine and archive source takes. Keep hosted services out of the trusted path except for explicitly authorised speech.
- Reuse FFmpeg and validated schemas. Isolate vendor-specific controls. Ship no weights, licensed beds, credentials or generated recordings. Expert review remains necessary for specialist content.

## First engineering checkpoint · 19 December 2026

Local validation used macOS x86-64, Python 3.14.2 and a separately installed FFmpeg 9.0.2. All 55 tests passed, covering the real file pipeline with synthetic input, fake network responses, budget failure, retry exhaustion, interruption, cache reuse, altered inputs, selected regeneration, DSP faults, tamper checks, catalogue lifecycle and delivery. Ruff passed. A wheel was built. pip-audit found no known vulnerabilities in the resolved environment after upgrading tooling. Secret scanning is part of CI.

Five isolated mock renders totalled 16 minutes. All passed and exported through simulated review in a disposable test sandbox. The live catalogue stayed absent. All masters measured −16.0 LUFS. MP3s measured −16.4 to −16.5 LUFS. Timing differed from target by at most 0.00005 s. These results apply to test tones only. No real narration or creative sign-off took place. No paid calls were made.

## Narration continuity checkpoint

Added per-passage pause weights, optional neighbouring text for speech synthesis and a private transition report. See the [listening study](research.md#listening-study) and [review procedure](audio.md#listening-across-a-pause). Offline tests exercise equal-level pitch and tone changes, edge padding, unvoiced input, repeated rests, context and cache isolation. The direct provider transport uses a stub. Evaluate real contextual synthesis in a separately authorised trial before adopting it. Existing approval and export gates remain in force.

## Word review checkpoint · 20 December 2026

The [study record](lessons.md) covers the controlled speech trials and three professional references. Two private morning mixes went through recorded import, deliberate rests, mastering, independent transcription, contextual audit and negative approval tests. A replacement changed one of eight passages. Neither mix has verified human acceptance. No public recording or credentials are included.

## Prioritised roadmap

1. **Release gate.** Check GitHub Actions, confirm supplier rights, budget and data handling. Obtain a verified word-by-word listening review and rights decision for a candidate. Reconcile reported charges with billing. Keep the rest of the library on hold until then.
2. **Quality and reliability.** Calibrate noise and timing thresholds with authorised diverse speech. Measure missed and false word flags against independently labelled audio. Evaluate neighbourhood context, take selection across revisions and exact vendor usage reconciliation. Test recovery after network loss and disk exhaustion.
3. **Scale.** Benchmark 30-minute originals and 500-item workspaces, index the ledger if needed, freeze release dependencies, generate a software bill of materials and validate native Windows locking and codecs.
4. **Adoption.** Compare a local speech model and structured writer on the same review rubric. Consider a local listening and editing interface after observing creators. Defer hosted systems and billing.

Resume with the creator guide, test suite and the first outstanding gate. Record the tested commit, provider model, versioned private workspace, budget, licence evidence and review results outside this repository.

## Quiet-passage checkpoint

The recorded path now supports local excerpts, internal holds, purpose-specific rests, optional click and sibilance treatment and timed file events. Tests cover isolated impulses, protected consonants and breaths, active edges, stereo phase cancellation, source edits, rejected cuts, background limits, timing and sample isolation. A private paired audition exercised full reassembly, fresh word evidence and negative export checks. Human device review, calibration on more speakers and independent listener preference remain open. See [the listening record](lessons.md#20-december-2026--listening-in-the-gaps).

## Contextual review checkpoint

Regression fixtures now cover a rushed sentence hidden by a comfortable average, a misplaced word, quiet ticks near consonants, sample timing and the difference between a technical pass and current release approval. A private reassembly reused existing takes and checked the full delivery file and each passage separately. See [the comparison](lessons.md#21-december-2026--the-first-sentence-after-silence). Next, compare the return cues and click treatments across more speakers and playback devices. Keep human preference and release approval open until independently recorded.

## Speech transition noise checkpoint

A controlled replay reproduced a reported rise in noise inside the narration clips. Automated fixtures now cover bypass, exact holds, breaths and consonants, short gaps, stereo cancellation, the two finished files and a silent long rest beside a noisy take. The private trial reproduced the same master and MP3 on a second render. See [the listening record](lessons.md#21-december-2026--noise-that-follows-the-voice). Broader calibration and a human listening decision still remain.

## Voice distance checkpoint

The [voice comparison](audio.md#bringing-a-distant-voice-closer) separates tone and level changes from the reduction of fading sound. Tests cover bypass, decay, steady vowels, breath level, digital holds, invalid settings, failed processing and finished-file noise checks. The private trial reused all takes, compared dry and mixed versions and repeated the word checks on the full MP3 and individual passages. Next, collect a human preference at matched volume and compare more narrators before considering any change to the defaults.

## Finished speech checkpoint

A [six-recording comparison](lessons.md#comparing-finished-speech) exposed differences that whole-session loudness and word accuracy missed. The new checks cover both excessive swings and excessive levelling, changes following processing, gradual drift and stretches of three passages. Regression tests use synthetic signals and verify that an additional transcript cannot silently clear an apparent error. The remaining release work is independent listening at matched levels on real playback devices, followed by a decision on the appropriate catalogue playback level. Test more voices and arrangements before generalising the provisional limits.

## Guided practice checkpoint

A private five-session study exercised seven-stage scoring, local recording preparation, selective pickups, six kinds of bounded action, voice-only and placed nature sounds, full-length two-model review and offline listening. Five clean local builds reproduced each final WAV, MP3, transcript and technical report from preserved takes with no speech purchases. The timing and delivery evidence belongs to that environment. It establishes no general production approval.

Next, collect independent human practice and playback results on licensed recordings. Prioritise a continuous human control against the same words, blinded comparisons of returning phrases, commercial evidence for every asset, and calibration of loudness and source checks across speakers and devices. Leave all material in private review until safeguarding, rights, quality and release approval are complete.
