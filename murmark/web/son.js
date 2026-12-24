/* Lecture : une seule tête pour toutes les pistes, on passe de l'une à l'autre au même instant. */
import {$, T, tous, borne, instant, avis, etat} from "./outils.js";
import {S, piste, decalage, NOM} from "./donnees.js";
import {animer, placer, regleSeule, coupeSeule, voir} from "./partition.js";

const LECTEURS = {};                                         // une balise audio par piste chargée
const local = k => borne(S.t - decalage(k), 0, piste(k).duree_s);
const place = (a, t) => { try { a.currentTime = t; } catch (_) { /* durée pas encore connue */ } };

export function brancher(k, pid) {                           // pid : piste à lire, ou null pour débrancher
  const vieux = LECTEURS[k];
  if (vieux && vieux.pid === pid) return;
  const reprise = S.joue && S.ecoute === k;
  const couper = () => { if (vieux) { vieux.a.onerror = vieux.a.onended = vieux.a.ontimeupdate = null; vieux.a.pause(); vieux.a.removeAttribute("src"); vieux.a.load(); } };
  if (!pid) { delete LECTEURS[k]; if (reprise) arreter(); couper(); return; }
  const a = new Audio();
  a.preload = "auto";
  a.volume = S.volume;
  a.src = "/audio/" + pid + ".wav";
  a.onended = () => { if (LECTEURS[k] && LECTEURS[k].a === a && S.ecoute === k && S.joue) { S.joue = false; S.t = piste(k).duree_s + decalage(k); afficher(); placer(); } };
  a.onerror = () => { if (LECTEURS[k] && LECTEURS[k].a === a) avis(T("Lecture impossible : {0}", NOM[k]), true); };
  a.ontimeupdate = () => { if (document.hidden && S.joue && S.ecoute === k && LECTEURS[k] && LECTEURS[k].a === a) battre(); };   // fenêtre masquée : la boucle continue
  LECTEURS[k] = {pid, a};
  if (!reprise) return couper();
  a.addEventListener("canplay", () => { place(a, local(k)); if (S.joue && S.ecoute === k) a.play().catch(() => {}); couper(); }, {once: true});   // réglage en direct : on enchaîne
}
export async function jouer() {
  const l = LECTEURS[S.ecoute], p = piste(S.ecoute);
  if (!l || !p) return;
  const fin = p.duree_s + decalage(S.ecoute), debut = decalage(S.ecoute);
  if (S.boucle && S.sel && (S.t < S.sel.a || S.t >= S.sel.b - 0.01)) S.t = S.sel.a;
  if (S.t >= fin - 0.03 || S.t < debut) S.t = debut;
  place(l.a, local(S.ecoute));
  S.joue = true;
  afficher();
  try { await l.a.play(); animer(); } catch (e) {
    if (e.name !== "AbortError") { S.joue = false; afficher(); avis(T("Lecture impossible : {0}", e.message), true); }
  }
}
export function arreter() {
  const l = LECTEURS[S.ecoute];
  if (l) { l.a.pause(); if (S.joue && Number.isFinite(l.a.currentTime) && piste(S.ecoute)) S.t = l.a.currentTime + decalage(S.ecoute); }
  S.joue = false;
  afficher(); placer(); coupeSeule();
}
export const basculer = () => (S.joue ? arreter() : jouer());
export function aller(t) {
  S.t = borne(t, 0, S.dur);
  const l = LECTEURS[S.ecoute];
  if (l && piste(S.ecoute)) place(l.a, local(S.ecoute));
  heure(); placer(); coupeSeule();
}
export function ecouter(k, lancer) {                         // change de piste sans perdre l'instant ; lancer : démarre aussi
  if (!piste(k)) return;
  if (k !== S.ecoute) {
    const joue = S.joue;
    if (joue) { const l = LECTEURS[S.ecoute]; if (l) { S.t = l.a.currentTime + decalage(S.ecoute); l.a.pause(); } }
    S.ecoute = k;
    etat(T("Écoute : {0}", NOM[k]));
    if (joue) { place(LECTEURS[k].a, local(k)); LECTEURS[k].a.play().catch(() => {}); }
  } else if (lancer && S.joue) return arreter();
  if (lancer && !S.joue) return jouer();
  afficher();
}
export function volume(v) { S.volume = v; for (const l of Object.values(LECTEURS)) l.a.volume = v; }
export function boucler() {
  if (!S.sel) return avis(T("Surlignez d'abord un passage : glissez sur un spectrogramme."));
  S.boucle = !S.boucle;
  afficher();
}
export function battre() {                                   // appelé à chaque image pendant la lecture
  const l = LECTEURS[S.ecoute];
  if (!l) return;
  if (l.a.readyState > 0 && !l.a.seeking) S.t = l.a.currentTime + decalage(S.ecoute);
  if (S.boucle && S.sel && S.t >= S.sel.b) { S.t = S.sel.a; place(l.a, local(S.ecoute)); }
  const {t0, t1} = S.vue, sp = t1 - t0;
  if (sp < S.dur - 1e-6 && (S.t > t1 || S.t < t0)) voir(S.t - sp * 0.04, S.t + sp * 0.96);
  heure(); placer(); coupeSeule();
}
function heure() { $("t-cur").textContent = instant(S.t); }
export function afficher() {
  const la = !!S.orig, p = piste(S.ecoute);
  for (const b of ["b-lire", "b-debut", "b-boucle"]) $(b).disabled = !la;
  const signe = (n, joue) => n.querySelector("use").setAttribute("href", joue ? "#g-pause" : "#g-lire");
  signe($("b-lire"), S.joue);
  $("b-lire").setAttribute("aria-label", S.joue ? T("Pause") : T("Lecture"));
  $("b-boucle").setAttribute("aria-pressed", String(S.boucle));
  const t = $("t-piste");
  t.textContent = p ? NOM[S.ecoute] : "";
  t.hidden = !p;
  t.dataset.e = S.ecoute;
  $("t-dur").textContent = instant(p ? p.duree_s + decalage(S.ecoute) : 0);
  for (const b of tous("button.ecoute")) {
    const k = b.dataset.ecoute, cible = k === "marque" && S.vueMarque === "filigrane" ? "residu" : k, active = S.ecoute === cible && !!piste(cible);
    b.disabled = !piste(cible);
    b.setAttribute("aria-pressed", String(active));
    b.setAttribute("aria-label", active && S.joue ? T("Pause") : T("Écouter : {0}", NOM[cible]));
    signe(b, active && S.joue);
  }
  heure();
  regleSeule();
}
