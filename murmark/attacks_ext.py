"""Attaques ÉTENDUES (absentes du rapport), communes à toutes les méthodes comparées.

Chaque attaque : f(audio_float, sr) -> (audio_attaqué_float, sr_sortie).
Les codecs passent par ffmpeg (même binaire que pydub). Tout est déterministe
(graine fixe pour le bruit) afin que toutes les méthodes subissent exactement la même chose.
"""
from __future__ import annotations

import os
import subprocess
import tempfile

import numpy as np
from scipy import signal

FFMPEG = "ffmpeg"


def _ffmpeg_roundtrip(audio, sr, enc_args, ext, out_sr=None, dec_args=None):
    """Encode int16 mono -> fichier compressé -> décode en float32 mono (ffmpeg)."""
    x = np.clip(np.asarray(audio, dtype=np.float64) * 32767, -32768, 32767).astype("<i2")
    fd, enc_path = tempfile.mkstemp(suffix="." + ext)
    os.close(fd)
    try:
        p = subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "s16le", "-ar", str(sr), "-ac", "1",
                            "-i", "-", *enc_args, enc_path], input=x.tobytes(), capture_output=True)
        if p.returncode != 0:
            raise RuntimeError(p.stderr.decode(errors="replace")[-400:])
        osr = out_sr or sr
        p = subprocess.run([FFMPEG, "-v", "error", *(dec_args or []), "-i", enc_path, "-ac", "1",
                            "-ar", str(osr), "-f", "f32le", "-"], capture_output=True)
        if p.returncode != 0:
            raise RuntimeError(p.stderr.decode(errors="replace")[-400:])
        return np.frombuffer(p.stdout, dtype="<f4").astype(np.float32), osr
    finally:
        os.remove(enc_path)


def mp3(bitrate):
    def f(audio, sr):
        return _ffmpeg_roundtrip(audio, sr, ["-c:a", "libmp3lame", "-b:a", bitrate], "mp3")
    f.__name__ = f"mp3_{bitrate}"
    return f


def aac_m4a(bitrate):
    """AAC natif ffmpeg en conteneur MP4 (comme format='ipod' de l'original)."""
    def f(audio, sr):
        return _ffmpeg_roundtrip(audio, sr, ["-c:a", "aac", "-b:a", bitrate, "-f", "ipod"], "m4a")
    f.__name__ = f"aac_m4a_{bitrate}"
    return f


def aac_adts(bitrate):
    """AAC brut (.aac/ADTS) : pas de liste d'édition -> le décodeur garde les échantillons
    d'amorçage (décalage temporel), cas fréquent en diffusion."""
    def f(audio, sr):
        return _ffmpeg_roundtrip(audio, sr, ["-c:a", "aac", "-b:a", bitrate, "-f", "adts"], "aac")
    f.__name__ = f"aac_adts_{bitrate}"
    return f


def opus(bitrate):
    """Opus (WebRTC/streaming) : codec à 48 kHz, redécodé à la fréquence d'origine."""
    def f(audio, sr):
        return _ffmpeg_roundtrip(audio, sr, ["-c:a", "libopus", "-b:a", bitrate], "ogg")
    f.__name__ = f"opus_{bitrate}"
    return f


def lowpass(cutoff):
    def f(audio, sr):
        b, a = signal.butter(6, cutoff / (sr / 2), "lowpass")
        return signal.filtfilt(b, a, audio).astype(np.float32), sr
    return f


def bandpass(lo, hi):
    def f(audio, sr):
        b, a = signal.butter(6, [lo / (sr / 2), hi / (sr / 2)], "bandpass")
        return signal.filtfilt(b, a, audio).astype(np.float32), sr
    return f


def gain(g):
    def f(audio, sr):
        return (np.asarray(audio, np.float32) * g).astype(np.float32), sr
    return f


def crop_start(seconds):
    """Supprime le début (montage, extrait d'un flux) : désynchronise la grille de trames."""
    def f(audio, sr):
        n = int(round(seconds * sr))
        return np.asarray(audio, np.float32)[n:].copy(), sr
    return f


def resample_keep(target_sr):
    """Conversion de fréquence d'échantillonnage CONSERVÉE (ex. plateforme en 48 kHz)."""
    def f(audio, sr):
        import librosa
        return librosa.resample(np.asarray(audio, np.float32), orig_sr=sr, target_sr=target_sr).astype(np.float32), target_sr
    return f


def noise(sigma, seed=1234):
    def f(audio, sr):
        rng = np.random.default_rng(seed)
        return (np.asarray(audio, np.float32) + rng.normal(0, sigma, len(audio))).astype(np.float32), sr
    return f


def chain(*fs):
    def f(audio, sr):
        for g in fs:
            audio, sr = g(audio, sr)
        return audio, sr
    return f


EXTENDED_ATTACKS = {
    "mp3_64k": mp3("64k"),
    "aac_m4a_64k": aac_m4a("64k"),
    "aac_adts_128k": aac_adts("128k"),
    "opus_64k": opus("64k"),
    "lowpass_4k": lowpass(4000),
    "bandpass_500_4k": bandpass(500, 4000),
    "gain_0.5": gain(0.5),
    "crop_start_1.5s": crop_start(1.5),
    "resample_48k_kept": resample_keep(48000),
    "combo_mp3128_noise_gain": chain(mp3("128k"), noise(0.002, seed=99), gain(0.8)),
}
