"""Tests de la méthode et de la ligne de commande (python -m pytest tests -q)."""
import hashlib
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")))
from murmark import ecc, improved as I  # noqa: E402
from murmark.mdct import analyze, synthesize  # noqa: E402

RNG = np.random.default_rng(0)
SR = 44100


def _music_like(seconds=40, sr=SR):
    """Signal de test : accords harmoniques modulés + bruit coloré (pas de silence)."""
    t = np.arange(int(seconds * sr)) / sr
    x = np.zeros_like(t)
    for f0 in (220.0, 277.2, 329.6, 440.0):
        for h in range(1, 8):
            x += np.sin(2 * np.pi * f0 * h * t + RNG.uniform(0, 6.28)) / h * (1 + 0.5 * np.sin(2 * np.pi * 0.3 * h * t))
    noise = np.convolve(RNG.normal(size=len(t)), np.ones(8) / 8, "same")
    x = x / np.abs(x).max() * 0.3 + 0.02 * noise
    return x.astype(np.float32)


def test_mdct_perfect_reconstruction_and_orthogonality():
    x = RNG.normal(size=30000)
    C, n = analyze(x, 1024)
    assert np.allclose(synthesize(C, 1024, n), x, atol=1e-10)
    C2 = C.copy()
    C2[3:10, 50:90] += RNG.normal(size=(7, 40))
    C3, _ = analyze(synthesize(C2, 1024, n), 1024)
    assert np.allclose(C3[1:-1], C2[1:-1], atol=1e-10)


def test_conv_code_corrects_noise():
    bits = RNG.integers(0, 2, 200).astype(np.uint8)
    c = ecc.conv_encode(bits)
    y = (1 - 2.0 * c) + RNG.normal(0, 0.8, len(c))
    d, _ = ecc.viterbi_decode(y, 200)
    assert np.array_equal(d, bits)


def test_roundtrip_gain_and_crop():
    x = _music_like()
    payload = b"ID:0123456789abcdef"
    y, info = I.embed(x, SR, payload)
    ok, msg, _ = I.extract(y, SR, len(payload))
    assert ok and msg == payload
    ok, msg, _ = I.extract(0.3 * y, SR, len(payload))          # invariance au gain
    assert ok and msg == payload
    ok, msg, inf = I.extract(y[54321:], SR, len(payload))      # rognage du début -> synchro
    assert ok and msg == payload and inf["searched"]


def test_sigma_perp_is_invariant_to_embedding():
    """La base de l'invariance : sigma_perp ne change pas quand on modifie selon u."""
    lay = I.Layout(I.Params(), 10)
    V = RNG.normal(size=(5, lay.G, lay.p.L))
    _, s1 = I._group_stats(V, lay.U)
    V2 = V + RNG.normal(size=(5, lay.G, 1)) * lay.U[None]
    _, s2 = I._group_stats(V2, lay.U)
    assert np.allclose(s1, s2)


def test_wrong_key_finds_nothing():
    from dataclasses import replace
    x = _music_like(30)
    payload = b"ID:cle"
    y, _ = I.embed(x, SR, payload)
    ok, _, _ = I.extract(y, SR, len(payload), replace(I.BEST, key="une-autre-cle"))
    assert not ok


def test_unmarked_signal_gives_no_false_positive():
    x = _music_like(30)
    ok, _, inf = I.extract(x, SR, 80)
    assert not ok and inf["searched"]


def test_temporal_guard_skips_frames_around_an_onset():
    """Silence puis attaque forte : les trames qui chevauchent l'attaque ne sont pas tatouées."""
    x = np.zeros(SR * 3)
    x[SR + 5000:] = 0.3 * RNG.normal(size=len(x) - SR - 5000)
    F = int(np.ceil(len(x) / 1024)) + 1
    keep = I._transient_mask(x, F, 1024, 0.0, 6.0)
    onset_frame = (SR + 5000) // 1024 + 1        # trame f couvre [fM - M, fM + M)
    assert not keep[onset_frame] and not keep[onset_frame - 1]
    assert keep[onset_frame + 10]                # régime stationnaire : tatouée


def test_cli_stereo_roundtrip(tmp_path):
    from murmark import cli
    left, right = _music_like(25), _music_like(25)
    src = str(tmp_path / "in.wav")
    cli.save(src, np.stack([left, right], axis=1).astype(np.float64), SR)
    dst = str(tmp_path / "out.mp3")
    info = cli.inserer(src, dst, "ID:1234")
    assert info["canaux"] == 2
    res = cli.extraire(dst)
    assert res["trouvé"] and res["message"] == "ID:1234"


def test_compact_payload_is_lossless():
    from murmark import payload as P
    from murmark.original_adapter import WATERMARK_TEXT
    b = P.pack(WATERMARK_TEXT)
    assert len(b) == P.PACKED_LEN == 48
    assert P.unpack(b) == WATERMARK_TEXT
    assert P.unpack(P.pack(WATERMARK_TEXT.ljust(80) + "  ")) == WATERMARK_TEXT        # bourrage ignoré
    t = "A:Éloïse Ben Saïd|D:000101000000|H:" + "0" * 40
    assert P.unpack(P.pack(t)) == t                                                     # UTF-8, zéros de tête
    for bad in ("A:x|D:2505201240|H:" + "a" * 40, "A:x|D:250520124030|H:" + "A" * 40,
                "A:" + "n" * 24 + "|D:250520124030|H:" + "a" * 40, "texte libre"):
        assert P.pack(bad) is None
    assert P.unpack(bytes([0xff] * 48)) is None                                         # D >= 10^12


