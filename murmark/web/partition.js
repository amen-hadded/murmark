/* Les trois sonagrammes et la bande du message, superposés : un même axe du temps, une seule tête de lecture,
   un seul surligneur. */
import {$, T, el, borne, densite, image, nb, pct, hz, instant, echec, ETROIT, CALME} from "./outils.js";
import {C, tirage, plafond, melange, fragments} from "./encre.js";
import {S, piste, decalage, bandeActuelle, NOM} from "./donnees.js";

const CLES = ["orig", "marque", "test"], TOUTES = [...CLES, "lu"], ZOOM_MIN = 0.02;
const B = {}, IMG = new Map(), EN_COURS = new Map();
let agir = {aller() {}, ouvrir() {}, change() {}};          // branchés par app.js

// ---------------------------------------------------------------- images
const largeur = () => Math.max(...CLES.map(k => B[k].n.clientWidth), 200);
export const base = pid => (IMG.get(pid) || [])[0] || null;
export function charger(pid, vite) {
  if (base(pid)) return Promise.resolve(base(pid));
  if (!EN_COURS.has(pid)) {
    const cols = Math.round(borne(largeur() * densite(), 320, vite ? 900 : 1600));
    EN_COURS.set(pid, image(pid, 0, S.P[pid].duree_s, cols, 256).then(im => { IMG.set(pid, [im]); return im; }).finally(() => EN_COURS.delete(pid)));
  }
  return EN_COURS.get(pid);
}
export function oublier(pid) { IMG.delete(pid); }
export function toutOublier(sauf) { for (const p of [...IMG.keys()]) if (p !== sauf) IMG.delete(p); }
function meilleure(pid, a, b, pps, rangs) {
  const l = IMG.get(pid);
  if (!l) return null;
  let m = l[0], note = -1;
  for (const w of l) {
    if (w !== l[0] && (w.t0 > Math.max(0, a) + 1e-3 || w.t1 < Math.min(b, w.duree) - 1e-3)) continue;
    const n = Math.min(1, w.cols / (w.t1 - w.t0) / pps) * (0.6 + 0.4 * Math.min(1, w.rows / rangs));
    if (n > note + 0.02) { m = w; note = n; }
  }
  return {im: m, note};
}
let minuteur = 0, ctl = null;
export function preciser(delai = 150) { clearTimeout(minuteur); minuteur = setTimeout(demanderDetails, delai); }
async function demanderDetails() {                          // images plus fines pour la vue et la ligne ouverte
  if (!S.orig) return;
  if (ctl) ctl.abort();
  const c = (ctl = new AbortController()), {t0, t1} = S.vue, span = t1 - t0, zoome = span < S.dur * 0.98, taches = [];
  for (const k of CLES) {
    const n = B[k].n, W = n.clientWidth * densite(), H = zone(B[k]).hs * densite(), pps = W / span, rangs = S.ouverte === k || !S.ouverte ? borne(H, 256, 640) : 256, dec = decalage(k);
    for (const co of couches(k)) {
      if (!base(co.pid)) continue;
      const m = meilleure(co.pid, t0 - co.dec, t1 - co.dec, pps, rangs);
      if (m.note > 0.9) continue;
      const D = S.P[co.pid].duree_s, marge = zoome ? span * 0.3 : 0, a = Math.max(0, t0 - dec - marge), b = Math.min(D, t1 - dec + marge);
      if (b - a < 0.005) continue;
      taches.push(image(co.pid, a, b, Math.round(borne(pps * (b - a), 64, 4096)), Math.round(rangs), c.signal).then(im => {
        const l = IMG.get(co.pid);
        if (!l) return;
        l.push(im);
        if (l.length > 6) l.splice(1, 1);
        redessiner();
      }));
    }
  }
  for (const r of await Promise.allSettled(taches)) if (r.status === "rejected" && r.reason.name !== "AbortError" && c === ctl) echec(r.reason);
}

// ce que montre chaque ligne : une ou deux encres sur la même feuille
function couches(k) {
  const dec = decalage(k);
  if (k === "lu") return [];                                  // la bande du message a son propre dessin
  if (k === "orig") return S.orig ? [{pid: S.orig, encre: "orig", dec}] : [];
  if (k === "marque") {
    if (!S.marque) return [];
    if (S.vueMarque === "filigrane") return [{pid: S.residu, encre: "marque", dec, propre: true}];
    if (S.vueMarque === "transparence") return [{pid: S.orig, encre: "orig", genre: "pale", dec}, {pid: S.residu, encre: "marque", dec, propre: true}];
    return [{pid: S.marque, encre: "marque", dec}];
  }
  if (!S.test) return [];
  const t = {pid: S.test, encre: "test", dec};
  return S.vueTest === "surimpression" && S.marque && !S.externe ? [{pid: S.marque, encre: "marque", dec: 0}, t] : [t];
}
const vivante = k => (k === "lu" ? !!S.puces : couches(k).length > 0);

