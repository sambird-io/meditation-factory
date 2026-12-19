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

Edit `morning.json` directly. Read the [manifest guide](editorial.md). For exact text use `new another-id "Intent" --script path.txt --seconds 300`. Verify names and pronunciation. Keep commands out of spoken text. If the brief is sensitive, use a neutral command-line description and edit the private JSON afterwards to avoid shell history.

Edit `workspace.json` for brand, editorial rules, named voices, beds, mastering, budget, allowed reviewer names and destinations. Missing keys use defaults. Unknown keys fail validation. Print the full configuration schema with `python -c 'from meditation_factory.workspace import Workspace; import json; print(json.dumps(Workspace.model_json_schema(), indent=2))'`.

- Choose `narration` and `ambience` by profile key. For natural woodland use a licensed file as shown in [mixing](audio.md). Built-in rain and surf are synthetic.
- Use `wpm` for timing prediction. Flexible pauses share remaining time after measuring speech and deducting fixed gaps. The weights are `sentence_s` for short cues under eight words, `paragraph_s` for the final gap, and `reflective_s` otherwise. Only an explicit segment `pause_s` is an absolute duration. Long targets with sparse text can create long rests. Read the estimate.
- To shape the practice, give a flexible segment a positive `pause_weight` up to 120. It replaces its default weight. If two flexible gaps have weights 2 and 5 they divide the available silence in that ratio. Use either a weight or a fixed `pause_s` per segment. Check the measured gaps in [the audio guide](audio.md#listening-across-a-pause).
- Choose `tolerance_s` to allow small timing deviations. If using entirely fixed pauses, make sure both the predicted and actual speech can fit. Leave a flexible gap to absorb variations.
- Use `reviewers` to restrict names or leave empty for any named operator. Set `separate_approver` to require a different person from both editor and listener. Names are attestations on a trusted local machine.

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

## First licensed reference

1. Copy `examples/demo/a-gentle-start.json` into a private workspace. Review the script, rights and safety first. Audition an authorised British voice. Check service retention, rate, terms and availability of PCM. Agree a budget before proceeding.
2. In the workspace replace `voices.default` with the profile below. Fill in the actual rights record. Set private environment variables `ELEVENLABS_VOICE_ID` and `ELEVENLABS_API_KEY` using a secret manager. The CLI never reads .env. The key is needed only for uncached generation.

```json
{
  "provider": "elevenlabs",
  "model": "eleven_multilingual_v2",
  "rights": "",
  "usd_per_k": "0.08",
  "speed": 0.9,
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

4. Record an actual listening assessment using the rubric below. Confirm pronunciation, pace, ambience and rights before signing off. Archive the approved reference and review notes. Compare later releases to it at matched volume before scaling production.

Speed affects the API. Warmth, breath, intonation, opening, closing and free-text direction are human notes. Pronunciation replacements are literal, case-sensitive whole words or phrases sent to synthesis. Verify the spoken result against the original transcript.

## Listening and release

Rate each dimension 1–5, noting a timestamp for any problem. Use 1 for intrusive or unsafe, 3 for usable with changes and 5 for ready to release. Check naturalness and breath, emotional connection, pace, authenticity, relaxation, pronunciation and intelligibility, ambience balance, technical finish and audience suitability. Listen on headphones and a phone. Resolve substantive concerns before approval. Record who reviewed and the actual findings.

```sh
meditate -w "$studio" listen morning --by "Listener" --notes "${LISTENING_NOTES:?notes required}"
meditate -w "$studio" approve morning --by "Publisher"
meditate -w "$studio" publish morning --sandbox
```

Sandbox export tests the file contract for mocks. For an approved licensed release run `publish a-gentle-start` without that flag after its own listening review and approval. Only offer the live catalogue to consumers. To withdraw a version, use `retire a-gentle-start` while its manifest and settings are current. Retirement removes the listing. Revoke any CDN or direct file access separately. Increment the manifest version before a replacement. Reopen older revisions using their saved inputs and original environment.

## Recovery

A failed command returns JSON on stderr and exit 2. Fix the cause before retrying. Run `render` again without a redo flag after interruption. Valid completed clips are reused. A pending request might have been billed. Reconcile with the provider before retrying. All attempted reservations remain counted, even on failure. Use `authorize` again only after approving any increase. Editing workspace settings creates a new revision. Archive the entire workspace including hidden state before migration. Never remove the ledger to bypass a limit.
