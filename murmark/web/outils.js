/* Langue, mise en forme, échanges avec le serveur, messages à l'écran.
   Les textes sont écrits en français dans les scripts et dans index.html ; T() renvoie leur version anglaise,
   tirée de i18n.js. Les libellés du serveur arrivent déjà dans les deux langues ({fr, en}) : loc() choisit. */
const EN = window.WM_EN || {};
const POSSEDE = Object.prototype.hasOwnProperty;
export let LANG = "en";
export function T(s, ...a) {
  const r = LANG === "en" && POSSEDE.call(EN, s) ? EN[s] : s;
  return a.length ? r.replace(/\{(\d+)\}/g, (m, i) => (a[+i] == null ? "" : String(a[+i]))) : r;
}
export const loc = x => (x == null ? "" : typeof x === "object" ? String(x[LANG] != null ? x[LANG] : x.fr) : String(x));
export const enClair = x => loc(x).replace(/ · /g, ", ");
export const locale = () => (LANG === "en" ? "en-US" : "fr-FR");

export const $ = id => document.getElementById(id);
export const tous = (s, r = document) => Array.from(r.querySelectorAll(s));
export const borne = (v, a, b) => (v < a ? a : v > b ? b : v);
export const densite = () => Math.min(2, window.devicePixelRatio || 1);
export const ETROIT = matchMedia("(max-width: 819px)");
export const DOIGT = matchMedia("(pointer: coarse)");
export const CALME = matchMedia("(prefers-reduced-motion: reduce)");

export function el(nom, attrs, ...enfants) {
  const e = document.createElement(nom);
  for (const k in attrs || {}) {
    const v = attrs[k];
    if (v == null || v === false) continue;
    if (k === "class") e.className = v;
    else if (k === "text") e.textContent = v;
    else if (k === "style") Object.assign(e.style, v);
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else e.setAttribute(k, v === true ? "" : String(v));
  }
  for (const c of enfants.flat()) if (c != null && c !== false) e.append(c);
  return e;
}
export function sv(nom, attrs, ...enfants) {
  const e = document.createElementNS("http://www.w3.org/2000/svg", nom);
  for (const k in attrs || {}) if (attrs[k] != null) e.setAttribute(k, String(attrs[k]));
  for (const c of enfants.flat()) if (c != null) e.append(c);
  return e;
}
export const glyphe = nom => sv("svg", {class: "g", "aria-hidden": "true"}, sv("use", {href: "#g-" + nom}));

// ---------------------------------------------------------------- nombres
const NF = new Map();
export function nb(v, d = 1) {
  if (v == null || !Number.isFinite(v)) return "?";
  let f = NF.get(LANG + d);
  if (!f) { f = new Intl.NumberFormat(locale(), {minimumFractionDigits: d, maximumFractionDigits: d}); NF.set(LANG + d, f); }
  return f.format(v).replace("-", "−");
}
export const court = s => (s.includes(LANG === "en" ? "." : ",") ? s.replace(/0+$/, "").replace(/[.,]$/, "") : s);
export const pct = (v, d = 1) => nb(v, d) + (LANG === "en" ? "%" : " %");
export const suivi = (a, b) => a + (LANG === "en" ? ": " : " : ") + b;       // « a : b », à la française ou à l'anglaise
export const sansEspace = t => /\S{30}/.test(t || "");                        // message codé : la coupure de ligne peut tomber n'importe où
export const khz = sr => court(nb(sr / 1000, 1)) + " kHz";
export function hz(f, bref) {
  if (f >= 1000) return court(nb(f / 1000, f >= 10000 ? 1 : 2)) + (bref ? "k" : " kHz");
  return Math.round(f) + (bref ? "" : " Hz");
}
export function instant(t, d = 1) {
  const q = 10 ** d, tot = Math.round(Math.max(0, Number.isFinite(t) ? t : 0) * q), m = Math.floor(tot / (60 * q)), r = tot - m * 60 * q;
  return m + ":" + String(Math.floor(r / q)).padStart(2, "0") + (d ? (LANG === "en" ? "." : ",") + String(r % q).padStart(d, "0") : "");
}
export function duree(s) {
  if (!Number.isFinite(s)) return "?";
  if (s < 59.95) return court(nb(s, 1)) + " s";
  const m = Math.floor(s / 60), r = Math.round(s - m * 60);
  return r >= 60 ? m + 1 + " min" : m + " min " + String(r).padStart(2, "0") + " s";
}
export function poids(n) {
  const u = LANG === "en" ? ["B", "KB", "MB"] : ["o", "Ko", "Mo"];
  return n < 1024 ? n + " " + u[0] : n < 1048576 ? nb(n / 1024, 0) + " " + u[1] : nb(n / 1048576, 1) + " " + u[2];
}
export const canaux = n => (n === 1 ? "mono" : n === 2 ? T("stéréo") : T("{0} canaux", n));
export const octetsUtf8 = s => new TextEncoder().encode(s).length;
export const racine = s => (s || "son").replace(/\.[^.]+$/, "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/[^A-Za-z0-9._-]+/g, "_").replace(/^_+|_+$/g, "").slice(0, 60) || "son";

export function pref(k, d) { try { return localStorage.getItem(k) ?? d; } catch (_) { return d; } }
export function retenir(k, v) { try { localStorage.setItem(k, v); } catch (_) { /* stockage indisponible */ } }
export function enregistrer(blob, nom) {
  const u = URL.createObjectURL(blob), a = el("a", {href: u, download: nom});
  document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(u), 5000);
}

