# SoundMatch algorithm and defense notes

SoundMatch finds a short recording inside its local SQLite music library. It does not compare waveforms sample by sample and it does not call a remote recognition service.

## Processing steps

1. **Decode and normalize.** FFmpeg reads the source format, mixes channels to mono, resamples to 11,025 samples per second, removes the DC mean, and scales the peak. The stored MP3 is kept as supplied; decoding is for indexing and matching.
2. **Build a spectrogram.** SciPy computes a Hann-window short-time Fourier transform with a 2,048-sample window and 256-sample hop. Each frame describes how much energy appears at each frequency.
3. **Find local peaks.** In the 180–5,000 Hz band, SoundMatch keeps local maxima above a clip-relative floor. It caps the number of peaks in nearby frames so a loud chord does not flood the fingerprint list.
4. **Pair peaks.** Each anchor peak is paired with up to five later peaks. A target is 0.1–2.0 seconds after its anchor. This makes each landmark describe two frequencies and the elapsed frames between them.
5. **Make a fingerprint key.** The two frequency-bin numbers and a quantized time difference are packed into an integer. The database stores each integer with the track ID and the anchor's position in that track. The file's SHA-256 prevents importing the same bytes twice.
6. **Vote for an offset.** For a query, the engine looks up matching fingerprint keys. For each match it subtracts query time from library time. Matches from the right song tend to agree on the same time offset, so votes are grouped in 0.12-second bins. A candidate must meet calibrated vote, query-coverage, and lead-over-runner-up cutoffs to be accepted.
7. **Estimate the timestamp.** The strongest offset cluster estimates where the recorded excerpt begins in the identified song. Repeated choruses may create multiple plausible offset clusters; the inspector and CSV retain those alternatives.

## Why the method works

Compression, microphone response, and room acoustics can change absolute loudness while leaving many strong frequency landmarks recognizable. A matching pair of peaks is more distinctive than one peak alone. The matching offset provides a second check: unrelated songs can share some landmarks, but their matches usually do not line up at one consistent position.

The current constants are intentionally small and readable: FFT size 2,048, hop size 256, peak band 180–5,000 Hz, and a 0.12-second offset bin. They are implementation choices for this class project, not universal best settings.

## Evaluation method

The only prepared audio is the 33-track user playlist. For unknown-song rejection, ten playlist tracks are selected deterministically and removed from a temporary evaluation copy of the index. The remaining 23 tracks are known songs. The deployed application still indexes all 33.

Threshold calibration uses two 5-second excerpts per indexed song and four separated 5-second excerpts per held-out song. The final clean queries use different seeded positions. Calibration selects vote, coverage, and margin cutoffs on balanced known/unknown accuracy; the final queries are not used to choose cutoffs.

The benchmark evaluates 2, 3, 5, and 10-second excerpts, MP3 encoding at 32/64/128 kbps, and additive Gaussian noise at 0/10/20 dB SNR. Noise and re-encoding are reproducible transformations of the supplied playlist clips, not room recordings. It also compares unique-hash overlap with the top time-offset-vote candidate on the same known query set. Both values are top-1 song selection before the rejection cutoff.

The UI and CSV report the 23-track split's clean accuracy and unknown false-accept rate, plus a separate known-song score against the full 33-track application index. Recognition latency covers fingerprinting and SQLite matching of already-decoded samples; it excludes file decoding and browser upload time. Index size is the actual SQLite file size after the evaluation copy is vacuumed. Both winning-offset error and nearest-supported-alternative error are reported: a repeated chorus can make the strongest offset land on a different repetition even when the right song is found.

## Measured results

Results are generated locally by `python3 backend/scripts/evaluate_v1_1.py --dataset playlist` and saved in ignored `backend/data/evaluation/summary-playlist.json` and `results-playlist.csv`. The latest run's exact values are summarized in the root README. These values apply only to the fixed split and playlist; they are not evidence of accuracy on a broad music catalog.

## Questions for a project defense

**Why use a spectrogram?** A waveform gives amplitude over time. The spectrogram makes frequency changes visible in each short frame, which is a useful representation for music landmarks.

**What does the hop size control?** It sets the time step between adjacent STFT frames. Here, 256 samples at 11,025 Hz is about 23 ms. A smaller hop gives denser timing at a higher processing and storage cost.

**Why pair two peaks?** One peak may occur in many songs. Two frequencies plus their relative timing make a more selective landmark while remaining fairly stable after audio is recorded through a microphone.

**Why vote on time offsets?** A true excerpt match should put many landmark pairs at nearly the same location in the indexed track. Random shared frequencies usually produce scattered offsets.

**How does the system reject an unknown song?** It rejects a query when the leading candidate has too few votes, too little coverage, or too small a lead over the runner-up. The thresholds are calibrated on separate excerpts from the playlist split.

**What does the timestamp mean?** It is the estimated start position of the clip within the identified audio file, based on the strongest cluster of reference-time minus query-time votes.

**Why can repeated music give more than one timestamp?** A repeated chorus can contain nearly identical fingerprints at two different positions. SoundMatch keeps strong alternate offset clusters and reports ambiguity rather than claiming every offset is unique.

**What are the main limitations?** The supplied set has only 33 recordings, its licensing was not verified by the application, and all unknown examples come from the same playlist. Clean known accuracy is below the project target in this run. Results should not be generalized to commercial-catalog scale or real speaker/microphone conditions.
