# Contributing

## A change that erases the message

This is the most useful thing you can bring. [Open an issue](https://github.com/amen-hadded/murmark/issues/new/choose), in English or in French, and say:

- what was done to the sound: the format and its bitrate, the software or the website it went through, a cut, a filter, noise;
- how long the sound was, and what it was: music, speech, stereo or mono;
- what Murmark said. In the terminal, copy what `extract` prints. In the page, copy the pilot detection (z) too.

Only attach a sound if you have the right to share it. A description is already a great help.

## Run the tests

```bash
pip install -r requirements.txt pytest
python -m pytest tests -q
```

They need ffmpeg and take less than a minute on a laptop. GitHub also runs them on Windows and Linux, for each pull
request.

## Change something

- **The page** (`murmark/web/`) is plain HTML, CSS and JavaScript, without a framework or a build. Its words are written in French, and translated in `i18n.js`. A test checks that each of them has its English version.
- **The method** (`murmark/improved.py`). Its settings were chosen on five excerpts that do not belong to the 200 files of the comparison. [results/](results/README.md) says how to measure again, on your own sounds. A new figure must come from a script of `eval/`.
- **The folder `original_code/`** must stay as it is: Murmark is compared with that code, and a test checks its fingerprint.
- **The rest.** A small pull request that does one thing is the easiest to accept.

What you send is published under the [MIT licence](LICENSE), like the rest of Murmark.
