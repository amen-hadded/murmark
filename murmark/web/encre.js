/* Encres et sonagrammes : la densité d'encre suit le niveau, comme sur le papier d'un sonagraphe.
   Interpolation des teintes dans l'espace OKLab, pour des dégradés réguliers à l'œil. */
import {borne} from "./outils.js";

const PETIT = new Uint8Array(new Uint32Array([1]).buffer)[0] === 1;     // ordre des octets de la machine
export const C = {};
const RAMPES = new Map();

export function rvb(h) {
  h = String(h).trim().replace("#", "");
  if (h.length === 3) h = h.split("").map(c => c + c).join("");
  const n = parseInt(h.slice(0, 6), 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}
const lin = c => { c /= 255; return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4; };
const delin = c => Math.round(borne(c <= 0.0031308 ? 12.92 * c : 1.055 * Math.max(c, 0) ** (1 / 2.4) - 0.055, 0, 1) * 255);
function oklab([r, g, b]) {
  const R = lin(r), G = lin(g), B = lin(b);
  const l = Math.cbrt(0.4122214708 * R + 0.5363325363 * G + 0.0514459929 * B), m = Math.cbrt(0.2119034982 * R + 0.6806995451 * G + 0.1073969566 * B), s = Math.cbrt(0.0883024619 * R + 0.2817188376 * G + 0.6299787005 * B);
  return [0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s, 1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s, 0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s];
}
function deOklab([L, a, b]) {
  const l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3, m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3, s = (L - 0.0894841775 * a - 1.291485548 * b) ** 3;
  return [delin(4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s), delin(-1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s), delin(-0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s)];
}
export function melange(a, b, u) { const A = oklab(rvb(a)), B = oklab(rvb(b)); return "rgb(" + deOklab(A.map((v, i) => v + (B[i] - v) * u)).join(",") + ")"; }

export function lireEncres() {
  const cs = getComputedStyle(document.documentElement), v = n => cs.getPropertyValue(n).trim();
  Object.assign(C, {nuit: document.documentElement.dataset.theme === "nuit", papier: v("--papier"), bureau: v("--bureau"), encre: v("--encre"), encre2: v("--encre2"), trait: v("--trait"),
    orig: v("--i-orig"), marque: v("--i-marque"), test: v("--i-test"), lecture: v("--i-lecture"), jaune: v("--jaune"), police: v("--police")});
  RAMPES.clear();
}
// rampe d'une encre : papier -> encre -> encre saturée (plus foncée le jour, plus claire la nuit)
function rampe(encre, genre) {
  const cle = encre + genre;
  if (RAMPES.has(cle)) return RAMPES.get(cle);
  const c = oklab(rvb(C[encre])), fond = oklab(rvb(genre === "calque" ? (C.nuit ? "#000000" : "#ffffff") : C.papier));
  const fin = C.nuit ? [Math.min(0.97, c[0] + 0.2), c[1] * 0.4, c[2] * 0.4] : [c[0] * 0.55, c[1] * 0.6, c[2] * 0.6];
  const pts = genre === "pale" ? [[0, fond], [1, c.map((v, i) => fond[i] + (v - fond[i]) * 0.36)]] : [[0, fond], [0.72, c], [1, fin]];
  const out = new Uint32Array(256);
  for (let i = 0; i < 256; i++) {
    const t = i / 255, j = pts.length > 2 && t > pts[1][0] ? 1 : 0, [ta, A] = pts[j], [tb, B] = pts[j + 1], u = (t - ta) / (tb - ta);
    const [r, g, b] = deOklab(A.map((v, k) => v + (B[k] - v) * u));
    out[i] = PETIT ? ((255 << 24) | (b << 16) | (g << 8) | r) >>> 0 : ((r << 24) | (g << 16) | (b << 8) | 255) >>> 0;
  }
  RAMPES.set(cle, out);
  return out;
}

// fragments du message : vert plein, relu juste ; rouge très pâle, relu faux (l'encre manque là où le message manque)
let FRAGMENTS = null;
export function fragments() {
  const cle = C.lecture + C.test + C.papier;
  if (FRAGMENTS && FRAGMENTS.cle === cle) return FRAGMENTS;
  const css = [], px = new Uint32Array(256);
  for (let i = 0; i < 256; i++) {
    const u = (i - 127.5) / 127.5, c = melange(C.papier, u > 0 ? C.lecture : C.test, u > 0 ? u : -u * 0.34), [r, g, b] = c.match(/\d+/g).map(Number);
    css.push(c);
    px[i] = PETIT ? ((255 << 24) | (b << 16) | (g << 8) | r) >>> 0 : ((r << 24) | (g << 16) | (b << 8) | 255) >>> 0;
  }
  return (FRAGMENTS = {cle, css, px});
}

// L'encre compense la pente naturelle des sons (3 dB par octave autour de 1 kHz) pour que l'aigu reste lisible.
// Les niveaux lus sous le pointeur, eux, ne sont pas corrigés.
const PENTE = 3;
export function pentes(im) {
  if (im.pentes) return im.pentes;
  const p = new Int16Array(im.rows), r = Math.log2(im.fmax / im.fmin);
  for (let i = 0; i < im.rows; i++) p[i] = Math.round(PENTE * (Math.log2(im.fmin / 1000) + r * (1 - (i + 0.5) / im.rows)) * 255 / -im.db_bas);
  return (im.pentes = p);
}
export function plafond(im) {            // niveau de l'encre pleine : dépassé par 0,3 % de l'image
  if (im.plafond != null) return im.plafond;
  const h = new Uint32Array(512), p = pentes(im);
  for (let r = 0, i = 0; r < im.rows; r++) for (let c = 0; c < im.cols; c++, i++) h[im.niv[i] + 128 + p[r]]++;
  let reste = im.niv.length * 0.003, b = 511;
  while (b > 0 && (reste -= h[b]) > 0) b--;
  return (im.plafond = im.db_bas - (im.db_bas * (b - 128)) / 255);
}
export function tirage(im, encre, genre, haut, plage) {
  const cle = [encre, genre, C.nuit, haut.toFixed(1), plage].join();
  im.tirages = im.tirages || new Map();
  if (im.tirages.has(cle)) return im.tirages.get(cle);
  const R = rampe(encre, genre), lut = new Uint32Array(512), p = pentes(im);
  for (let b = 0; b < 512; b++) {
    const db = im.db_bas - (im.db_bas * (b - 128)) / 255;
    lut[b] = R[Math.round(255 * borne((db - haut + plage) / plage, 0, 1) ** 1.25)];
  }
  const cv = document.createElement("canvas");
  cv.width = im.cols; cv.height = im.rows;
  const ctx = cv.getContext("2d"), px = ctx.createImageData(im.cols, im.rows), m = new Uint32Array(px.data.buffer), s = im.niv;
  for (let r = 0, i = 0; r < im.rows; r++) { const d = 128 + p[r]; for (let c = 0; c < im.cols; c++, i++) m[i] = lut[s[i] + d]; }
  ctx.putImageData(px, 0, 0);
  if (im.tirages.size > 2) im.tirages.delete(im.tirages.keys().next().value);
  im.tirages.set(cle, cv);
  return cv;
}

// ---------------------------------------------------------------- code-barres du message
export function codeBits(cv, hexa, ref, hauteur = 10) {
  const l = cv.clientWidth - parseFloat(getComputedStyle(cv).paddingLeft) * 2, d = Math.min(3, window.devicePixelRatio || 1);
  const n = [256, 192, 128].find(k => l / k >= (k > 128 ? 3 : 1.5) && (l * d) / k >= 2) || 96;      // bits par ligne, selon la place
  const bits = hexa ? hexa.length * 4 : ref ? ref.length * 4 : 384, lignes = Math.ceil(bits / n), pas = Math.max(1, Math.floor((l * d) / n)), H = Math.round(hauteur * d), saut = Math.round(3 * d);
  if (l <= 0) return;
  cv.width = pas * n; cv.height = lignes * H + (lignes - 1) * saut;
  cv.style.width = "auto";
  cv.style.height = "auto";
  cv.style.maxWidth = "100%";
  cv.style.boxSizing = "content-box";
  cv.style.width = cv.width / d + "px";
  cv.style.height = cv.height / d + "px";
  const ctx = cv.getContext("2d"), bit = (h, i) => (parseInt(h[i >> 2], 16) >> (3 - (i & 3))) & 1;
  for (let i = 0; i < bits; i++) {
    const x = (i % n) * pas, y = Math.floor(i / n) * (H + saut);
    if (!hexa) { if (i % 8 === 0) { ctx.fillStyle = C.trait; ctx.fillRect(x, y + H - 1, pas, 1); } continue; }
    const v = bit(hexa, i), faux = ref && (ref.length !== hexa.length || bit(ref, i) !== v);
    if (faux) { ctx.fillStyle = C.jaune; ctx.fillRect(x, y, pas, H); }
    if (v) { ctx.fillStyle = faux ? C.test : C.encre; ctx.fillRect(x, y, pas, H); }
  }
}

// ---------------------------------------------------------------- rosace de la clé (guilloché des billets de banque)
const ROSACES = new Map();
async function empreinte(cle) {
  const o = new TextEncoder().encode(cle);
  if (window.crypto && crypto.subtle) return new Uint8Array(await crypto.subtle.digest("SHA-256", o));
  const r = new Uint8Array(32); let h = 2166136261;                       // contexte non sécurisé : FNV-1a répété
  for (let i = 0; i < 32; i++) { for (const b of [...o, i]) h = Math.imul(h ^ b, 16777619); r[i] = h >>> 24; }
  return r;
}
export async function rosace(svg, cle) {
  svg.dataset.cle = cle;
  if (!ROSACES.has(cle)) {
    const o = await empreinte(cle), u = i => o[i] / 255, traces = [];
    for (let c = 0; c < 2; c++) {
      const k = c * 9, a = 5 + (o[k] % 9), b = 3 + (o[k + 1] % 7), r = c ? 17 + 6 * u(k + 2) : 34 + 4 * u(k + 2), da = (c ? 5 : 7) + 4 * u(k + 3), db = (c ? 3 : 4) + 4 * u(k + 4), ph = 6.283 * u(k + 5), n = c ? 6 : 9;
      for (let q = 0; q < n; q++) {
        let d = "";
        const f = (6.283 * q) / n;
        for (let i = 0; i <= 260; i++) {
          const t = (6.28319 * i) / 260, m = r + da * Math.cos(a * t + f) + db * Math.cos(b * a * t * 0.5 * 2 + ph - f), x = m * Math.cos(t), y = m * Math.sin(t);
          d += (i ? "L" : "M") + x.toFixed(2) + " " + y.toFixed(2);
        }
        traces.push(d + "Z");
      }
    }
    ROSACES.set(cle, traces.join(""));
    if (ROSACES.size > 40) ROSACES.delete(ROSACES.keys().next().value);
  }
  if (svg.dataset.cle !== cle) return;                                    // une clé plus récente a été tapée
  svg.textContent = "";
  const p = document.createElementNS("http://www.w3.org/2000/svg", "path");
  p.setAttribute("d", ROSACES.get(cle));
  svg.append(p);
}
