"""MDCT orthogonale (fenêtre sinus, recouvrement 50 %, TDAC) via DCT-IV.

Propriétés vérifiées dans tests/test_core.py :
  - reconstruction parfaite (imdct(mdct(x)) == x)
  - orthogonalité : mdct(imdct(C)) == C pour les trames intérieures, donc une modification
    des coefficients est retrouvée EXACTEMENT par l'analyse (pas d'effet de bloc, contrairement
    à la DCT par blocs disjoints de la méthode d'origine).
"""
from __future__ import annotations

import numpy as np
from scipy.fft import dct


def sine_window(M):
    n = np.arange(2 * M)
    return np.sin(np.pi * (n + 0.5) / (2 * M))


def _fold(z, M):
    """z : (..., 2M) trames fenêtrées -> (..., M) entrée de la DCT-IV."""
    h = M // 2
    a, b, c, d = z[..., :h], z[..., h:M], z[..., M:M + h], z[..., M + h:]
    return np.concatenate([-c[..., ::-1] - d, a - b[..., ::-1]], axis=-1)


def _unfold(u, M):
    h = M // 2
    u1, u2 = u[..., :h], u[..., h:]
    return np.concatenate([u2, -u2[..., ::-1], -u1[..., ::-1], -u1], axis=-1)


def frame_signal(x, M, offset=0, n_frames=None):
    """Trames de 2M échantillons, pas M, à partir de x[offset]. Vue (sans copie) si possible."""
    x = np.asarray(x)
    avail = (len(x) - offset - M) // M
    if n_frames is None:
        n_frames = avail
    n_frames = max(0, min(n_frames, avail))
    if n_frames == 0:
        return np.zeros((0, 2 * M), dtype=x.dtype)
    base = x[offset: offset + (n_frames + 1) * M]
    return np.lib.stride_tricks.sliding_window_view(base, 2 * M)[::M][:n_frames]


def mdct_frames(frames, M, win=None):
    win = sine_window(M) if win is None else win
    return dct(_fold(frames * win, M), type=4, norm="ortho", axis=-1)


def imdct_frames(C, M, win=None):
    win = sine_window(M) if win is None else win
    return _unfold(dct(C, type=4, norm="ortho", axis=-1), M) * win


def overlap_add(frames, M, length=None):
    F = frames.shape[0]
    out = np.zeros((F + 1) * M, dtype=np.float64)
    # moitiés gauches et droites ajoutées séparément (vectorisé)
    out[: F * M] += frames[:, :M].reshape(-1)
    out[M: (F + 1) * M] += frames[:, M:].reshape(-1)
    if length is not None:
        out = out[:length]
    return out


def analyze(x, M):
    """Analyse complète avec rembourrage : retourne C (F, M) et la longueur d'origine.
    La trame f couvre les échantillons d'origine [f*M - M, f*M + M)."""
    x = np.asarray(x, dtype=np.float64)
    n = len(x)
    F = int(np.ceil(n / M)) + 1
    padded = np.zeros((F + 1) * M)
    padded[M: M + n] = x
    frames = frame_signal(padded, M, 0, F)
    return mdct_frames(frames, M), n


def synthesize(C, M, n):
    y = overlap_add(imdct_frames(C, M), M)
    return y[M: M + n]
