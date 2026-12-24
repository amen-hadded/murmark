/* Ligne « Message » : où lire, avec quelle clé, ce qu'il reste de chaque fragment, et la feuille de résultat. */
import {$, T, el, loc, borne, nb, pct, suivi, sansEspace, khz, choisir, groupe, etat, noter} from "./outils.js";
import {S, piste, rendre, nomMethode, nomCourt, NOM} from "./donnees.js";
import {codeBits, rosace} from "./encre.js";
import {ouvrirFichier} from "./insertion.js";
import {relancer} from "./chaine.js";
import * as P from "./partition.js";

const L = {methode: null, cle: null};                        // null : comme à l'insertion
const methode = () => L.methode || (S.ins ? S.ins.methode : S.methode);
const cle = () => (L.cle != null ? L.cle : S.ins ? S.ins.cle : "");
export const demandeLecture = () => ({methode: methode(), cle: cle(), puces: true, direct: !S.externe && L.methode == null && L.cle == null});
export const cibleLue = () => (S.cible === "auto" || !S[S.cible] ? (S.test ? "test" : "marque") : S.cible);

// ---------------------------------------------------------------- verdict : e, état du voyant ; c, titre court de la ligne ; t et d, phrases
export function verdict(r, k) {
  const controle = k === "orig";
  if (r.methode === "optimisee") {
    if (r.trouve && r.identique === false) return {e: "demi", c: T("Autre message"), t: T("Un autre message"), d: T("Le contrôle CRC-32 est bon, mais ce texte n'est pas celui inséré dans ce son.")};
    if (r.trouve) return {e: "oui", c: T("Message intact"), t: T("Message retrouvé intact"), d: r.identique ? T("Identique au message inséré, caractère pour caractère. Contrôle CRC-32 réussi.") : T("Contrôle CRC-32 réussi. Pas de message de référence pour comparer.")};
    if ((r.z_pilotes || 0) >= (r.seuil_z || 4)) return {e: "demi", c: T("Message illisible"), t: T("Filigrane présent, message illisible"), d: T("Les pilotes sont détectés, mais aucun décodage ne passe le contrôle CRC-32.")};
    return controle ? {e: "neutre", c: T("Aucun message"), t: T("Aucun filigrane"), d: T("C'est le résultat attendu : le son d'origine sert de témoin.")}
      : {e: "non", c: T("Message perdu"), t: T("Filigrane perdu"), d: T("Pilotes absents ou trop faibles : autre clé, autre méthode, ou son trop dégradé.")};
  }
  if (r.erreur) return {e: "non", c: T("Message perdu"), t: T("Lecture impossible"), d: r.erreur};
  if (r.crc === "ok") return r.identique === false ? {e: "demi", c: T("Autre message"), t: T("Un autre message"), d: T("Le contrôle CRC-32 est bon, mais ce texte n'est pas celui inséré dans ce son.")}
    : {e: "oui", c: T("Message intact"), t: T("Message retrouvé intact"), d: r.identique ? T("Identique au message inséré, caractère pour caractère. Contrôle CRC-32 réussi.") : T("Contrôle CRC-32 réussi. Pas de message de référence pour comparer.")};
  if (r.crc === "absent" && r.identique) return {e: "oui", c: T("Message intact"), t: T("Message retrouvé intact"), d: T("Son court : la méthode du rapport n'ajoute pas de CRC. La comparaison se fait avec le message inséré.")};
  if (controle) return {e: "neutre", c: T("Aucun message"), t: T("Aucun message valable"), d: T("C'est le résultat attendu : le son d'origine sert de témoin.")};
  const [n, sur] = ecarts(r);
  return {e: "non", c: T("Message faux"), t: T("Message faux"), d: (n ? T("Caractères faux : {0} sur {1}.", n, sur) + " " : "") + (r.crc === "absent" ? T("Son court : sans CRC, la méthode du rapport rend un texte même quand le filigrane est perdu.") : T("Contrôle CRC-32 en échec. La méthode du rapport rend le texte malgré tout."))};
}
function ecarts(r) {                                         // caractères différents du message inséré, quand il est connu
  if (!r.attendu || !r.message) return [0, 0];
  const a = r.attendu.trimEnd(), b = r.message.trimEnd(), n = Math.max(a.length, b.length);
  let f = 0;
  for (let i = 0; i < n; i++) f += a[i] !== b[i];
  return [f, n];
}
const hexa = r => r.charge || (r.methode !== "optimisee" && r.message ? Array.from(r.message.slice(0, 80).padEnd(80)).map(c => (c.charCodeAt(0) & 255).toString(16).padStart(2, "0")).join("") : null);
function compare(lu, attendu) {                              // caractères différents surlignés en jaune
  const n = el("code", {class: sansEspace(lu) ? "serre" : null});
  if (attendu == null) { n.textContent = lu; return n; }
  const a = attendu.trimEnd(), b = lu.trimEnd();
  let i = 0;
  while (i < Math.max(a.length, b.length)) {
    const faux = a[i] !== b[i], d = i;
    while (i < Math.max(a.length, b.length) && (a[i] !== b[i]) === faux) i++;
    const s = b.slice(d, i) || " ".repeat(Math.min(i - d, 40));
    n.append(faux ? el("mark", {text: s}) : s);
  }
  return n;
}
function jauge(z, seuil) {
  const u = v => borne(v, 0, 40) / 40, n = el("div", {class: "jauge", role: "img", "aria-label": T("z des pilotes : {0}", nb(z, 1))}), pose = (v, ...q) => { const e = el("div", {class: "j-t"}, ...q); e.style.setProperty("--u", u(v)); return e; };
  const p = el("i"); p.style.setProperty("--u", u(z));
  n.append(p, ...[0, seuil, 10, 20, 30, 40].map(v => { const e = pose(v, el("span", {text: v === 40 ? "40+" : v === seuil ? T("{0}, seuil", v) : String(v)})); if (v === seuil) e.classList.add("seuil"); return e; }));
  return n;
}

