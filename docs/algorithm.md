# SoundMatch algorithm and defense notes

SoundMatch finds a short recording inside its local SQLite music library. It does not compare waveforms sample by sample and it does not call a remote recognition service.

## Processing steps

1. **Decode and normalize.** FFmpeg reads the source format, mixes channels to mono, resamples to 11,025 samples per second, removes the DC mean, and scales the peak. The stored MP3 is kept as supplied; decoding is for indexing and matching.
2. **Build a spectrogram.** SciPy computes a Hann-window short-time Fourier transform with a 2,048-sample window and 256-sample hop. Each frame describes how much energy appears at each frequency.
3. **Find local peaks.** In the 180–5,000 Hz band, SoundMatch keeps local maxima above a clip-relative floor. It caps the number of peaks in nearby frames so a loud chord does not flood the fingerprint list.
4. **Pair peaks.** Each anchor peak is paired with up to five later peaks. A target is 0.1–2.0 seconds after its anchor. This makes each landmark describe two frequencies and the elapsed frames between them.
5. **Make a fingerprint key.** The two frequency-bin numbers and a quantized time difference are packed into an integer. The database stores each integer with the track ID and the anchor's position in that track. The file's SHA-256 prevents importing the same bytes twice.
6. **Vote for an offset.** For a query, the engine looks up matching fingerprint keys. For each match it subtracts query time from library time. Matches from the right song tend to agree on the same time offset, so votes are grouped in 0.12-second bins. Each cluster records raw votes and distinct query fingerprint instances supporting it. The winning cluster and song are ranked by distinct support, with raw votes as a tie-breaker. Coverage is distinct support divided by all query fingerprints. A candidate must meet calibrated vote, coverage, and distinct-support margin cutoffs to be accepted.
7. **Estimate the timestamp.** The strongest offset cluster estimates where the recorded excerpt begins in the identified song. Repeated choruses may create multiple plausible offset clusters; the inspector and CSV retain those alternatives.

## Why the method works

Compression, microphone response, and room acoustics can change absolute loudness while leaving many strong frequency landmarks recognizable. A matching pair of peaks is more distinctive than one peak alone. The matching offset provides a second check: unrelated songs can share some landmarks, but their matches usually do not line up at one consistent position.

The current constants are intentionally small and readable: FFT size 2,048, hop size 256, peak band 180–5,000 Hz, and a 0.12-second offset bin. The distinct-support margin is `(top distinct support - runner-up distinct support) / top distinct support`. The 12-second full-index acceptance cutoffs are 32 raw votes, 5% distinct query-fingerprint coverage, and a 59% distinct-support margin. Raw `vote_coverage` divides votes by query fingerprints and caps at one; several indexed matches for one query fingerprint can inflate it. Acceptance uses `coverage`, the share of distinct query fingerprint instances supporting the winning offset. Both measurements are available in the diagnostic and calibration CSV.

## Evaluation method

The app indexes only the 33-track user playlist. `evaluate_v1_1.py` retains the earlier split diagnostic: ten playlist tracks are removed from a temporary 23-track index and act as same-playlist unknowns. Its thresholds are written to `thresholds-playlist-split.json`, so this diagnostic cannot replace the app's deployed thresholds. `calibrate_full_index.py` calibrates against the full 33-track index using four separated 12-second excerpts from every indexed track and four excerpts from each of 16 distinct unknown recordings. The final test uses a different 12-second excerpt from every indexed track and one excerpt from each of 16 other unknown recordings. Unknown audio is query-only and is never imported into the app index.

Full-index calibration maximizes correct known accepts subject to at most 5% false accepts among its 64 unknown excerpts and at most one wrong known accept. It selected 32 votes, 5% distinct coverage, and a 59% distinct-support margin. The final known excerpts use different seeded positions, and final unknowns come from different recordings. The held-out final set is scored after the cutoffs are selected.

The benchmark evaluates 2, 3, 5, and 10-second excerpts, MP3 encoding at 32/64/128 kbps, and additive Gaussian noise at 0/10/20 dB SNR. Noise and re-encoding are reproducible transformations of the supplied playlist clips, not room recordings. It also compares unique-hash overlap with the top time-offset-vote candidate on the same 23-track diagnostic queries. Both values are top-1 song selection before the rejection cutoff.

The split UI and CSV report the 23-track diagnostic's clean accuracy and same-playlist unknown rejection, plus a separate known-song score on the full 33-track index using the split's diagnostic threshold. The full-index calibration writes a separate summary for independent unknown recordings and updates the app threshold. Recognition latency covers fingerprinting and SQLite matching of already-decoded samples; it excludes file decoding and browser upload time. Index size is the actual SQLite file size after the evaluation copy is vacuumed. Both winning-offset error and nearest-supported-alternative error are reported: a repeated chorus can make the strongest offset land on a different repetition even when the right song is found.

## Measured results

The split diagnostic is generated by `python3 backend/scripts/evaluate_v1_1.py --dataset playlist`. Full-index acceptance is calibrated by `python3 backend/scripts/calibrate_full_index.py` with separate unknown calibration and final test recordings. Summaries and thresholds are saved under ignored `backend/data/evaluation/`.

