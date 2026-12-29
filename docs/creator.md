# Creator operating guide

## Prepare the workspace

Install from the [quick start](../README.md). For a durable workspace use an empty directory outside the checkout, with access limited to the production team.

```sh
studio="$HOME/Documents/my-private-studio"
meditate -w "$studio" init
meditate -w "$studio" new morning "A ten-minute morning practice for an overwhelming day"
meditate -w "$studio" show morning
meditate -w "$studio" estimate morning
```

Use [a guided score](guided.md) for explicit actions and minimum, preferred and maximum time after each thought. Run `meditate -w "$studio" plan morning` for the script and estimated timing before preparing or generating audio.

Edit `morning.json` directly. Read the [manifest guide](editorial.md). For exact text use `new another-id "Intent" --script path.txt --seconds 300`. Verify names and pronunciation. Keep commands out of spoken text. If the brief is sensitive, use a neutral command-line description and edit the private JSON afterwards to avoid shell history.

Edit `workspace.json` for brand, editorial rules, named voices, beds, mastering, budget, allowed reviewer names and destinations. Missing keys use defaults. Unknown keys fail validation. Use `meditate schema workspace`, `meditate schema manifest` and `meditate schema catalogue` for the structural contracts. Run `plan ID` for cross-field and editorial checks.

