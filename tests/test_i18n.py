"""Langues de l'interface (python -m pytest tests -q) : chaque texte affiché a sa version anglaise.

La page est en anglais par défaut. Ses textes sont écrits en français (index.html et les scripts de murmark/web/) et
traduits par le dictionnaire murmark/web/i18n.js ; le serveur envoie ses libellés dans les deux langues
({"fr": …, "en": …}).
"""
import ast
import io
import json
import os
import re
import shutil
import sys
from html.parser import HTMLParser

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
WEB = os.path.join(ROOT, "murmark", "web")
sys.path.insert(0, ROOT)

LIT = r'"(?:[^"\\\n]|\\.)*"'                       # littéral JS entre guillemets doubles
A_TRADUIRE = re.compile(r"[A-Za-zÀ-ÿ]{3,}|\d[ \u00a0\u202f]\d{3}|\d,\d")      # un mot, ou un nombre écrit à la française
TOUCHE = re.compile(r"^(.*\S)\s\(([^()]{1,9})\)$", re.S)                        # « Texte (touche) », comme dans outils.js
FRENCH = re.compile(r"[éèêëàâçùûôîïœ«»]")
VOID = {"input", "img", "br", "meta", "link", "use", "path", "circle", "rect", "line", "polyline", "stop", "source", "hr"}
# seuls textes dont la traduction anglaise est le texte lui-même (vérifiés un par un)
SAME = {"Murmark", "Position", "Documentation", "English", "Français", "Zoom", "Original", "WAV", "PNG", "Message", "Date", "Format",
        "SNR", "NMR", "SNR {0} dB, NMR {1} dB", "Message intact", "compact", "Pause", "MDCT", "IMDCT", "STDM-QIM", "CRC-32",
        "DCT", "Haar, cA", "Hamming (7,4)", "5 coefficients", "Segments", "Vote", "Modulation", "Reconstruction",
        "reconstruction", "correction", "positions", "projections", "mono"}


def _read(*p):
    return io.open(os.path.join(*p), encoding="utf-8").read()


def _dictionary():
    m = re.search(r"window\.WM_EN\s*=\s*(\{.*\});\s*$", _read(WEB, "i18n.js"), re.S)
    assert m, "i18n.js : objet window.WM_EN introuvable"
    pairs = json.loads(m.group(1), object_pairs_hook=list)
    keys = [k for k, _ in pairs]
    dup = sorted({k for k in keys if keys.count(k) > 1})
    assert not dup, f"i18n.js : clés en double {dup}"
    return dict(pairs)


