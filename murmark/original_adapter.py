"""Adaptateur vers le code ORIGINAL du rapport (rapport6.py, copie figée, SHA-256 dans
original_code/SHA256SUMS.txt).

Rien n'est réimplémenté ici : on charge le module original et on appelle ses classes
(AudioWatermarker, AudioQualityAnalyzer, AudioAttacker) dans le même ordre que
WatermarkComparisonApp.process_single_file / test_attack_robustness.

Provenance des paramètres (étiquettes de preuve) :
  - segment 2048, graine 42, bande 33-66 %, 5 coefficients/bit, DWT haar niveau 1 cA :
    explicite (rapport Fig. 4.1 + valeurs par défaut de rapport6.py)
  - force de modulation initiale 0.01 : explicite (Fig. 4.1 « Force de modulation : 0.01 »,
    Fig. 4.2 « Méthode DCT: 0.010000 ») ; la valeur par défaut du code est 0.005
  - texte du watermark : format et longueur du rapport (80 caractères), avec un auteur et une empreinte
    d'exemple ; les campagnes de results/ ont été faites avec le texte exact de la Fig. 4.2
  - attaques mp3 128k, aac 128k (conteneur ipod/m4a), passe-haut 500 Hz, rééchantillonnage
    sr//2 aller-retour, bruit gaussien sigma=0.005 : explicite (code rapport6.py)
"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import os
import time
import types

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ORIG_PATH = os.path.normpath(os.path.join(HERE, "..", "original_code", "rapport6.py"))

REPORT_PARAMS = dict(
    segment_length=2048,
    seed=42,
    modulation_strength=0.01,
    band_lower_pct=33.0,
    band_upper_pct=66.0,
    n_coeffs=5,
    dwt_level=1,
    dwt_wavelet="haar",
    dwt_coeff_type="cA",
)

WATERMARK_TEXT = "A:Auteur Exemple 00001|D:260101120000|H:8f3de05fe185226ce3acfd04bce626367543bf18"
assert len(WATERMARK_TEXT) == 80

REPORT_ATTACKS = ["mp3", "aac", "highpass", "resample", "noise"]  # ordre de get_selected_attacks()

_ORIG = None


def load_original():
    global _ORIG
    if _ORIG is None:
        spec = importlib.util.spec_from_file_location("rapport6_original", ORIG_PATH)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _ORIG = mod
    return _ORIG


def make_context(params=None, watermark_text=WATERMARK_TEXT):
    """Équivalent de WatermarkComparisonApp.__init__ + apply_params, sans interface Tk."""
    orig = load_original()
    p = dict(REPORT_PARAMS)
    if params:
        p.update(params)
    wmk = orig.AudioWatermarker()
    wmk.segment_length = int(p["segment_length"])
    wmk.seed = int(p["seed"])
    wmk.modulation_strength = float(p["modulation_strength"])
    wmk.band_lower_pct = float(p["band_lower_pct"])
    wmk.band_upper_pct = float(p["band_upper_pct"])
    wmk.n_coeffs = int(p["n_coeffs"])
    wmk.dwt_level = int(p["dwt_level"])
    wmk.dwt_wavelet = p["dwt_wavelet"]
    wmk.dwt_coeff_type = p["dwt_coeff_type"]
    ctx = types.SimpleNamespace(
        watermarker=wmk,
        quality_analyzer=orig.AudioQualityAnalyzer(),
        attacker=orig.AudioAttacker(),
        watermark_text=watermark_text,
    )
    # la méthode originale, liée à notre contexte
    ctx.test_attack_robustness = lambda *a: orig.WatermarkComparisonApp.test_attack_robustness(ctx, *a)
    return ctx


def run_report_protocol(file_path, attacks=REPORT_ATTACKS, extra_attacks=None, params=None,
                        extra_quality=False):
    """Rejoue process_single_file() de rapport6.py, à l'identique et dans le même ordre,
    puis (optionnel) des attaques supplémentaires APRÈS les attaques du rapport (pour ne pas
    perturber l'état du générateur aléatoire global utilisé par l'attaque « noise »).

    Retourne (results_dict, watermarked_dct, watermarked_dwt_dct, audio, sample_rate)."""
    ctx = make_context(params)
    log = io.StringIO()
    t = {}
    with contextlib.redirect_stdout(log):
        t0 = time.perf_counter()
        audio, sample_rate, fmt = ctx.watermarker.audio_to_numpy(file_path)
        t["load_s"] = time.perf_counter() - t0
        results = {
            "file_info": {"path": file_path, "format": fmt, "sample_rate": sample_rate,
                          "duration": len(audio) / sample_rate, "size": os.path.getsize(file_path)},
            "dct": {}, "dwt_dct": {}, "quality_metrics": {}, "robustness_results": {},
        }
        t0 = time.perf_counter()
        wm_dct, ms_dct = ctx.watermarker.embed_watermark_with_test(
            (audio, sample_rate), ctx.watermark_text, method="DCT", fmt=fmt)
        t["embed_dct_s"] = time.perf_counter() - t0
        results["dct"]["modulation_strength"] = ms_dct
        t0 = time.perf_counter()
        wm_dwt, ms_dwt = ctx.watermarker.embed_watermark_with_test(
            (audio, sample_rate), ctx.watermark_text, method="DWT+DCT",
            dwt_level=ctx.watermarker.dwt_level, dwt_wavelet=ctx.watermarker.dwt_wavelet,
            dwt_coeff_type=ctx.watermarker.dwt_coeff_type, fmt=fmt)
        t["embed_dwt_dct_s"] = time.perf_counter() - t0
        results["dwt_dct"]["modulation_strength"] = ms_dwt
        qa = ctx.quality_analyzer
        for name, fn in (("snr", qa.calculate_snr), ("psnr", qa.calculate_psnr),
                         ("mse", qa.calculate_mse), ("ncc", qa.calculate_ncc)):
            results["quality_metrics"][name] = {"dct": fn(audio, wm_dct), "dwt_dct": fn(audio, wm_dwt)}
        t0 = time.perf_counter()
        for attack_type in attacks:
            results["robustness_results"][attack_type] = ctx.test_attack_robustness(
                audio, wm_dct, wm_dwt, sample_rate, attack_type)
        t["attacks_s"] = time.perf_counter() - t0
        if extra_attacks:
            t0 = time.perf_counter()
            for name, fn in extra_attacks.items():
                results["robustness_results"][name] = extended_attack(ctx, fn, wm_dct, wm_dwt, sample_rate)
            t["extra_attacks_s"] = time.perf_counter() - t0
    # métriques supplémentaires (hors rapport), calculées APRÈS le protocole d'origine ;
    # désactivées par défaut pour que la campagne de reproduction reste homogène
    if extra_quality:
        from .metrics import nmr_proxy, segsnr
        results["extra_quality"] = {
            "dct": {"segsnr": segsnr(audio, wm_dct), **nmr_proxy(audio, wm_dct, sample_rate)},
            "dwt_dct": {"segsnr": segsnr(audio, wm_dwt), **nmr_proxy(audio, wm_dwt, sample_rate)},
        }
    text = log.getvalue()
    results["log"] = {
        "attempts_dct_and_dwt": text.count("Tentative avec modulation_strength"),
        "crc_ok_count": text.count("CRC vérifié avec succès"),
        "crc_fail_count": text.count("CRC non vérifié"),
    }
    results["timing"] = t
    return results, wm_dct, wm_dwt, audio, sample_rate


def extended_attack(ctx, attack_fn, wm_dct, wm_dwt, sample_rate):
    """Même logique que test_attack_robustness (extraction originale, succès = égalité du
    texte après strip), pour une attaque qui n'existe pas dans le rapport."""
    res = {"dct": {"success": False, "extracted_text": ""}, "dwt_dct": {"success": False, "extracted_text": ""}}
    for key, wm, extract in (("dct", wm_dct, ctx.watermarker.extract_watermark),
                             ("dwt_dct", wm_dwt, ctx.watermarker.extract_watermark_dwt_dct)):
        try:
            attacked, _sr_out = attack_fn(np.copy(wm), sample_rate)  # l'original ignore sr
            if key == "dct":
                out = extract(attacked, len(ctx.watermark_text),
                              modulation_strength=ctx.watermarker.modulation_strength)
            else:
                out = extract(attacked, len(ctx.watermark_text),
                              modulation_strength=ctx.watermarker.modulation_strength,
                              dwt_level=ctx.watermarker.dwt_level, dwt_wavelet=ctx.watermarker.dwt_wavelet,
                              dwt_coeff_type=ctx.watermarker.dwt_coeff_type)
            res[key]["extracted_text"] = out
            res[key]["success"] = out.strip() == ctx.watermark_text.strip()
        except Exception as e:  # l'original capture aussi les exceptions et compte un échec
            res[key]["error"] = f"{type(e).__name__}: {e}"
    return res
