<p align="right">English | <a href="README.fr.md">Français</a></p>

# Murmark

**Ten people received your song before its release. One of them put it online. Which one?**

Murmark hides a message in the sound itself, a different one in each copy. Cut the file, turn it into MP3, filter it, add noise: the message can still be read, without the original.

[![Tests](https://github.com/amen-hadded/murmark/actions/workflows/tests.yml/badge.svg?event=push)](https://github.com/amen-hadded/murmark/actions/workflows/tests.yml)
[![MIT licence](https://img.shields.io/badge/licence-MIT-1f3fb0)](#licence)
[![Python 3.12 or 3.13](https://img.shields.io/badge/python-3.12_or_3.13-1f3fb0)](#try-it)
[![Works offline](https://img.shields.io/badge/works-offline-1f3fb0)](#try-it)
[![The page speaks English and French](https://img.shields.io/badge/page-English%2C_Fran%C3%A7ais-1f3fb0)](README.fr.md)

![The story in four lines. Your song. Copy 7 gets its own message: "Copy 7 of 10, for Alex". The copy is found online, with 3 seconds cut off and compressed to MP3. Murmark reads: "Copy 7 of 10, for Alex"](docs/demo.webp)

<sub>Alex is made up. The rest is real: an example sound of the project, marked, cut, turned into MP3 at 64 kb/s, then read by the program. About three pieces of the message out of ten come out wrong, and the error correction still gives the exact text.</sub>

| | |
|---:|:---|
| **199&nbsp;of&nbsp;199** | recordings still give their message after MP3 or AAC at 128 kb/s. The better of the two methods I started from: 179 after MP3, 73 after AAC |
| **198&nbsp;of&nbsp;199** | when the first second and a half is cut off. Before: none |
| **0** | message "found" in 200 recordings that carry none |
| **0.3&nbsp;s** | to mark a minute and a half of sound, on a laptop, without a graphics card |
| **0&nbsp;bytes** | of your sound leave your computer |

<sub>These counts come from the previous version of Murmark, which corrects fewer errors. The current one was run on 25 of these recordings, drawn at random: it read the message after each of the 15 changes.</sub>

## Try it

You need [Python](https://www.python.org/downloads/) 3.12 or 3.13, and [ffmpeg](https://ffmpeg.org/download.html), which reads and writes the sound files:

- on Windows, `winget install Gyan.FFmpeg`, then open a new terminal;
- on macOS, `brew install ffmpeg`;
- on Debian or Ubuntu, `sudo apt install ffmpeg python3-tk`.

```bash
git clone https://github.com/amen-hadded/murmark
cd murmark
pip install -r requirements.txt
python -m murmark
```

A page opens in your browser. Choose one of the three example sounds or drop your own, hide a message, attack the sound, and watch which pieces survive. It works offline, in English or French.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/bench-night.webp">
  <img src="docs/bench.webp" alt="The page: the original sound, the marked one, the same after MP3 compression, and the message read back piece by piece">
</picture>

Can you hear the message? The page has a blind test: ten tries to tell the marked sound from the original.

In the terminal, two commands are enough:

```bash
python -m murmark embed song.mp3 copy7.wav --text "Copy 7 of 10, for Alex" --key "my secret"
python -m murmark extract copy7.wav --key "my secret"
```

Always choose your own key: the default one is in this code, so anyone could read the message. At each change, GitHub runs the tests on Windows and Linux, with Python 3.12 and 3.13. They also passed on macOS (Python 3.12, December 2026). The page itself has only been used on Windows 11 so far.

## Your turn: who leaked this one?

[docs/leaked.mp3](docs/leaked.mp3) is another of the ten copies. It was cut at both ends, turned to mono and compressed to MP3 at 64 kb/s. The key is `ten copies`.

```bash
python -m murmark extract docs/leaked.mp3 --key "ten copies"
```

## What it is good for

- **Find the copy that leaked.** Give each person a copy with its own message.
- **Sign a recording.** Tags are removed in one click. A name and a date hidden in the sound follow it from one format to the next.
- **See what a conversion does to a sound.** The page compares 19 changes on three methods, side by side.

## What survives

Messages read, out of the same 199 files as in the report of my final-year project:

| Change made to the marked sound | DCT (report) | DWT+DCT (report) | Murmark, previous version |
|---|:---:|:---:|:---:|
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

The two columns of the report match its published figures exactly for the five changes it tested. The previous version of Murmark embeds the message in the same way as the current one but corrects fewer errors. All the figures, and how the settings were chosen, are in [results/](results/README.md).

The page makes the same comparison on your own sound. Here is one of the examples, after 19 changes:

![Nineteen changes on three methods. Murmark reads 18 messages, DCT 5 and DWT+DCT 8](docs/attacks.webp)

## How it works

1. The message gets a CRC-32 checksum, then a turbo code: 5 bits are sent for each bit of the message.
2. The sound goes through a transform with overlapping blocks (MDCT). Only the band from 600 to 4200 Hz is used, because compression and filters damage it least.
3. Each bit moves a combination of 14 coefficients by a small step. The step follows the local level of the sound, so nothing is added to silences.
4. A secret key chooses every position. Without it, nothing is found.
5. Known pilot bits show whether a sound is marked, and find the message again after a cut. The message is repeated over the whole sound, and all the copies are added up.

## What it cannot do

- **It is not proof.** How well it resists someone who tries to erase the message on purpose was not studied. Whoever knows the method might manage it.
- Changes of speed or pitch, a loudspeaker recorded with a microphone and strong dynamic compression are not covered. Very loud noise destroys the message.
- Short sounds are harder. A free text needs at least 8.7 seconds, and a stereo excerpt of 16 seconds lost its message after MP3 at 64 kb/s. Longer sounds repeat it more often.
- No listening test was organised. Murmark adds more energy than the methods of the report (mean signal-to-noise ratio of 31.8 dB, against 43.4 and 41.1) but places it where the sound hides it better, according to a simplified estimate.

## Where it comes from

Murmark starts from the watermarking method of my final-year project, for my bachelor's degree at ISET'Com (2025), published in [audio-watermarking](https://github.com/amen-hadded/audio-watermarking). The original code is here, unmodified. Run again, it gives the figures of the report, and shows where the message is lost: AAC, a low-pass filter, a cut. Murmark was written to survive these. Its name joins *murmur* and *mark*.

## Help it get better

The most useful thing you can bring is a change that erases the message. [Tell me about it](https://github.com/amen-hadded/murmark/issues/new/choose): what was done to the sound, how long it was, and what the program said. [CONTRIBUTING.md](CONTRIBUTING.md) says how to run the tests and what can be changed.

If you find it useful, a star helps other people to find it.

## In this repository

| Path | Contents |
|---|---|
| `murmark/` | the method (`improved.py`), the command line, the local server and its page (`web/`, no external library) |
| `original_code/` | the code of the report, unmodified, used for the comparison |
| `eval/`, `results/` | measurement scripts, figures |
| `tests/` | 33 tests: method, command line, server, translations |

```bash
pip install pytest
python -m pytest tests -q
```

## Licence

Murmark is under the [MIT licence](LICENSE): you can use it, change it and share it, for free or not, as long as the licence stays with it. The folder `original_code/` is not covered: it holds the code of my final-year project, kept only for the comparison.

To cite this work, use the "Cite this repository" button or [CITATION.cff](CITATION.cff).