class _Page(HTMLParser):
    """Textes et attributs affichés du corps de la page (hors scripts, styles et dessins)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack, self.skip, self.body, self.found = [], 0, False, []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "body":
            self.body = True
        if tag not in VOID:
            sk = tag in ("script", "style") or "sprite" in (a.get("class") or "").split()
            self.stack.append(sk)
            self.skip += sk
        if self.body and not self.skip:
            self.found += [a[k].strip() for k in ("title", "aria-label", "placeholder", "alt", "data-bulle") if a.get(k)]

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if tag not in VOID and self.stack:
            self.skip -= self.stack.pop()

    def handle_data(self, d):
        if self.body and not self.skip and d.strip():
            self.found.append(d.strip())


def _diagram_texts(js):
    """Textes des blocs des schémas (principe.js) : [texte, sous-titre, genre, titre, détail], box(…) et titre(…)."""
    src = js[js.index("function schema("):js.index("export function montrerPrincipe(")]
    el = r"(?:\w+\s*\?\s*" + LIT + r"\s*:\s*)?" + LIT
    suite = r"(" + el + r")\s*,\s*(" + el + r")\s*,\s*" + LIT + r"\s*,\s*(" + el + r")\s*,\s*(" + el + r")\s*"
    blocs = re.findall(r"\[\s*" + suite + r"\]", src) + re.findall(r"\bbox\([^\"\n]*" + suite + r"\)", src)
    titres = re.findall(r"\btitre\(\s*\d+\s*,\s*(" + LIT + r")\s*\)", src)
    genres = re.findall(r'"(?:sig|msg|key)"\s*,', src)
    assert len(blocs) >= len(genres) and len(blocs) > 25 and len(titres) == 4, "structure de schema() modifiée ?"
    out = [json.loads(x) for b in blocs for g in b for x in re.findall(LIT, g)] + [json.loads(x) for x in titres]
    return [s for s in out if s]


def test_every_displayed_text_has_an_english_version():
    en = _dictionary()
    page = _Page()
    page.feed(_read(WEB, "index.html"))
    js = {f: _read(WEB, f) for f in sorted(os.listdir(WEB)) if f.endswith(".js") and f != "i18n.js"}
    seen = set()
    for s in page.found:                                 # le texte entier, sinon le texte et la touche à part (outils.js, fixe)
        m = None if s in en else TOUCHE.match(s)
        seen |= {("index.html", x) for x in (m.groups() if m else [s])}
    seen |= {("schéma", s) for s in _diagram_texts(js["principe.js"])}
    for f, code in js.items():
        seen |= {(f, json.loads(s)) for s in re.findall(r"\bT\(\s*(" + LIT + ")", code)}
        autres = re.findall(r"\bT\((?!\s*\")[^)]*\)?", code)           # texte non lisible d'ici : seulement les deux cas suivis
        assert not autres or f in ("principe.js", "outils.js"), f"{f} : T() sans texte écrit en clair {autres}"
    assert len(js) > 8 and len(seen) > 350
    wanted = {(w, s) for w, s in seen if w.endswith(".js") or A_TRADUIRE.search(s)}
    missing = sorted(f"{where} : {s}" for where, s in wanted if s not in en and (A_TRADUIRE.search(s) or "{" not in s))
    assert not missing, "textes sans traduction anglaise :\n" + "\n".join(missing)

    for fr, tr in en.items():
        assert sorted(re.findall(r"\{\d+\}", fr)) == sorted(re.findall(r"\{\d+\}", tr)), f"repères {{n}} différents : {fr!r}"
        assert fr.count("|") == tr.count("|"), f"séparateurs « | » différents : {fr!r}"
        assert tr.strip() and tr == tr.strip(), f"traduction vide ou entourée d'espaces : {fr!r}"
        assert tr != fr or fr in SAME, f"traduction identique au français (à traduire, ou à ajouter à SAME) : {fr!r}"
        if fr != "Français":
            assert not FRENCH.search(tr), f"traduction encore en français : {fr!r} → {tr!r}"
            assert not re.search(r"\s[:;!?%]", tr), f"ponctuation française dans la traduction : {tr!r}"
    used = {s for _, s in seen}
    unused = sorted(k for k in en if k not in used)
    assert not unused, f"i18n.js : clés inutilisées {unused}"

    html = _read(WEB, "index.html")
    assert html.index("/static/i18n.js") < html.index("/static/app.js"), "i18n.js doit être chargé avant app.js"
    assert '<html lang="en"' in html and 'id="langues"' in html and 'data-lang="en"' in html and 'data-lang="fr"' in html


def test_server_texts_are_bilingual():
    from murmark import cli, interface as W

    def walk(x, path="catalogue"):
        if isinstance(x, dict):
            if "fr" in x:
                assert set(x) == {"fr", "en"} and all(isinstance(v, str) and v for v in x.values()), path
                assert not FRENCH.search(x["en"]), f"{path} : anglais attendu, reçu {x['en']!r}"
            for k, v in x.items():
                walk(v, f"{path}.{k}")
        elif isinstance(x, list):
            for i, v in enumerate(x):
                walk(v, f"{path}[{i}]")

    W.PISTES = W.Pistes()
    try:
        walk(W.api_catalogue())
    finally:
        shutil.rmtree(W.PISTES.dir, ignore_errors=True)
    assert W.Erreur("fichier introuvable", "file not found").texte == {"fr": "fichier introuvable", "en": "file not found"}
    try:
        cli.preparer_message("x" * 90)
    except ValueError as e:
        assert W._erreur_cli(e).texte == {"fr": "message de 90 octets > 80", "en": "message of 90 bytes > 80"}
    # fréquences écrites comme dans la page : 4 kHz et non 4000 Hz, virgule en français, point en anglais
    for cle, params, fr, en in (("passe_bas", {"fc": 4000}, "Passe-bas 4 kHz", "Low-pass 4 kHz"),
                                ("passe_haut", {"fc": 500}, "Passe-haut 500 Hz", "High-pass 500 Hz")):
        assert W.construire(cle, params, 44100)[1] == {"fr": fr, "en": en}
    assert W._hz(22050) == ("22,05 kHz", "22.05 kHz") and W._hz(999) == ("999 Hz", "999 Hz")

    # chaque message écrit en dur dans le serveur a sa version anglaise
    noeuds = [(f, n) for f in ("interface.py", "cli.py") for n in ast.walk(ast.parse(_read(ROOT, "murmark", f)))]
    for f, node in noeuds:
        if not isinstance(node, ast.Call):
            continue
        name = getattr(node.func, "id", None) or getattr(node.func, "attr", None)
        msg = {"Erreur": node.args[:1], "Refus": node.args[:1], "_erreur": node.args[1:2]}.get(name)
        need = {"Erreur": 2, "Refus": 2, "_erreur": 3}.get(name)
        if msg and isinstance(msg[0], (ast.Constant, ast.JoinedStr)):
            assert len(node.args) + len(node.keywords) >= need, f"{f}, ligne {node.lineno} : message sans anglais"
