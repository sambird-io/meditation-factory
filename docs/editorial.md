# From a brief to a listening script

Start with [A Gentle Start](../examples/demo/a-gentle-start.json). Read the spoken text aloud at an easy conversational pace. Mark where a listener needs time to find something, make a choice or simply rest. Write one invitation at a time. A concrete detail such as the seam of a sleeve can carry more meaning than several adjectives. Remove promises about how the listener will feel.

## Editing the manifest

Each JSON file describes one script and arrangement. Keep it in a private, versioned workspace. Print the full contract with `meditate schema manifest`. Use `meditate -w "$studio" plan ID` to check the script in its editorial context.

| Fields | Creator decision |
| --- | --- |
| `id`, `version` | Keep the stable slug across releases. Increment the positive integer for each new edition. Slugs use 1–80 lower-case ASCII letters, digits, underscores or hyphens, beginning with a letter or digit. |
| `brief`, `prompt_version`, `objective` | Preserve the original request, how the text was prepared and the emotional intention. Revise the objective to reflect the actual piece. |
| `title`, `description`, `audience`, `language`, `category`, `tags`, `safety`, `artwork` | Check these as public copy. Use a language tag such as `en-GB`. Artwork is an optional public HTTPS address or relative catalogue path without credentials or query parameters. Supply the artwork separately. |
| `credits` | Optional public `narrator`, `license` notice and `attribution` list. Keep private IDs, ledger references and reviewer names out. Editorial exclusions also apply to these fields. |
| `calibration_wpm`, `arrival_s` | Start with `[85, 105]`. Use an authored arrival of 0–30 seconds only with guided timing. |
| `narration`, `ambience`, `target_s` | Select named workspace profiles and the planned duration in seconds. |
| `timing`, `purpose` | Use [guided timing](guided.md) for bounded actions across seven stages. Choose `natural` for conversational delivery with purpose-specific rests or `target` to distribute remaining time. Set morning, grounding, reflective, breathing or sleep. |
| `opening`, `closing`, segment `direction` | Private notes for the performer and listener reviewing the take. The included speech adapter does not interpret freeform direction. Configure the mix fades separately. |
| `segments` | Each entry has a unique slug, spoken `text`, optional `direction` and `pause_s`. Keep IDs stable through edits. Use a non-negative number of seconds after a take, including the final take. Omit or set to `null` for a flexible gap. Use a separate take for a precisely timed gap. |

With guided timing, every passage has a `rest` object. Use `stage`, `kind`, a concrete `action` and `min_s`, `preferred_s`, `max_s`. Write the question or movement first, then determine how long it needs. Other timing policies use either a fixed `pause_s`, a relative `pause_weight` or a natural `pause_for`. Use one policy per manifest and one type of pause per passage. Keep any `trim_db` exception on the affected segment. Mark decisions about the spoken text separately from changes to the mix.

## What the local writer can do

The offline writer recognises English minute requests such as “ten-minute” or “7.5 minutes”, with a three-minute fallback and an explicit seconds override. It selects original passages for morning, evening, overwhelm or grounding. Longer requests add sensory exercises, then lengthen the spaces. Check the planned pauses, particularly for long sessions. The writer does not interpret every nuance, infer a voice from an accent request or translate copy. Write a bespoke script by importing plain text with a blank line between takes. Directions belong in the manifest.

For a specific style or another language, add an `editorial` object to the workspace. This example assumes a configured bed named `rain`. Passage lists provide the complete spoken sequence. The first matching keyword in document order wins. A configured passage collection with no match requires an edit or import. Category matching falls back to the first configured category. Audience matching falls back to `audience`. Confirm both before review.

```json
{
  "editorial": {
    "language": "en-GB",
    "audience": "Adults",
    "audiences": ["Adults"],
    "categories": ["Grounding", "Reflection"],
    "prompt": "Offer a choice of looking or listening.",
    "prompt_version": "room-2",
    "style": "Speak as if to one person sitting nearby.",
    "forbidden": ["perfect calm", "color"],
    "required": ["if you like"],
    "narration": "default",
    "ambience": "quiet",
    "ambience_keywords": {"rain": "rain"},
    "passages": {
      "window": [
        "Settle where you can safely pause. You can stop at any time.",
        "If you like, look towards a window. Or listen for a sound from outside.",
        "When you're ready, take in the room again."
      ]
    }
  }
}
```

The local writer uses the prompt as the objective and the style as a performance note. A separate writer implementing `DraftProvider` can interpret those fields when composing copy. [Ollama](https://docs.ollama.com/capabilities/structured-outputs) supports schema-constrained responses locally. [OpenAI](https://developers.openai.com/api/docs/guides/structured-outputs) offers structured generation through a hosted API. Both require model-specific testing and validation. A hosted writer would also need explicit budgeting and permission to send private text. Neither service is invoked here. Validate any generated JSON with `Manifest.model_validate_json`, retain the prompt and model revision privately, then run the ordinary review workflow.

## Review before synthesis

The checker compares the declared language and configured taxonomy, finds repeated segments and longer repeated sentences, flags performance markup and screens selected English phrases about unsafe breathing, medical claims and coercion. Required phrases apply to speech. Forbidden phrases also apply to descriptive copy. Checks ignore punctuation and case. Add specialist `ContentCheck` callables alongside `review` when integrating the Python engine.

These are incomplete heuristics. They can miss paraphrases and flag negated advice. A human reviewer fluent in the target language must assess pronunciation, regional usage, tone, accessibility, repetitions, duration and suitability for this audience. Provide an alternative to closing the eyes or following the breath. Let people opt out. Avoid forced breathing and breath retention. Never suggest replacing care, addiction treatment, supervised detoxification or emergency help. Arrange qualified review for specialist audiences. [NCCIH](https://www.nccih.nih.gov/health/meditation-and-mindfulness-effectiveness-and-safety) discusses adverse experiences and cautions against delaying care. [NHS breathing guidance](https://www.nhs.uk/mental-health/self-help/guides-tools-and-activities/breathing-exercises-for-stress/) emphasises comfort.

## Design evidence

[Headspace](https://www.headspace.com/content/meditation/body-scan/47) presents a concrete technique with multiple durations. [Insight Timer](https://help.insighttimer.com/support/solutions/articles/67000722612-content-creation-making-the-most-of-the-lengths-filter-on-insight-timer) helps creators plan around length filters. [Calm](https://support.calm.com/hc/en-us/articles/360016390734-Using-Calm-s-Content-to-Fall-Asleep) offers several types of listening for bedtime. [Meditopia](https://meditopia.com/en/content-licensing) groups content around specific needs and series. These patterns informed the independent controls for duration, themes, listening context and background layers. The product descriptions establish available features. They do not establish clinical benefit or explain retention. Test the original scripts and performances with intended listeners before scaling a collection.
