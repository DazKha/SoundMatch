# How SoundMatch recognizes a song

SoundMatch compares a short recording with fingerprints stored for indexed tracks. A query can start anywhere in a song and may contain microphone noise or compression, so the system looks for small frequency patterns that recur in the same order.

## Processing the audio

### 1. Decode and standardize

FFmpeg decodes the uploaded or indexed file, averages it to mono, and resamples it to 11,025 samples per second. The backend replaces non-finite values, removes the mean, and scales the largest absolute sample to 0.95. This gives indexing and recognition a shared sample rate and amplitude convention.

### 2. Make a spectrogram

The short-time Fourier transform (STFT) measures frequency energy in overlapping windows. SoundMatch uses a 2,048-sample Hann window and moves it forward by 256 samples at a time. At 11,025 Hz, each step is about 23.2 ms. The output is a matrix: columns are time frames and rows are frequency bins.

The spectrogram is calculated with SciPy. The Signal Inspector displays this calculated output, rather than an illustration.

### 3. Find local peaks

The peak detector searches between 180 Hz and 5,000 Hz. It converts magnitudes to decibels and keeps local maxima in a 9-bin-by-3-frame neighborhood if they are at least 7 dB above the 65th percentile of the clip's magnitudes. It then keeps at most six peaks for each three-frame time bucket.

A peak is a strong point in the spectrogram. The retained peaks form a sparse constellation map, which is easier to store and match than every spectrogram cell.

### 4. Pair peaks into fingerprints

For each peak called an anchor, the engine looks for later target peaks between 0.10 and 2.0 seconds away. It takes at most five targets, choosing them from separate short time windows so a dense chord does not dominate. A fingerprint records the two frequency bins and the time difference between the peaks.

The values are packed into a deterministic integer:

```text
key = (anchor_frequency_bin << 16)
    | (target_frequency_bin << 6)
    | min(63, round(delta_frames / 2))
```

Frequency bins and relative timing are more stable than raw audio samples under changes in volume and encoding. The bin pair and time gap make a more specific pattern than a single peak. SoundMatch implements this pairing and key generation itself; FFmpeg, NumPy, and SciPy handle decoding and standard signal operations.

### 5. Build the SQLite index

For each indexed track, SQLite stores each fingerprint key, its track ID, and the anchor's time in the full track. Hash and track indexes support lookup and library operations. Track rows also keep metadata, collection, source and license details, duration, audio path, SHA-256, and fingerprint count.

A repeated import of the same bytes is detected by SHA-256 before another track or set of fingerprint rows is written. Audio, the database, and generated evaluation files are kept outside Git.

### 6. Match a query and estimate the timestamp

The query goes through the same processing and fingerprint steps. For each query key found in SQLite, SoundMatch compares the stored anchor time with the query-relative anchor time:

```text
candidate song position = stored anchor time - query anchor time
```

If several matching fingerprints produce similar positions, they vote for one time offset. Positions are first grouped into 120 ms bins, then neighboring bins within three bins are merged. The winning cluster supplies the candidate track, vote count, and median offset. Strong alternative clusters are kept because repeated choruses or phrases can match at multiple places.

Coverage is the winning cluster's vote count divided by the number of query fingerprints, capped at 1. The top candidate is returned only if it meets the minimum votes, minimum coverage, and minimum lead over the runner-up. The lead is `(top votes - runner-up votes) / top votes`. Otherwise the query is rejected as unknown or inconclusive.

Thresholds are calibrated independently for each collection from fixed-seed known and unknown excerpts. Calibration excerpts and final benchmark excerpts use separated positions. The final combined-library fallback thresholds are 128 votes, 6% coverage, and a 60% lead. The generated-only thresholds are 96, 8%, and 25%; the licensed-only thresholds are 96, 6%, and 60%. A threshold file produced by the latest evaluation run is used by the running app; the source constants provide the combined fallback when no file exists.

## Evaluation results and their limits

