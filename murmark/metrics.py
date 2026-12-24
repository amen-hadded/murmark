"""Métriques de qualité.

- snr / psnr / mse / ncc : celles du rapport, calculées par le code ORIGINAL
  (AudioQualityAnalyzer de rapport6.py), pour une comparaison à l'identique.
- segsnr : SNR segmental (trames de 2048, trames silencieuses exclues, bornes [-10, 50] dB).
- nmr_proxy : rapport bruit/masque inspiré de PEAQ (NMRtotB et RelDistFramesB), avec un
  modèle psychoacoustique SIMPLIFIÉ (bandes de 0,5 Bark, étalement de Schroeder, décalage
  tonal/bruité de Johnston selon la platitude spectrale, seuil absolu de Terhardt).
  C'est une APPROXIMATION : ce n'est pas un ODG PEAQ certifié (ITU-R BS.1387).
  Repères : NMR total < -10 dB ~ distorsion masquée ; RDF = % de trames dont une bande
  dépasse le seuil de masquage de plus de 1,5 dB.
  Variante *_tm : ajoute l'étalement temporel (masquage postérieur) du modèle FFT de PEAQ,
  absent de la première version (diagnostic : les trames les plus pénalisées suivaient une
  trame plus forte de > 10 dB). Les clés d'origine sont calculées exactement comme avant.
"""
from __future__ import annotations

import numpy as np

SR_REF = 44100
_N = 2048
_HOP = 1024
_LEVEL_DB = 96.0 - 20 * np.log10(_N / 4)   # sinus pleine échelle -> 96 dB SPL au pic


def _bark(f):
    return 13.0 * np.arctan(0.00076 * f) + 3.5 * np.arctan((f / 7500.0) ** 2)


def _ath_db(f):
    fk = np.maximum(f, 20.0) / 1000.0
    return 3.64 * fk ** -0.8 - 6.5 * np.exp(-0.6 * (fk - 3.3) ** 2) + 1e-3 * fk ** 4


class _Model:
    def __init__(self, sr):
        f = np.fft.rfftfreq(_N, 1.0 / sr)
        z = _bark(f)
        self.band = np.minimum((z / 0.5).astype(int), 48)          # 49 bandes de 0,5 Bark
        valid = f <= min(16000.0, sr / 2)
        self.band[~valid] = -1
        self.nb = 49
        zc = (np.arange(self.nb) + 0.5) * 0.5
        dz = zc[:, None] - zc[None, :]                              # maskee - masker
        sf_db = 15.81 + 7.5 * (dz + 0.474) - 17.5 * np.sqrt(1 + (dz + 0.474) ** 2)
        self.spread = 10 ** (sf_db / 10)                            # (maskee, masker)
        self.zc = zc
        ath = 10 ** ((_ath_db(f) - _LEVEL_DB) / 10)
        self.ath_band = np.zeros(self.nb)
        for b in range(self.nb):
            sel = self.band == b
            self.ath_band[b] = ath[sel].sum() if sel.any() else np.inf
        self.win = np.hanning(_N)

    def bands(self, P):
        E = np.zeros((P.shape[0], self.nb))
        for b in range(self.nb):
            sel = self.band == b
            if sel.any():
                E[:, b] = P[:, sel].sum(axis=1)
        return E


_MODELS = {}


def _frames(x):
    n = (len(x) - _N) // _HOP + 1
    if n <= 0:
        return np.zeros((0, _N))
    return np.lib.stride_tricks.sliding_window_view(x, _N)[::_HOP][:n]