The new 12-second calibration used 132 known excerpts and 64 excerpts from 16 separate unknown recordings. The selected cutoff accepted 66 correct known calibration excerpts, no wrong known excerpts, and 3 unknown excerpts. On the separate final set, raw-vote ranking with the previous 32/12%/43% cutoffs produced 30/33 top-1 ranking, 17 correct known accepts, zero wrong known accepts, and 6 accepted unknowns. Ranking by distinct support and applying the calibrated 32/5%/59% cutoffs produced 32/33 top-1 ranking, 19 correct known accepts, zero wrong known accepts, and zero accepted unknowns. The `scores-full-index.csv` file has per-query scores for the current run.

The exact browser failure is saved at `backend/data/evaluation/mic-failure.webm`. FFprobe reports 11.699 seconds, mono Opus, 48 kHz. It produces 4,233 query fingerprints and 875 peaks. The top candidate is “Something Just Like This” (1,259 votes, 559 distinct supports, 13.2% coverage, offset +20.991 s); “Thinking Out Loud” ranks fourth. The correct song has a 144-support offset cluster at +8.916 s and a stronger 249-support cluster at +204.127 s. The top candidate passes the vote and coverage cutoffs, but its 36.7% lead fails the 59% margin cutoff. Lowering that cutoff enough to accept this result would accept the wrong song.

The indexed “Thinking Out Loud” MP3 matches the supplied playlist file byte-for-byte (SHA-256 `fe42d88170425ffabbbf757860153d300c01f495eaf82b5933eb1bdc36bf3cc1`). A clean 11.7-second excerpt from 0 s ranks the correct song first (452 distinct supports), but is rejected at a 31.6% lead. A clean excerpt from +8.916 s is accepted at that offset with 1,074 supports and a 63.7% lead. The microphone clip has just 144 supports at the same offset. Its lower 180–500 Hz magnitude and extra detected peaks show a capture-spectrum difference; the exact-hash alignment is evidence for audio from the indexed version, making a different version less likely but not ruling it out. The weak support and shifted strongest cluster point to capture-chain changes and uncertain segment alignment. The margin rule correctly prevents a false accept, and this alignment does not establish that playback began at 0 s.

The UI offers a download link for the exact MediaRecorder blob sent to `/api/recognize` and now requests `autoGainControl: false`, as well as disabled echo cancellation and noise suppression. Four earlier 12-second speaker-to-microphone recordings plus the supplied failure all have incorrect top-1 rankings and are rejected (0/5 correct top-1, 0/5 correct accepts, 0/5 wrong accepts, 5/5 known rejections). No unknown microphone recordings are available. In a same-playlist 12-second check against a temporary 23-track index, exact hashes gave 22/23 clean known top-1 rankings, 13/23 correct accepts, zero wrong accepts, 10/23 known rejections, and zero false accepts among 10 held-out playlist clips. A separate run of the official 5-second split evaluator calibrated 64 votes, 4% coverage, and a 50% margin from 46 known and 40 held-out excerpts; its final split accepted 19/23 known clips correctly, had zero wrong known accepts and 4 known rejections, and falsely accepted 1/10 held-out playlist clips.

A query-side prototype allowing ±1 FFT-bin tolerance ranked the supplied failure correctly, but the lead was only 1.3%; with the deployed cutoff it accepted 0/23 clean known clips and rejected all 10/10 unknown clips. This broad tolerance was not adopted because it did not preserve a usable confidence margin. The new browser capture constraint applies only to future recordings; these saved captures predate it, and no controlled before/after microphone capture has been measured. Results apply to this 33-track playlist and small held-out set, not a broad music catalog.

The generated 12-second physical test files and databases remain under ignored `backend/data/`. The original recording can be downloaded from the app and diagnosed with FFmpeg directly; WebM/Opus does not need WAV conversion. These measurements apply only to this playlist and small local unknown sample; they are not evidence of accuracy on a broad music catalog.

## Questions for a project defense

**Why use a spectrogram?** A waveform gives amplitude over time. The spectrogram makes frequency changes visible in each short frame, which is a useful representation for music landmarks.

**What does the hop size control?** It sets the time step between adjacent STFT frames. Here, 256 samples at 11,025 Hz is about 23 ms. A smaller hop gives denser timing at a higher processing and storage cost.

**Why pair two peaks?** One peak may occur in many songs. Two frequencies plus their relative timing make a more selective landmark while remaining fairly stable after audio is recorded through a microphone.

**Why vote on time offsets?** A true excerpt match should put many landmark pairs at nearly the same location in the indexed track. Random shared frequencies usually produce scattered offsets.

**How does the system reject an unknown song?** It rejects a query when the leading candidate has too few votes, too little distinct query-fingerprint support at one offset, or too small a distinct-support lead over the runner-up. App thresholds are calibrated on the full 33-track index with query-only unknown recordings that are separate from the final unknown test.

**What does the timestamp mean?** It is the estimated start position of the clip within the identified audio file, based on the strongest cluster of reference-time minus query-time votes.

**Why can repeated music give more than one timestamp?** A repeated chorus can contain nearly identical fingerprints at two different positions. SoundMatch keeps strong alternate offset clusters and reports ambiguity rather than claiming every offset is unique.

**What are the main limitations?** The supplied set has only 33 recordings and its licensing was not verified by the application. The full-index rule accepted 19/33 final known excerpts, with zero wrong known accepts and zero accepted of 16 separate unknown recordings. The previous raw-vote rule on those same windows accepted 17/33 known excerpts and six unknowns; top-1 ranking was 30/33. All five available physical microphone captures are rejected; the exact supplied clip ranks the wrong song first. The new browser gain-control constraint has not yet been validated with a fresh capture. Results should not be generalized to commercial-catalog scale.
