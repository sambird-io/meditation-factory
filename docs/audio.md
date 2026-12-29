# Mixing and listening

The mix starts with a mono narration track. Keep a sentence or a connected thought together so that its internal rhythm survives. Split at a genuine break, especially where a listener needs time to practise. Rerender two neighbouring clips together if the change in tone between them is obvious. Check for clipped consonants and repeated or synthetic breaths. There is no added breathing track.

## Choosing a bed

For a fully scored session, use [aligned stereo stems](production-audio.md). The relative levels, looping, ducking and automatic bed fades described next apply to ordinary sound beds. Printed stems preserve their own timing and fades with a separate gain for each file.

Define reusable profiles under `beds` in `workspace.json`, then select a profile by name in the manifest's `ambience` field. Here is a workspace fragment.

```json
{
  "beds": {
    "quiet": [],
    "shore": [{"kind":"surf", "level_db":-25, "seed":11}],
    "park": [
      {"kind":"file", "path":"beds/trees.wav", "license":"Own field recording, release log 15", "level_db":-27},
      {"kind":"rain", "level_db":-32, "duck_db":4}
    ]
  },
  "mastering": {
    "lufs":-16, "true_peak_db":-1, "tolerance_lu":1, "rate":48000,
    "bitrate_kbps":128, "fade_in_s":1, "fade_out_s":3,
    "max_gap_s":3, "max_spread_db":9, "min_voice_margin_db":14, "highpass_hz":55
  }
}
```

Use `quiet` when the environment or subject merits full silence. Rain and surf are original, seeded, filtered noise textures for timing and mix trials. They repeat around every 16 seconds. For a natural soundscape, audition a longer owned or licensed mono or stereo WAV. Prepare a clean loop with matching dynamics at both ends and no recognisable repeated events. Keep assets inside the private workspace. Loop transitions use an equal-power overlap of `crossfade_s` (default 0.8 s, capped at one third of source duration). Each loop begins after the overlap region. An asset with a sharp transition can still click or swell.

`level_db` sets each layer's RMS relative to the median active narration segment. Each layer dips by `duck_db` (default 6 dB) during narration, anticipating it by 400 ms and returning over one second. Short gaps keep the bed down. Fades apply to the bed. Leave a final pause for the soundscape to settle. Check headphones, phone speaker and mono fold-down, particularly the loudest bird call, wave or musical accent. Drop the bed a few dB before trying vocal compression.