def test_compact_payload_roundtrip_through_embedding():
    from murmark import payload as P
    from murmark.original_adapter import WATERMARK_TEXT
    x = _music_like(30)
    b = P.pack(WATERMARK_TEXT)
    wm, info = I.embed(x, SR, b)
    ok, msg, _ = I.extract(wm, SR, len(b), search=False)
    assert ok and P.unpack(msg) == WATERMARK_TEXT


def test_turbo_code_corrects_noise():
    from murmark import turbo
    rng = np.random.default_rng(5)
    u = rng.integers(0, 2, 416).astype(np.uint8)
    for npar in (1, 2):
        c = turbo.encode(u, npar)
        assert len(c) == turbo.coded_length(416, npar)
        y = (1.0 - 2.0 * c) + rng.normal(0, 1.0, len(c))           # Es/N0 = -3 dB
        b, _, _ = turbo.decode(y, 416, npar, iters=8)
        assert np.array_equal(b, u)


def test_cli_auto_format_compact_and_text(tmp_path):
    from murmark import cli
    from murmark.original_adapter import WATERMARK_TEXT
    src = str(tmp_path / "in.wav")
    cli.save(src, np.stack([_music_like(25), _music_like(25)], axis=1).astype(np.float64), SR)
    dst = str(tmp_path / "out_c.m4a")
    assert cli.inserer(src, dst, WATERMARK_TEXT)["format"] == "compact"
    res = cli.extraire(dst)
    assert res["trouvé"] and res["format"] == "compact" and res["message"] == WATERMARK_TEXT
    dst2 = str(tmp_path / "out_t.mp3")
    assert cli.inserer(src, dst2, "texte libre, pas au format A/D/H")["format"] == "texte"
    res2 = cli.extraire(dst2)
    assert res2["trouvé"] and res2["format"] == "texte" and res2["message"] == "texte libre, pas au format A/D/H"


def test_command_line_in_english_and_french(tmp_path, capsys):
    from murmark import cli
    src, dst = str(tmp_path / "in.wav"), str(tmp_path / "out.flac")
    cli.save(src, _music_like(20)[:, None].astype(np.float64), SR)
    assert cli.main(["embed", src, dst, "--text", "Tunis, 2026", "--key", "k"]) == 0
    info = json.loads(capsys.readouterr().out)
    assert info["format"] == "text" and info["message_bytes"] == 80 and info["copies"] > 2
    assert cli.main(["extract", dst, "--key", "k"]) == 0
    lu = json.loads(capsys.readouterr().out)
    assert lu["found"] and lu["message"] == "Tunis, 2026"
    assert cli.main(["extraire", dst]) == 1                                             # sans la clé : rien, code 1
    assert json.loads(capsys.readouterr().out)["trouvé"] is False
    assert cli.main(["embed", src, dst, "--text", "x" * 81]) == 2
    assert capsys.readouterr().err == "error: message of 81 bytes > 80\n"
    assert cli.main(["inserer", src, str(tmp_path / "out.xyz"), "--texte", "x"]) == 2
    assert "extension non gérée" in capsys.readouterr().err


def test_the_leaked_copy_of_the_readme_gives_its_message(capsys):
    """Le README donne ce fichier à lire. La réponse n'est pas écrite en clair dans le dépôt : ici, son empreinte."""
    from murmark import cli
    f = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "docs", "leaked.mp3"))
    assert cli.main(["extract", f, "--key", "ten copies"]) == 0
    lu = json.loads(capsys.readouterr().out)
    assert hashlib.sha256(lu["message"].encode("utf-8")).hexdigest() == "546a4c244a727eab58edb92a681ebbadb05cd419bd1b6d922dc24b06f491ef54"
    assert cli.main(["extract", f]) == 1                                                # sans la clé : rien


def test_example_sounds_are_reproducible():
    from murmark import sons
    lot = sons.fabriquer()
    assert [n for n, _ in lot] == ["Trio", "Oud", "Darbouka"] and lot[0][1].shape == (int(sons.DUREE * SR), 2)
    for _, x in lot:
        assert 0.75 < np.abs(x).max() < 0.85 and np.all(np.isfinite(x))
    assert np.array_equal(sons.fabriquer()[0][1], lot[0][1])
    y = sons._corde("la4", 0.0, 5)[2000: 2000 + 2 ** 15]                                # note juste : 440 Hz à 2 Hz près
    S = np.abs(np.fft.rfft(y * np.hanning(len(y)), 2 ** 18))
    f = np.arange(len(S)) * SR / 2 ** 18
    bande = (f > 400) & (f < 480)
    assert abs(f[bande][np.argmax(S[bande])] - 440) < 2


def test_original_code_is_untouched():
    """Les comparaisons portent sur le code du rapport tel quel : même empreinte que le fichier d'origine."""
    d = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "original_code")
    with open(os.path.join(d, "SHA256SUMS.txt"), encoding="ascii") as f:
        empreinte, nom = f.read().split()
    with open(os.path.join(d, nom.lstrip("*")), "rb") as f:
        assert hashlib.sha256(f.read()).hexdigest() == empreinte


def test_turbo_interleaver_shortcut_is_exact():
    from murmark import turbo
    for K in (416, 672):
        full, _ = turbo._interleaver_search(K, 0)
        assert np.array_equal(turbo.interleaver(K), full)
        assert np.array_equal(np.sort(full), np.arange(K))