def _nmr_core(Er, Ee, Pr_sel, m, temporal):
    """Er, Ee : énergies par bande (F, nb) de TOUTES les trames, dans l'ordre temporel."""
    gm = np.exp(np.mean(np.log(Pr_sel + 1e-20), axis=1))
    am = np.mean(Pr_sel, axis=1) + 1e-20
    sfm_db = 10 * np.log10(gm / am)
    alpha = np.clip(sfm_db / -60.0, 0, 1)
    offset_db = alpha[:, None] * (14.5 + m.zc[None, :]) + (1 - alpha[:, None]) * 5.5
    S = Er @ m.spread.T                                             # énergie étalée
    if temporal:
        # étalement temporel (masquage postérieur) comme le modèle FFT de PEAQ (BS.1387, 2.1.8) :
        # Ef[n] = a Ef[n-1] + (1-a) S[n] ; S'[n] = max(S[n], Ef[n]) ;
        # a = exp(-pas/tau), tau = 8 ms + (100 Hz / fc) * (30 ms - 8 ms)
        fc = 600.0 * np.sinh(m.zc / 6.0)                            # Bark -> Hz (approx.)
        tau = 0.008 + (100.0 / np.maximum(fc, 20.0)) * (0.030 - 0.008)
        a = np.exp(-(_HOP / SR_REF) / tau)
        Ef = np.zeros(S.shape[1])
        St = np.empty_like(S)
        for i in range(S.shape[0]):
            Ef = a * Ef + (1 - a) * S[i]
            St[i] = np.maximum(S[i], Ef)
        S = St
    T = np.maximum(S * 10 ** (-offset_db / 10), m.ath_band[None, :])
    return Ee / T


def nmr_proxy(ref, test, sr):
    """Retourne les clés d'origine (nmr_total_db, rdf_pct, ... : SANS masquage temporel, calcul
    inchangé) et les clés *_tm (AVEC masquage postérieur de type PEAQ)."""
    ref = np.asarray(ref, dtype=np.float64)
    test = np.asarray(test, dtype=np.float64)
    n = min(len(ref), len(test))
    ref, err = ref[:n], test[:n] - ref[:n]
    m = _MODELS.setdefault(sr, _Model(sr))
    Fr = _frames(ref) * m.win
    Fe = _frames(err) * m.win
    Pr = np.abs(np.fft.rfft(Fr, axis=1)) ** 2
    Pe = np.abs(np.fft.rfft(Fe, axis=1)) ** 2
    # trames actives seulement (comme PEAQ : seuil d'énergie)
    frame_db = 10 * np.log10(np.mean(Fr ** 2, axis=1) + 1e-20)
    active = frame_db > -70.0
    if not active.any():
        nan = float("nan")
        return {"nmr_total_db": nan, "rdf_pct": nan, "active_frames": 0, "nmr_p95_frame_db": nan,
                "nmr_tm_total_db": nan, "rdf_tm_pct": nan, "nmr_tm_p95_frame_db": nan}
    sel = m.band >= 0
    Er, Ee = m.bands(Pr), m.bands(Pe)
    out = {"active_frames": int(active.sum())}
    for temporal, suf in ((False, ""), (True, "_tm")):
        if temporal:
            nmr = _nmr_core(Er, Ee, Pr[:, sel], m, True)[active]
        else:   # calcul d'origine, restreint aux trames actives avant l'étalement (identique à v1)
            nmr = _nmr_core(Er[active], Ee[active], Pr[active][:, sel], m, False)
        nmr_frame = np.mean(nmr, axis=1)
        out["nmr" + suf + "_total_db"] = float(10 * np.log10(np.mean(nmr_frame) + 1e-30))
        out["rdf" + suf + "_pct"] = float(100.0 * np.mean(10 * np.log10(np.max(nmr, axis=1) + 1e-30) > 1.5))
        out["nmr" + suf + "_p95_frame_db"] = float(np.percentile(10 * np.log10(nmr_frame + 1e-30), 95))
    return out


def segsnr(ref, test, lo=-10.0, hi=50.0):
    ref = np.asarray(ref, dtype=np.float64)
    test = np.asarray(test, dtype=np.float64)
    n = min(len(ref), len(test))
    R = _frames(ref[:n]); E = _frames(test[:n] - ref[:n])
    pr = np.sum(R ** 2, axis=1); pe = np.sum(E ** 2, axis=1)
    act = 10 * np.log10(pr / _N + 1e-20) > -60.0
    if not act.any():
        return float("nan")
    s = 10 * np.log10(pr[act] / np.maximum(pe[act], 1e-20))
    return float(np.mean(np.clip(s, lo, hi)))


def report_metrics(ref, test):
    """SNR/PSNR/MSE/NCC avec le code original (identique au rapport)."""
    from .original_adapter import load_original
    qa = load_original().AudioQualityAnalyzer()
    return {"snr": qa.calculate_snr(ref, test), "psnr": qa.calculate_psnr(ref, test),
            "mse": qa.calculate_mse(ref, test), "ncc": qa.calculate_ncc(ref, test)}
