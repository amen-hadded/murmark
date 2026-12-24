/* État de la page, partagé par tous les modules. */
import {T, loc, envoyer} from "./outils.js";

export const S = {
  cat: null,                                              // catalogue du serveur : exemples, attaques, méthodes
  P: {},                                                  // pistes connues du serveur, par identifiant
  orig: null, marque: null, residu: null, test: null,     // pistes montrées (identifiants)
  externe: null,                                          // autre fichier à lire, à la place du marqué
  exemple: null,                                          // clé de l'exemple chargé
  ouverte: "orig",                                        // ligne ouverte, ou null : hauteurs égales
  dur: 1, vue: {t0: 0, t1: 1}, t: 0, sel: null,
  attend: true,                                           // un son s'ouvre : les lignes vides ne disent encore rien
  mode: "sona", plage: 70, bande: true, plafond: -20,
  vueMarque: "marque", vueTest: "test",
  ecoute: "orig", joue: false, boucle: false, volume: 0.85,
  methode: "optimisee", profil: "standard", ins: null,    // ins : dernière insertion (réglages et mesures)
  baie: [],                                               // attaques, dans l'ordre d'application
  cible: "auto", lu: null, puces: null, hist: [],         // puces : état de chaque fragment du message lu
  banc: {methodes: [], attaques: [], res: {}, marques: {}, court: false, arret: false, dt: 0},
};
export const piste = k => S.P[S[k]] || null;
export const inscrire = t => (S.P[t.id] = t);

// le serveur garde chaque son créé : ceux qui ne servent plus lui sont rendus, un peu plus tard, une fois les demandes en cours finies
const PERIMEES = new Set();
let menage = 0;
export function rendre(...pids) {
  for (const p of pids) if (p) PERIMEES.add(p);
  clearTimeout(menage);
  menage = setTimeout(balayer, 5000);
}
function balayer() {
  const garde = new Set([S.orig, S.marque, S.residu, S.test, S.externe, ...(S.banc.court ? Object.values(S.banc.marques) : [])]), l = [...PERIMEES].filter(p => !garde.has(p));
  if (!l.length) return;
  for (const p of l) { PERIMEES.delete(p); delete S.P[p]; }
  envoyer("/api/oublier", {pistes: l}).catch(() => { /* effacées au plus tard à l'arrêt du serveur */ });
}
export function toutRendre() {                             // la page se ferme
  const l = [...new Set([...PERIMEES, ...Object.keys(S.P)])];
  if (l.length) fetch("/api/oublier", {method: "POST", keepalive: true, headers: {"Content-Type": "application/json", "X-WM": "1"}, body: JSON.stringify({pistes: l})}).catch(() => {});
}

export const NOM = {
  get orig() { return T("Original"); }, get marque() { return T("Marqué"); }, get residu() { return T("Filigrane seul"); },
  get test() { return S.externe && S.test ? T("Autre fichier") : T("Attaqué"); },
};
export const nomMethode = m => (S.cat && S.cat.methodes[m] ? loc(S.cat.methodes[m].nom) : m || "?");
export const nomCourt = m => (m === "optimisee" ? "Murmark" : m === "dct" ? "DCT" : "DWT+DCT");
export const preselection = c => S.cat.preselections.find(p => p.cle === c);
export const typeAttaque = c => S.cat.types.find(t => t.cle === c);

// durée retirée au début par les coupes : la ligne « Attaqué » est décalée d'autant pour rester en face de l'original
export function decalage(k) {
  if (k === "lu") k = S.lu ? S.lu.k : k;
  if (k !== "test" || !S.test) return 0;
  return (S.P[S.test].coupes || 0);
}
export function bandeDe(methode, sr) {
  const m = S.cat && S.cat.methodes[methode];
  return m ? (m.bande_hz ? m.bande_hz.slice() : [m.bande_rel[0] * sr, m.bande_rel[1] * sr]) : null;
}
export const bandeActuelle = () => { const m = piste("marque") || piste("orig"); return m ? bandeDe(m.methode || S.methode, m.sr) : null; };
export function dureeTotale() {
  let d = 0;
  for (const k of ["orig", "marque", "test"]) { const p = piste(k); if (p) d = Math.max(d, p.duree_s + decalage(k)); }
  return d || 1;
}
