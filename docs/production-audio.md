# A recorded voice with an aligned soundscape

Work from an authorised, unaltered recording in a private workspace. Match levels on the isolated narration. Keep the beds out of that decision. Save transcript, versioned edits, provenance and the untreated take together. Never store real work or provider credentials in this repository.

The [versioned example](../examples/production-profile.json) is a data file for a local editor. It contains no media or licences. `workspace` is a valid workspace fragment with the offline test voice by default. `manifest_fields` belongs in a **guided** manifest. The voice treatment and event list are Python API inputs. They are not additional keys for the workspace validator. Replace the fixture paths and licence notes with your own evidence before using real assets. Use different names for successive revisions, including dry and mixed prints.

## Prepare the performance

Work on unclipped 48 kHz mono floating point data. Inspect before processing. Compare the same words at comparable active levels, including soft entries and ends. Keep whole thoughts together. Replacing a performance can be better than trying to equalise its pitch, register or cadence. A 3 dB return is a useful listening lead, never a gain instruction.

```python
from pathlib import Path
from meditation_factory import phrases, restoration, scenes
from meditation_factory.workspace import Workspace, read

profile = read(Path("examples/production-profile.json"))
settings = Workspace.model_validate(profile["workspace"])
treatment = phrases.Treatment.model_validate(profile["treatment"])


def prepare(take, reviewed_points):
    original = phrases.analyse(take)
    clean, points = restoration.soften(
        take, [restoration.Spot.model_validate(p) for p in reviewed_points]
    )
    audio, trace = phrases.process(clean, treatment)
    revised = phrases.analyse(audio)
    return audio, (original, points, trace, revised)
```

* The detector compares the 70th percentile of qualifying 40 ms frames across at least 560 ms of quiet, over at most 2.52 s per side with at least eight qualifying frames each. The active and weighted measurements are speech proxies. Keep the programme loudness checks.
* `phrases.distance(previous, current)` takes the two **profile** dictionaries. It flags marked changes in weighted level, body, presence, air or stronger voice level. Vowels, pitch and consonants affect these values. They cannot measure physical microphone distance. A missing result is a reason to listen.
* Freeze the original `frames` and use `phrases.compare` on matching analysis frames for the same performance. Keep changed readings in a separate comparison. Repeat the detector on the final voice to include newly formed gaps.
* `Treatment.control` takes a reason and ordered `db` or `presence` pairs in seconds and dB on the selected clip. The first and last values hold outside the points. Return to zero where appropriate. Stay within ±7 dB and ±2 dB respectively, at least 10 ms apart. Keep curves broader than a consonant. The stabiliser follows supported voice, and the high-band de-esser can back off during air. A default treatment returns an unprocessed copy.
* For a confirmed isolated sound give `Spot` its centre in `at_s`, `width_ms`, `depth_db`, `reason` and optionally `taper_ms` and `part` (`whole` or `upper`). Handle bounds, overlap and overload are checked. Leave uncertain breaths and stops for review. Check tails again after filtering.
* Keep the edit specification, tool version and output digest with every prepared recording. A replacement needs new listening and narration verification. Reuse unrelated takes and recheck the adjoining lines. See [recorded sessions](guided.md).

## Lay out the scene

Give each independent layer its own stereo array spanning the full target. Schedule one-shots on the **programme** clock. The source offset, event duration, attack, extra dB of decay and final release are explicit. A shorter-than-planned source, a tail outside the programme or a single frame inside a protected interval fails placement. Declare protected ranges on every one-shot lane. Ambient layers that are meant to continue can be held steady. For a session with no bell omit its cues entirely.

```python
def arrange(air, bells, authorised_sources):
    for row in profile["events"]:
        cue = scenes.Cue.model_validate(row)
        scenes.place(
            bells, authorised_sources[cue.asset], cue, 48000, protected=profile["protected"]
        )
    scenes.automate(air, 48000, profile["air_gain_db"])
```

`scenes.place` adds into a stereo destination and `scenes.automate` modifies the chosen array in place using half-cosine interpolation in dB. Use fresh destinations for every render. The source names in the example refer to a caller-supplied dictionary. An event's `curve` accepts `cosine`, `sine` or `linear`. Check the actual release and the first returning word together. Print complete stereo WAVs with quiet edges. Author the final fades in the printed stems. Keep the full isolated narration separate.

## Render and prove

1. Set the guided manifest's optional `arrival_s` before planning. It reserves 0–30 s before the first **clip**, including no allowance for quiet already inside that clip. It counts towards the target. The first spoken syllable can therefore occur later. Use zero where the first words are urgent. The planner will not borrow a protected interval to force a fit.
2. Select a dedicated bed of `kind: "stem"` layers. Each needs a safe local WAV path, permission record, explicit `level_db` between −60 and 0 and `duck_db: 0`. Zero dB preserves the calibrated stem. Stems cannot be mixed with looping layers or repositioned. Render full-length scenes even if one lane is silent. Include the right sources, licence evidence and mandatory credit text with the private job.
3. Use the existing `plan`, `inspect`, `sample`, `render`, `qa` and audit workflow. A mixed stem sample must cover the complete script. Select a smaller recorded sample with `--dry` to audition the voice. The renderer keeps the arrival only if the sample includes the first passage. Trim and stem changes invalidate the mix identity without requesting unrelated speech again.
4. Check the complete voice, bed, WAV and decoded MP3. The renderer checks input shape, duration, finite samples, clipping, mix edges, occupied margin and 100 ms event level. For an authored bed it retains absolute quiet measurements and subtracts the exact aligned bed at the known fixed mastering gain. This leaves an unexpected residual to test against the floor limit. The 95th percentile must also stay within 6 dB of that limit. No gain is estimated from the output. Regular beds retain the existing absolute test. Noise already baked into an approved stem is part of this reference, so listen to **each stem alone** as well.
5. Check the archive and a fresh extraction. Verify actual file hashes, decoded lengths, transcript, attribution and playback. A successful render, profile test or automated transcript never grants editorial, licensing, safety or human approval.

## Compatibility and recovery

The catalogue and workspace schema stay at 1. `arrival_s` disappears from the serialised manifest when zero, retaining old guided fingerprints. Existing relative beds still require at most −6 dB. An older renderer cannot interpret a printed stem or a nonzero arrival. Retain the exact previous toolchain, workspace, source hashes and decisions for older builds. Use a new workspace to migrate. If the authoring process fails, discard only its incomplete private staging output, verify the last sealed inputs and repeat that stage with a new destination. Keep zero spending unless explicitly authorised. Never reuse an older build's sign-off.