// ---------------------------------------------------------------- dessin
let trame = 0, sale = false;
export function redessiner() { sale = true; animer(); }
export function animer() { if (!trame) trame = requestAnimationFrame(image_suivante); }
let battement = () => {};
export function surBattement(f) { battement = f; }
function image_suivante() {
  trame = 0;
  if (S.joue) battement();
  if (sale) { sale = false; toutDessiner(); if (viseur.t != null) survoler(B[viseur.k], viseur.souris); }      // la vue a bougé sous le pointeur
  if (S.joue) animer();
}
function ajuster(cv) {
  const d = densite(), w = Math.max(1, Math.round(cv.clientWidth * d)), h = Math.max(1, Math.round(cv.clientHeight * d));
  if (cv.width !== w || cv.height !== h) { cv.width = w; cv.height = h; }
  const ctx = cv.getContext("2d");
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  ctx.globalAlpha = 1;
  ctx.globalCompositeOperation = "source-over";
  ctx.clearRect(0, 0, w, h);
  return [ctx, w, h, d];
}
const copies = b => b.k === "marque" && S.ouverte === "marque" && S.ins && S.ins.infos.cycle_s && S.mode !== "onde";
function zone(b) {                                           // partage de la hauteur : sonagramme, onde, copies du message
  const H = b.n.clientHeight, pied = copies(b) ? 24 : ETROIT.matches && S.ouverte === b.k ? 18 : 0, u = H - pied;
  if (S.mode === "onde") return {hs: 0, yo: 0, ho: u, H, u};
  if (S.mode === "deux" && u > 120) return {hs: Math.round(u * 0.72), yo: Math.round(u * 0.72), ho: u - Math.round(u * 0.72), H, u};
  return {hs: u, yo: 0, ho: 0, H, u};
}
export function versY(f, im, hs) { return hs * (1 - Math.log(borne(f, im.fmin, im.fmax) / im.fmin) / Math.log(im.fmax / im.fmin)); }
const versF = (y, im, hs) => im.fmin * (im.fmax / im.fmin) ** (1 - borne(y / hs, 0, 1));

