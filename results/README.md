# Measurements

All the figures of the project, and how to get them again. The sounds are not included: they are music and speech
recordings that belong to other people. Comments in the code name the campaigns by number (`run_012`, for example); the
number is given with each table below. The raw files of the campaigns contain the names of the recordings, so they are
replaced here by `corpus.csv`, where each file is only a number.

| File | Contents |
|---|---|
| `reproduction.json` | results of the original code on the 200 files of the report |
| `corpus.csv` | one line per file and per version: quality, and 1 or 0 for each change (message read or not) |

Quality measures:

- **SNR**, signal-to-noise ratio: higher means less added energy, heard or not.
- **NMR**, noise-to-mask ratio: how far the added noise lies below what the sound hides. Lower is better. It is a simplified
  estimate inspired by PEAQ (`murmark/metrics.py`), not PEAQ itself and not a listening test.
- **Frames above the threshold**: share of 46 ms frames where this estimate says the noise may be heard.

The secret key chooses the positions of the message. The default key was changed after run_024: the current version was
measured again on the corpus sample with the new one (run_025), the other campaigns used an earlier one.

Section 3 also counts temporal masking (a loud sound hides what comes just after it). Sections 2 and 4 do not, so their
values differ a little for the same embedding.

## 1. The report, reproduced (run_003)

The original code, unmodified, on the 200 files used in the report.

| | DCT | In the report | DWT+DCT | In the report |
|---|---|---|---|---|
| Mean SNR (dB) | 43.38 | 43.38 | 41.09 | 41.09 |
| Mean PSNR (dB) | 63.92 | 63.92 | 61.63 | 61.63 |
| Read after AAC 128 kb/s | 70 | 70 | 73 | 73 |
| Read after high-pass filter, 500 Hz | 198 | 198 | 194 | 194 |
| Read after MP3 128 kb/s | 179 | 179 | 163 | 163 |
| Read after noise, sigma 0.005 | 182 | 182 | 157 | 157 |
| Read after resampling to half the rate | 2 | 2 | 131 | 131 |

Figures 4.6 (70.9 / 29.1 %) and 4.8 (49.1 / 32.5 / 18.4 %) of the report are also found again.

Embedding fails on one file (number 196). The original tool still displays 200 files out of 200 and computes its averages on
the other 199.

```bash
python eval/run_baseline.py --workers 4
python eval/summarize_baseline.py results/run_NNN_baseline
```

## 2. Comparison on the same corpus (run_009, run_013, run_025)

The same 200 files, with the five changes of the report and ten others. File 196, on which the original embedding fails, is left
out: 199 files. The counts of DCT and DWT+DCT on the five changes of the report are exactly those of the report.

The version of Murmark measured here is the **previous one** (`BEST_CONV` in the code): the message is embedded in the
same way, with the same step and the same quality, but the error correction is weaker and the text is not compacted.

| Change | Murmark, previous version | DCT | DWT+DCT |
|---|---|---|---|
| None | 199 | not measured | not measured |
| MP3 128 kb/s | 199 | 179 | 163 |
| AAC 128 kb/s | 199 | 70 | 73 |
| High-pass filter, 500 Hz | 199 | 198 | 194 |
| Resampling to half the rate | 199 | 2 | 131 |
| Noise, sigma 0.005 | 190 | 182 | 157 |
| MP3 64 kb/s | 199 | 153 | 127 |
| AAC 64 kb/s | 198 | 60 | 56 |
| Raw AAC 128 kb/s (shifts the sound) | 197 | 0 | 0 |
| Opus 64 kb/s | 199 | 157 | 140 |
| Low-pass filter, 4 kHz | 199 | 0 | 5 |
| Band-pass filter, 500 to 4000 Hz | 199 | 0 | 1 |
| Volume halved | 199 | 198 | 196 |
| First 1.5 s cut off | 198 | 0 | 0 |
| Conversion to 48 kHz | 199 | 8 | 8 |
| MP3 128 kb/s, then noise and volume | 197 | 179 | 155 |
| Mean SNR (dB) | 31.8 | 43.4 | 41.1 |
| Mean noise-to-mask ratio (dB) | -14.3 | -8.0 | 3.1 |
| Frames above the masking threshold (%) | 4.4 | 61.8 | 69.5 |

False detections in the 200 unmarked files: none.

The **current version** was run on 25 of these files, drawn at random (`--sample 25 --seed 2026`), next to the others on the
same 25 files:

| Change | Murmark | Murmark, previous version | DCT | DWT+DCT |
|---|---|---|---|---|
| None | 25 | 25 | not measured | not measured |
| MP3 128 kb/s | 25 | 25 | 23 | 21 |
| AAC 128 kb/s | 25 | 25 | 9 | 7 |
| High-pass filter, 500 Hz | 25 | 25 | 25 | 25 |
| Resampling to half the rate | 25 | 25 | 0 | 15 |
| Noise, sigma 0.005 | 25 | 23 | 22 | 20 |
| MP3 64 kb/s | 25 | 25 | 20 | 16 |
| AAC 64 kb/s | 25 | 25 | 8 | 6 |
| Raw AAC 128 kb/s (shifts the sound) | 25 | 25 | 0 | 0 |
| Opus 64 kb/s | 25 | 25 | 21 | 20 |
| Low-pass filter, 4 kHz | 25 | 25 | 0 | 0 |
| Band-pass filter, 500 to 4000 Hz | 25 | 25 | 0 | 0 |
| Volume halved | 25 | 25 | 25 | 25 |
| First 1.5 s cut off | 25 | 25 | 0 | 0 |
| Conversion to 48 kHz | 25 | 25 | 3 | 3 |
| MP3 128 kb/s, then noise and volume | 25 | 25 | 22 | 19 |
| Mean SNR (dB) | 32.3 | 32.3 | 43.6 | 41.5 |
| Mean noise-to-mask ratio (dB) | -13.9 | -13.9 | -8.1 | 2.8 |
| Frames above the masking threshold (%) | 4.9 | 4.8 | 62.4 | 70.7 |

