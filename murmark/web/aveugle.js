/* Test à l'aveugle (ABX) : X est tiré au sort entre l'original et le marqué ; on écoute, on compare, on répond.
   Les deux passages tournent ensemble, au même échantillon : seul le volume passe de l'un à l'autre, si bien que
   la bascule elle-même ne trahit rien. */
import {$, T, el, nb, borne, instant, echec, etat, noter, densite, CALME} from "./outils.js";
import {S, piste} from "./donnees.js";
import {arreter} from "./son.js";
import {tirer} from "./partition.js";

const ESSAIS = 10, MINI = 5, LONG = 6, MAXI = 15;
let A = null;                                                // test en cours : contexte audio, gains, tirage, réponses

// passage d'un WAV 16 bits du serveur, lu directement dans le fichier (les longs sons ne sont pas chargés en entier)
async function passage(ctx, pid, a, b) {
  const lireOctets = async (i, j) => { const r = await fetch("/audio/" + pid + ".wav", {headers: {Range: `bytes=${i}-${j}`}}); if (!r.ok) throw new Error(T("Erreur {0}", r.status)); return r.arrayBuffer(); };
  const v = new DataView(await lireOctets(0, 4095));
  let p = 12, bloc = 2, canaux = 1, sr = 44100, debut = 44;
  while (p + 8 <= v.byteLength) {
    const id = String.fromCharCode(v.getUint8(p), v.getUint8(p + 1), v.getUint8(p + 2), v.getUint8(p + 3)), n = v.getUint32(p + 4, true);
    if (id === "fmt ") { canaux = v.getUint16(p + 10, true); sr = v.getUint32(p + 12, true); bloc = v.getUint16(p + 20, true); }
    if (id === "data") { debut = p + 8; break; }
    p += 8 + n + (n & 1);
  }
  const i0 = Math.round(a * sr), n = Math.round((b - a) * sr), s = new Int16Array(await lireOctets(debut + i0 * bloc, debut + (i0 + n) * bloc - 1)), m = Math.floor(s.length / canaux), buf = ctx.createBuffer(canaux, m, sr);
  for (let c = 0; c < canaux; c++) {
    const x = buf.getChannelData(c), f = Math.min(m >> 1, Math.round(sr * 0.012));
    for (let i = 0; i < m; i++) x[i] = s[i * canaux + c] / 32768;
    for (let i = 0; i < f; i++) { x[i] *= i / f; x[m - 1 - i] *= i / f; }      // fondu de 12 ms : la reprise ne claque pas
  }
  return buf;
}
function bornes() {                                          // le passage surligné, sinon six secondes autour de la tête de lecture
  const D = Math.min(piste("orig").duree_s, piste("marque").duree_s);
  if (S.sel && S.sel.b - S.sel.a >= 0.5) return [S.sel.a, Math.min(S.sel.b, S.sel.a + MAXI, D)];
  const l = Math.min(LONG, D), a = borne(S.t || (D - l) / 2, 0, D - l);
  return [a, a + l];
}
const hasard = () => crypto.getRandomValues(new Uint8Array(1))[0] & 1;