function poser(ctx, im, source, a, b, W, y, h) {
  const u = im.cols / (im.t1 - im.t0), s0 = (a - im.t0) * u, s1 = (b - im.t0) * u, c0 = borne(s0, 0, im.cols), c1 = borne(s1, 0, im.cols);
  if (c1 - c0 < 1e-6) return;
  ctx.imageSmoothingQuality = "high";
  ctx.drawImage(source, c0, 0, c1 - c0, im.rows, ((c0 - s0) / (s1 - s0)) * W, y, ((c1 - c0) / (s1 - s0)) * W, h);
}
function onde(ctx, im, a, b, W, y, h, encre) {
  const mid = y + h / 2, amp = h * 0.47, n = im.cols, u = n / (im.t1 - im.t0), col = x => (a + (x / W) * (b - a) - im.t0) * u, eff = new Float32Array(W);
  let suite = null;
  ctx.fillStyle = encre;
  for (let x = 0; x < W; x++) {
    let i = Math.floor(col(x)), j = Math.floor(col(x + 1));
    if (j < 0 || i >= n) { suite = null; continue; }
    i = Math.max(0, i); j = Math.min(n - 1, Math.max(i, j));
    let mn = 127, mx = -128, r = 0;
    for (; i <= j; i++) { mn = Math.min(mn, im.crete[2 * i]); mx = Math.max(mx, im.crete[2 * i + 1]); r = Math.max(r, im.rms[i]); }
    let y1 = mid - (mx / 127) * amp, y2 = mid - (mn / 127) * amp;
    if (suite !== null) { y1 = Math.min(y1, suite); y2 = Math.max(y2, suite); }
    ctx.fillRect(x, y1, 1, Math.max(1, y2 - y1));
    suite = mid - ((mx + mn) / 254) * amp;
    eff[x] = (r / 255) * amp;
  }
  ctx.fillStyle = melange(encre, C.papier, 0.45);
  for (let x = 0; x < W; x++) if (eff[x] > 1) ctx.fillRect(x, mid - eff[x], 1, 2 * eff[x]);
}
function dessinerBande(b) {
  const [ctx, W, H, d] = ajuster(b.cv), liste = couches(b.k), z = zone(b), {t0, t1} = S.vue, premiere = liste.length && base(liste[0].pid);
  ctx.fillStyle = C.papier;
  ctx.fillRect(0, 0, W, H);
  if (!premiere) return;
  const hs = Math.round(z.hs * d);
  liste.forEach((c, i) => {
    const m = meilleure(c.pid, t0 - c.dec, t1 - c.dec, W / (t1 - t0), z.hs * d);
    if (!m) return;
    if (hs) {
      ctx.globalCompositeOperation = i ? (C.nuit ? "screen" : "multiply") : "source-over";
      poser(ctx, m.im, tirage(m.im, c.encre, i ? "calque" : c.genre || "", c.propre ? plafond(base(c.pid)) : S.plafond, S.plage), t0 - c.dec, t1 - c.dec, W, 0, hs);
      ctx.globalCompositeOperation = "source-over";
    }
    if (z.ho && i === liste.length - 1) {
      if (hs) { ctx.fillStyle = C.trait; ctx.fillRect(0, hs, W, 1); }
      onde(ctx, m.im, t0 - c.dec, t1 - c.dec, W, z.yo * d, z.ho * d, C[c.encre]);
    }
  });
  const c = liste[liste.length - 1], fin = ((S.P[c.pid].duree_s + c.dec - t0) / (t1 - t0)) * W;       // après la fin du son : le bureau
  if (fin < W) { ctx.fillStyle = C.bureau; ctx.fillRect(Math.max(0, fin), 0, W, H); }
  const bande = S.bande && hs && b.k !== "orig" && bandeActuelle();
  if (bande && S.ouverte === b.k) {
    ctx.strokeStyle = C.marque;
    ctx.lineWidth = Math.max(1, d);
    ctx.setLineDash([2 * d, 5 * d]);
    for (const f of bande) { const y = Math.round(versY(f, premiere, hs)) + 0.5; ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(W, y); ctx.stroke(); }
    ctx.setLineDash([]);
  }
  if (copies(b)) dessinerCopies(ctx, W, z.u * d, d, S.ins.infos.cycle_s, 0, piste("marque").duree_s, C.marque);
  else if (z.u < z.H) dessinerGraduations(ctx, W, z.u * d, d, 13, 3);
}
function dessinerCopies(ctx, W, y, d, cyc, debut, D, encre, parts) {        // chaque accolade : une copie complète du message
  const {t0, t1} = S.vue, x = t => ((t - t0) / (t1 - t0)) * W, n = Math.floor((D - debut) / cyc + 0.02);
  ctx.font = `${13 * d}px ${C.police}`;
  ctx.textBaseline = "middle";
  ctx.lineWidth = Math.max(1, 1.5 * d);
  ctx.strokeStyle = ctx.fillStyle = encre;
  for (let i = 0; debut + i * cyc < D - 0.05; i++) {
    const a = x(Math.max(0, debut + i * cyc)) + 1.5 * d, b = x(Math.min(D, debut + (i + 1) * cyc)) - 1.5 * d, entiere = i < n;
    if (b < 0 || a > W) continue;
    const g = Math.max(a, 0), l = Math.min(b, W), txt = (entiere ? T("copie {0}", i + 1) : T("début de la copie {0}", i + 1)) + (parts && parts.has(i) ? ", " + pct(parts.get(i), 0) : ""), tw = ctx.measureText(txt).width, place = l - g > tw + 24 * d, m = (g + l) / 2, yy = y + 12 * d;
    ctx.setLineDash(entiere ? [] : [3 * d, 3 * d]);
    ctx.beginPath();
    if (a >= 0) { ctx.moveTo(a, y + 4 * d); ctx.lineTo(a, yy); } else ctx.moveTo(0, yy);
    if (place) { ctx.lineTo(m - tw / 2 - 6 * d, yy); ctx.moveTo(m + tw / 2 + 6 * d, yy); }
    ctx.lineTo(l, yy);
    if (entiere && b <= W) ctx.lineTo(b, y + 4 * d);
    ctx.stroke();
    if (place) ctx.fillText(txt, m - tw / 2, yy + d);
  }
  ctx.setLineDash([]);
}
const PAS = [0.001, 0.002, 0.005, 0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 1800];
const SOUS = {15: 3, 30: 3, 60: 4, 120: 4, 1800: 3};
function dessinerGraduations(ctx, W, y, d, corps, trait, haut, bord = W) {        // bord : aucun nombre au-delà
  const {t0, t1} = S.vue, pps = W / (t1 - t0), pas = PAS.find(p => p * pps >= 74 * d) || 3600, sous = SOUS[pas] || (String(pas).replace(/[0.]/g, "")[0] === "2" ? 4 : 5);
  const dec = pas >= 1 ? 0 : pas >= 0.1 ? 1 : pas >= 0.01 ? 2 : 3;
  ctx.font = `${corps * d}px ${C.police}`;
  ctx.textBaseline = "alphabetic";
  ctx.fillStyle = C.encre;
  let libre = -Infinity;
  for (let i = Math.ceil((t0 * sous) / pas - 1e-9); (i * pas) / sous <= t1 + 1e-9; i++) {
    const t = (i * pas) / sous || 0, x = Math.round((t - t0) * pps), gros = i % sous === 0, l = (gros ? trait * 2.6 : trait) * d;
    ctx.fillRect(Math.min(x, W - d), haut ? y - l : y, Math.max(1, d), l);
    if (!gros || x > bord) continue;
    const s = t < 60 && dec === 0 ? nb(t, 0) + (i === 0 ? " s" : "") : t < 60 ? nb(t, dec) : instant(t, dec), w = ctx.measureText(s).width;
    const g = x + 4 * d + w > bord ? x - w - 4 * d : x + 4 * d;                 // au bord droit, le nombre passe à gauche du trait
    if (g < libre) continue;
    ctx.fillText(s, g, haut ? y - 7 * d : y + 15 * d);
    libre = g + w + 6 * d;
  }
}
function dessinerRegle() {
  const cv = $("regle").firstElementChild, a = $("ascenseur"), tout = $("b-tout"), zoome = !!S.orig && S.vue.t1 - S.vue.t0 < S.dur * 0.999;
  a.hidden = tout.hidden = $("b-moins").disabled = !zoome;
  if (zoome) { a.firstElementChild.style.left = (S.vue.t0 / S.dur) * 100 + "%"; a.firstElementChild.style.width = ((S.vue.t1 - S.vue.t0) / S.dur) * 100 + "%"; }
  if (!cv.clientWidth) return;                          // téléphone, une ligne ouverte : pas de règle, mais les boutons de zoom
  const [ctx, W, H, d] = ajuster(cv);
  if (!S.orig) return;
  const x = t => ((t - S.vue.t0) / (S.vue.t1 - S.vue.t0)) * W;
  if (S.sel) { ctx.fillStyle = C.jaune; ctx.fillRect(x(S.sel.a), H - 21 * d, x(S.sel.b) - x(S.sel.a), 21 * d); if (C.nuit) ctx.fillStyle = "#17191a"; }
  const cache = zoome ? cv.getBoundingClientRect().right - tout.getBoundingClientRect().left : 0;      // bouton posé sur le bout de la règle
  dessinerGraduations(ctx, W, H, d, 13, 4, true, cache > 0 ? W - (cache + 5) * d : W);
}
// marge de droite : axe des fréquences et coupe du sonagramme à l'instant visé (« section » du sonagraphe)
function dessinerAxe(b) {
  if (!b.axe.clientWidth) return;
  const [ctx, W, H, d] = ajuster(b.axe), liste = couches(b.k), im = liste.length && base(liste[0].pid);
  if (!im || !(S.ouverte === b.k || (!S.ouverte && b.n.clientHeight > 130))) return;
  const z = zone(b), hs = z.hs * d;
  if (!hs) return;
  const t = viseur.t != null ? viseur.t : S.t;
  liste.forEach(c => {
    const m = meilleure(c.pid, t - c.dec, t - c.dec, 1e9, 256), i = m && Math.floor(((t - c.dec - m.im.t0) / (m.im.t1 - m.im.t0)) * m.im.cols);
    if (!m || i < 0 || i >= m.im.cols) return;
    const haut = c.propre ? plafond(base(c.pid)) : S.plafond;
    ctx.beginPath();
    ctx.moveTo(0, 0);
    for (let r = 0; r < m.im.rows; r++) {
      const db = m.im.db_bas - (m.im.db_bas * m.im.niv[r * m.im.cols + i]) / 255;
      ctx.lineTo(borne((db - haut + S.plage) / S.plage, 0, 1.1) * W * 0.82, ((r + 0.5) / m.im.rows) * hs);
    }
    ctx.lineTo(0, hs);
    ctx.globalAlpha = c.genre === "pale" ? 0.18 : 0.42;
    ctx.fillStyle = C[c.encre];
    ctx.fill();
    ctx.globalAlpha = 1;
  });
  ctx.font = `${13 * d}px ${C.police}`;
  ctx.textBaseline = "middle";
  ctx.fillStyle = C.encre;
  let bas = Infinity;
  for (const f of [50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000]) {
    if (f < im.fmin || f > im.fmax) continue;
    const y = Math.round(versY(f, im, hs));
    if (bas - y < 15 * d || y < 9 * d || y > H - 40 * d) continue;
    bas = y;
    ctx.fillRect(0, y, 7 * d, Math.max(1, d));
    ctx.fillText(f === 1000 ? "1 kHz" : hz(f, true), 11 * d, y + d);
  }
  const bande = S.bande && b.k !== "orig" && bandeActuelle();
  if (bande) {
    const [y2, y1] = bande.map(f => Math.round(versY(f, im, hs)));
    ctx.fillStyle = C.marque;
    ctx.fillRect(W - 9 * d, y1, 5 * d, y2 - y1);
  }
}
// la bande du message : une case par fragment, en face de l'instant et du registre où il est inséré
function ruban(ctx, W, h, d) {
  const p = S.puces, {t0, t1} = S.vue, R = p.rangs, u = W / (t1 - t0), pas = p.pas_s * u, x0 = (p.debut_s + decalage("lu") - t0) * u, lut = fragments(), jeu = h / R > 6 * d ? Math.max(1, Math.round(d)) : 0;
  const y = r => Math.round((r * h) / R), haut = r => Math.max(1, y(r + 1) - y(r) - jeu);
  if (pas >= 3 * d) {                                        // assez de place : cases séparées
    for (let c = Math.max(0, Math.floor(-x0 / pas)), n = Math.min(p.cols, Math.ceil((W - x0) / pas)); c < n; c++) {
      const a = Math.round(x0 + c * pas), l = Math.max(1, Math.round(x0 + (c + 1) * pas) - a - Math.max(1, Math.round(d * 0.8)));
      for (let r = 0; r < R; r++) { const v = p.v[r * p.cols + c]; if (v === -128) continue; ctx.fillStyle = lut.css[v + 128]; ctx.fillRect(a, y(r), l, haut(r)); }
    }
    return;
  }
  const cv = document.createElement("canvas"), cx = cv.getContext("2d");
  cv.width = W; cv.height = R;
  const im = cx.createImageData(W, R), m = new Uint32Array(im.data.buffer);
  for (let x = 0; x < W; x++) {
    const a = Math.max(0, Math.floor((x - x0) / pas)), b = Math.min(p.cols, Math.max(a + 1, Math.floor((x + 1 - x0) / pas)));
    if (x + 1 <= x0 || a >= p.cols) continue;
    for (let r = 0; r < R; r++) {
      let s = 0, n = 0;
      for (let c = a; c < b; c++) { const v = p.v[r * p.cols + c]; if (v !== -128) { s += v; n++; } }
      if (n) m[r * W + x] = lut.px[Math.round(s / n) + 128];
    }
  }
  cx.putImageData(im, 0, 0);
  ctx.imageSmoothingEnabled = false;
  for (let r = 0; r < R; r++) ctx.drawImage(cv, 0, r, W, 1, 0, y(r), W, haut(r));
  ctx.imageSmoothingEnabled = true;
}
function dessinerRuban(b) {
  const [ctx, W, H, d] = ajuster(b.cv), p = S.puces, ouverte = S.ouverte === "lecture";
  ctx.fillStyle = C.papier;
  ctx.fillRect(0, 0, W, H);
  if (b.axe.clientWidth) ajuster(b.axe);
  if (!p) return;
  const pied = ouverte && p.cycle_s ? 24 : 0, h = H - pied * d, t = piste(S.lu.k), fin = t.duree_s + decalage("lu"), x = ((fin - S.vue.t0) / (S.vue.t1 - S.vue.t0)) * W;
  ruban(ctx, W, h, d);
  if (x < W) { ctx.fillStyle = C.bureau; ctx.fillRect(Math.max(0, x), 0, W, H); }
  if (pied) dessinerCopies(ctx, W, h, d, p.cycle_s, p.phase_s + decalage("lu"), fin, C.lecture, p.parts);
  if (!ouverte || !b.axe.clientWidth) return;
  const a = b.axe.getContext("2d"), R = p.rangs, saut = Math.ceil((15 * d) / (h / R));
  a.font = `${13 * d}px ${C.police}`;
  a.textBaseline = "middle";
  for (let r = R - 1, i = 0; r >= 0; r--, i++) {            // registre de chaque piste, et pistes pilotes
    const y = Math.round(((r + 0.5) * h) / R), f = (p.bords_hz[i] + p.bords_hz[i + 1]) / 2;
    a.fillStyle = p.pilotes.includes(r) ? C.lecture : C.encre;
    a.fillRect(0, p.pilotes.includes(r) ? y - 3 * d : y, 7 * d, p.pilotes.includes(r) ? 6 * d : Math.max(1, d));
    if (i % saut === 0) { a.fillStyle = C.encre; a.fillText(hz(Math.round(f / 50) * 50, true), 11 * d, borne(y, 8 * d, h - 7 * d) + d); }
  }
}
function toutDessiner() {
  if (!S.cat) return;
  for (const k of CLES) { dessinerBande(B[k]); dessinerAxe(B[k]); }
  dessinerRuban(B.lu);
  dessinerRegle();
  placer();
}

