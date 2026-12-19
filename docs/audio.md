# Mixing and listening

The mix starts with a mono narration track. Keep a sentence or a connected thought together so that its internal rhythm survives. Split at a genuine break, especially where a listener needs time to practise. Rerender two neighbouring clips together if the change in tone between them is obvious. Check for clipped consonants and repeated or synthetic breaths. There is no added breathing track.

## Choosing a bed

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

## Listening across a pause

Use the private quality report as a cue sheet. `takes` follows script order. Each entry in `transitions` points to the incoming segment (counting from one). `at_s` approximates its first audible sound. `gap_s` includes quiet material at both clip edges as well as the programmed pause. The estimate uses 40 ms windows within 32 dB of the 95th percentile of nonzero frame power. Breath, room noise and soft consonants can affect the boundaries.

The following thresholds are starting points for listening, based on a single narrator throughout the session.

| Cue | What triggers it | What to check |
| --- | --- | --- |
| pitch | Median periodic pitch changes by at least 2.5 semitones | Does a new sentence sound like a different speaker? |
| tone | The 1.4–4 kHz share of energy below 4 kHz changes by at least 5 dB | Has the voice moved closer or become muffled? |
| level | Active levels after gain correction differ by at least 3 dB | Is the return startling or hard to hear? |
| repeated gap | Three or more gaps of at least four seconds fall within a 0.4 s range | Do these instructions call for equally long rests? |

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