Record creator, source URL, licence, evidence of acquisition and obligations in your private records. The `license` field requires a nonblank reference. Verification and any required attribution belong to the publisher. [Freesound](https://freesound.org/help/faq/) has varying asset licences, including non-commercial restrictions. [A Sound Effect's standard agreement](https://www.asoundeffect.com/license-agreement/) covers certain synchronised uses including voice productions and apps, with restrictions. Check each library, seat count and intended distribution before use. Keep raw stems and loops private. No vendor audio ships with this project.

## Timing evidence

`quality.json` contains two timing checks. Use both when diagnosing a short rest.

- `pause_checks` reopens the mono narration stem. It verifies the initial arrival, each resampled clip length, audible data, repeated identical spans and exact zeros in each inserted gap, including the ending. `expected_frames` and `actual_frames` must agree after rounding each requested gap to the nearest sample. A field recording can continue in a separate stem. This exact test applies to the narration stem alone.
- For a guided score, `pacing.rests` measures the time from the estimated end of one passage to the next onset or end of the piece. It includes quiet clip edges. `heard_s` must be within the written bounds with 80 ms allowance for two 40 ms activity windows. Soft sounds can move those boundaries. Check the listener's experience of time in the finished MP3.

`phrase_wpm` divides the script word count by total active phrase spans in minutes. It includes ordinary hesitation between words and subtracts known inserted holds inside prepared recordings. `programme_wpm` uses the full running time. `inserted_s` includes scheduled gaps and prepared holds. The initial arrival is separate. A reader with 100 words in 60 seconds of phrases and 60 seconds of space has a phrase rate of 100 wpm and a programme rate of 50 wpm.

`calibration_wpm` defaults to an initial English range of 85–105. The purpose guide can independently flag a pace or a long gap. Compare `pacing.passages` with the text and audition the returns at normal playback speed. Adjust sentence shape, performance and space before trying another render. A figure in range cannot establish whether a voice sounds at ease.

## Repeating a render

Pin the engine, dependencies, codec build, platform, source bytes and profile settings. Preserve the same cached performances. Compare `master.wav`, `mobile.mp3` and `transcript.txt` by SHA-256. The private floating-point working stems may carry a creation timestamp in a WAV `PEAK` chunk. For those, compare sample rate, channel count, frame count and decoded samples. Keep the original file hashes for tamper detection. Fresh build IDs, timestamps, ledger entries and review records deliberately differ. A fresh online synthesis is a new performance even with the same text.

## Listening across a pause

Use the private quality report as a cue sheet. `takes` follows script order. Each entry in `transitions` points to the incoming segment (counting from one). `at_s` approximates its first audible sound. `gap_s` includes quiet material at both clip edges as well as the programmed pause. The estimate uses 40 ms windows within 32 dB of the 95th percentile of nonzero frame power. Breath, room noise and soft consonants can affect the boundaries.

The following thresholds are starting points for listening, based on a single narrator throughout the session.

| Cue | What triggers it | What to check |
| --- | --- | --- |
| pitch | Median periodic pitch changes by at least 2.5 semitones | Does a new sentence sound like a different speaker? |
| tone | The 1.4–4 kHz share of energy below 4 kHz changes by at least 5 dB | Has the voice moved closer or become muffled? |
| level | Active levels after gain correction differ by at least 3 dB | Is the return startling or hard to hear? |
| repeated gap | Three or more gaps of at least four seconds fall within a 0.4 s range | Do these instructions call for equally long rests? |
| return | Measured gap reaches the purpose's practice pause, allowing 80 ms for frame boundaries | Does the first phrase come in too quickly or forcefully? |
| brisk passage or sentence | At least seven English words and over 110% of the purpose's upper pace guide | Are the words clear and connected, including the end of the thought? |

The last two cues come from `pacing.passages` and the full word audit. Sentence estimates include pauses inside the measured span. Passage rates subtract known preparation holds. Passage timing uses signal edges. For multi-sentence passages the audit also estimates individual rates from matching words, extending outer boundaries to include the measured onset or release. Treat recognition timing as approximate. Missing, displaced and unreliable boundaries require manual attention. The audit skips affected word measurements and adjacent gap estimates so that a misplaced word cannot turn speech into a breath alarm. Recheck the original in context.

Pitch uses normalised autocorrelation on strong frames in a 65–350 Hz search range. Insufficient periodic evidence gives a null reading. Whisper, unusual registers and harmonics can defeat this estimate. Different vowels and consonants can change the tone cue. These measures summarise whole takes and may miss a change within a passage. A cue never retunes audio, changes a pause or grants listening approval.

1. Listen to the adjoining narration takes without ambience, including the last words before the pause and the first words afterwards. Check the words against the script.
2. Compare one change at a time at matched playback level. Keep the same narrator and background when testing timing. Mark timestamps where attention goes to the edit. Try an existing alternate before ordering a retake.
3. Play the final encoded session uninterrupted, including every full pause. Check headphones, a phone speaker and mono playback. Listen for background swells and disappearing final consonants. Record unresolved transitions in the listening notes. Withhold approval if any still distract.

## What the measurements mean

1. Mono clips are polyphase-resampled. A two-pole high-pass reduces rumble (set `highpass_hz` to 0 to bypass). A bounded adjustment of up to 4 dB towards −23 dBFS active RMS reduces jumps. Six-millisecond edge ramps reduce clicks. Programmed silences are zeros in `voice.wav`, rounded independently to the nearest output sample. Provider silence stays intact. The reported `speech_frames` gives inclusive starts and exclusive ends of supplied clips.
2. The stereo `bed.wav` and centred narration are measured together with [FFmpeg ebur128](https://ffmpeg.org/ffmpeg-filters.html#ebur128-1). One fixed gain preserves quiet passages. If the predicted peak needs limiting, a fourfold oversampled [lookahead limiter](https://ffmpeg.org/ffmpeg-filters.html#alimiter) leaves 1 dB extra headroom for encoding. Loudness can miss target under heavy limiting. Resolve the source before relaxing thresholds.
3. The 24-bit WAV and MP3 both carry the title. Both are decoded and measured again for integrated loudness and true peak. The default −16 LUFS ±1 LU and maximum −1 dBTP follow [Apple's spoken-word guidance](https://podcasters.apple.com/support/893-audio-requirements). These are starting values for a stereo meditation. Recheck distribution requirements. Use 44.1 or 48 kHz and MP3 at 96, 128, 160, 192, 256 or 320 kbps. At 128 kbps allow about 9.6 MB for ten minutes of playback.
4. Clipping at source, unusable audio and decode failure abort processing. The report flags long runs of quiet 40 ms windows inside a clip, active-level spread, large sample jumps, sustained broadband noise, insufficient voice margin, channel or duration discrepancies and output loudness or peak failures. The margin compares the quietest active segment against the highest bed RMS during speech across one-second blocks. Very short transients may escape it. Noise detection uses spectral flatness and can miss hiss under speech, hum or intermittent background sounds. Listen to every transition and the words themselves before approval.

Use a recent FFmpeg build with libmp3lame, ebur128 and alimiter on PATH or set `FFMPEG` to a trusted binary. A separately installed imageio-ffmpeg is also recognised. Use a libsndfile build with MP3 support. Stems are floating-point WAVs. Budget approximately 53 MB per finished minute at 48 kHz including both stems, the master and the default MP3, plus cached sources and revisions. Timeline processing streams to disk. Each ambience source and the current narration segment must fit in RAM. Archive sources, licence evidence, tool versions and the approved master. Different encoders, filters or libraries can produce different bytes.

## Natural timing

With `timing` set to `natural`, the planner budgets silence after connected thoughts. A short cue contains fewer than eight words. It subtracts existing quiet at the preceding and following clip edges from each flexible rest. It never shortens a recorded pause or changes playback speed. A fixed `pause_s` still adds exactly that much silence. For a flexible, non-final weighted cue the requested gap equals the practice gap times `pause_weight / reflective_s`, capped at the guide maximum. The last flexible gap uses the finish value.

| Purpose | Cue, s | Practice, s | Finish, s | Maximum flexible rest, s | English phrase rate cue, words/min |
| --- | ---: | ---: | ---: | ---: | ---: |
| morning | 2 | 5 | 4 | 8 | outside 115–185 |
| grounding | 2.5 | 6 | 5 | 10 | outside 105–180 |
| reflective | 3 | 9 | 6 | 16 | outside 95–175 |
| breathing | 2 | 7 | 5 | 13 | outside 100–180 |
| sleep | 4 | 12 | 10 | 22 | outside 80–165 |

These are adjustable editorial starting points for listening. The breathing preset leaves space to observe a natural breath. It prescribes no respiratory cycle. Choose the purpose explicitly when category and brief disagree. The planner checks category first, then brief and falls back to reflective. Programme rate divides the word count by the entire duration. Phrase rate excludes clip edges and inserted gaps but includes internal rests. Both use whitespace counts.

## Listening thresholds

A technical pass covers the master and MP3. At defaults, require −16 LUFS within 1 LU, true peak no higher than −1 dBTP, at least 14 dB of voice margin with a bed, segment level spread at most 9 dB and no unplanned source gap above 3 seconds. Explicitly timed gaps belong to the arrangement. Do not raise the tolerances to get a pass.

The word sheet flags uncertain recognition below 0.85 or without a score, disagreements with the original script, watch terms, suspicious boundaries and unusually long words. It checks gaps inside a sentence above 0.9 seconds and sentence breaks above 2.5 seconds within one take. A 40 ms frame above −35 dBFS inside a gap can indicate a breath, a sound or a timing error. Relative to neighbouring aligned words, a pitch shift over six semitones or a peak frame more than 8 dB louder or 13 dB quieter prompts a check. Sparse pitch estimates remain uncertain. These heuristics cannot certify phonemes, accent, intent or warmth. Review every word, even without a flag.

For file beds with bright calls, try a layer `burst_margin_db` between 2 and 18. This gently reduces high-band excursions relative to the median using the same envelope in both channels. Check for audible pumping. Mastering `soften_plosives` targets brief isolated releases with most energy below 170 Hz. It logs every intervention. Both treatments are off by default. Compare dry takes to the final encoded mix before retaining them.

A listener must check every word and cue, explain flagged decisions, hear the whole programme and give each dimension at least 4/5. No unresolved issue may remain. Score 1 for disruptive, 2 for distracting, 3 for needs revision, 4 for natural and reassuring and 5 for exceptional. No averaging across weak dimensions. The scorecard covers pronunciation, requested accent, cadence and emphasis, warmth, naturalness, voice consistency, breath, pace and silence, ambience, transitions, audio integrity and immersion. Names are local attestations. The software cannot prove that a human listened.

## Finding the source of static

Start with the same passage at a fixed listening volume. Compare the original file, the prepared clip, the voice stem, the bed by itself, the lossless master and the decoded delivery. Use the start and end of a sentence as references. A clipped edge, a brief tick, a constant noise floor and a sharp S need different remedies.

- If the source already contains the problem, compare a different take at the same level. Keep the same speaker, words and context. Test a single setting at a time with repeated readings. Never add stock breaths. Keep natural breaths that belong to the performance.
- If only an edit clicks, move the cut into a real gap. The importer checks for a quiet 80 ms region, rejects transients above 0.01 peak amplitude inside that region and tapers both cut edges. Check that neither consonants nor breaths are cut. The source inspection also flags active clip edges before the mix fades.
- If noise disappears with the bed off, inspect the original ambience at its actual mix gain. Normalising a quiet field recording can raise the entire background. Remove the noisy layer, select a cleaner recording or place short natural events. Avoid filtering the voice for a problem in the bed.
- If the master is clean and the MP3 is distracting, compare the lossless and decoded versions on the same device and try a higher delivery bitrate. Encoding cannot recover information absent from a source file. Check at a normal listening volume before judging an amplified diagnostic clip.

### Audition settings

The following workspace fragment illustrates optional controls. The selected file needs at least 15 seconds of audio and the programme must extend past the end of the placement. Set the licence to the actual source record.

```json
{
  "beds": {
    "quiet": [],
    "garden": [{
      "kind": "file", "path": "garden.wav", "license": "Original field recording",
      "highpass_hz": 240, "duck_db": 2, "level_db": -38,
      "placements": [
        {"after_segment": 2, "start_s": 10, "duration_s": 5, "offset_s": -1, "fade_s": 1.5}
      ]
    }]
  },
  "mastering": {
    "bitrate_kbps": 192, "soften_clicks": true, "deess_db": 2,
    "level_match": 0.5, "max_rest_floor_dbfs": -62
  }
}
```

A placement references the end of a supplied clip, counting segments from one. It moves with that passage. A negative offset starts the event before that edge. Source time starts at zero. Each event plays once with linked stereo fades. Both fades must fit. A layer with placements is silent elsewhere. Its reference for relative gain is the loudest measured 100 ms block in either channel after the fades. An ordinary layer still loops and uses whole-loop RMS. Overlapping sounds add together. Check the rendered mix. Layer high-pass filtering affects the background only.

The speech processor runs on a copy. Compare each treatment against its bypass.

| Control | Behaviour |
| --- | --- |
| `soften_clicks` | Off by default. Measure isolated impulses, nearby pairs and faint peaks in deep rests. If enabled, use short tapered reductions up to 22 dB. Hard sample jumps remain failures even after attenuation. |
| `deess_db` | Default zero, maximum 5 dB. Reduce a dominant high band above 4.5 kHz during short bursts. Listen for softened consonants or a lisp. The strongest event per passage appears on the worksheet. All detected events are listed under `takes[].source.sibilants`. |
| `level_match` | Default 1 applies the original correction towards −23 dBFS, limited to 4 dB. A smaller fraction preserves more of a single performance’s dynamics. Zero leaves the supplied relative levels intact. The final loudness and spread checks still apply. |

### How to read the noise report

`takes[].source` reports the original active edges, suspected clicks, a quiet interval and the later gain correction. A source interval needs at least 320 ms below the peak frame level by 20 dB. The reported window has the highest 20th percentile level among those intervals. This can pick up a soft word or breath. An absent measurement means there was no qualifying window.

`rests` covers each **inserted** gap of at least 0.9 s, including the tail. Exclude 200 ms at both ends and analyse complete 100 ms windows using the louder channel. Compare `floor_dbfs` (20th percentile) with `p95_dbfs` for bed, master and decoded MP3. Bed readings precede mastering gain. The calculation bottoms out at −140 dBFS. A sparse event can have a low floor and an audible peak.

A floor above −58 dBFS in the master or MP3 prompts listening. A decoded floor above −80 dBFS and more than 6 dB above the master also prompts listening. An optional `max_rest_floor_dbfs` from −100 to −30 blocks builds when either delivery exceeds it. Leave this unset for intentional continuous backgrounds unless you have a suitable limit. It cannot identify a hiss under speech, certify a quiet listening environment or distinguish ambience from noise. The thresholds are local production choices. Confirm on headphones and a phone.

### Check a possible click

Compare the source, voice stem, bed, master and decoded MP3 at the same instant. Inspect the next and previous consonants as well as the sound itself. A sharp release can belong to the word. Keep the bypass if attenuation makes the word less clear.

The detector measures millisecond frames before processing. It checks isolated peaks up to eight frames long, plus pairs of peaks up to four frames each with a quiet interval of 7–23 frames. A separate test compares faint peaks with the louder of the two surrounding noise floors. It requires quiet flanks on both sides and at least 13 dB above each flank's median. When enabled, attenuation is 14 dB for the original isolated test, 8 dB for a pair and up to 22 dB for the quiet-floor test. Overlapping candidates receive one treatment. The 3 ms tapers leave the rest of the take untouched. The worksheet requires a reason whether a candidate was treated or left alone.

## Hiss at the start and end of speech

A recording can carry a small amount of broadband noise that starts a fraction of a second before the voice and stops just after it. The listener hears a change each time a new take begins. The longer rest test deliberately leaves space around the edges of recorded clips. This check looks inside those clips, including gaps too short for the rest test.

The factory measures these intervals even when processing is off. To try an isolated narration cleanup, merge the following keys into the existing `mastering` object in a private workspace.

```json
{
  "hiss_reduction_db": 12,
  "max_hiss_dbfs": -85
}
```

These are example settings for a sparse arrangement. The first number controls the maximum reduction in dB from 0 to 36. The second is an optional upper limit for the estimated broadband component in **either** finished file, from −110 to −40 dBFS. A more negative limit is stricter. Defaults are zero reduction and no blocking limit. A continuous bed can exceed a quiet-voice limit even when the speech itself is clean.

### How to read the evidence

- `takes[].source.hiss` stores the treatment status, probe locations in 10 ms frames, and any uncertain friction sounds. The processor uses the levelled voice after the earlier click, sibilance and edge treatments. It keeps positions fixed before applying hiss reduction. The input recording remains unchanged.
- `hiss_probes` reports seconds on the assembled timeline. Compare `before_dbfs` with `after_dbfs` immediately around hiss reduction, before any close-mic treatment. Compare `bed_dbfs`, `master_dbfs` and `mobile_dbfs` separately. The master and decoded MP3 include all enabled processing. Both stereo channels are checked independently and the louder result is retained.
- Each 10 ms Hann window estimates diffuse energy between 1.5 and 12 kHz from the median spectral power. The reported value is the highest level sustained for at least five frames in any consecutive six. This reduces the influence of a brief tick or narrow birdsong. It cannot identify a source on its own or certify inaudibility.
- Frames below both −55 dBFS and 40 dB under the clip reference are candidates. A second test catches louder steady broadband sound. Short ambiguous sounds between syllables prompt listening. The check leaves 20 ms beside detected speech. At least 60 ms must remain. With a configured limit, no measurable interval anywhere in a passage fails the gate. A missing entrance or exit prompts replay even when other windows pass.
- A measurement over the configured limit fails technical QA. Even without a limit, values above −85 dBFS and certain increases in the MP3 prompt listening. Compare recordings using matched intervals and the same arrangement. Build history includes the probe count, the highest final estimate and the requested reduction.

### What the processor changes

Two low-pass filters split the voice into three complementary bands at 320 Hz and 2.3 kHz. The processor estimates a separate background level in each from quiet nonzero frames. It needs roughly 100 ms of usable material, excluding dips shorter than about 50 ms. Insufficient evidence leaves the signal untouched. Extremely quiet sources bypass treatment too.

Smooth gain curves reduce weak background between phrases and return towards unity for speech. Brief look-ahead and hold protect onsets and releases. Strong syllables protect all three bands. The process preserves sample count and digital holds. Compare the bypass for pumping, altered breaths and soft consonants. No gain curve can reliably separate every breath from hiss.

## Bringing a distant voice closer

Listen to the same passage without ambience first. A hollow sound can be present in the original recording. Decide whether you hear it during the vowel, in the sound that lingers afterwards, or both. Keep the original for comparison.

Merge the following example into the `mastering` object in the private workspace. Start with both values at zero and change one at a time.

```json
{
  "close_mic": 0.6,
  "tail_reduction_db": 4
}
```

- `close_mic` ranges from 0 to 1. Broad filters ease resonance around 250 and 510 Hz, bring articulation forward near 2.4 kHz and soften the upper treble. Gentle level changes follow the syllables. The processor blends in less of this treatment near the noise floor and where little low or mid frequency energy is present, to protect airy breaths and consonants.
- `tail_reduction_db` ranges from 0 to 9 dB. It limits how much the processor can reduce fading energy in each frequency band. The processor compares ten bands with a smoothed envelope delayed by about 36 ms. It favours quieter, falling sounds and gives the highest bands less weight. Smoothing across frequency and time helps avoid audible changes in tone.

The processor runs on centred narration after hiss reduction. It preserves the sample count and digital holds. It adds no artificial room, breaths or delays. With both values at zero, the samples pass through unchanged.

Check `takes[].source.proximity` for the settings, applied gain correction, measured level change and peak on a treated take. A change of more than 1 dB in the take level, clipping or a large sample jump fails the technical check. Compare loudness again on the final files. Each treated passage prompts a listening decision.

Fading energy can belong to the voice itself. These controls cannot measure the room or recover a different performance. Listen for missing word endings, exaggerated breaths, brittle consonants and a voice that changes distance between phrases. Keep the lighter setting when the difference is uncertain. If the source still distracts, consider a different take.

## Checking voice consistency

Start with a recording of similar purpose and duration. Compare both voices at similar listening volume. Leave space for deliberate changes of emphasis. The [reference comparison](lessons.md#comparing-finished-speech) gives examples of variation in finished recordings.

```sh
meditate benchmark reference.wav previous.mp3 candidate.mp3
```

This command reads local mono or stereo files at 16 kHz or higher and emits one JSON line per file. It runs without a workspace. It reports integrated loudness in LUFS, true peak in dBTP and the following estimates. The command creates no review, copies no reference and sends no audio to a service.

| Measure | How to read it |
| --- | --- |
| `eligible_s` | Total time in frames used for the voice estimate. This excludes most rests and bright unvoiced sounds. |
| `voice_range_db` | Difference between the 90th and 10th percentile levels of those 40 ms frames. High values can mean strong accents or disappearing syllables. Low values can mean a flattened delivery. |
| `phrase_range_db` | Same difference across active 400 ms windows starting every 80 ms. Check the rise and fall across a thought. |

The method `speech-range-v1` averages channels, then uses a level reference at the 96th percentile of frames within 40 dB of the strongest frame. Eligible voice frames have both overall and 125–1400 Hz energy within 18 dB of the reference or higher, with 4–8 kHz energy more than 6 dB below the lower band. The phrase estimate uses windows above the reference minus 16 dB. Less than two seconds of eligible voice or fewer than 25 active windows leave the respective result empty. Silence, music, bells, a loud bed and stereo cancellation can all affect these estimates. Compare the isolated voice too.

### Trying a correction

Merge a control at a time into the workspace's `mastering` object. These are example trial settings.

```json
{
  "voice_compression": 0.6,
  "tone_match": 0.3,
  "voice_range_db": [8, 11.5]
}
```

- `voice_compression` sets the maximum amount from 0 to 1. Processing starts above 8.5 dB of local range and reaches the chosen amount at 13.5 dB. A smoothed gain curve follows strong speech with up to 4.7 dB of reduction or 3.4 dB of lift before level matching. Airy sounds and quiet edges receive less treatment.
- `tone_match` ranges from 0 to 1. Each take moves partway towards the session's median upper-to-lower speech energy ratio. Correction is limited to ±2 dB in a broad midrange band. At least three measurable passages are needed. Vowels and word choice also change this ratio. Listen before accepting a correction.
- Both treatments default to zero. A sample uses the median of its selected passages, so the final mix needs its own review. Insufficient evidence for a passage prompts a listening check. The processor leaves digital holds intact. A change of more than 1 dB in overall take level, a large jump or clipping fails the check.
- `voice_range_db` is an optional pair of increasing bounds between 0 and 18 dB. Choose limits before the trial. A result outside those inclusive bounds or insufficient evidence on the narration, master or MP3 fails technical QA. Leave it unset for material where this measure is unsuitable. It never changes the processing.

The report's `segment_db` retains the original active reference used to place the bed. `takes[].level_db` measures actual processed narration. `consistency` shows whole-file results and the finished WAV and MP3 passage profiles. The existing `max_spread_db` limit also checks the difference between the loudest and quietest measurable passage levels in each delivery file, using the 70th percentile of eligible frames per passage.

On the MP3, listen again if this level moves by 3 dB, the median 1.4–4 kHz to 125–1400 Hz ratio moves by 6 dB across a join or the ratio departs by 4.5 dB from the session median. The worksheet also marks ranges outside 7–12 dB across three consecutive passages or the whole stem. These replay cues are local editorial choices. They cannot establish a change of speaker or certify emotional delivery.

## Measurements for a guided practice

Use the [score guide](guided.md) to distinguish a conversation from time to act. On measured takes `pacing.rests` covers the previous audible ending to the next audible onset, including clip padding. The final opportunity reaches the actual end. Compare `heard_s` to both written bounds. The speech span estimate includes internal breaths and punctuation. Neither words per minute nor the percentage of quiet tells you whether you can follow the instructions.

Listen for a detached pulse at the start of a take and for sounds isolated by quiet inside it. An isolated ending might be the final T of a word. The diagnostic filter never becomes the delivered waveform. Preserve the consonant, check the same place in the raw recording and the final mix, then repeat local inspection. Change the performance if a natural connection cannot be made. `trim_db` can bring an entire phrase down by up to 6 dB when a return stands out after a long rest. Measure the resulting voice spread before accepting it.

The two delivery files report `lra_lu`, `left_minus_right_db` and `mono_loss_db` alongside LUFS and dBTP. Listen again after switching to mono. Absolute imbalance over 1 dB or mono loss over 1 dB fails this centred-voice contract. Loudness range is descriptive. Preserve speech dynamics and review individual returns even when integrated levels match. Listen from beginning to end at a fixed, comfortable playback level on the intended devices before calibrating a house target.