// ---------------------------------------------------------------- serveur
async function reponse(chemin, opts) {
  let r;
  try { r = await fetch(chemin, opts); } catch (e) {
    if (e.name === "AbortError") throw e;
    throw new Error(T("Le serveur ne répond plus. Relancez « python -m murmark »."));
  }
  if (r.ok) return r;
  let d = null;
  try { d = await r.json(); } catch (_) { /* corps vide */ }
  throw new Error((d && loc(d.erreur)) || T("Erreur {0}", r.status));
}
export const lire = async (chemin, signal) => (await reponse(chemin, {signal})).json();
export const envoyer = async (chemin, corps) => (await reponse(chemin, {method: "POST", headers: {"Content-Type": "application/json", "X-WM": "1"}, body: JSON.stringify(corps || {})})).json();
export async function image(pid, t0, t1, cols, rows, signal) {
  const r = await reponse(`/api/image/${pid}?t0=${t0.toFixed(5)}&t1=${t1.toFixed(5)}&cols=${cols}&rows=${rows}`, {signal});
  const m = JSON.parse(r.headers.get("X-Image")), b = await r.arrayBuffer();
  return Object.assign(m, {crete: new Int8Array(b, 0, 2 * m.cols), rms: new Uint8Array(b, 2 * m.cols, m.cols), niv: new Uint8Array(b, 3 * m.cols)});
}
export function televerser(fichier, role, avance) {
  return new Promise((ok, ko) => {
    const x = new XMLHttpRequest();
    x.open("POST", "/api/televerser?nom=" + encodeURIComponent(fichier.name) + "&role=" + role);
    x.setRequestHeader("X-WM", "1");
    x.setRequestHeader("Content-Type", "application/octet-stream");
    x.upload.onprogress = e => { if (e.lengthComputable && avance) avance(e.loaded / e.total); };
    x.onload = () => {
      let d = null;
      try { d = JSON.parse(x.responseText); } catch (_) { /* rien */ }
      if (x.status >= 200 && x.status < 300) ok(d); else ko(new Error((d && loc(d.erreur)) || T("Erreur {0}", x.status)));
    };
    x.onerror = () => ko(new Error(T("Envoi interrompu : le serveur ne répond plus.")));
    x.send(fichier);
  });
}

// ---------------------------------------------------------------- messages
const JOURNAL = [];
export function etat(msg) { $("etat").textContent = msg; }
export function noter(fr) { JOURNAL.unshift({t: new Date(), fr}); if ($("d-journal").open) montrerJournal(); }   // fr : fonction, relue dans la langue affichée
export function montrerJournal() {
  const ol = $("journal");
  ol.textContent = "";
  if (!JOURNAL.length) ol.append(el("li", {}, el("span"), T("Rien pour l'instant.")));
  for (const j of JOURNAL.slice(0, 300)) ol.append(el("li", {}, el("time", {text: j.t.toLocaleTimeString(locale())}), el("span", {text: j.fr()})));
}
export function avis(msg, erreur = false) {
  const n = el("div", {class: erreur ? "erreur" : "", role: erreur ? "alert" : "status"}, el("p", {text: msg}),
    el("button", {type: "button", "aria-label": T("Fermer"), onclick: () => n.remove()}, glyphe("fermer")));
  const box = $("avis");
  box.append(n);
  while (box.children.length > 3) box.firstChild.remove();
  setTimeout(() => n.remove(), erreur ? 9000 : 4500);
}
export function echec(e) {
  if (e && e.name === "AbortError") return;
  const m = (e && e.message) || String(e);
  avis(m, true); etat(m); noter(() => m);
}