The V1.1 final clean set uses one five-second query for each indexed track and 11 unknown queries: 10 separate licensed recordings and one generated holdout. The combined index contains 70 tracks: 50 generated benchmark tracks and 20 licensed Kevin MacLeod tracks. The other 10 licensed recordings are not in the index and act as unknowns.

| Index | Correct known IDs | Licensed unknowns rejected | Generated unknown rejected | Mean recognition time* |
| --- | ---: | ---: | ---: | ---: |
| Generated, 50 tracks | 42/50 (84%) | 10/10 | 1/1 | 76.3 ms |
| Licensed, 20 tracks | 17/20 (85%) | 9/10 | 1/1 | 64.0 ms |
| Combined, 70 tracks | 51/70 (72.9%) | 9/10 | 1/1 | 110.7 ms |

\*Recognition time is measured after audio has been decoded and excludes FFmpeg file decoding. The combined index's 9/10 licensed unknown rejection is a 10% false-accept rate on this small set. *Oppressive Gloom* was accepted as *At Rest*. The result meets the 90% unknown-rejection target for this sample but misses the 90% clean known-ID target.

Reviewing the final combined query CSV shows that all 19 missed known queries were rejected as unknown rather than assigned a wrong known track. This is consistent with the conservative rejection cutoff: on the combined known set, the matcher prefers an unknown result over returning a low-confidence song. The separate false accept is the unknown *Oppressive Gloom* query, which passed the cutoff as *At Rest*.

On the same known queries, counting shared hashes without time-offset voting selected the correct track for 40/70 queries. Time-offset voting selected 51/70. For correctly identified combined queries, the top offset error had a 0.150 s mean and 0.005 s median. If the nearest strong alternative offset is allowed for repeated sections, error was 0.005 s median and 0.013 s at the 95th percentile.

The evaluation also varies query duration, MP3 bitrate, and deterministic Gaussian noise, and writes one row per query to CSV. For the combined index, correct known IDs were 24/70 at two seconds, 37/70 at three seconds, and 44/70 at ten seconds; the five-second final result was 51/70. At 0 dB signal-to-noise ratio, only 2/70 known queries were identified. Noise and compression are synthesized conditions, not recordings captured in different rooms.

This is a small, narrow sample. The licensed collection has one artist, the chart manifest has no authorized commercial audio, and ten unknown tracks are too few to estimate real-world false-accept performance reliably. A 90% validation target is an engineering goal, not a claim based on these results.

## Questions for a project defense

**Why convert stereo to mono?** The task is to identify the song, not its stereo placement. Averaging channels cuts the processing size while retaining the main music content.

**Why resample every file?** A fixed sample rate gives all frequency bins the same meaning and keeps the index and query processing consistent.

**Why use an STFT instead of one FFT for the whole song?** A single FFT loses the order of sounds. The STFT shows how frequency energy changes over time.

**Why keep peaks instead of all spectrogram values?** Peaks form a compact description and are less sensitive to overall loudness than raw waveform samples.

**Why pair an anchor with a later peak?** The frequency pair and time gap describe a pattern. The relative timing still works when a recording begins partway through a song.

**Why vote for a time offset?** Unrelated hash matches usually imply scattered offsets. A real excerpt tends to produce many matches that agree on one song position.

**How does unknown rejection work?** The top track needs enough votes, enough coverage of the query fingerprints, and a clear lead over the runner-up. Thresholds are selected using separate calibration excerpts.

**Why can a timestamp be ambiguous?** Songs repeat sections. Two different positions may contain the same pattern, so the application can expose multiple strong offset clusters.

**Why is recognition worse in noise?** Noise can create new peaks or cover the song's peaks. The 0 dB test leaves the song and noise at equal RMS levels and only 2/70 combined known queries passed.

**What is the main limitation?** The measured library is small and not diverse. It contains no authorized recordings from the 50 chart entries, so these numbers do not establish performance on a commercial catalog.