False detections in the 25 unmarked files: none. Twenty-five files are a small sample: the counts show that nothing was
lost, not that the message can always be read.

NMR and frames above the threshold are computed here without temporal masking (it was not measured for the original code in
this campaign). Two files failed in the first campaigns for lack of memory, one for each code, and were run again alone
(run_023, run_024). The first campaigns used the text shown in the report; the runs from 022 on use the example text of this
repository, of the same length. With the text of the report and the earlier key, this code gives the earlier figures again to
the last digit (checked on one file).

```bash
python eval/corpus_table.py
```

To measure again on your own files: `python eval/run_baseline.py --extra`, `python eval/run_improved.py --extra --compact`
(current version) and `python eval/run_improved.py --extra --base best_conv` (previous version).

## 3. Comparison on five development excerpts (run_020, run_021)

Five excerpts of 90 s that do not belong to the corpus. The settings were chosen on these same excerpts, so the table
compares methods; it does not predict a success rate.

| | DCT | DWT+DCT | Murmark, 80-byte text | Murmark, compact message |
|---|---|---|---|---|
| NMR (dB) | -10.0 | 3.6 | -15.3 | **-15.4** |
| Frames above the threshold | 31.7 % | 49.1 % | 3.0 % | 3.3 % |
| 10 usual changes | 22/50 | 18/50 | 50/50 | **50/50** |
| White noise 15 dB below the sound | 1/5 | 3/5 | 4/5 | 5/5 |
| 12 dB below | 1/5 | 1/5 | 4/5 | 4/5 |
| 10 dB below | 1/5 | 0/5 | 2/5 | 4/5 |
| 8 dB below | 0/5 | 0/5 | 2/5 | 2/5 |
| 6 dB below | 0/5 | 0/5 | 1/5 | 2/5 |
| MP3 32 kb/s | 0/5 | 0/5 | 4/5 | 5/5 |
| Opus 24 kb/s | 0/5 | 0/5 | 2/5 | 3/5 |
| AAC 48 kb/s | 1/5 | 0/5 | 5/5 | 5/5 |
| First 1.37 s cut off, then MP3 128 kb/s | 0/5 | 0/5 | 5/5 | 5/5 |
| Raw AAC 128 kb/s (shifts the sound) | 0/5 | 0/5 | 5/5 | 5/5 |
| Total of the 10 hard changes | 4/50 | 4/50 | 34/50 | **40/50** |
| Time to embed 90 s | 10.0 s | 18.3 s | 0.35 s | 0.35 s |
| Mean time to read | not measured | not measured | 0.36 s | 0.23 s |

The times were measured with five or six processes at once. Alone, on one excerpt, the current version embeds in 0.26 s and
reads in 0.10 s.

Usual changes: MP3 and AAC at 128, 96 and 64 kb/s, Opus 64 kb/s, high-pass filter at 500 Hz, resampling to half the rate,
noise of standard deviation 0.005.

```bash
python eval/fec_dev.py --set release
python eval/dev_original_quality.py
python eval/original_release_dev.py results/run_NNN_dev_original_quality/dev_original.json
```

## 4. How the settings were chosen

Always on the five development excerpts. The first run on the corpus (run_011) was stopped after 26 files because it showed a
weakness against noise in quiet speech; the correction was again chosen on the development excerpts.

**Embedding** (run_005 to run_014). Ten usual changes on five excerpts; beta is the strength, L the number of coefficients
per bit.

| Setting | NMR (dB) | Frames above the threshold | Messages read | Raw bit errors, 64 kb/s codecs | Noise 15 / 12 dB below |
|---|---|---|---|---|---|
| DCT of the report | -9.9 | 32.3 % | 22/50 | | |
| DWT+DCT of the report | 4.0 | 49.6 % | 18/50 | | |
| MDCT and STDM, beta 0.6, L 14 | -16.0 | 2.8 % | 38/50 | 0.224 | |
| beta 0.8 | -13.8 | 5.5 % | 50/50 | 0.138 | |
| with the guard before quiet passages | -14.7 | 4.6 % | 50/50 | 0.142 | |
| **with distortion compensation, beta 1.6 (kept)** | -14.4 | 4.6 % | **50/50** | **0.045** | 4/5, 2/5 |
| L 28, same distortion | -13.8 | 6.2 % | 50/50 | 0.113 | 2/5, 1/5 |
| whitening and interleaving | -16.3 | 2.3 % | 38/50 | 0.203 | |
| interleaving without whitening | -6.0 | 27.1 % | 50/50 | 0.047 | |
| no weighting by decision | -16.0 | 2.8 % | 34/50 | 0.250 | |
| 600 to 5500 Hz | -15.1 | 3.7 % | 36/50 | 0.269 | |

**Error correction and message length** (run_018, run_019). Same embedding; eight hard changes on five excerpts.

| Code | Message | Hard changes read |
|---|---|---|
| Convolutional, rate 1/3 (previous version) | 80 bytes | 15/40 |
| Convolutional, rate 1/3 | 48 bytes | 23/40 |
| Turbo, rate 1/3 | 80 bytes | 18/40 |
| Turbo, rate 1/3 | 48 bytes | 21/40 |
| Turbo, rate 1/5 | 80 bytes | 23/40 |
| Turbo, rate 1/5 | 48 bytes | 26/40 |
| Turbo, rate 1/5, weights started on the pilots | 80 bytes | 24/40 |
| **Turbo, rate 1/5, weights started on the pilots (kept)** | 48 bytes | **30/40** |
