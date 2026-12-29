# Security and rights

Report vulnerabilities using GitHub private vulnerability reporting if enabled. Otherwise contact the maintainer privately via their GitHub profile contact method. If no route is available, open an issue requesting a private contact without including vulnerability details. Never post tokens, private audio, scripts or personal information.

This release assumes a trusted single operator or trusted team and a local filesystem. Anyone who can edit the workspace can forge state, bypass reviewer names, change budgets or modify media. Restrict access and use encrypted backups. Run only trusted binaries and extensions. Inspect incoming manifests and audio in isolation. Keep FFmpeg and native codecs patched. Do not process arbitrary uploaded files on a server.

Keep the entire consumer workspace outside the source checkout. Use a private secrets manager and a provider key with limited scope and a hard account cap. Do not put identifiers or keys into manifests. Never send sensitive or identifiable text to a hosted service without authorisation, an appropriate data handling agreement and retention review. The speech request includes the spoken text after pronunciation substitutions, selected model and settings, any configured pronunciation dictionary locators and, when enabled, adjacent script context. The voice identifier goes in the API path. Local inputs, output paths, cost records and logs can still contain private data. Provider request IDs and character-cost headers can be retained for reconciliation. Treat these records, the spoken text, audition files and word evidence as private. Sanitise reports before sharing. Rotate exposed keys and review provider history.

Use only the live catalogue and its referenced assets for application deployment. Keep scripts, stems, ledger, takes and sandbox private. Verify public-facing fields and rights before approval. Archive evidence for all licences, including credits, modification rights, territories, commercial use, subscription status and any withdrawal requirements.

## Dependency review

This project ships Python source and original JSON examples. It does not vendor models, FFmpeg, musical assets or a runtime environment. The development review covered the direct runtime packages and notable native components.

| Component | Licence considerations |
| --- | --- |
| Pydantic 2 | MIT. Check resolved core and typing dependencies with each release. |
| NumPy 2 and SciPy 1 | BSD family with additional bundled notices. Binary builds may include BLAS, compilers and other runtimes with separate terms. |
| SoundFile 0.14 | BSD 3-Clause wrapper. Binary wheels may include [libsndfile](https://github.com/libsndfile/libsndfile) under LGPL terms. |
| `imageio-ffmpeg` (optional) | Its Python wrapper and bundled platform executable have separate terms. Inspect the actual executable and notices before redistributing a runtime. |
| [FFmpeg](https://ffmpeg.org/legal.html) | External executable. Build flags affect LGPL, GPL or other restrictions. Check the actual build before bundling. |
| pytest, Ruff, pip-audit and detect-secrets | Development tools only. Review resolved versions and advisories in CI. |

Preserve notices and assess all native libraries before shipping binaries or containers. Recheck exact dependencies, licences and vulnerability reports for every distribution. The repository's Apache 2.0 terms do not convey voice, music, model, performer, trademark or generated-output rights. This inventory is a technical review, not legal clearance.
