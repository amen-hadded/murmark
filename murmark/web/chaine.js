/* Insertion, attaques puis lecture du message : tout ce qui suit un réglage modifié est refait.
   Une seule demande à la fois ; pendant le calcul, seul le dernier réglage compte. */
import {$, T, loc, envoyer, echec, etat, nb, noter} from "./outils.js";
import {S, inscrire, rendre, dureeTotale} from "./donnees.js";
import * as P from "./partition.js";
import {brancher, afficher} from "./son.js";
import {reglages, messageValide, apresInsertion} from "./insertion.js";
import {attaquesActives, dureeCoupee, legendeTest, perimer} from "./attaques.js";
import {apresLecture, demandeLecture, cibleLue} from "./lecture.js";

const RANG = {lecture: 1, attaques: 2, insertion: 3};
let prevu = null, courant = null;
export function relancer(quoi, {neuf = false, vite = false} = {}) {
  prevu = {rang: Math.max(RANG[quoi], prevu ? prevu.rang : 0), neuf: neuf || !!(prevu && prevu.neuf), vite: vite && (!prevu || prevu.vite)};
  if (!courant) courant = boucle().finally(() => { courant = null; });
  return courant;
}
export const occupe = () => !!courant;
async function boucle() {
  while (prevu) { const d = prevu; prevu = null; try { await executer(d); } catch (e) { echec(e); } }
}
const travail = (k, oui) => $("l-" + k).classList.toggle("calcul", oui);

async function executer(d) {
  const source = S.orig;
  if (!source) return;
  if (d.rang === 3) {
    if (!messageValide()) return;
    const r = reglages();
    travail("marque", true);
    if (!d.vite) etat(T("Insertion du message"));
    try {
      const rep = await envoyer("/api/inserer", Object.assign({source}, r)), neufs = [inscrire(rep.marque).id, inscrire(rep.residu).id];
      if (S.orig !== source) return rendre(...neufs);         // un autre son a été ouvert entre-temps
      await Promise.all(neufs.map(p => P.charger(p)));
      if (S.orig !== source) return rendre(...neufs);
      apresInsertion(rep, r, d.neuf);
      perimer();
      document.dispatchEvent(new Event("banc"));
    } finally { travail("marque", false); }
    if (prevu && prevu.rang === 3) return;                  // un réglage plus récent attend déjà
  }
  const depart = S.externe || S.marque;
  if (!depart) return;
  let lu = null;
  if (d.rang >= 2) {
    const liste = attaquesActives(), dernier = ["test", "auto"].includes(S.cible), ancien = S.test;
    travail("test", liste.length > 0);
    try {
      const rep = liste.length ? await envoyer("/api/chaine", {piste: depart, attaques: liste, extraire: dernier ? demandeLecture() : null}) : null;
      if (S.orig !== source) return rep && rendre(inscrire(rep.piste).id);
      const plein = S.vue.t1 - S.vue.t0 >= S.dur * 0.999;
      let id = S.externe;
      if (rep) {
        rep.piste.coupes = dureeCoupee();
        id = inscrire(rep.piste).id;
        await P.charger(id, d.vite);
        S.calcul = rep.temps_s;
        lu = rep.extraction;
      } else if (id) await P.charger(id);
      if (S.orig !== source) return rep && rendre(id);
      S.test = id;
      if (ancien && ancien !== id && ancien !== S.externe) { P.oublier(ancien); rendre(ancien); }
      if (!d.vite || S.ecoute === "test") brancher("test", id);
      if (!id && S.ecoute === "test") S.ecoute = "marque";
      S.dur = dureeTotale();
      if (plein) S.vue = {t0: 0, t1: S.dur}; else P.voir(S.vue.t0, S.vue.t1);
      if (d.neuf && id) P.imprimer("test");
    } finally { travail("test", false); }
  }
  if (!lu) {
    if (prevu && prevu.rang >= 2) return;
    const k = cibleLue();
    if (!S[k]) return;
    travail("lecture", true);
    try { lu = await envoyer("/api/extraire", Object.assign({piste: S[k], format: "auto", profil: "auto"}, demandeLecture())); } finally { travail("lecture", false); }
    if (S.orig !== source) return;
  }
  const repos = !prevu && !d.vite;
  apresLecture(lu, repos);
  if (d.neuf) P.imprimer("lu");
  legendeTest(); afficher(); P.nommer(); P.redessiner();
  if (repos) {
    P.preciser(d.neuf ? 700 : 60);
    if (S.test && d.rang >= 2 && S.P[S.test].libelles) { const l = S.P[S.test].libelles, t = S.calcul; if (l.length) noter(() => T("Attaques appliquées : {0} ({1} s)", l.map(loc).join(", "), nb(t, 2))); }
  }
}