// ---------------------------------------------------------------- infobulles : « Texte (touche) » dans title
export function bulle(n, texte) { n.dataset.bulle = texte; n.removeAttribute("title"); if (!n.textContent.trim() && !n.hasAttribute("aria-label")) n.setAttribute("aria-label", texte.replace(/\s*\([^)]*\)$/, "")); }
export function initBulles() {
  const b = $("bulle");
  let sur = null, delai = 0;
  const cacher = () => { clearTimeout(delai); b.hidden = true; sur = null; };
  const montrer = n => {
    const t = n.dataset.bulle;
    if (!t || !n.isConnected) return;
    const m = /^(.*?)\s*\(([^()]{1,9})\)$/s.exec(t);
    b.textContent = m ? m[1] : t;
    if (m) b.append(el("kbd", {text: m[2]}));
    b.hidden = false;
    const r = n.getBoundingClientRect(), k = b.getBoundingClientRect();
    b.style.left = borne(r.left + r.width / 2 - k.width / 2, 6, innerWidth - k.width - 6) + "px";
    b.style.top = (r.bottom + 7 + k.height < innerHeight ? r.bottom + 7 : r.top - k.height - 7) + "px";
  };
  document.addEventListener("pointerover", e => {
    if (e.pointerType === "touch") return;
    const n = e.target.closest ? e.target.closest("[data-bulle]") : null;
    if (n === sur) return;
    cacher();
    if (n) { sur = n; delai = setTimeout(montrer, 380, n); }
  });
  document.addEventListener("pointerup", e => {
    const n = e.pointerType === "touch" && e.target.closest ? e.target.closest(".d-box[data-bulle], .cel[data-bulle]") : null;
    if (n) setTimeout(montrer, 0, n);
  });
  document.addEventListener("focusin", e => { const n = e.target.closest ? e.target.closest("[data-bulle]") : null; if (n && n.matches(":focus-visible")) montrer(n); });
  for (const ev of ["focusout", "pointerdown"]) document.addEventListener(ev, cacher, true);
  addEventListener("scroll", cacher, true);
}

// ---------------------------------------------------------------- groupes de choix (boutons radio)
const cocher = (b, oui) => { b.setAttribute("aria-checked", String(oui)); b.tabIndex = oui ? 0 : -1; };      // un seul arrêt de tabulation par groupe
export function choisir(groupe, valeur) {
  const b = tous('[role="radio"]', groupe);
  for (const x of b) cocher(x, x.dataset.v === String(valeur));
  if (b.length && !b.some(x => x.tabIndex === 0)) b[0].tabIndex = 0;
}
export function groupe(n, quand) {
  for (const b of tous('[role="radio"]', n)) b.tabIndex = b.getAttribute("aria-checked") === "true" ? 0 : -1;
  n.addEventListener("click", e => { const b = e.target.closest('[role="radio"]'); if (b && !b.disabled) quand(b.dataset.v, b); });
  n.addEventListener("keydown", e => {
    const sens = {ArrowLeft: -1, ArrowUp: -1, ArrowRight: 1, ArrowDown: 1}[e.key], b = tous('[role="radio"]:not(:disabled)', n), i = b.indexOf(document.activeElement);
    if (!sens || i < 0) return;
    e.preventDefault(); e.stopPropagation();
    const j = b[(i + sens + b.length) % b.length];
    j.focus(); j.click();
  });
}

// ---------------------------------------------------------------- langue des textes fixes
const FIXES = [], TOUCHE = /^(.*\S)\s\(([^()]{1,9})\)$/s;         // « Texte (touche) » : le texte et le nom de la touche se traduisent à part
const fixe = k => { const m = POSSEDE.call(EN, k) ? null : TOUCHE.exec(k); return m ? T(m[1]) + " (" + T(m[2]) + ")" : T(k); };
export function relever() {
  const garder = (n, a, v) => { const k = (v || "").trim(), m = TOUCHE.exec(k); if (k && (POSSEDE.call(EN, k) || (m && POSSEDE.call(EN, m[1])))) FIXES.push([n, a, v]); };
  for (const n of tous("[title]", document.body)) { bulle(n, n.getAttribute("title")); }
  const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let n = w.nextNode(); n; n = w.nextNode()) garder(n, null, n.nodeValue);
  for (const n of tous("[aria-label], [placeholder], [data-bulle]"))
    for (const a of ["aria-label", "placeholder", "data-bulle"]) if (n.hasAttribute(a)) garder(n, a, n.getAttribute(a));
}
export function mettreLangue(l) {
  LANG = l === "fr" ? "fr" : "en";
  document.documentElement.lang = LANG;
  document.title = "Murmark, " + T("banc de tatouage audio");
  for (const [n, a, v] of FIXES) {
    const k = v.trim(), s = fixe(k);
    if (a) n.setAttribute(a, s); else n.nodeValue = v.replace(k, () => s);
  }
  for (const b of $("langues").children) cocher(b, b.dataset.lang === LANG);
}
export function premiereLangue() {
  const u = new URL(location.href), q = u.searchParams.get("lang");
  if (q === "en" || q === "fr") {                 // ?lang=fr (option --lang fr) : retenu, puis retiré de l'adresse
    retenir("wm-lang", q);
    u.searchParams.delete("lang");
    try { history.replaceState(null, "", u.pathname + u.search + u.hash); } catch (_) { /* adresse inchangée */ }
    return q;
  }
  return pref("wm-lang", "en") === "fr" ? "fr" : "en";
}
