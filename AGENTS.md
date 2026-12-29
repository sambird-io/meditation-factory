# Working in Meditation Factory

Read [requirements](docs/REQUIREMENTS.md), [status](docs/DELIVERY_STATUS.md) and [acceptance](docs/ACCEPTANCE_CRITERIA.md) first. Check the [architecture](docs/ARCHITECTURE.md), [decisions](docs/DECISIONS.md) and [creator workflow](docs/creator.md) before changing a contract. The older [plan](docs/plan.md) is historical.

- Keep the public engine generic. Use original, non-proprietary examples and temporary workspaces. Store private inputs, profiles, identifiers, licences, recordings, exports, API secrets and reviewer evidence outside this checkout. Do not edit consuming applications.
- Preserve zero default spend, per-attempt reservations, verified cache reuse and explicit retakes. No paid request without an approved numeric limit and rights. Keep network traffic out of tests. Do not infer permission from credentials.
- Separate text, speech, DSP, technical QA, listening and delivery. Never simulate listening, permission or approval on an actual recording. Only synthetic fixtures can exercise positive release gates. Mock media stays in the sandbox. Publishing to people requires explicit owner approval.
- Work from a failing behaviour or measurable acceptance test. Keep fixes small, run focused regressions and then [the full checks](CONTRIBUTING.md). Record outcomes, compatibility and real limitations in the delivery record. Use a separate reviewer for material changes.
- Use focused conventional commits. Inspect status and show messages and paths for approval before committing or pushing. Preserve other people's work. Never use a history rewrite to prepare a release.
