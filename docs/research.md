# Provider choices and library economics

Provider comparison dated 19 December 2026. ElevenLabs [API pricing](https://elevenlabs.io/pricing/api) and the [speech request contract](https://elevenlabs.io/docs/api-reference/text-to-speech/convert) rechecked 29 December 2026. Prices in USD are planning inputs. Confirm the selected account, SKU, model, voice premium, taxes, region and rights before every paid run. The integration used a simulated transport. Hosted billing and live provider sound were unverified.

## Evidence and selection

| Candidate | Documented behaviour | Trade-off for this project |
| --- | --- | --- |
| [ElevenLabs Multilingual v2](https://elevenlabs.io/pricing/api) | 29 languages, 10,000 characters per request, positioned for consistent long form. Advertised API rate $0.08/1,000 characters. [British voices](https://elevenlabs.io/text-to-speech/british-accent) are available. | First adapter. Low local compute, simple HTTPS and explicit speed settings. Audition the specific voice for warmth, accent and consonants. Availability and repeatability depend on the service. |
| ElevenLabs Flash v2.5 | [Pricing](https://elevenlabs.io/pricing/api) lists Flash/Turbo at $0.04/1,000. [Speech guide](https://elevenlabs.io/docs/eleven-creative/playground/text-to-speech) describes support for 32 languages. | Implemented option. Same conservative segment limit. Half the advertised cost, no evidence here of equivalent emotional continuity. Low latency has little value offline. |
| ElevenLabs v3 and v4 | [API pricing](https://elevenlabs.io/pricing/api) lists $0.08/1,000, expressive tags and broader language coverage. [Speed controls](https://elevenlabs.io/docs/eleven-api/guides/how-to/text-to-speech/migrate-from-openai) are model-specific. | Defer. Tag interpretation, speed limitations and expressive variability complicate timing and the distinction between script and direction. |
| [OpenAI GPT-4o mini TTS](https://developers.openai.com/api/docs/guides/text-to-speech) | Prompted accent, tone and delivery, multilingual output, AI voice disclosure. [Rate card](https://developers.openai.com/api/docs/models/gpt-4o-mini-tts) lists $0.60/M input text tokens and $12/M output audio tokens. | Future hosted comparator. Text instructions could reduce retakes. Require token telemetry and test British delivery. At an **assumed** 750 text and 6,000 audio tokens for a ten-minute piece, $0.07245 or $0.00725/finished minute. Verify before budgeting. |
| [Kokoro 82M](https://huggingface.co/hexgrad/Kokoro-82M) | Apache-licensed weights and a [voice inventory](https://huggingface.co/hexgrad/Kokoro-82M/blob/main/VOICES.md) including British English. | Promising CPU trial for privacy and portability. $0 API fees. Benchmark hardware throughput, language front ends, pronunciation and per-voice provenance before distribution. More packaging work. |

[ElevenLabs terms guidance](https://elevenlabs.io/docs/help-center/legal/can-i-publish-the-content-i-generate-on-the-platform) excludes free-plan generations from commercial use and restricts beta services. A paid plan still requires rights to inputs, permitted voice use and compliance with current terms. Record the applicable contract when generating. Never imitate an identifiable performer. Confirm the terms for any alternative separately.

The [create speech endpoint](https://elevenlabs.io/docs/api-reference/text-to-speech/convert) returns binary audio. Request 24 kHz PCM to avoid a lossy source and verify plan access. [Response headers](https://elevenlabs.io/docs/api-reference/introduction) may report character cost and request ID. There is no assumed final dollar receipt. Language metadata travels with the job. Multilingual v2 detects language from the text and the selected voice affects accent.

Use connected thoughts, typically one to three related sentences. Single-word calls can reset intonation, longer calls may bury an important silence and increase retake costs. The adapter sends each take independently by default. Optional surrounding text uses [previous_text and next_text](https://elevenlabs.io/docs/api-reference/text-to-speech/convert) to help connect phrases. Check the result by ear. An API contract test can verify the request fields but cannot establish that a voice stays consistent. Merge adjacent lines if a boundary sounds unnatural. Keep intentional silence on the timeline. Audition the transitions and noise floor before expanding the library.

[ebook2audiobook](https://github.com/DrewThomasson/ebook2audiobook) is useful prior art for multi-engine book conversion. This engine needs a narrower review and timing model, reusable beds and separate catalogue approval. Reuse FFmpeg, libsndfile, SciPy and NumPy for DSP. See [audio](audio.md) for mastering sources, commercial effects licensing and procedural alternatives, and [editorial](editorial.md) for writing engines, competing catalogues and safety.

## Listening study

We sampled the opening, middle and closing of three short guided practices and inspected quiet intervals throughout each track. Peter Morgan’s *Three minute breathing* starts conversationally and makes room for an extended practice. In Vidyamala Burch’s *The Tension Release Meditation*, small pauses separate related cues and longer rests follow invitations to explore a sensation. Both are available through [Bradford Teaching Hospitals](https://sparc.bradfordhospitals.nhs.uk/resources/meditation-and-relaxation/). In Diana Winston’s *Body and Sound Meditation*, natural breath and a softer ending remain audible. Listen on [UCLA Mindful](https://www.uclahealth.org/uclamindful/guided-meditations).

A practical test is to ask what the listener is doing during a rest. Give time to look or feel before adding another choice. Keep connected words together. Review the return to speech at normal speed. The three examples suggest different ways to pace a practice. They do not establish a universal pause length. Reference audio, transcripts and speaker profiles are excluded from the project.

## Budget scenarios

Assume ten finished minutes with five minutes of speech, 100 spoken words/minute and six characters per word including spaces. That gives 3,000 characters. One fresh Multilingual v2 pass costs $0.24, or $0.024 per finished minute. Flash costs $0.12, or $0.012 per finished minute. Model maintenance as replacement of 10% of the original characters each year. Adjust for minimum subscriptions, negotiated rates and extra takes. The example excludes writing, recording rights, labour, compute, local backup and tax.

| Pieces | Initial v2 | Initial Flash | Annual v2 refresh | MP3 GB | Monthly MP3 storage |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 25 | $6 | $3 | $0.60 | 0.24 | $0.0044 |
| 50 | $12 | $6 | $1.20 | 0.48 | $0.0089 |
| 100 | $24 | $12 | $2.40 | 0.96 | $0.0178 |
| 250 | $60 | $30 | $6 | 2.40 | $0.0444 |
| 500 | $120 | $60 | $12 | 4.80 | $0.0888 |

At 128 kbps a complete stream is about 9.6 MB. Storage illustrates [R2 Standard](https://developers.cloudflare.com/r2/pricing/) at the announced $0.0185/GB-month planning rate for new 2027 accounts, before free tiers and rounding. The prior rate is $0.015. At 100,000 complete plays per month, plan for 960 GB transferred. Direct R2 egress is listed as free, and one Class B read per play would cost $0.036 before allowances and rounding. Range requests, separate CDNs, caching and backend services change this. A hypothetical $0.05/GB egress service adds $48. Playback never invokes a synthesiser.

Private storage is much larger. Budget about 53 MB/minute for one set of default WAV stems, master and MP3 plus source takes, multiple renders and backups. Five hundred ten-minute renders need roughly 265 GB before those extras. Keep private storage out of delivery costs.
