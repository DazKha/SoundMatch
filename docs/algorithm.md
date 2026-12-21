# How SoundMatch recognizes a song

SoundMatch does not compare recordings byte by byte. A microphone recording and the indexed song usually differ because of room noise, speaker response, volume, compression, or recording position. Instead, SoundMatch describes repeated patterns in the sound as a set of small fingerprints.

## Processing steps

### 1. Decode and standardize audio

FFmpeg reads MP3, WAV, M4A, OGG, FLAC, and browser recording formats. It converts stereo to mono and resamples to 11,025 samples per second. The backend removes the mean value and scales the waveform peak to 0.95. Each audio sample then uses the same clock and amplitude range.

### 2. Build a spectrogram

An audio waveform describes pressure changes over time. A spectrogram describes how much energy appears at each frequency as time moves forward.

SoundMatch applies a Hann window and a 2,048-sample short-time Fourier transform (STFT), with a 256-sample hop. At 11,025 Hz, one hop is about 23.2 ms. Each column is a short overlapping window of sound; each row is a frequency bin.

### 3. Find local spectral peaks

The engine looks between 180 Hz and 5,000 Hz. A peak must be a local maximum in a nearby frequency/time neighborhood and clear an adaptive level based on the clip’s spectrogram. The implementation keeps at most six peaks in each three-frame region so a loud chord does not create too many similar points.

Peak locations form a sparse constellation map. The plot in Signal Inspector uses those actual points.

### 4. Pair peaks and make a deterministic fingerprint

For each anchor peak, the engine considers later peaks 0.1 to 2 seconds away. It chooses up to five targets from separate short time windows. A fingerprint stores the two frequency bins and their time difference.

The integer key packs these values:

```text
key = (anchor_frequency_bin << 16)
    | (target_frequency_bin << 6)
    | quantized_time_difference
```

The time difference is rounded to two STFT hops and capped at six bits. The key is deterministic: identical peak pairs make the same key on indexing and query processing. Fingerprint generation and matching are implemented in this project; FFmpeg, NumPy, and SciPy provide standard decoding and signal operations.

### 5. Index hashes in SQLite

Each SQLite fingerprint row contains a hash, track ID, and the anchor’s time within that track. An index on the hash finds candidate rows quickly. Track metadata stores title, artist, source/license fields, audio path, duration, SHA-256, and fingerprint count.

### 6. Vote for a track and time offset

When a query fingerprint matches a stored hash, it votes for:

```text
estimated_track_position = stored_anchor_time - query_anchor_time
```

If many pairs from a query agree on the same position, they create a strong cluster. Nearby 120 ms offset bins are merged. The track with the strongest cluster is the top candidate. The matcher also retains substantial alternative clusters: repeated passages can look alike at multiple song positions.

The calibrated 50-track cutoff is 48 cluster votes, at least 8% query coverage, and an 8% lead over the runner-up. These values are saved by the evaluation script; the code uses the same defaults when that file is absent. Thresholds are small-library values; adding a very different library may justify recalibration.

## Why time-offset voting helps

Counting shared fingerprints alone can favor a song that happens to share common frequency pairs. Offset voting asks whether those pairs also agree on a single time shift. A coherent performance produces many votes around one offset, while unrelated matches tend to scatter.

On the final 50-track query set, hash overlap identified 78/100 known clips correctly; offset voting identified 87/100. That is a nine-clip difference on a small generated dataset, not proof that one method always wins.

## Validation design

Threshold tuning uses 101 five-second known excerpts at independent positions, eight song excerpts from a separately held-out track, deterministic synthetic ambient noise, and generated speech when macOS `say` is available. Final evaluation uses different seeded clip positions, including four stratified positions from the held-out track. The runner changes one experimental condition at a time: duration, added 0 dB Gaussian noise, MP3 bitrate, unknown audio, and score type. It writes each query result to CSV.

Tests include random starts that are not aligned to the STFT hop, silence, a separate held-out song, synthetic environmental noise, and a generated spoken sentence. On this machine the clean final set identified 87/100 clips, and the held-out song was rejected 4/4 times. A 0 dB noise mix identified 11/100 known queries. The test set is too small and too uniform to claim general-purpose recognition.

## Defense questions and short answers

**Why convert stereo to mono?** The prototype matches a song, not its stereo position. Averaging channels reduces duplicated work while preserving the main music content.

**Why resample?** A fixed sample rate gives the database and every query identical frequency-bin meanings and predictable processing cost.

**Why use an STFT instead of one FFT for the whole song?** A whole-song FFT shows which frequencies exist but loses their order. The STFT preserves when frequency peaks occur.

**Why use peaks rather than every spectrogram value?** Peaks create a compact description that is less sensitive to overall volume and small background changes.

**What does an anchor-target pair add?** The two frequencies and their relative time make a more specific pattern than a single peak. Relative timing survives when a query starts partway through the song.

**What does the vote offset mean?** It estimates the position in the original song by subtracting the query-relative anchor time from the indexed anchor time.

**How do you reject an unknown song?** A candidate needs enough consistent votes, sufficient coverage of the query fingerprints, and a lead over the next track. Calibration and unknown examples help select these values.

**Why can a timestamp be ambiguous?** A chorus or repeated phrase may occur more than once. If several positions create strong clusters, the application returns alternatives and marks the estimate ambiguous.

**Why does heavy noise hurt?** Noise adds peaks that do not belong to the song and can cover the song’s useful peaks. In this pilot, 0 dB Gaussian noise only identified 11/100 known queries.

**What is the main limitation?** The pilot library contains a small set of rule-generated CC0 tracks. Results do not show how well the system recognizes diverse commercial recordings.

**Why is the implementation suitable for a small project?** It uses one Python process, SQLite, FFmpeg, NumPy, SciPy, and a small React client. There are no remote recognition APIs, model training, queues, or distributed services.
