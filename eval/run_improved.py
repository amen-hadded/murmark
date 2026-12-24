"""Campagne « méthode optimisée » sur le MÊME corpus et le MÊME protocole que le rapport
(mêmes fonctions d'attaque originales, mêmes paramètres), plus les attaques étendues.

Usage :
  python eval/run_improved.py --extra --compact --workers 4      version actuelle, attaques étendues comprises
  python eval/run_improved.py --sample 25 --seed 2026 --extra     25 fichiers tirés au hasard
  python eval/run_improved.py --base best_conv --extra            version précédente (code convolutif)
"""
from __future__ import annotations

import argparse
import json
import os
import random
import sys
import time
import traceback
from concurrent.futures import ProcessPoolExecutor, as_completed

import numpy as np

sys.path.insert(0, os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")))
from eval.common import corpus_files, done_files, files_to_retry, append_jsonl, new_run_dir, provenance  # noqa: E402

REPORT_ATTACK_PARAMS = {  # identiques à test_attack_robustness() de rapport6.py
    "mp3": ("mp3_compression", ("128k",)),
    "aac": ("aac_compression", ("128k",)),
    "highpass": ("highpass_filter", (500,)),
    "resample": ("resample", None),   # cible sr // 2
    "noise": ("add_noise", (0.005,)),
}


def work(file_path, cfg, with_extra, payload_text=None, base='best', compact=False):
    from murmark import improved as I
    from murmark.metrics import nmr_proxy, segsnr, report_metrics
    from murmark.original_adapter import load_original, WATERMARK_TEXT
    from murmark import attacks_ext as A
    t_all = time.perf_counter()
    name = os.path.basename(file_path)
    try:
        orig = load_original()
        loader = orig.AudioWatermarker()
        att = orig.AudioAttacker()
        from dataclasses import replace
        p = replace({'v1': I.V1, 'v2': I.V2, 'best': I.BEST, 'best_v1': I.BEST_V1, 'best_conv': I.BEST_CONV, 'robust': I.ROBUST, 'robust_conv': I.ROBUST_CONV}[base], **{k: (tuple(v) if isinstance(v, list) else v) for k, v in cfg.items()})
        text = payload_text or WATERMARK_TEXT
        if compact:                      # option hors protocole : codage sans perte sur 48 octets
            from murmark import payload as P
            payload = P.pack(text)
            assert payload is not None and P.unpack(payload) == text.strip()
        else:
            payload = text.encode("utf-8")
        audio, sr, fmt = loader.audio_to_numpy(file_path)       # même chargement que l'original
        t0 = time.perf_counter()
        wm, info = I.embed(audio, sr, payload, p)
        t_emb = time.perf_counter() - t0
        res = {"file_info": {"sample_rate": sr, "duration": len(audio) / sr, "format": fmt},
               "embed_info": info, "quality": {**report_metrics(audio, wm), "segsnr": segsnr(audio, wm),
                                                **nmr_proxy(audio, wm, sr)},
               "robustness": {}, "timing": {"embed_s": t_emb}}

        def check(attacked, sr_att):
            t1 = time.perf_counter()
            ok, msg, inf = I.extract(attacked, sr_att, len(payload), p)
            dt = time.perf_counter() - t1
            if compact:
                text_out = (P.unpack(msg) or "") if ok else ""
            else:
                text_out = msg.decode("utf-8", errors="replace") if ok else ""
            return {"success": bool(ok and text_out.strip() == text.strip()), "crc_ok": bool(ok),
                    "pilot": inf.get("pilot_score"), "searched": inf.get("searched"),
                    "offset": inf.get("offset"), "phase_shift": inf.get("phase_shift"),
                    "soft_corr": inf.get("soft_corr"), "dd_passes": inf.get("dd_passes"), "extract_s": dt}

        # signal marqué sans attaque
        res["robustness"]["none"] = check(wm, sr)
        rng_seed = int.from_bytes(name.encode()[:8].ljust(8, b"\0"), "big") % (2 ** 32)
        for an, (meth, args) in REPORT_ATTACK_PARAMS.items():
            try:
                if an == "resample":
                    attacked = att.resample(np.copy(wm), sr, sr // 2)
                elif an == "noise":
                    np.random.seed(rng_seed)          # bruit reproductible (même sigma que l'original)
                    attacked = att.add_noise(np.copy(wm), *args)
                else:
                    attacked = getattr(att, meth)(np.copy(wm), sr, *args)
                res["robustness"][an] = check(attacked, sr)
            except Exception as e:
                res["robustness"][an] = {"success": False, "error": f"{type(e).__name__}: {e}"}
        if with_extra:
            for an, fn in A.EXTENDED_ATTACKS.items():
                try:
                    attacked, sra = fn(np.copy(wm), sr)
                    res["robustness"][an] = check(attacked, sra)
                except Exception as e:
                    res["robustness"][an] = {"success": False, "error": f"{type(e).__name__}: {e}"}
            # faux positif : le fichier ORIGINAL (non marqué) ne doit rien livrer (CRC refusé)
            fp = check(np.asarray(audio, np.float32), sr)
            res["false_positive_unmarked"] = {"crc_ok": fp["crc_ok"], "pilot": fp["pilot"],
                                              "searched": fp["searched"], "extract_s": fp["extract_s"]}
        return {"file": name, "ok": True, "result": res, "wall_s": time.perf_counter() - t_all}
    except Exception as e:
        return {"file": name, "ok": False, "error": f"{type(e).__name__}: {e}",
                "traceback": traceback.format_exc(), "wall_s": time.perf_counter() - t_all}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cfg", default="{}")
    ap.add_argument("--tag", default="improved")
    ap.add_argument("--resume", default=None)
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--pick", action="append", help="nom d'un fichier à traiter (répéter l'option pour plusieurs)")
    ap.add_argument("--sample", type=int, default=None, help="nombre de fichiers tirés au hasard dans le corpus")
    ap.add_argument("--seed", type=int, default=1, help="graine du tirage de --sample")
    ap.add_argument("--retry-memory", action="store_true",
                    help="avec --resume : refaire les fichiers dont la dernière ligne est une MemoryError")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--extra", action="store_true")
    ap.add_argument("--payload", default=None, help="texte du message (défaut : celui du rapport)")
    ap.add_argument("--base", default="best", choices=["v1", "v2", "best", "best_v1", "best_conv", "robust", "robust_conv"])
    ap.add_argument("--compact", action="store_true", help="message A/D/H codé sans perte sur 48 octets")
    args = ap.parse_args()
    cfg = json.loads(args.cfg)
    out = args.resume or new_run_dir(args.tag)
    jsonl = os.path.join(out, "per_file.jsonl")
    meta = os.path.join(out, "run_meta.json")
    if not os.path.exists(meta):
        from murmark import improved as I
        from dataclasses import asdict
        with open(meta, "w", encoding="utf-8") as f:
            from dataclasses import replace as _rep
            base_p = {"v1": I.V1, "v2": I.V2, "best": I.BEST, "best_v1": I.BEST_V1, "best_conv": I.BEST_CONV, "robust": I.ROBUST, "robust_conv": I.ROBUST_CONV}[args.base]
            json.dump({"argv": sys.argv, "params": asdict(_rep(base_p, **{k: (tuple(v) if isinstance(v, list) else v) for k, v in cfg.items()})), "payload": args.payload, "compact": args.compact,
                       "provenance": provenance(), "started": time.ctime()}, f, indent=1)
    files = corpus_files()
    if args.pick:
        files = [p for p in files if os.path.basename(p) in args.pick]
    if args.sample:
        files = sorted(random.Random(args.seed).sample(files, min(args.sample, len(files))))
    if args.limit:
        files = files[: args.limit]
    done = done_files(jsonl) - (files_to_retry(jsonl) if args.retry_memory else set())
    todo = [p for p in files if os.path.basename(p) not in done]
    print(f"[run] {out} : {len(todo)} fichiers ({len(done)} déjà faits)", flush=True)
    t0 = time.time()
    with ProcessPoolExecutor(max_workers=args.workers) as ex:
        futs = [ex.submit(work, p, cfg, args.extra, args.payload, args.base, args.compact) for p in todo]
        for i, fu in enumerate(as_completed(futs)):
            r = fu.result()
            append_jsonl(jsonl, r)
            print(f"[{i+1}/{len(todo)}] {r['file']} ok={r['ok']} {r['wall_s']:.1f}s (écoulé {(time.time()-t0)/60:.1f} min)", flush=True)
    print("[run] terminé", flush=True)


if __name__ == "__main__":
    main()
