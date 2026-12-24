"""Campagne « reproduction » : code original (rapport6.py) sur le corpus original.

Usage :
  python eval/run_baseline.py --limit 2                          un essai
  python eval/run_baseline.py --workers 4 [--extra]              le corpus, avec ou sans les attaques étendues
  python eval/run_baseline.py --resume results/run_XXX --workers 4
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import traceback
from concurrent.futures import ProcessPoolExecutor, as_completed

sys.path.insert(0, os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")))
from eval.common import corpus_files, done_files, files_to_retry, append_jsonl, new_run_dir, provenance  # noqa: E402


def extra_attack_table():
    """Attaques hors rapport (étendues), appliquées APRÈS celles du rapport."""
    from murmark import attacks_ext as A
    return A.EXTENDED_ATTACKS


def work(file_path, with_extra):
    from murmark.original_adapter import run_report_protocol
    t0 = time.perf_counter()
    try:
        extra = extra_attack_table() if with_extra else None
        res, *_ = run_report_protocol(file_path, extra_attacks=extra, extra_quality=with_extra)
        return {"file": os.path.basename(file_path), "ok": True, "result": res,
                "wall_s": time.perf_counter() - t0}
    except Exception as e:
        return {"file": os.path.basename(file_path), "ok": False,
                "error": f"{type(e).__name__}: {e}", "traceback": traceback.format_exc(),
                "wall_s": time.perf_counter() - t0}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--resume", default=None)
    ap.add_argument("--tag", default="baseline")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--pick", action="append", help="nom d'un fichier à traiter (répéter l'option pour plusieurs)")
    ap.add_argument("--retry-memory", action="store_true",
                    help="avec --resume : refaire les fichiers dont la dernière ligne est une MemoryError")
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--extra", action="store_true", help="ajouter les attaques étendues")
    args = ap.parse_args()

    out = args.resume or new_run_dir(args.tag)
    jsonl = os.path.join(out, "per_file.jsonl")
    meta_path = os.path.join(out, "run_meta.json")
    if not os.path.exists(meta_path):
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump({"argv": sys.argv, "provenance": provenance(), "started": time.ctime()}, f, indent=1)

    files = corpus_files()
    if args.pick:
        files = [p for p in files if os.path.basename(p) in args.pick]
    if args.limit:
        files = files[: args.limit]
    done = done_files(jsonl) - (files_to_retry(jsonl) if args.retry_memory else set())
    todo = [p for p in files if os.path.basename(p) not in done]
    print(f"[run] {out} : {len(todo)} fichiers à traiter ({len(done)} déjà faits)", flush=True)

    t0 = time.time()
    if args.workers <= 1:
        for i, p in enumerate(todo):
            r = work(p, args.extra)
            append_jsonl(jsonl, r)
            print(f"[{i+1}/{len(todo)}] {r['file']} ok={r['ok']} {r['wall_s']:.1f}s", flush=True)
    else:
        with ProcessPoolExecutor(max_workers=args.workers) as ex:
            futs = {ex.submit(work, p, args.extra): p for p in todo}
            for i, fu in enumerate(as_completed(futs)):
                r = fu.result()
                append_jsonl(jsonl, r)
                el = time.time() - t0
                print(f"[{i+1}/{len(todo)}] {r['file']} ok={r['ok']} {r['wall_s']:.1f}s (écoulé {el/60:.1f} min)", flush=True)
    print("[run] terminé", flush=True)


if __name__ == "__main__":
    main()
