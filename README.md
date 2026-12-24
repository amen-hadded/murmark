# Murmark

Hides a message in a sound and reads it back **without the original file**, even after MP3 or AAC compression, added noise, a filter or a cut.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/bench-night.webp">
  <img src="docs/bench.webp" alt="The test bench: the original sound, the marked one, the same after MP3 compression, and the message read back piece by piece">
</picture>

The name joins *murmur* and *mark*. The project starts from the watermarking method of my final-year project at Smart Tunisian Technoparks (S2T), for my bachelor's degree at ISET'Com (2025), published in [audio-watermarking](https://github.com/amen-hadded/audio-watermarking). Murmark first runs the original code again and finds the same figures as the report. It then replaces the method with a more robust one and compares the two.

[Version française, plus détaillée](README.fr.md)

## How it works

1. The message gets a CRC-32 checksum, then a turbo code: 5 bits are sent for each bit of the message.
2. The sound goes through a transform with overlapping blocks (MDCT). Only the band from 600 to 4200 Hz is used, because compression and filters damage it least.
3. Each bit moves a combination of 14 coefficients by a small step. The step follows the local level of the sound, so nothing is added to silences.
4. A secret key chooses every position. Without it, nothing is found.
5. Known pilot bits show whether a sound is marked, and find the message again after a cut. The message is repeated over the whole sound, and all the copies are added up.

## Results

Messages read, out of the same 199 files as in the report:

| Change made to the marked sound | DCT (report) | DWT+DCT (report) | Murmark, previous version |
|---|---|---|---|
| MP3, 128 kb/s | 179 | 163 | **199** |
| MP3, 64 kb/s | 153 | 127 | **199** |
| AAC, 128 kb/s | 70 | 73 | **199** |
| AAC, 64 kb/s | 60 | 56 | **198** |
| Opus, 64 kb/s | 157 | 140 | **199** |
| High-pass filter, 500 Hz | 198 | 194 | **199** |
| Low-pass filter, 4 kHz | 0 | 5 | **199** |
| Resampling to half the rate | 2 | 131 | **199** |
| Noise, sigma 0.005 | 182 | 157 | **190** |
| First 1.5 s cut off | 0 | 0 | **198** |

No message was found in the unmarked files. The two columns of the report match its published figures exactly for the five changes it tested.

The previous version embeds the message in the same way as the current one but corrects fewer errors. The current version was run on 25 of these files, drawn at random: it read the message after every change, noise included. All the figures, and how the settings were chosen, are in [results/](results/README.md).

**Limits.** Changes of speed or pitch, recording a loudspeaker with a microphone and strong dynamic compression are not covered. Very loud noise destroys the message, and so do some changes on sounds of about 20 seconds. The sound must last at least 5.4 seconds (8.7 for an 80-byte text). Murmark adds more energy than the methods of the report (mean signal-to-noise ratio of 31.8 dB, against 43.4 and 41.1) but places it where the sound hides it better, according to a simplified estimate. No listening test was done, and resistance to someone who knows the method and tries to erase the message was not studied.

## Run it

You need Python 3.10, 3.11 or 3.12 and [ffmpeg](https://ffmpeg.org/). On Linux, also install `python3-tk`. So far it has only been tried on Windows 11 with Python 3.12.

```bash
git clone https://github.com/amen-hadded/murmark.git
cd murmark
pip install -r requirements.txt
python -m murmark
```

The test bench opens at http://127.0.0.1:8765, in English or French, and works offline. Mark a sound, attack it, and see which parts of the message survive. The three example sounds are computed by the program; drop your own file on the page to use it.

![Nineteen changes on three methods, for the first example sound](docs/attacks.webp)

From the command line:

```bash
python -m murmark embed song.mp3 marked.wav --text "Any text, up to 80 bytes" --key "my secret"
python -m murmark extract marked.wav --key "my secret"
```

Always choose your own key: the default one is in this code, so anyone could read the message.

## Tests

```bash
pip install pytest
python -m pytest tests -q
```

## Contents

| Path | Contents |
|---|---|
| `murmark/` | the method (`improved.py`), the command line, the local server and its page (`web/`, no external library) |
| `original_code/` | the code of the report, unmodified, used for the comparison |
| `eval/`, `results/` | measurement scripts, figures |
| `tests/` | method, command line, server, translations |