// ---------------------------------------------------------------- repères posés sur les feuilles
const viseur = {t: null, k: null, souris: null};
let poignees = [];
export function definirPoignees(liste) { poignees = liste; placerPoignees(); }
function placerPoignees() {
  const b = B.test, im = S.test && base(S.test), z = zone(b), voir = im && z.hs && S.ouverte === "test";
  for (const n of [...b.n.querySelectorAll(".poignee")]) if (!voir || !poignees.some(p => p.id === n.dataset.id)) n.remove();
  if (!voir) return;
  for (const p of poignees) {
    let n = b.n.querySelector(`.poignee[data-id="${p.id}"]`);
    if (!n) {
      n = el("div", {class: "poignee", "data-id": p.id, tabindex: "0", role: "slider", "aria-orientation": "vertical"}, el("span"));
      const f = e => { const r = b.n.getBoundingClientRect(); poignees.find(q => q.id === n.dataset.id).regler(versF(e.clientY - r.top, base(S.test) || im, zone(b).hs)); };
      n.addEventListener("pointerdown", e => { if (e.button) return; e.stopPropagation(); e.preventDefault(); n.focus({preventScroll: true}); n.setPointerCapture(e.pointerId); n.dataset.tire = "1"; });
      n.addEventListener("pointermove", e => { if (n.dataset.tire) { n.dataset.tire = "2"; e.stopPropagation(); f(e); } });
      for (const ev of ["pointerup", "pointercancel"]) n.addEventListener(ev, e => { e.stopPropagation(); if (n.dataset.tire === "2") poignees.find(q => q.id === n.dataset.id).fin(); delete n.dataset.tire; });
      n.addEventListener("keydown", e => { const s = {ArrowUp: 1, ArrowRight: 1, ArrowDown: -1, ArrowLeft: -1}[e.key]; if (s) { e.preventDefault(); e.stopPropagation(); poignees.find(q => q.id === n.dataset.id).pas(s * (e.shiftKey ? 10 : 1)); } });
      n.addEventListener("keyup", e => { if (e.key.startsWith("Arrow")) poignees.find(q => q.id === n.dataset.id).fin(); });
      n.addEventListener("dblclick", e => e.stopPropagation());
      b.n.append(n);
    }
    n.style.top = versY(p.f, im, z.hs) + "px";
    n.firstChild.textContent = p.nom + " " + hz(p.f);
    for (const [a, v] of [["aria-label", p.nom], ["aria-valuemin", p.min], ["aria-valuemax", p.max], ["aria-valuenow", p.f], ["aria-valuetext", hz(p.f)]]) n.setAttribute(a, v);
  }
}
export function placer() {
  const {t0, t1} = S.vue, sp = t1 - t0 || 1, pos = t => ((t - t0) / sp) * 100;
  for (const k of TOUTES) {
    const b = B[k], la = vivante(k), x = pos(S.t);
    b.tete.hidden = !la || x < -0.05 || x > 100.05;
    b.tete.style.left = x + "%";
    const v = viseur.t != null && la;
    b.viseur.hidden = !v;
    if (v) b.viseur.style.left = pos(viseur.t) + "%";
    const s = la && S.sel, g = s && borne(pos(S.sel.a), 0, 100), d = s && borne(pos(S.sel.b), 0, 100);
    b.sel.hidden = !s || d - g < 0.02 || d - g > 99.9;       // tout est surligné : la règle le montre déjà
    if (s) { b.sel.style.left = g + "%"; b.sel.style.width = d - g + "%"; }
    const dec = la ? decalage(k) : 0, c = borne(pos(dec), 0, 100);
    b.coupee.hidden = !dec || c <= 0;
    if (dec) { b.coupee.style.width = c + "%"; b.coupee.firstChild.textContent = T("{0} s coupées", nb(dec, 2)); }
  }
  placerPoignees();
}
export function regleSeule() { dessinerRegle(); placer(); }
export function coupeSeule() { if (S.ouverte && B[S.ouverte]) dessinerAxe(B[S.ouverte]); }

