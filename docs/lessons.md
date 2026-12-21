# Delivery decisions and regression cases

Keep a short, versioned record of observations, controlled changes and remaining uncertainty. Add a test when a failure can be reproduced. Keep the voice identity, rights evidence, raw audio, private profile, exact trials and listening decisions in the private workspace. A promising setting becomes a reference only after a listener and approver accept a complete mix.

## 20 December 2026 · Natural speech and deliberate space

We compared two British voices on identical copy. Six combinations of speed and stability each produced two 43-word readings. We then compared two longer performances per voice, assembled the morning practice and changed a single passage. All audio stayed private. The hosted trials were imported recordings. The direct API adapter was exercised with simulated transport.

| Observation | Factory response | Regression |
| --- | --- | --- |
| A listener found “open” unnatural although recognition confidence exceeded 98%. | In British English, always replay that word in its invitation. Check the first vowel, first-syllable stress, the weaker second syllable and the link to the next phrase. Save voice-specific findings across scripts. | A correct, high-confidence “open” still needs a written decision. |
| Slowing a whole take stretched ordinary words. Two takes at identical settings varied by more than four seconds on the short passage. | Start at normal speed. Compare at least two readings of the same sentence. Give the listener time after a complete thought. | Changing the duration estimate never stretches speech in natural mode. |
| A clearer word arrived in a noticeably darker voice. | Check both joins and the entire revised programme. Reuse unaffected takes. An explicitly rejected waveform cannot clear review with a new cache key. | Stereo and pitch fixtures, one-passage reassembly, rejected take replay. |
| The recogniser changed its reading of the same phrase after a bed adjustment. | Transcribe the delivery file anew. Preserve apparent substitutions, additions and omissions for contextual review. | A new audio checksum or build invalidates the old assessment. |
| A low consonant release and bright birds drew attention away from the instruction. | Offer local, optional attenuation and keep the affected consonant on the worksheet. Judge the bed during rests too. | A brief low burst is attenuated while sustained vowels survive. Stereo gain remains linked. |

### Professional comparison

Listening samples covered the opening, middle and end of three professional recordings. The rate estimates below use a local English recogniser across the full file, including practice time, introductions and endings. They are approximate. No reference clips or transcripts are redistributed.

