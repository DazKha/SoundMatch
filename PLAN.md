# SoundMatch release plan

1. Preserve the 33-track playlist, existing recordings and original index. Verify unique audio digests and the unverified license label.
2. Compare bounded offset windows using the old index. Evaluate changes to peak selection and pairing on separate rebuilt indexes.
3. Calibrate on clean examples, query-only unknown recordings and saved development microphone captures. Test on separate clean positions, separate unknown music and fresh physical microphone captures.
4. Validate the FastAPI routes and production frontend build. Exercise recognition, library preview, signal plots, microphone recording and CSV export. Keep Evaluation Lab split thresholds separate from the full-index settings.
5. Keep the demonstration offline with verified local audio excerpts. Write the algorithm explanation and demo guidance in Vietnamese.
6. Verify the release on `codex/soundmatch-v1.1` and retain the baseline snapshot under ignored `backend/data/experiments/`.

The isolated playlist reset imported 33 files with zero duplicates or errors and preserved its saved recording. The final index contains 2,803,049 fingerprints. On the final 12-second set, clean top-1 and correct acceptance both reached 33/33, with 16/16 unknown clips rejected. The browser verified five fresh recordings through the tested MacBook microphone path, plus a second “Firework” excerpt in the deployed app.

See [README.md](README.md) for reproduction commands and [docs/DEMO.md](docs/DEMO.md) for the demonstration sequence.