// ---------------------------------------------------------------- vue : zoom, défilement, pointeur
export function voir(a, b) {
  const D = S.dur, sp = borne(b - a, Math.min(ZOOM_MIN, D), D);
  a = borne(a, 0, D - sp);
  if (Math.abs(a - S.vue.t0) < 1e-9 && Math.abs(a + sp - S.vue.t1) < 1e-9) return;
  S.vue = {t0: a, t1: a + sp};
  redessiner();
  preciser();
}
export const toutVoir = () => voir(0, S.dur);
export function zoomer(t, f) { const {t0, t1} = S.vue, sp = t1 - t0, ns = borne(sp * f, ZOOM_MIN, S.dur), r = (t - t0) / sp; voir(t - r * ns, t - r * ns + ns); }
export function zoomCentre(f) { const {t0, t1} = S.vue; if (S.orig) zoomer(S.t >= t0 && S.t <= t1 ? S.t : (t0 + t1) / 2, f); }
export function zoomSelection() { if (S.sel) voir(S.sel.a, S.sel.b); }
export function deselectionner() { S.sel = null; S.boucle = false; agir.change(); redessiner(); }

function survoler(b, e) {
  const r = b.n.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top, lu = b.k === "lu", liste = couches(b.k), im = lu ? S.puces : liste.length && base(liste[liste.length - 1].pid), z = zone(b);
  if (!im || x < 0 || y < 0 || x > r.width || y > r.height) return quitter();
  const t = S.vue.t0 + (x / r.width) * (S.vue.t1 - S.vue.t0), mots = [instant(t, 2)];
  viseur.t = t; viseur.k = b.k; viseur.souris = {clientX: e.clientX, clientY: e.clientY};
  if (lu) mots.push(...fragmentSous(t, y / (r.height - (S.ouverte === "lecture" && im.cycle_s ? 24 : 0))));
  else if (y < z.hs) {
    const c = liste[liste.length - 1], f = versF(y, im, z.hs), m = meilleure(c.pid, t - c.dec, t - c.dec, 1e9, 1e9).im, i = Math.floor(((t - c.dec - m.t0) / (m.t1 - m.t0)) * m.cols), j = Math.floor((y / z.hs) * m.rows);
    mots.push(hz(f));
    if (i >= 0 && i < m.cols && j < m.rows) { const q = m.niv[j * m.cols + i]; mots.push((q ? nb(m.db_bas - (m.db_bas * q) / 255, 0) : "< −140") + " dB"); }
  }
  for (const k of TOUTES) B[k].lu.hidden = k !== b.k;
  b.lu.textContent = mots.join("   ");
  b.lu.style.whiteSpace = "pre";
  const w = b.lu.offsetWidth, h = b.lu.offsetHeight;
  b.lu.style.left = (x + 14 + w > r.width ? x - w - 12 : x + 14) + "px";
  b.lu.style.top = borne(y - h - 8, 0, r.height - h) + "px";
  placer();
  coupeSeule();
}
function fragmentSous(t, u) {                                 // ce que dit la case sous le pointeur
  const p = S.puces, c = Math.floor((t - decalage("lu") - p.debut_s) / p.pas_s), r = Math.floor(u * p.rangs), v = c >= 0 && c < p.cols && r >= 0 && r < p.rangs ? p.v[r * p.cols + c] : -128;
  if (u > 1 || r >= p.rangs) return [];
  const i = p.rangs - 1 - r, mots = [hz(p.bords_hz[i]) + " – " + hz(p.bords_hz[i + 1])];
  return v === -128 ? mots : [...mots, v > 0 ? T("fragment juste") : T("fragment faux")];
}
function quitter() {
  if (viseur.t == null) return;
  viseur.t = viseur.k = null;
  for (const k of TOUTES) { B[k].lu.hidden = true; B[k].viseur.hidden = true; }
  coupeSeule();
}
// cliquer : tête de lecture ; glisser : surligner (au doigt, une fois zoomé : défiler) ; pincer ou molette : zoom
function attacher(n, k) {
  const doigts = new Map();
  let geste = null, x0 = 0, y0 = 0, tA = 0, vue0 = null, bouge = false, pince = null;
  const la = () => S.orig && (!k || vivante(k)), cadre = () => n.getBoundingClientRect(), tEn = (x, w) => S.vue.t0 + (x / w) * (S.vue.t1 - S.vue.t0);
  n.addEventListener("pointerdown", e => {
    if (!la() || (e.pointerType === "mouse" && e.button > 1)) return;
    n.setPointerCapture(e.pointerId);
    doigts.set(e.pointerId, {x: e.clientX, y: e.clientY});
    const r = cadre();
    if (doigts.size === 2) {
      const [a, b] = [...doigts.values()];
      pince = {d: Math.hypot(a.x - b.x, a.y - b.y) || 1, c: (a.x + b.x) / 2 - r.left, vue: {...S.vue}, w: r.width};
      geste = "pincer";
      return;
    }
    if (doigts.size > 2) return;
    const zoome = S.vue.t1 - S.vue.t0 < S.dur * 0.98;
    geste = e.button === 1 || e.altKey || (e.pointerType === "touch" && zoome && k) ? "defiler" : "surligner";
    if (e.button === 1) e.preventDefault();
    x0 = e.clientX; y0 = e.clientY; bouge = false; vue0 = {...S.vue};
    tA = borne(tEn(e.clientX - r.left, r.width), 0, S.dur);
  });
  n.addEventListener("pointermove", e => {
    if (k && e.pointerType !== "touch" && la()) survoler(B[k], e);
    if (!doigts.has(e.pointerId)) return;
    doigts.set(e.pointerId, {x: e.clientX, y: e.clientY});
    const r = cadre();
    if (geste === "pincer") {
      if (doigts.size < 2) return;
      const [a, b] = [...doigts.values()], d = Math.hypot(a.x - b.x, a.y - b.y) || 1, c = (a.x + b.x) / 2 - r.left, s0 = pince.vue.t1 - pince.vue.t0;
      const s = borne((s0 * pince.d) / d, ZOOM_MIN, S.dur), t = pince.vue.t0 + (pince.c / pince.w) * s0 - (c / pince.w) * s;
      voir(t, t + s);
      return;
    }
    if (!bouge && Math.abs(e.clientX - x0) < 4 && Math.abs(e.clientY - y0) < 4) return;
    bouge = true;
    if (geste === "surligner") {
      const t = borne(tEn(e.clientX - r.left, r.width), 0, S.dur);
      S.sel = {a: Math.min(tA, t), b: Math.max(tA, t)};
      agir.change();
      regleSeule();
    } else if (geste === "defiler") { const s = vue0.t1 - vue0.t0, dt = (-(e.clientX - x0) / r.width) * s; voir(vue0.t0 + dt, vue0.t1 + dt); }
  });
  const fin = e => {
    if (!doigts.has(e.pointerId)) return;
    doigts.delete(e.pointerId);
    if (geste === "pincer") { if (!doigts.size) geste = null; return; }
    if (e.type === "pointerup" && !bouge) {
      const r = cadre(), t = tEn(e.clientX - r.left, r.width);
      if (S.sel && (t < S.sel.a || t > S.sel.b)) deselectionner();           // hors du passage surligné : il s'efface
      agir.aller(t);
    }
    else if (geste === "surligner" && S.sel && S.sel.b - S.sel.a < (S.vue.t1 - S.vue.t0) * 0.003) deselectionner();
    geste = null;
  };
  n.addEventListener("pointerup", fin);
  n.addEventListener("pointercancel", fin);
  n.addEventListener("wheel", e => {
    if (!la()) return;
    const r = cadre(), lateral = e.shiftKey || Math.abs(e.deltaX) > Math.abs(e.deltaY), defile = document.scrollingElement.scrollHeight > innerHeight + 2;
    if (lateral) { const d = (((e.shiftKey && !e.deltaX ? e.deltaY : e.deltaX) * (e.deltaMode ? 24 : 1)) / r.width) * (S.vue.t1 - S.vue.t0); e.preventDefault(); voir(S.vue.t0 + d, S.vue.t1 + d); }
    else if (e.ctrlKey || e.metaKey || !defile) { e.preventDefault(); zoomer(tEn(e.clientX - r.left, r.width), Math.exp(e.deltaY * (e.deltaMode ? 0.05 : 0.0022))); }
  }, {passive: false});
  n.addEventListener("dblclick", () => { if (la()) { if (S.sel) zoomSelection(); else toutVoir(); } });
  if (k) n.addEventListener("pointerleave", quitter);
}
function attacherAscenseur() {
  const a = $("ascenseur");
  let prise = null;
  const t = e => { const r = a.getBoundingClientRect(); return ((e.clientX - r.left) / r.width) * S.dur; };
  a.addEventListener("pointerdown", e => { e.stopPropagation(); e.preventDefault(); a.setPointerCapture(e.pointerId); const s = S.vue.t1 - S.vue.t0, x = t(e); prise = x >= S.vue.t0 && x <= S.vue.t1 ? x - S.vue.t0 : s / 2; voir(x - prise, x - prise + s); });
  a.addEventListener("pointermove", e => { e.stopPropagation(); if (prise != null) { const s = S.vue.t1 - S.vue.t0, x = t(e) - prise; voir(x, x + s); } });
  for (const ev of ["pointerup", "pointercancel"]) a.addEventListener(ev, e => { e.stopPropagation(); prise = null; });
}