// ---------------------------------------------------------------- fragments du message (murmark/puces.py)
function deballer(p) {
  if (!p) return null;
  const o = atob(p.b64), v = new Int8Array(o.length);
  for (let i = 0; i < o.length; i++) v[i] = o.charCodeAt(i);
  return Object.assign({v, parts: new Map(p.copies)}, p, {b64: null});
}
function legendeFragments() {
  const g = $("g-lu"), p = S.puces, cle = (c, s) => el("span", {class: "mes"}, el("i", {class: "frag " + c}), s);
  g.textContent = "";
  if (!p) return;
  g.append(cle("juste", T("fragment juste") + " " + pct(p.justes_pct)), cle("faux", T("fragment faux")),
    el("span", {class: "mes long", text: S.lu.r.methode === "optimisee" ? T("Le code correcteur rétablit le message à partir des fragments justes.") : T("Chaque bit est décidé au vote de ses cinq fragments.")}));
}

// ---------------------------------------------------------------- feuille de résultat
export function montrerLecture() {
  const lg = $("lu-long"), i = $("temoin").firstElementChild, ligne = $("l-lecture");
  lg.textContent = "";
  legendeFragments();
  if (!S.lu) { i.removeAttribute("data-e"); delete ligne.dataset.e; $("nom-lecture").textContent = T("Message"); $("s-lecture").textContent = ""; P.texteAttente("lu", S.attend ? "" : T("Le message lu s'affichera ici.")); return; }
  const {r, k} = S.lu, v = verdict(r, k), h = hexa(r), ref = S.ins && k !== "orig" && !S.externe ? S.ins.infos.charge : null, opt = r.methode === "optimisee";
  i.dataset.e = ligne.dataset.e = v.e;
  $("nom-lecture").textContent = v.c;
  $("s-lecture").textContent = T("lu dans : {0}", nomLu(k)) + (opt ? ", z " + nb(r.z_pilotes, 1) : "");
  if (S.puces) P.texteAttente("lu"); else P.texteAttente("lu", k === "orig" ? T("Le son d'origine ne porte aucun message.") : T("Message de départ inconnu : ses fragments ne peuvent pas être vérifiés."));
  lg.append(el("div", {class: "dit"}, el("p", {class: "verdict", text: v.t}), el("p", {class: "verdict-s", text: v.d})));
  if (opt) lg.append(el("div", {class: "pilotes"}, el("span", {class: "mes"}, T("Détection des pilotes") + " ", el("b", {text: "z " + nb(r.z_pilotes, 1)})), jauge(r.z_pilotes || 0, r.seuil_z || 4)));
  const dl = el("dl", {class: "compare"}), b1 = el("canvas", {class: "code-bits", role: "img", "aria-label": T("Bits du message inséré")}), b2 = el("canvas", {class: "code-bits", role: "img", "aria-label": T("Bits du message lu")});
  if (r.attendu) dl.append(el("dt", {text: T("Inséré")}), el("dd", {}, el("code", {class: sansEspace(r.attendu) ? "serre" : null, text: r.attendu}), ref ? b1 : ""));
  dl.append(el("dt", {text: T("Lu")}), el("dd", {}, r.message ? compare(r.message, r.attendu) : el("span", {class: "note", text: T("rien")}), h || ref ? b2 : ""));
  lg.append(dl);
  const m = (a, b) => el("span", {class: "mes"}, a + " ", el("b", {text: b})), g = el("div", {class: "mesures"}, m(T("Méthode"), nomMethode(r.methode)));
  if (opt) g.append(m(T("Synchronisation"), r.recherche_synchro ? (r.trouve ? T("retrouvée, décalage de {0} échantillons", nb(r.decalage, 0)) : T("recherchée")) : T("grille d'origine")));
  if (opt && r.trouve) g.append(m("Format", r.format === "compact" ? T("compact") : T("texte")));
  if (!opt) g.append(m("CRC-32", {ok: T("réussi"), echec: T("en échec"), absent: T("absent")}[r.crc] || "?"));
  g.append(m(T("Son analysé"), khz(r.sr)), m(T("Calcul"), nb(r.temps_s, 2) + " s"));
  lg.append(g);
  bitsLus = () => { if (b1.clientWidth) codeBits(b1, ref); if (b2.clientWidth) codeBits(b2, h, ref); };
  bitsLus();
}
let bitsLus = () => {};
export const redessinerLus = () => bitsLus();
const nomLu = k => (k === "test" && S.externe ? S.P[S.externe].nom : NOM[k]);
export function resumeLecture() {                            // rappel du verdict sous le sonagramme attaqué
  if (!S.lu || S.lu.k !== "test") return "";
  const v = verdict(S.lu.r, "test"), z = S.lu.r.z_pilotes;
  return el("span", {class: "mes verdict-c", "data-e": v.e}, el("i"), el("b", {text: v.t}), z != null ? " z " + nb(z, 1) : "");
}
export function apresLecture(r, repos) {
  const k = cibleLue(), t = piste(k), v = verdict(r, k);
  S.lu = {r, k};
  S.puces = deballer(r.puces);
  if (repos) {
    const nom = nomLu(k), libs = k === "test" ? t.libelles || [] : [], h = {r, k, nom, libs, ext: !!S.externe}, p = S.hist[0];
    const meme = p && JSON.stringify([p.k, p.libs, p.r.z_pilotes, p.r.message, p.r.methode]) === JSON.stringify([h.k, h.libs, r.z_pilotes, r.message, r.methode]);
    if (!meme) { S.hist.unshift(h); S.hist.length = Math.min(S.hist.length, 12); noter(() => T("Lecture ({0}) : {1}", nomLu(k), verdict(r, k).t) + (r.z_pilotes != null ? ", z " + nb(r.z_pilotes, 1) : "")); }
    etat(v.t + (r.z_pilotes != null ? ", z " + nb(r.z_pilotes, 1) : ""));
  }
  montrerLecture(); cibles(); passees();
}
export function passees() {
  const n = S.hist.slice(1), plusieurs = new Set(S.hist.map(h => h.r.methode)).size > 1;
  $("passees").hidden = !n.length;
  $("hist").textContent = "";
  for (const h of n) $("hist").append(el("li", {}, el("span", {text: suivi((h.libs.length ? h.libs.map(loc).join(", ") : h.ext ? h.nom : NOM[h.k]) + (plusieurs ? ", " + nomCourt(h.r.methode) : ""), verdict(h.r, h.k).t.toLocaleLowerCase())}), el("span", {text: h.r.z_pilotes != null ? "z " + nb(h.r.z_pilotes, 1) : ""})));
}