export async function ouvrirAveugle() {
  if (!S.marque || !S.orig) return;
  arreter();
  fermer();
  const d = $("d-aveugle"), [a, b] = bornes(), moi = (A = {a, b, ecoute: null, rep: [], x: hasard(), fini: false});
  d.showModal();
  const cv = $("abx-bande"), k = densite();
  cv.width = Math.round(cv.clientWidth * k); cv.height = Math.round(cv.clientHeight * k);
  const im = tirer("orig", cv.width, cv.height, a, b);
  if (im) cv.getContext("2d").drawImage(im, 0, 0);
  montrer();
  try {
    const ctx = (moi.ctx = new AudioContext({sampleRate: piste("orig").sr}));
    const bufs = await Promise.all([S.orig, S.marque].map(p => passage(ctx, p, a, b)));
    if (A !== moi) return ctx.close();
    moi.maitre = ctx.createGain(); moi.maitre.gain.value = S.volume; moi.maitre.connect(ctx.destination);
    moi.t0 = ctx.currentTime + 0.06; moi.duree = bufs[0].duration;
    moi.gains = bufs.map(buf => { const s = ctx.createBufferSource(), g = ctx.createGain(); s.buffer = buf; s.loop = true; g.gain.value = 0; s.connect(g).connect(moi.maitre); s.start(moi.t0); return g; });
    ecouter("a");
    avancer();
  } catch (e) { echec(e); }
}
function ecouter(q) {
  if (!A || !A.gains) return;
  A.ecoute = A.ecoute === q ? null : q;                      // le même bouton coupe le son
  const n = {a: 0, b: 1, x: A.x}[A.ecoute];
  if (A.ctx.state === "suspended") A.ctx.resume();
  A.gains.forEach((g, i) => { g.gain.cancelScheduledValues(A.ctx.currentTime); g.gain.setTargetAtTime(i === n ? 1 : 0, A.ctx.currentTime, 0.004); });
  montrer();
}
function avancer() {
  if (!A || !A.ctx) return;
  const u = ((A.ctx.currentTime - A.t0) / A.duree) % 1;
  $("abx-tete").style.left = Math.max(0, u) * 100 + "%";
  $("abx-tete").hidden = !A.ecoute;
  requestAnimationFrame(avancer);
}
function repondre(q) {
  if (!A || A.fini) return;
  A.rep.push({x: A.x, dit: q});
  A.x = hasard();
  if (A.ecoute === "x") { A.ecoute = null; ecouter("x"); }
  if (A.rep.length >= ESSAIS) finir(); else montrer();
}
// chances d'avoir au moins k bonnes réponses sur n en répondant au hasard
function auHasard(k, n) { let c = 1, s = 0; for (let i = 0; i <= n; i++) { if (i >= k) s += c; c = (c * (n - i)) / (i + 1); } return s / 2 ** n; }
function finir() {
  A.fini = true;
  const n = A.rep.length, k = A.rep.filter(r => r.x === r.dit).length, p = auHasard(k, n);
  if (S.ins) S.ins.aveugle = {k, n, p};
  noter(() => T("Test à l'aveugle : {0} bonnes réponses sur {1}", k, n));
  montrer();
  document.dispatchEvent(new Event("aveugle"));
}
function montrer() {
  const n = A.rep.length;
  for (const b of $("abx-choix").children) b.setAttribute("aria-pressed", String(b.dataset.q === A.ecoute));
  const c = $("abx-cases");
  c.textContent = "";
  for (let i = 0; i < ESSAIS; i++) c.append(el("i", {class: i >= n ? "" : A.fini ? (A.rep[i].x === A.rep[i].dit ? "juste" : "faux") : "fait"}));
  c.setAttribute("aria-label", T("{0} réponses sur {1}", n, ESSAIS));
  $("abx-questions").hidden = A.fini;
  $("abx-stop").hidden = n < MINI || A.fini;
  $("abx-passage").textContent = T("Passage de {0} à {1}, répété.", instant(A.a, 1), instant(A.b, 1));
  const f = $("abx-fin");
  f.hidden = !A.fini;
  f.textContent = "";
  if (!A.fini) return;
  const {k, p} = {k: A.rep.filter(r => r.x === r.dit).length, p: auHasard(A.rep.filter(r => r.x === r.dit).length, n)};
  f.append(el("p", {class: "verdict", text: T("{0} bonnes réponses sur {1}", k, n)}),
    el("p", {class: "verdict-s", text: (p < 0.05 ? T("Vous entendez une différence.") : T("Rien ne montre que vous entendez une différence.")) + " " + T("En répondant au hasard, on ferait au moins aussi bien {0} fois sur 100.", p < 0.01 ? nb(p * 100, 1) : nb(p * 100, 0))}),
    el("div", {class: "actions"}, el("button", {type: "button", class: "plein", text: T("Recommencer"), onclick: ouvrirAveugle})));
}
export function fermer() {
  const t = A;
  A = null;
  if (t && t.ctx) t.ctx.close().catch(() => {});
}
export function relireAveugle() { if (A && $("d-aveugle").open) montrer(); }
export function lierAveugle() {
  const d = $("d-aveugle");
  $("b-aveugle").addEventListener("click", ouvrirAveugle);
  d.addEventListener("close", fermer);
  for (const b of $("abx-choix").children) b.addEventListener("click", () => ecouter(b.dataset.q));
  for (const b of d.querySelectorAll("[data-rep]")) b.addEventListener("click", () => repondre(+b.dataset.rep));
  $("abx-stop").addEventListener("click", finir);
  d.addEventListener("keydown", e => {
    const q = {a: "a", b: "b", x: "x"}[e.key.toLowerCase()];
    if (q && !e.ctrlKey && !e.metaKey && !e.altKey) { e.preventDefault(); ecouter(q); }
  });
}