- Choose `narration` and `ambience` by profile key. For natural woodland use a licensed file as shown in [mixing](audio.md). Built-in rain and surf are synthetic.
- Use `wpm` for timing prediction. In target mode flexible pauses share remaining time after measuring speech and deducting fixed gaps. The weights are `sentence_s` for short cues under eight words, `paragraph_s` for the final gap, and `reflective_s` otherwise. Only an explicit segment `pause_s` is an absolute duration. Long targets with sparse text can create long rests. Read the estimate.
- To shape the practice, give a flexible segment a positive `pause_weight` up to 120. It replaces its default weight. In target mode, if two flexible gaps have weights 2 and 5 they divide the available silence in that ratio. Use either a weight or a fixed `pause_s` per segment. Check the measured gaps in [the audio guide](audio.md#listening-across-a-pause).
- Choose `tolerance_s` to allow small timing deviations. In target mode, if using entirely fixed pauses, make sure both the predicted and actual speech can fit. Leave a flexible gap to absorb variations.
- Use `reviewers` to restrict names or leave empty for any named operator. Real recordings always require different people as editor, listener and approver. Both the initial script editor and the person clearing the final wording must be independent of the listener and the approver. One editor can do both editorial checks. The optional `separate_approver` switch extends separation of the approver to mock exercises. Names are local attestations. They provide no identity authentication.

## Optional speech context

Set `neighbour_context` to `true` on the voice profile to include up to 240 characters from each adjoining passage after pronunciation substitutions. The direct ElevenLabs adapter sends those excerpts separately from the words to speak. Directions remain private. Confirm that these extra words may go to the provider. The default is off. This setting does not control external studio tools.

With context enabled a text change may invalidate up to three takes. The estimate and ledger conservatively count the extra characters. Check the new estimate before authorising. Changes to pauses alone reuse unchanged speech. New configuration fields change the input snapshot, so retain prior workspaces and the original engine for older reviews.

## Produce and listen

Perform these steps separately. Run review only after editing and checking the full script and metadata. The example assumes the free mock.

```sh
meditate -w "$studio" review morning --by "Editor"
meditate -w "$studio" authorize morning --max-usd 0
meditate -w "$studio" render morning
meditate -w "$studio" preview morning --segment s01
meditate -w "$studio" preview morning
meditate -w "$studio" qa morning
meditate -w "$studio" cost morning
meditate -w "$studio" list
```

The `qa` output includes `transitions`. For each `listen_for` cue, start playback in the preceding sentence and listen through the pause. Open the returned paths in an audio player. Check the first and last phrase, every join and the full running order. With the default profile, editing one passage invalidates just that take. Recheck the new revision with review and authorize. To request a different performance of unchanged words use `render morning --redo s01` before final approval. A mock replay produces the same sound. Changing only a bed reuses the original cached narration. Explicit retakes are pinned to the current revision. Preserve their source IDs if moving to another revision.

For a batch, append IDs to `estimate`, `review`, `authorize` or `render`. A cap applies **per ID and version**. Run sequentially in a single workspace. A command error stops the batch. Technical failures yield exit 1 and allow other renders to finish. Use `list` to inspect progress. Never bulk-approve final audio.

## Production status

Run `meditate -w "$studio" status morning` for a short result. The lifecycle reflects the selected input revision. A different script, profile or tool version can open a new draft. `list` shows the saved journals. `qa` checks the full file set, audit and current approvals. A render and its technical checks run in the same command.

| Lifecycle | Evidence and next action |
| --- | --- |
| `draft` | Check the script, public fields, voice rights and plan before `review`. |
| `validated` | The script was reviewed. Check `stage` to see whether generation was authorised. Estimate and approve any cumulative cap before rendering. |
| `narration_ready` | Takes are available but the mix has yet to finish. Check timing with `inspect` and resume `render`. |
| `qa_failed` | A mix exists and failed at least one technical check. Read `issues`. Fix the cause and repeat QA. |
| `qa_passed` | The rendered media passed technical checks. Run the complete transcription audit for real speech. |
| `awaiting_human_review` | The worksheet and audio are ready. An independent listener must resolve every word and cue and complete the rubric. |
| `human_reviewed` | Prepare a fresh `clearance` form. Require the evidence and separate approval before release. |
| `approved` | Current review and permissions passed. Obtain release authority before `publish`. |
| `published` | The local catalogue includes this build. Revalidate it and synchronise only with authorised destinations. |
| `retiring` or `retired` | Resume an interrupted withdrawal or keep the archived files for audit. |

Authorising a retake returns a passed job to `validated`. The previous build remains available for inspection until the replacement passes preflight and starts. A failed preflight leaves the selected takes and build intact.

The timing exercise uses `sandbox_human_reviewed`, `sandbox_approved` and `sandbox_exported`. Look at `mock` and `release_approved` as well. Original `quality.json` records the result at render time. A fresh `qa` command can withhold approval for changed evidence, new findings, an expired permission or a broken catalogue. Treat any nonzero exit as a stop for that gate.

## Reading the spend report

`estimate` reports missing characters, `estimated_usd` for one attempt and `with_retries_usd` for the configured maximum. Check `cost ID` before raising a cap. Each attempted request is reserved **before** the provider call. An HTTP failure, a timeout, an interrupted write or an unconfirmed bill can leave a pending reservation. A reservation is a limit on planned spend. Actual provider billing must be reconciled separately.

- `job_reserved_usd` and `month_reserved_usd` sum reservations. Exposure uses the higher of the reservation and any reported USD charge per attempt. A discount never silently unlocks budget. The month is UTC.
- `reserved_usd_per_minute` divides the cumulative job reservations by `duration_s` in minutes. The live ledger uses `duration_basis: target` so that an operator without the voice credentials or a finished render can still reconcile a job. The build’s `costs.json` uses `duration_basis: rendered`. These figures can differ considerably for natural timing.
- `reported_usd` can be null. The ElevenLabs adapter preserves available request IDs and character costs in private usage records. It assigns no invoice value to those headers. `cost` needs the manifest and workspace but no speech credentials.
- An exact cached or free render can use a zero cap even when historical spending exceeds a reduced ceiling. Any new paid request needs room under all three limits. An explicit retake is new work. Use `estimate ID --redo SEGMENT`, `authorize ID --redo SEGMENT --max-usd AMOUNT` and `render ID --redo SEGMENT` after checking the price.
- A batch processes jobs sequentially. A stop does not undo earlier jobs. Check each journal and ledger, reconcile uncertain calls and resume only incomplete jobs. Never delete a reservation to create headroom.

## When a wash of sound follows the voice

Make a dry sample covering the previous passage and the return. Compare the same section with the bed. In `quality.json`, use `hiss_probes` to see how each short interval changed. The [audio guide](audio.md#hiss-at-the-start-and-end-of-speech) explains the units, limits and controls.

1. Keep the original. Start with `hiss_reduction_db` at zero. Check the quiet part of the take before the first word, after the last word and inside the sentence. A clean middle of a long rest can disguise a noisy entrance.
2. If the sound follows the voice, compare a treated sample at the same playback level. Increase the reduction only as needed. Check quiet word endings, breaths, unvoiced consonants and the first syllable after a long gap. If the voice loses detail, back off or replace the source. If the bed is responsible, edit the bed instead.
3. Confirm the result in the full WAV and MP3. A threshold intended for a very sparse arrangement can reject an intentional continuous bed. Choose a limit for the arrangement before the comparison. Keep unmeasured edges on the listening list.
4. Repeat the complete audit and listening review. A technical pass cannot resolve a report from someone who still hears a problem.

## When the voice sounds far away

1. Make a [dry sample](#audition-a-few-passages-before-a-full-render) with both voice controls at zero. Include a breath, a soft ending and a return from silence. Compare the unprocessed take at a similar playback level. If the impression appears only with the bed, adjust its balance or placement first.
2. Keep the same take, pauses and noise settings. Try [each voice control](audio.md#bringing-a-distant-voice-closer) separately. Listen for warmth on vowels and for a natural end to quiet words. If the narrator sounds thin, breathless or cut off, reduce the treatment.
3. Alternate the original and preferred versions at matched loudness. Check the full mix on the intended device. Reject a change that draws attention to the processing. Record a human decision for each passage and repeat the full review before release.

## Review a return from silence

1. Include the previous passage in a local sample. Check `pacing.passages` for the measured pause, incoming pace and `listen_for` notes. The first passage in an excerpt has no preceding audio.
2. After a complete render, run `audit`. In the worksheet choose the return cue. Replay starts up to two seconds before the previous phrase ends. Listen through the entire gap and the following sentence. Does the guide sound as close and as patient as before?
3. Compare with the dry voice. If words run together, try a different connected reading. If a phrase needs room, use a hold in an existing quiet interval and compare both versions at matched volume. A longer pause elsewhere can make a rate look better while leaving the same hurried words.
4. After any edit, rebuild and audit the complete MP3. Check every word and cue. Leave distracting or uncertain delivery unresolved until a listener verifies the correction.

`qa` verifies the files even when the technical gate failed. The legacy `passed` field describes the render only. Use `technical_passed`, `audited`, `human_review_required` and `release_approved` to distinguish the stages. After an audit, `pending_listening_decisions` counts **all** words and cues until a complete assessment is accepted. Flag counts remain visible for comparison.

Run `meditate -w "$studio" qa morning --require-approval` before a release handoff. Exit 0 means current approval, 1 means the check failed and 2 means an error such as stale evidence or a checksum mismatch. Mock or sandbox output cannot satisfy this check. Publication still verifies rights and package integrity separately.

## First licensed reference

1. Copy `examples/demo/a-gentle-start.json` into a private workspace. Review the script, rights and safety first. Audition an authorised British voice. Check service retention, rate, terms and availability of PCM. Agree a budget before proceeding.
2. In the workspace replace `voices.default` with the profile below. Fill in the actual rights record. Leave `commercial_use` false for private auditions. Set it to true only after checking the commercial terms, plan, voice and intended distribution in a new production revision. Set private environment variables `ELEVENLABS_VOICE_ID` and `ELEVENLABS_API_KEY` using a secret manager. The CLI never reads .env. The key is needed only for uncached generation.

```json
{
  "provider": "elevenlabs",
  "model": "eleven_multilingual_v2",
  "rights": "",
  "usd_per_k": "0.08",
  "speed": 1.0,
  "stability": 0.6,
  "similarity": 0.75,
  "style": 0,
  "wpm": 105,
  "pronunciation": {}
}
```

3. Set `budget.job_usd` and `budget.month_usd` to approved ceilings. Keep `retries` at zero initially. Include any premium in the rate. Configure a vendor-side limit too. Run the following one step at a time, setting `APPROVED_USD` only to the agreed per-job cap.

```sh
meditate -w "$studio" estimate a-gentle-start
meditate -w "$studio" review a-gentle-start --by "Editor"
meditate -w "$studio" authorize a-gentle-start --max-usd "${APPROVED_USD:?budget required}"
meditate -w "$studio" render a-gentle-start
meditate -w "$studio" cost a-gentle-start
meditate -w "$studio" qa a-gentle-start
meditate -w "$studio" preview a-gentle-start
```

4. Complete the [word audit](#audit-the-finished-mix) and record an actual listening assessment using the rubric below. Confirm pronunciation, pace, ambience and rights before signing off. Archive the approved reference and review notes. Compare later releases to it at matched volume before scaling production.

Speed affects the API. Warmth, breath, intonation, opening, closing and free-text direction are human notes. Pronunciation replacements match whole words or phrases without regard to case. The longest match wins. The engine applies each replacement once and sends the resulting text to synthesis. Verify the spoken result against the original transcript.

## Listening and release

For every recorded or synthesised session go straight to [audit the finished mix](#audit-the-finished-mix). The assessment and clearance must match the current build. Listen on headphones and a phone, including the gaps before returns. Record timestamps for uncertainty, ask for a repair and repeat the review on the revised mix. A text note by itself cannot qualify a real recording.

### Mock exercise only

Use the following three commands only with the free timing tones from the example. They exercise the sandbox catalogue contract. They provide no evidence about a voice, a listener or a publishable recording.

```sh
meditate -w "$studio" listen morning --by "Listener" --notes "${LISTENING_NOTES:?notes required}"
meditate -w "$studio" approve morning --by "Publisher"
meditate -w "$studio" publish morning --sandbox
```

### Authorised distribution and withdrawal

Only after the real session passes [all release checks](#audit-the-finished-mix) and the owner has authorised distribution, use `publish a-gentle-start` for that licensed session. Only offer the live catalogue to consumers. To withdraw a version, use `retire a-gentle-start` while its manifest and settings are current. If the original manifest, voice settings or credentials are unavailable, use `meditate -w "$studio" retire a-gentle-start --version 1` with the correct live version. This path uses the local catalogue and private receipt. Retirement removes the listing and preserves the immutable files. Revoke any CDN or direct file access separately. Increment the manifest version before a replacement. Reopen older revisions using their saved inputs and original environment.

## Recovery

Retain a backup of the complete private tree and the original executable before switching engine versions. A new engine opens a distinct revision. Restore the original environment to administer old approvals. Rebuild older catalogues in a separate studio and collect fresh evidence before migrating them. Copying an old approval or budget ledger into a fresh state is unsafe. Keep original charges accounted for when setting new caps.

When restoring a cache, keep the WAV with its original JSON receipt. V1 binds the pair to its key. A legacy receipt may lack this field. Recover the work using the earlier engine, or reimport a documented source as a recording. For fresh paid synthesis, use the explicit retake sequence above with new permission. Mixing revisions does not grant permission to generate again.

For an interrupted publication, repeat `publish` with the same revision and destination, or withdraw the version. An interrupted retirement can be resumed using the same command. A missing index after a prior export needs restoration from backup. Never replace a lost catalogue with an empty one.

A failed quality or approval check returns a report with exit 1. Operational errors return JSON on stderr and exit 2. Fix the cause before retrying. A malformed `state.json` needs its matching revision restored from a verified backup. Keep the damaged copy for investigation. Preserve the live usage ledger and reconcile any requests made since the backup. Run `render` again without a redo flag after interruption. Valid completed clips are reused. A corrupt or incomplete cached take blocks production. Recover the original matching WAV and receipt from backup or explicitly regenerate just the affected synthesised segment after checking costs. Preserve the broken pair for investigation. A pending request might have been billed. Reconcile with the provider before retrying. All attempted reservations remain counted, even on failure. Use `authorize` again only after approving any increase. Editing workspace settings creates a new revision. Archive the entire workspace including hidden state before migration. Never remove the ledger to bypass a limit.

## Choosing pace

For an initial British English audition use a short representative passage covering a question, a return after a pause and an ending. Try two or three authorised voices with identical copy and settings. Compare without music at matched loudness. Listen for an easy accent, natural vowels, a warm return, comfortable pace and an unobtrusive breath. Reject distracting speech before ordering more. A speed parameter is only a starting point.

Start around 85–105 spoken words per minute. `calibration_wpm` sets the two integer bounds for a script. The cue is advisory. `pacing.phrase_wpm` uses measured speech spans and removes authored rests and holds. `programme_wpm` includes the whole recording. Inspect faster individual passages even when the average is in range. Rephrase or replace them as needed. See [timing evidence](audio.md#timing-evidence).

For new briefs without a requested duration, the factory uses natural timing. A minute count in the brief, `--seconds` or an existing manifest without `timing` selects target timing. Override with `--timing natural --purpose morning`. The natural plan treats `target_s` as an estimate. It measures rests separately from speaking rate. See [purpose guides](audio.md#natural-timing). Start with a normal reading, compare a repeat and change one setting at a time before ordering the full script.

## Import a continuous performance

Select a voice profile with `provider` set to `recorded` and document its rights. The default disclosure is synthetic even for WAV imports. Set `human_performance` to true only for a documented human reading with permission. `commercial_use` is a separate declaration and defaults to false. Use a stable, distinct profile key per narrator. Keep a private receipt for any external spend. Importing existing audio makes no network calls and cannot account for costs charged outside the workspace. Prepare the recording before estimating or opening the job.

```sh
meditate -w "$studio" prepare morning --source reading.wav --windows cuts.json
meditate -w "$studio" inspect morning
meditate -w "$studio" estimate morning
```

Use mono audio at 16 kHz or above. For three paragraphs a cuts file might contain `[[12.1,13.0],[21.4,22.2]]`. Supply one ordered window per join, at least 0.2 seconds long, verified by ear. The factory searches for 80 ms of quiet and applies short edge fades. The editor must verify the correct sentence falls either side. For a single passage omit the windows. Use the normal editorial review, authorisation with zero additional spend and render steps. Changing a recording opens a fresh revision. Replace a single recorded passage with `prepare morning --source new-read.wav --segment s01`. Inspect the surrounding rhythm and audition connected passages. Use `--redo` only for synthesis.

## Audit the finished mix

All non-mock providers require a word audit. Use a compatible local Python environment for the optional `asr` extra, for example Python 3.12 with `python -m pip install '.[asr]'` from this checkout. Obtain an appropriate local faster-whisper model separately. Use a multilingual model for other languages. Check model terms and retain provenance. The recogniser receives the full MP3 without a script prompt.

```sh
meditate -w "$studio" audit morning --model /path/to/local-model
```

If using a separate ASR environment, run the standalone script in that environment. Set `FFMPEG` if needed. Use the exact MP3 from `preview`.

```sh
python src/meditation_factory/transcribe.py "$mp3" /path/to/local-model --language en-GB > evidence.json
meditate -w "$studio" audit morning --evidence evidence.json
```

An independent recogniser can supply the same JSON format. Include `audio_sha256`, a nonblank `recogniser` label and ordered `words` with `text`, `start` and `end` in seconds, and optional `confidence` from 0 to 1. Never fill the evidence from a prompt. A wrong file digest, non-finite numbers or impossible times block the audit.

An independent human listener opens the private HTML beside its MP3. Follow the entire practice at normal speed first. Record the playback equipment and whether you would choose it again, with a reason. Mark a time to revisit it. Use **Save progress** before closing and load that draft on the exact same sheet. For a difficult passage use the corrections view. Keep all downloads private.

Check each word against the performance in context and each cue against the experience of the practice. Explain every flagged word and every cue. Report any uncertainty and request repair. Each of the twelve diagnostic ratings must reach 4/5. The seven overall ratings also need specific evidence. Vocal realism and pacing each carry 20%, emotional presence and script each carry 15%, engineering, sound design and the complete experience each carry 10%. Each rating must reach 9/10 and the unrounded weighted result must reach 9.5/10. A positive, reasoned return decision, complete practice and independent human review are required. Save honest results even on a failed audition. No tool can supply those attestations.

For a real session with verified commercial rights, create a new blank clearance form for this build. Keep an original copy and give the completed copy a distinct name. The editorial and safeguarding reviewers document who checked what, when and where the actual evidence is held. A specialist should cover sensitive audiences. Confirm the scope, grant, fingerprint, verification date and validity of the script, narrator and exact takes, all layers, any artwork and the delivery. Use ISO dates such as `2026-12-01`, or `perpetual` for an expressly perpetual grant. Artwork fingerprints bind the published reference. Retain a hash of the actual artwork and use an immutable reference. Leave any uncertain permission unconfirmed.

Run the following steps separately. Supply real names and actual paths. The listener, editor and approver must be distinct. Keep approval on hold if the reviewer declined, critical concerns remain or a permission is missing.

```sh
meditate -w "$studio" clearance morning --out "$studio/morning-blank.json"
meditate -w "$studio" listen morning --by "$LISTENER" --notes "$LISTENING_NOTES" --assessment "$assessment"
meditate -w "$studio" approve morning --by "$APPROVER" --clearance "$studio/morning-checked.json"
meditate -w "$studio" qa morning --require-approval
meditate -w "$studio" history morning
```

The listener name must match the form. Only proceed after a real review. A new render requires a fresh audit and full listening pass. Running the audit again is allowed on a quality-checked, human-reviewed or approved build before publication. It clears the current listening and approval decisions. For a published release, start a new edition before changing the audio. The notes-only demo path is limited to mock tones in the sandbox.

## Correct a passage and retain the lesson

- Use `watch morning --by "Editor" --word open --notes "Check stress in the whole invitation"` with the usual workspace prefix. Append `--reject-segment light` to block a confirmed bad take. Use the actual segment ID. The finding follows this voice and language to future scripts. New relevant findings require fresh review before release or sync.
- For hosted speech, check `estimate morning --redo light` against the remaining cumulative cap before `render morning --redo light`. For recorded input use `prepare morning --source replacement.wav --segment light`, then review, authorise and render the new revision. Recheck both joins, every word and the full encoded session. A replacement with identical rejected audio still fails.
- A private profile may include `"watch_words": {"open":"Check the second syllable"}`. Confirm any pronunciation change on two sentences before adding a local `pronunciation` alias. Aliases match whole words or phrases case-insensitively in one pass. Keep the editorial text intact. For compatible [ElevenLabs speech requests](https://elevenlabs.io/docs/api-reference/text-to-speech/convert), set `dictionaries` to up to three objects containing `pronunciation_dictionary_id` and `version_id`. Keep IDs private. A native dictionary change invalidates all prompts using it. Test support for the chosen model and rule type. Imported audio must already contain the correction.
- Use `history` to compare technical results, cost reservations, requests, changed waveforms, alignment and listening scores. Replacement rate counts different waveform hashes among same-voice, same-ID, same-text passages compared with the preceding build. First builds have no rate. Unavailable provider charges and listener scores stay null. Check `cost` for interrupted requests. Keep settings from successful approvals in private version control. See the [delivery record](lessons.md).

## Audition a few passages before a full render

For an authorised recording, keep a connected performance together where possible. Use `timing: "natural"` in the manifest. For each passage choose at most one of `pause_s`, `pause_weight` or `pause_for`. The last uses the selected purpose’s timing guide. A `link` uses half the cue time, `cue` leaves a short response, `practice` gives time to act, `listen` uses the longest rest and `finish` leaves closing space. The planner accounts for existing quiet at both edges. Keep explicit fixed gaps for timed instructions.

The example assumes three segments named s01, s02 and s03, a recorded profile and a single mono file. The example times must be replaced with real quiet windows found by listening. Two cut windows create three clips. The optional holds add time inside a clip without dividing it into separately levelled takes.

```sh
printf '%s\n' '[[7.1,7.6],[15.2,15.8]]' > cuts.json
printf '%s\n' '[[3.3,3.8,0.35],[10.1,10.6,0.5]]' > holds.json
meditate -w "$studio" prepare session --source performance.wav --windows cuts.json --holds holds.json --lead-in 0.7
meditate -w "$studio" sample session --first s01 --last s02 --dry
meditate -w "$studio" sample session --first s01 --last s02
```

Use original file seconds throughout. Each hold gives the start and end of a quiet search interval followed by 0.05 to 1.5 seconds to insert. Order both lists and avoid overlaps. The interval must be at least 200 ms. Longer opportunities to practise deserve a separate passage. The optional lead-in adds up to two seconds before the first clip. Each source edit requires checking both sides by ear.

The two samples apply the same voice treatment. The dry sample mutes ambience. Compare treatment settings by changing one value and sampling again. Listen at matched loudness, compare the joins, and allow time to carry out the instruction. A sample has its own mastering gain and fades. Continuous layers restart locally and only placements anchored to the selected passages are included. Widen the selection if an event extends beyond its bounds.

Samples use existing recorded files only. No speech request, cost reservation, state transition or publication is possible through this command. Output lives in the private samples folder. After choosing a version, use the normal script review, authorisation, full render, fresh audit and human review. See the [noise report](audio.md#how-to-read-the-noise-report) before accepting a technical pass.

## Compare with a reference practice

Pick a voice-led recording you have permission to analyse. Run the [local comparison](audio.md#checking-voice-consistency) on the full files. At the same perceived volume, alternate an opening, a question, a return after silence and a closing thought. Compare the original, the dry revision and the delivery MP3. Cover the labels if possible. Check the whole experience afterwards.

Listen on headphones and the intended phone speaker. Ask whether you can follow the invitation without adjusting volume, whether the person feels equally close on each return and whether you would choose to listen again. Log any distracting word or shift with a time and a reason. Keep an expressive change when it serves the instruction. If the issue is in the performance, review the original take before increasing compression.

## Cross-check the transcript

```sh
meditate -w "$studio" audit session --evidence primary.json --cross-check alternate.json
```

Use full-file evidence for the exact same delivery MP3. Repeat `--cross-check` for another pass. Different models and silence settings can produce different errors. The primary evidence supplies the timestamps and match count. Other passes add flags for changed or missing words and replay cues for possible extras. None can dismiss a concern from another pass. Listen across the word and both sides of the pause. Include a reason for every flagged word and cue. Repeating the audit replaces its evidence and clears listening and approval, so supply the complete set together. The previous evidence and state are archived under `review-history/<build>/<change>` in the revision directory. Keep an independent backup of the original workspace, including hidden files, and save any unsubmitted listening drafts separately.
