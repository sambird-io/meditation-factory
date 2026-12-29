# Meditation Factory

A local, provider-independent production engine for guided meditation. Start with a brief or your own paragraphs. Edit the script, choose a voice and sound bed, estimate costs, render separate tracks and review the finished recording before exporting a catalogue.

**V1 · Python 3.11+ · macOS and Linux.** Use timing tones to learn the workflow at zero cost. Import authorised recordings for real speech or configure a licensed ElevenLabs voice. The hosted adapter has offline transport tests. Live account verification is conditional on credentials, rights and an approved budget.

[Delivery evidence](docs/DELIVERY_STATUS.md) · [V1 requirements](docs/REQUIREMENTS.md) · [Acceptance checks](docs/ACCEPTANCE_CRITERIA.md) · [Decisions](docs/DECISIONS.md)

[![Architecture showing the private workspace, optional voice provider, review gates and approved catalogue](docs/architecture.svg)](docs/ARCHITECTURE.md)

For recorded speech and full-length stereo layers, see [voice editing and soundscapes](docs/production-audio.md) and the [versioned example](examples/production-profile.json). The example uses local fixtures and has no paid provider.

## Try a morning practice

Install Python 3.11+ and FFmpeg with libmp3lame. On macOS use `brew install python ffmpeg`. On a recent Ubuntu release use `sudo apt install python3 python3-venv ffmpeg libsndfile1`. Use WSL2 on Windows for now. FFmpeg needs `libmp3lame`, `alimiter` and `ebur128`. Set `FFMPEG` to an executable path to override discovery. Where a bundled binary is available, `python -m pip install '.[ffmpeg]'` can replace the installation step below. With that extra, the engine tries the bundled executable after PATH. Work from a clean checkout.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
python -m pip check
meditate --version
studio="$(mktemp -d)"
cp examples/demo/*.json "$studio/"
meditate -w "$studio" plan a-gentle-start
meditate -w "$studio" show a-gentle-start
meditate -w "$studio" estimate a-gentle-start
```

Read the script and directions. Once satisfied, use your own name for the review.

```sh
meditate -w "$studio" review a-gentle-start --by "Editor"
meditate -w "$studio" authorize a-gentle-start --max-usd 0
meditate -w "$studio" render a-gentle-start
meditate -w "$studio" qa a-gentle-start
meditate -w "$studio" status a-gentle-start
meditate -w "$studio" preview a-gentle-start
```

Open the returned MP3 path at low volume. Expect tones separated by deliberate pauses. This tests timing, metering and export. Use a durable directory outside the repository for real work.

**A technical pass still needs listening review.** For real recordings, `qa` verifies the build and shows the audit, pending decisions and current approval. Use `qa ID --require-approval` before handing off an approved recording. A mock never passes this check. See [how to review a return from silence](docs/creator.md#review-a-return-from-silence).

### Finish the offline exercise

These commands simulate the review of **timing tones only** in the disposable workspace above. They create a test catalogue. Never use these example attestations for a real recording.

```sh
meditate -w "$studio" listen a-gentle-start --by "Tester" --notes "Timing tones only"
meditate -w "$studio" approve a-gentle-start --by "Tester"
meditate -w "$studio" publish a-gentle-start --sandbox
meditate -w "$studio" status a-gentle-start
cat "$studio/sandbox/catalogue.json"
```

Expect `sandbox_exported`, `release_approved: false` and an item marked `test_only`. A plain `publish` fails for tones. To rerun the complete exercise, start in a new directory. For a batch, pass a space-separated list of new IDs to `estimate`, `review`, `authorize` and `render`. The cap applies separately to each ID and version.

### Inspect the contracts

```sh
meditate schema manifest
meditate schema workspace
meditate schema catalogue
```

Each prints one JSON Schema without opening a workspace. Use `plan` too. It checks editorial rules, references and timing that the structural schema alone cannot express. `estimate` adds cache and budget information. The CLI writes one JSON object per job. Exit 1 indicates a failed check and 2 indicates a command error. The [creator guide](docs/creator.md#production-status) explains what to do next.

## Give each invitation time

[Write a guided score](docs/guided.md) when the listener needs time to act. Keep words, private direction and each rest separate. Try the seven-stage example with the same demo workspace.

```sh
meditate -w "$studio" score one-sound --source examples/one-sound.score
meditate -w "$studio" plan one-sound
```

Before recording, check the plan for feasible timing, pronounced text and listener choices. After preparing recordings, use `inspect one-sound` to check the actual joins and practice intervals without making speech requests. A guided render honours the written bounds. If the target cannot fit, adjust the brief or recording.

A [real release](docs/creator.md#audit-the-finished-mix) needs an editor, an independent listener who followed the practice and a separate approver. Each of seven evidenced scores must reach 9 out of 10 and the weighted result must reach 9.5. Word and cue checks still apply. Commercial use defaults to off. Document safeguarding and permission for each asset before approval.

## Listen before rendering

With a prepared recording, [compare a few passages](docs/creator.md#audition-a-few-passages-before-a-full-render) with and without ambience. The [mixing guide](docs/audio.md#finding-the-source-of-static) explains how to trace noise, keep breaths intact and check the quiet parts of a finished file.

If you hear a rush as the narrator starts or stops, [check the quiet edges](docs/audio.md#hiss-at-the-start-and-end-of-speech). Every render measures short quiet intervals inside the narration and rechecks the same times in the bed, master and decoded MP3. Voice cleanup and a blocking noise limit are separate options.

If a voice still sounds distant with the bed muted, [compare a closer voice](docs/audio.md#bringing-a-distant-voice-closer). Two optional controls let you change the tone and reduce the sound that lingers after a syllable. Both default to zero.

## Compare finished speech

Use `meditate benchmark reference.wav mobile.mp3` with local files you have permission to analyse. It reports how much the level changes within speech alongside integrated loudness and peak. See the [six reference recordings](docs/lessons.md#comparing-finished-speech) and [how to interpret the measurements](docs/audio.md#checking-voice-consistency). Optional compression, tone matching and a two-sided acceptance range are available for individual workspaces.

If two transcriptions disagree, [keep both on the worksheet](docs/creator.md#cross-check-the-transcript). A matching transcript cannot establish that the voice sounds natural.

## Make your own

```sh
meditate -w "$studio" new morning "A ten-minute morning practice for a busy day"
meditate -w "$studio" new shore "An afternoon reset" --script my-script.txt --seconds 300
```

Edit the resulting JSON in your preferred text editor. A blank line separates imported takes. The local writer uses original English templates or your own passages. It does not call a language model. The same review commands work on either input. Use a different slug for a new script if a file already exists.

- [Delivery lessons and benchmarks](docs/lessons.md) describes the listening trials, voice regressions and limits of the measurements.
- [Creator guide](docs/creator.md) covers mixing, budgets, recovery, listening, approval and export.
- [Writing and safety](docs/editorial.md) explains the editable format, review rules and evidence.
- [Audio guide](docs/audio.md) explains source preparation, licensing and technical measurements.
- [Provider research and cost model](docs/research.md) covers speech choices, storage and playback.
- [Architecture and integration](docs/ARCHITECTURE.md) describes private workspaces, providers and catalogue v1.
- [Delivery record and roadmap](docs/plan.md) preserves earlier development checkpoints. Current gates are in [delivery status](docs/DELIVERY_STATUS.md).
- [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [Changelog](CHANGELOG.md)

## Rights

The repository includes the [Apache License 2.0](LICENSE). No third-party recordings, voice profiles or weights ship here. Verify commercial, attribution and distribution rights independently for the text, narrator, ambient layers, artwork and generated output. An automated pass cannot establish listener safety, legal clearance or emotional quality.
