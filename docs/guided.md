# Direct a practice with room to respond

Start with one listener, one moment in their day and one small thing they can actually try. Write down what the person may need to do instead, including leaving immediately. Read the text aloud while doing the action yourself. Leave time to choose, act, notice and stop. Prefer a shorter script over asking someone to keep up.

## Compile the performance sheet

Try the [two-minute score](../examples/one-sound.score) from the checkout. A fresh workspace defaults to free timing tones. Use a private, durable directory for real performances.

```sh
studio="$(mktemp -d)"
meditate -w "$studio" init
meditate -w "$studio" score one-sound --source examples/one-sound.score
meditate -w "$studio" plan one-sound
meditate -w "$studio" status one-sound
```

`score` compiles the text to the same JSON contract shown by `meditate schema manifest`. `plan` validates without authorising any synthesis. `status` shows which revision is active. See the [lifecycle](creator.md#production-status) and [timing evidence](audio.md#timing-evidence).

The first five lines are the title, seconds and purpose on one line, private brief, public description and private objective. The available purposes are `grounding`, `morning`, `reflective`, `breathing` and `sleep`. Add optional `@safety` lines for public listening advice. If an exit is important within the practice, speak it too.

Use all seven headings in order, with at least one spoken row in each. Their spelling is fixed.

| Heading | Question for the writer |
|---|---|
| `# arrival` | What makes this a good moment to pause? |
| `# comfort` | Can I move, keep my eyes open, change focus or stop? |
| `# practice` | Is there one specific thing I can try? |
| `# deepening` | Can I learn from a small detail, even when nothing changes? |
| `# reflection` | Can I try this independently and come back after a distraction? |
| `# integration` | Where might this fit into ordinary life? |
| `# return` | Can I take my time leaving? In a sleep practice, can I miss the end? |

Each row binds one thought to one opportunity after it. Include several linked sentences in a thought when there is no intervening task.

```text
id kind preferred [minimum maximum] [trim=-1.5] | listener action | spoken text | optional private direction
edge body 10 7 15 | Locate one detail | Could you follow the edge with your eyes? | Let the question finish lightly.
listen silence 25 | Practise without interruption | I'll be quiet for a little while.
```

Omit the last separator when there is no direction. Use a unique, stable, lower-case slug for each cue. Use seconds throughout. `trim` attenuates a complete passage by 0–6 dB during mixing. Omit it initially. A direction remains private. Only the spoken text goes in the transcript. Review any substitutions in the plan and any context going to a speech provider.

| Kind | Typical use | Lower limit in the score | Default minimum × preferred | Default maximum × preferred |
|---|---|---:|---:|---:|
| conversation | Finish a thought together | 1.2 | 0.74 | 1.20 |
| transition | Reorient | 2.2 | 0.71 | 1.33 |
| body | Move, settle, feel or look | 5.5 | 0.73 | 1.36 |
| reflection | Let a question land | 4.5 | 0.72 | 1.40 |
| breath | Notice unforced breathing or stay with a sound | 9 | 0.83 | 1.36 |
| silence | Practise without guidance | 14 | 0.78 | 1.45 |

Default bounds round to two decimals. The minimum is at least the listed lower limit. Specify both bounds together to override the multipliers. Equal minimum, preference and maximum lock a particular opportunity. These are editing defaults. Decide the length by trying the practice. A hand-written guided JSON manifest can use smaller minima, which `plan` flags for review.

The compiler refuses existing output names. Change a compiled manifest explicitly or import into a fresh working folder and compare before replacing it. Choose configured names with `--voice` and `--bed`. The default comes from the editorial settings. Use the `guided` policy for explicitly bounded intervals. The [natural](audio.md#natural-timing) and proportional target policies still work with earlier manifests.

## Test the reading

`plan` estimates from the profile before recordings exist. It checks the text, pronounced aliases and file placements. It needs no provider identity, credentials or generation request. A planning estimate can be wrong. When importing recordings, apply pronunciation in the original performance, remove substitution rules, document rights and use the [recording workflow](creator.md). Once every recorded cue is prepared, run the following before rendering.

```sh
meditate -w "$studio" inspect one-sound
meditate -w "$studio" sample one-sound --first detail --last carry --dry
```

These two commands assume a recorded profile and real prepared inputs. With the default mock or a synthesiser, `inspect` needs all the takes already in cache. It never generates missing ones. `inspect` checks source integrity, duplicate clips, audible edges, isolated sounds, transitions and the measured timeline. It makes no listening decision. Use [the ordinary review and authorisation steps](creator.md#produce-and-listen) before a full render. Keep the mock out of real media.

On a measured guided timeline the engine counts quiet already present at the tail of one clip and head of the next. The last rest extends to the end of the file. The initial lead belongs to the recording. The planner fits the remaining frames between the minimum and preferred gaps, or between preferred and maximum. Each share is proportional to available flexibility. Largest remainders resolve fractional frames. The planner leaves every word at its recorded speed. If the target is impossible, use the stated feasible range to change the content, take, bounds or duration. A long recorded hesitation cannot be removed by the planner.

Read `pacing.passages`, `pacing.rests` and the transcript together. For every action listen from the preceding sentence until after the return. Test conversational links separately from task time. An unusually fast short sentence deserves replay even where the session average is slow. An unusually slow question can sound like a test. Recheck breaths and consonants at each join. [Listen all the way through, document the decision and verify permissions](creator.md#audit-the-finished-mix).