// ---------------------------------------------------------------- mise en place
export function imprimer(k) {                                // l'image sort de gauche à droite, comme du rouleau
  if (CALME.matches || document.hidden) return;
  const b = B[k], o = {duration: 640, easing: "linear"}, s = el("i", {class: "stylet"});
  for (const a of b.cv.getAnimations()) a.cancel();
  b.n.append(s);
  b.cv.animate([{clipPath: "inset(0 100% 0 0)"}, {clipPath: "inset(0 0 0 0)"}], o);
  const a = s.animate([{left: "0%"}, {left: "100%"}], o);
  a.onfinish = a.oncancel = () => s.remove();
}
export function texteAttente(k, ...contenu) { const n = B[k].txt; n.textContent = ""; n.append(...contenu); n.hidden = !contenu.length; B[k].ligne.classList.toggle("sans", contenu.length > 0); }
export function nommer() {
  for (const k of CLES) B[k].n.setAttribute("aria-label", T("{0} : spectrogramme. Cliquer pour placer la tête de lecture, glisser pour surligner.", NOM[k]));
  B.lu.n.setAttribute("aria-label", S.puces ? T("Fragments du message au fil du son : {0} % justes.", nb(S.puces.justes_pct, 1)) : T("Fragments du message"));
}
export function creer(actions) {
  agir = actions;
  const ro = new ResizeObserver(() => { redessiner(); preciser(260); });
  for (const k of TOUTES) {
    const n = document.querySelector(`[data-bande="${k}"]`), ligne = n.closest(".ligne");
    const b = (B[k] = {k, n, ligne, axe: ligne.querySelector(".axe"), cv: el("canvas", {"aria-hidden": "true"}), coupee: el("div", {class: "coupee", hidden: true}, el("span")), sel: el("div", {class: "surligne", hidden: true}),
      viseur: el("div", {class: "viseur", hidden: true}), tete: el("div", {class: "tete", hidden: true}), lu: el("div", {class: "lu-ici", hidden: true}), txt: el("div", {class: "attente-txt", hidden: true})});
    n.setAttribute("role", "group");
    n.append(b.cv, b.coupee, b.sel, b.viseur, b.tete, b.txt, b.lu);
    attacher(n, k);
    ro.observe(n);
  }
  attacher($("regle"), null);
  attacherAscenseur();
  ro.observe($("regle"));
}
// image d'une ligne pour la fiche imprimée et l'export PNG : feuille du jour, toute la largeur demandée
export function tirer(k, W, H, t0 = S.vue.t0, t1 = S.vue.t1) {
  const liste = couches(k), im = k === "lu" ? S.puces : liste.length && base(liste[0].pid);
  if (!im) return null;
  const cv = document.createElement("canvas"), ctx = cv.getContext("2d");
  cv.width = W; cv.height = H;
  ctx.fillStyle = C.papier;
  ctx.fillRect(0, 0, W, H);
  if (k === "lu") ruban(ctx, W, H, 2);
  liste.forEach((c, i) => {
    const m = meilleure(c.pid, t0 - c.dec, t1 - c.dec, W / (t1 - t0), H).im;
    ctx.globalCompositeOperation = i ? (C.nuit ? "screen" : "multiply") : "source-over";
    poser(ctx, m, tirage(m, c.encre, i ? "calque" : c.genre || "", c.propre ? plafond(base(c.pid)) : S.plafond, S.plage), t0 - c.dec, t1 - c.dec, W, 0, H);
  });
  return cv;
}