// ---------------------------------------------------------------- réglages
export function cibles() {
  const c = $("c-cible"), k = cibleLue();
  if (!c.children.length) for (const v of ["test", "marque", "orig"]) c.append(el("button", {type: "button", role: "radio", "data-v": v}));
  for (const b of c.children) { b.textContent = NOM[b.dataset.v]; b.disabled = !S[b.dataset.v]; }
  choisir(c, k);
  const s = $("x-methode");
  if (s.children.length !== Object.keys(S.cat.methodes).length) { s.textContent = ""; for (const m in S.cat.methodes) s.append(el("option", {value: m})); }
  for (const o of s.children) o.textContent = nomMethode(o.value);
  s.value = methode();
  for (const n of document.querySelectorAll(".optimisee-x")) n.hidden = methode() !== "optimisee";
  if (document.activeElement !== $("x-cle")) $("x-cle").value = cle();
  rosace($("rosace-x"), cle());
  const n = $("n-cle"), autre = S.ins && !S.externe && cle() !== S.ins.cle;
  n.textContent = "";
  if (autre && methode() === "optimisee") n.append(T("Cette clé n'est pas celle de l'insertion : les deux rosaces diffèrent."), " ", el("button", {type: "button", class: "lien", text: T("Reprendre la bonne clé"), onclick: () => { L.cle = null; cibles(); relancer("lecture"); }}));
  $("b-externe").textContent = S.externe ? T("Revenir au son marqué") : T("Lire un autre fichier");
}
export function lierLecture() {
  groupe($("c-cible"), v => { S.cible = v; cibles(); relancer("lecture"); });
  $("x-methode").addEventListener("change", e => { L.methode = S.ins && e.target.value === S.ins.methode ? null : e.target.value; cibles(); relancer("lecture"); });
  $("x-cle").addEventListener("input", e => { L.cle = S.ins && e.target.value === S.ins.cle ? null : e.target.value; rosace($("rosace-x"), cle()); });
  $("x-cle").addEventListener("change", () => { cibles(); relancer("lecture"); });
  $("b-lire-message").addEventListener("click", () => relancer("lecture"));
  $("b-externe").addEventListener("click", () => { if (S.externe) { rendre(S.externe); S.externe = null; S.cible = "auto"; relancer("attaques", {neuf: true}); } else $("f-externe").click(); });
  $("f-externe").addEventListener("change", async e => { const f = e.target.files[0]; e.target.value = ""; if (f) lireExterne(f); });
}
export async function lireExterne(f) {
  const t = await ouvrirFichier(f, "externe");
  if (!t) return;
  S.P[t.id] = t;
  await P.charger(t.id);
  rendre(S.externe);
  S.externe = t.id; S.cible = "auto"; S.vueTest = "test";
  noter(() => T("Autre fichier à lire : {0}", t.nom));
  await relancer("attaques", {neuf: true});
}