| Guide | Approximate words per minute including rests | Listening observation |
| --- | ---: | --- |
| [Peter Morgan, Three minute breathing](https://sparc.bradfordhospitals.nhs.uk/resources/meditation-and-relaxation/) | 108 | Everyday connected speech, then a generous opportunity to practise. |
| [Vidyamala Burch, The Tension Release Meditation](https://sparc.bradfordhospitals.nhs.uk/resources/meditation-and-relaxation/) | 92 | Related instructions stay connected. The guide gives more time after a change of attention. |
| [Diana Winston, Body and Sound Meditation](https://www.uclahealth.org/uclamindful/guided-meditations) | 81 | Soft breaths and small variations in the endings make the invitation feel personal. Use this example to study delivery. |

The earlier 156-word morning test filled 160 seconds, or 58.5 words per minute. Two shorter arrangements measured about 84 and 89 overall, with roughly 132 and 147 words per minute inside passages. Their pacing felt more conversational in sampled listening. One sounded more reserved and the other brighter. The trial changed performance, rests and mix between rounds, so it cannot isolate the cause of that preference. No verified human comparison or approval was recorded. These three examples cannot establish an ideal rate for different practices or listeners.

### Next comparison

1. Use the same words, model, speaker, context and output format. Change one setting, produce repeated takes within a cap and log all costs including discarded performances.
2. Match listening level, alternate order and hide the settings during the first pass. Listen dry and with identical ambience. Check words in context and any join on both sides.
3. Ask where attention left the practice, whether the voice felt present and reassuring, and whether the listener would voluntarily return tomorrow. Record verbatim concerns privately. Compare time, cost, replacement rate, recognition findings and individual listening dimensions separately.
4. Keep a dated private profile and dictionary version alongside the build and acceptance evidence. Promote only a reviewed configuration. Check a new, previously unheard script before wider reuse. Never treat a lower flag count as proof of improvement.

## 20 December 2026 · Listening in the gaps

A listener heard static in a technically passing mix. The bed alone reproduced a continuous rushing sound. In the corresponding voice-only rests we measured digital silence. The noise was already present before final encoding. The old speech-margin check measured background under narration and missed the main distraction during pauses.

In a private trial, six rests in the previous mix exceeded a provisional −62 dBFS ceiling for sustained background. After replacing the continuous layer with three short field-recording events, none of the new rests exceeded that ceiling. This comparison used different performances and arrangements. The isolating control was the paired dry mix for each edition. A quiet floor can coexist with a distracting event. Review both the floor and the high percentile, then listen.

Six short readings compared two stability settings on one speech model and a second model at its defaults. The second model changed the grouping of words more than adjusting stability in the first pair of trials. It also ran through some questions too quickly. In the assembled trial, extending existing quiet windows and comparing alternative endings brought the estimated phrase rate from 189 to 176 words per minute. No voiced samples were stretched. This rate counts pauses within clips and depends on segmentation.

Against the [professional examples](#professional-comparison), listen particularly to how long a guide waits after an open question, how lightly an alternative is introduced and whether the next invitation sounds connected. Some generated examples still sound rehearsed. Keep a retake only after comparing its neighbouring sentences and listening to the full mix. Different models and settings move together in the second comparison, and there is no independent human preference result yet.

## 21 December 2026 · The first sentence after silence

A private trial passed the meters at 174 words per minute within passages. After almost ten seconds of quiet, the next passage measured 179. Its first sentence was closer to 226 by alignment. A pause between sentences had hidden the contrast. Two shorter closing passages were each above 200. Replay from the previous thought and check the return before looking at the average.

Two local timing trials used the same performance. The longer holds sounded disconnected in an assisted comparison. A lighter edit reused the performance and adjusted only quiet intervals. The closing passages measured about 181 and 185 words per minute. Faster sentences remained on the worksheet. These estimates depend on where the recogniser placed word edges. No independent listening preference has been established.

Faint ticks were present in the voice while the bed was silent. Compare peaks over a few milliseconds as well as sustained noise over a rest. Keep nearby breath and consonant releases audible. Check both the untreated source and the final encoding.

A complete transcript matched every word, yet one word landed in the preceding passage. That timing made the next spoken sound appear to be noise in a pause. Isolating the passage recovered the word in context. Preserve the original evidence and prompt a listener at the expected passage before drawing conclusions from a gap.

## 21 December 2026 · Noise that follows the voice

A listener heard hiss when speech began and ended even though the long rests passed. In an isolated narration replay the background started in the quiet lead-in and continued after the final spoken sound. The same change was present in the lossless master and MP3 where the ambience was silent.

A private comparison held all 11 prepared takes, frame positions and the complete stereo ambience stem fixed. A detailed spectral treatment removed audible fragments of the voice in the difference signal. A smoother three-band treatment preserved more speech detail. At a trial limit of −85 dBFS, 36 of 37 matched intervals in the original exceeded the limit in at least one finished file. The treated mix had no exceedances. The median estimated broadband level in the MP3 moved from −78.6 to −112.4 dBFS. This result describes those intervals and the specific mix. One entrance was too short for the sustained test.

The first detector also interpreted four instances of the initial consonant in words such as “feet” as noise. Replaying the surrounding words made their role clear. Keep short ambiguous sounds between strong syllables on the listening worksheet. Do not suppress a consonant to improve a score.

For the next comparison, include breathy speakers, intentional room tone, continuous beds and listening on the target device. The speaker and the listener's playback system can both affect whether a transition is distracting. There is no independent listener sign-off on the trial.

## 21 December 2026 · Perceived voice distance

A voice could sound hollow in a quiet passage even after passing the noise checks. The impression was audible in the isolated take. The comparison held the 11 takes, pauses, stereo ambience and integrated MP3 loudness fixed. Listen separately to a vowel, its ending and the first words after a long gap.

In this trial the combination of a small tonal change and lower energy after syllables sounded closer than changing tone alone. Further reduction risked losing soft endings. The first level adjustment raised a simulated breath by about 3.5 dB. Reducing the blend on airy sounds kept the change below 2 dB in the fixture at both supported rates. Keep a real breath and quiet consonants in the listening comparison.

All 37 measurable noise intervals passed the same trial limit. A pitch estimate at one return moved just across the listening threshold. Keep the cue and replay the whole phrase before considering a retake. These results describe one comparison. A listener still needs to judge warmth, distance and comfort on the target device.

## Comparing finished speech

The factory's [local meter](audio.md#checking-voice-consistency) measured six complete, voice-led recordings. Listening covered excerpts at the opening, middle and end. Two further Headspace recordings were checked after the initial comparison of Basics and the three earlier references. These are measurements of the linked recordings, rounded here to 0.1 dB. No publisher supplied these as acceptance limits.

| Recording | 40 ms voice range (dB) | 400 ms phrase range (dB) | Integrated LUFS |
| --- | ---: | ---: | ---: |
| [Headspace · Basics, session 1](https://www.headspace.com/meditation/basic-meditation) | 10.3 | 9.8 | −22.9 |
| [Headspace · Meditation for Stress](https://www.headspace.com/meditation/calming-meditation) | 9.8 | 9.8 | −26.1 |
| [Headspace · Work meditation, five-minute audio](https://www.headspace.com/meditation/work-meditation) | 9.4 | 10.0 | −24.1 |
| [UCLA Mindful · Body and Sound](https://www.uclahealth.org/uclamindful/guided-meditations) | 9.3 | 8.3 | −24.3 |
| [Vidyamala Burch · Tension Release](https://sparc.bradfordhospitals.nhs.uk/resources/meditation-and-relaxation/) | 10.6 | 9.0 | −23.9 |
| [Peter Morgan · Three minute breathing](https://sparc.bradfordhospitals.nhs.uk/resources/meditation-and-relaxation/) | 8.9 | 8.3 | −28.5 |

The Headspace examples allowed pronounced changes of pace and softer returns without making the narrator sound further away. The UCLA recording preserved quiet breaths. The last two recordings used quite different amounts of silence. Bells, channel count, mastering, accent, selection of words and the number of recordings by one guide limit comparisons. Integrated loudness here describes these source files. In-app gain and listener volume are unknown.

[Insight Timer's recording advice](https://help.insighttimer.com/support/solutions/articles/67000664783-recording-tips) informed checks for microphone distance, light compression, retained vocal character and real-device replay. [Calm's short practices](https://www.calm.com/blog/essentials) and [Meditopia's explanation of guidance](https://meditopia.com/en/meditation/guided-meditation) informed the editorial question of whether someone following a cue for the first time can act before the next one. These three sources contributed guidance only. Their audio is outside the measured set.

### What changed in the trial

An earlier private MP3 passed loudness and noise checks but measured 12.92 dB of voice range and 10.45 dB of phrase range. A provisional 8–11.5 dB voice range was chosen before rendering the candidates. Equal compression throughout the recording brought the voice range to 10.56 dB but left the final three passages at 12.33 dB. A second pass varied compression with the original dynamics of each passage. It measured 10.13 dB and 8.62 dB respectively across the whole MP3. All takes, ambient samples, pause positions and integrated MP3 loudness were unchanged.

The revised MP3 still measured −16.3 LUFS, louder than the reference files. A separate −24.1 LUFS trial kept exactly the same stems and gave the same range measurements. Compare loudness separately before choosing a catalogue level. A shift in tone can still come from a vowel or an emotional choice. Recheck the audible effect of corrections even if every reading is within bounds.

The primary transcription matched the entire script. Two additional passes using a smaller model disagreed with it at quiet word endings. The isolated passages matched. Carry each disagreement forward for contextual listening. No human preference or approval was inferred from these checks.
