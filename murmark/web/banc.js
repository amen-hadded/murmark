/* Banc d'essai : chaque méthode contre chaque attaque, en une matrice ; tableau CSV et fiche imprimée. */
import {$, T, LANG, el, sv, tous, loc, enClair, locale, nb, suivi, khz, duree, instant, canaux, racine, enregistrer, envoyer, echec, avis, etat, noter, bulle, ETROIT} from "./outils.js";
import {S, piste, rendre, nomMethode, nomCourt, preselection, NOM} from "./donnees.js";
import {reglages, messageValide} from "./insertion.js";
import {remplacer} from "./attaques.js";
import {verdict} from "./lecture.js";
import {tirer} from "./partition.js";
import {C, lireEncres, rosace} from "./encre.js";

const ascii = t => /^[\x20-\x7E]*$/.test(t) && t.length <= 80 && !!t.trim();
const coches = (id, tout) => tous("input[value]", $(id)).filter(i => tout || i.checked).map(i => i.value);

export function listes() {                                   // refaites au changement de langue, les cases restent cochées
  const garde = id => ($(id).children.length ? new Set(coches(id)) : null), gm = garde("b-methodes"), ga = garde("b-attaques");
  const ligne = (v, nom, on, desc) => { const i = el("input", {type: "checkbox", value: v}), l = el("label", {}, i, el("span", {text: nom})); i.checked = on; if (desc) bulle(l, desc); return l; };
  $("b-methodes").textContent = $("b-attaques").textContent = "";
  for (const m in S.cat.methodes) $("b-methodes").append(ligne(m, nomMethode(m), !gm || gm.has(m), enClair(S.cat.methodes[m].detail)));
  for (const g in S.cat.groupes) {
    const l = S.cat.preselections.filter(p => p.groupe === g), t = el("input", {type: "checkbox"}), box = el("div", {class: "groupe", "data-g": g}, el("label", {}, t, el("span", {text: loc(S.cat.groupes[g])})), l.map(p => ligne(p.cle, loc(p.libelle), !ga || ga.has(p.cle), loc(p.description))));
    t.addEventListener("change", () => { for (const i of tous("input[value]", box)) i.checked = t.checked; prevoir(); });
    $("b-attaques").append(box);
  }
  prevoir();
}
function prevoir() {
  for (const g of tous(".groupe", $("b-attaques"))) { const i = tous("input[value]", g), n = i.filter(x => x.checked).length, t = g.querySelector("input"); t.checked = n === i.length; t.indeterminate = n > 0 && n < i.length; }
  const m = coches("b-methodes").length, a = coches("b-attaques").length, txt = S.ins ? S.ins.texte : reglages().texte;
  $("n-banc").textContent = S.banc.court ? "" : T("{0} essais : {1} attaques sur {2} méthodes.", m * a, a, m) + (ascii(txt) ? "" : " " + T("Les méthodes du rapport seront ignorées : leur message doit être en ASCII, 80 caractères au plus."));
  $("b-banc").disabled = !m || !a || !S.orig || S.banc.court;
  if (!S.banc.methodes.length) montrerBanc();
}
async function lancer() {
  const methodes = coches("b-methodes"), attaques = coches("b-attaques"), r = S.ins ? {texte: S.ins.texte, cle: S.ins.cle, format: S.ins.format, profil: S.ins.profil} : reglages();
  if (!messageValide()) return avis(T("Corrigez d'abord le message."), true);
  const ms = methodes.filter(m => m === "optimisee" || ascii(r.texte)), source = S.orig, t0 = performance.now();
  if (!ms.length) return;
  const B = (S.banc = {methodes: ms, attaques, res: {}, marques: {}, qualite: {}, court: true, arret: false, dt: 0}), total = ms.length * attaques.length;
  $("b-stop").hidden = false;
  montrerBanc(); prevoir();
  let n = 0;
  try {
    for (const m of ms) {
      if (B.arret) break;
      const la = piste("marque");
      if (la && la.methode === m) { B.marques[m] = la.id; B.qualite[m] = S.ins.qualite; montrerBanc(); continue; }
      etat(T("Insertion : {0}", nomMethode(m)));
      const q = await envoyer("/api/inserer", Object.assign({source, methode: m}, r));
      S.P[q.marque.id] = q.marque;
      rendre(q.residu.id);
      B.marques[m] = q.marque.id;
      B.qualite[m] = q.qualite;
      montrerBanc();
    }
    for (const a of attaques) for (const m of ms) {
      if (B.arret || S.orig !== source) break;
      (B.res[a] = B.res[a] || {})[m] = "cours";
      cellule(a, m);
      etat(T("Essai {0} sur {1} : {2}, {3}", ++n, total, loc(preselection(a).libelle), nomMethode(m)));
      try { B.res[a][m] = await envoyer("/api/tester", {piste: B.marques[m], attaque: a}); } catch (e) { B.res[a][m] = {echec: e.message}; }
      cellule(a, m); resume();
    }
  } catch (e) { echec(e); }
  B.court = false;
  B.dt = (performance.now() - t0) / 1000;
  $("b-stop").hidden = true;
  rendre(...Object.values(B.marques));
  if (S.banc !== B) return;
  const bilan = () => (B.arret ? T("Banc arrêté : {0}", scores(B)) : T("Banc terminé en {0} s : {1}", nb(B.dt, 0), scores(B)));
  etat(bilan()); noter(bilan);
  montrerBanc(); prevoir();
}
const note = (r, m) => (!r || r === "cours" ? null : r.echec ? "demi" : {oui: "oui", demi: "demi"}[verdict(r, "test").e] || "non");
const score = (m, B = S.banc) => B.attaques.filter(a => note((B.res[a] || {})[m], m) === "oui").length;
const scores = (B, bref) => B.methodes.map((m, i) => nomCourt(m) + "\u00a0" + score(m, B) + (i && bref ? "" : "/" + B.attaques.length)).join(", ");
function resume() { $("s-banc").textContent = S.banc.methodes.length ? scores(S.banc, true) : T("pas encore lancé"); }

// un disque par essai : plein, message retrouvé ; cercle barré, perdu ; demi, détecté mais illisible
function signe(e) {
  const s = sv("svg", {viewBox: "0 0 26 26", "aria-hidden": "true"}, sv("circle", {class: "d", cx: 13, cy: 13, r: 10}));
  if (e === "non") s.append(sv("path", {class: "m", d: "M8.2 6.8 13 11.6 17.8 6.8 19.2 8.2 14.4 13 19.2 17.8 17.8 19.2 13 14.4 8.2 19.2 6.8 17.8 11.6 13 6.8 8.2z"}));
  if (e === "demi") s.append(sv("path", {class: "m", d: "M13 3a10 10 0 0 0 0 20z"}));
  return s;
}
function contenu(a, m) {
  const r = (S.banc.res[a] || {})[m], e = note(r, m), nom = loc(preselection(a).libelle) + ", " + nomMethode(m);
  if (!e) return el("span", {class: "cel", "data-e": r === "cours" ? "cours" : "", "aria-label": nom}, signe());
  const v = r.echec ? {t: T("Erreur"), d: r.echec} : verdict(r, "test"), b = el("button", {type: "button", class: "cel", "data-e": e, "aria-label": suivi(nom, v.t), onclick: () => rejouer(a, m)}, signe(e), r.z_pilotes != null ? el("span", {class: "z", text: nb(r.z_pilotes, 0)}) : "");
  b.dataset.bulle = nom + ". " + v.t + (r.z_pilotes != null ? ", z " + nb(r.z_pilotes, 1) : "") + ". " + T("Cliquer pour rejouer cet essai.");
  return b;
}
function cellule(a, m) {
  const td = document.querySelector(`#mat-long td[data-a="${a}"][data-m="${m}"]`);
  if (td) td.replaceChildren(contenu(a, m));
  mini();
}
const affiche = () => (S.banc.methodes.length ? S.banc : {methodes: coches("b-methodes"), attaques: coches("b-attaques")});   // pas encore lancé : essais prévus
export function montrerBanc() {
  const B = S.banc, {methodes, attaques} = affiche(), box = $("mat-long");
  resume(); mini();
  box.textContent = "";
  $("b-csv").disabled = !B.methodes.length || B.court;
  $("b-fiche").disabled = !S.orig;
  $("g-banc").textContent = B.dt ? T("{0}, {1} s", S.orig ? piste("orig").nom : "", nb(B.dt, 1)) : "";
  const td = (a, m) => el("td", {"data-a": a, "data-m": m}, contenu(a, m)), t = el("table");
  const qual = m => { const q = (B.qualite || {})[m]; return q ? el("small", {text: T("SNR {0} dB, NMR {1} dB", nb(q.snr_db, 1), nb(q.nmr_db, 1))}) : ""; };
  const nomA = a => { const n = el("span", {text: loc(preselection(a).libelle)}); bulle(n, loc(preselection(a).description)); return n; };
  if (ETROIT.matches) t.append(el("tbody", {}, el("tr", {}, el("th"), methodes.map(m => el("th", {scope: "col"}, nomCourt(m), qual(m)))), attaques.map(a => el("tr", {}, el("th", {}, nomA(a)), methodes.map(m => td(a, m)))), el("tr", {}, el("th"), methodes.map(m => el("td", {class: "score", "data-s": m})))));
  else t.append(el("thead", {}, el("tr", {}, el("th"), attaques.map(a => el("th", {scope: "col"}, nomA(a))), el("th"))), el("tbody", {}, methodes.map(m => el("tr", {}, el("th", {scope: "row"}, nomMethode(m), qual(m)), attaques.map(a => td(a, m)), el("td", {class: "score", "data-s": m})))));
  const cle = (e, s) => el("span", {}, el("span", {class: "cel", "data-e": e}, signe(e)), s);
  box.append(t, el("div", {class: "cle"}, cle("oui", T("message retrouvé, identique")), cle("demi", T("filigrane détecté, message illisible")), cle("non", T("message perdu")), el("span", {text: T("Le nombre est le z des pilotes.")})),
    Object.keys(B.qualite || {}).length > 1 ? el("p", {class: "note", text: T("À lire avec le SNR et le NMR : une méthode qui s'entend davantage résiste plus facilement.")}) : "");
  scoresTable();
}
function scoresTable() { for (const n of tous("[data-s]", $("mat-long"))) n.textContent = S.banc.methodes.length ? score(n.dataset.s) + "/" + S.banc.attaques.length : ""; }
function mini() {                                            // la même matrice, réduite, dans la ligne repliée
  scoresTable();
  const B = S.banc, {methodes, attaques} = affiche(), box = $("mat-court");
  box.textContent = "";
  if (!methodes.length || !attaques.length) return;
  const s = sv("svg", {class: "mini", viewBox: `0 0 ${attaques.length * 10} ${methodes.length * 10}`, preserveAspectRatio: "none", role: "img", "aria-label": B.methodes.length ? scores(B) : T("pas encore lancé")});
  methodes.forEach((m, j) => attaques.forEach((a, i) => { const e = note((B.res[a] || {})[m], m); s.append(sv("rect", {x: i * 10 + 0.5, y: j * 10 + 1, width: 9, height: 8, fill: e === "oui" ? C.lecture : e === "demi" ? C.test : "none", "fill-opacity": e === "demi" ? 0.45 : 1, stroke: e === "non" || e === "demi" ? C.test : e ? "none" : C.trait, "stroke-width": 1, "vector-effect": "non-scaling-stroke"})); }));
  box.append(s);
}
function rejouer(a, m) {                                     // l'attaque choisie passe dans la baie, à écouter et à régler
  if (S.banc.court) return;
  if (a === "aucune") { S.baie = []; }
  const suite = () => (a === "aucune" ? document.dispatchEvent(new CustomEvent("ouvrir", {detail: "marque"})) : (remplacer({preset: a}), document.dispatchEvent(new CustomEvent("ouvrir", {detail: "test"}))));
  if (S.ins && S.ins.methode !== m) { document.dispatchEvent(new CustomEvent("methode", {detail: m})); }
  suite();
}

// ---------------------------------------------------------------- CSV
function csv() {                                             // anglais : virgule et point décimal ; français : point-virgule et virgule
  const B = S.banc, en = LANG === "en", sep = en ? "," : ";", num = (v, d) => (v == null || !Number.isFinite(v) ? "" : en ? v.toFixed(d) : v.toFixed(d).replace(".", ",")), on = v => (v == null ? "" : v ? T("oui") : T("non"));
  const l = [en ? ["group", "attack", "method", "result", "message_identical", "pilot_z", "crc", "sync_searched", "attack_time_s", "extraction_time_s", "snr_db", "nmr_db"] : ["groupe", "attaque", "methode", "resultat", "message_identique", "z_pilotes", "crc", "synchro_recherchee", "temps_attaque_s", "temps_extraction_s", "snr_db", "nmr_db"]];
  for (const a of B.attaques) for (const m of B.methodes) {
    const r = (B.res[a] || {})[m];
    if (!r || r === "cours") continue;
    l.push([loc(S.cat.groupes[preselection(a).groupe]), loc(preselection(a).libelle), nomMethode(m), r.echec || verdict(r, "test").t, on(r.identique), num(r.z_pilotes, 2), r.crc || "", on(r.recherche_synchro), num(r.temps_attaque_s, 3), num(r.temps_s, 3), num((B.qualite[m] || {}).snr_db, 2), num((B.qualite[m] || {}).nmr_db, 1)]);
  }
  const cel = v => { const s = String(v); return s.includes(sep) || /["\n\r]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s; };
  enregistrer(new Blob(["\ufeff" + l.map(r => r.map(cel).join(sep)).join("\r\n")], {type: "text/csv;charset=utf-8"}), (en ? "benchmark_" : "banc_essai_") + racine(piste("orig").nom) + ".csv");
}

// ---------------------------------------------------------------- fiche A4
export function fiche() {
  const qualite = m => { const q = (S.banc.qualite || {})[m]; return q ? el("small", {text: T("SNR {0} dB, NMR {1} dB", nb(q.snr_db, 1), nb(q.nmr_db, 1))}) : ""; };
  const o = piste("orig"), B = S.banc, nuit = document.documentElement.dataset.theme;
  for (const n of tous(".papier")) n.remove();
  document.documentElement.dataset.theme = "jour";           // toujours imprimée en encre sur papier blanc
  lireEncres();
  const f = el("section", {class: "papier"}), ros = sv("svg", {class: "rosace", viewBox: "-50 -50 100 100"});
  f.append(el("div", {class: "f-tete"}, el("div", {}, el("h1", {text: T("Murmark, fiche d'essai")}), el("p", {class: "f-date", text: T("Éditée le {0}. Vue de {1} à {2}.", new Date().toLocaleString(locale()), instant(S.vue.t0, 1), instant(S.vue.t1, 1))})), S.ins && S.ins.methode === "optimisee" ? ros : ""));
  if (S.ins) rosace(ros, S.ins.cle);
  const fig = (k, txt) => { const c = tirer(k, 1800, k === "lu" ? 132 : 270), nom = k === "lu" ? T("Message") : NOM[k]; if (c) f.append(el("figure", {class: k}, el("img", {src: c.toDataURL("image/png"), alt: nom}), el("figcaption", {}, el("b", {text: nom + ". "}), txt))); };
  fig("orig", [o.nom, duree(o.duree_s), khz(o.sr), canaux(o.canaux), "SHA-1 " + o.sha1].join(", ") + ".");
  if (S.ins) {
    const q = S.ins.qualite;
    fig("marque", (S.vueMarque === "marque" ? "" : (S.vueMarque === "filigrane" ? T("Filigrane seul") : T("Par transparence")) + ", ") + nomMethode(S.ins.methode) + ", " + T("SNR {0} dB, NMR {1} dB", nb(q.snr_db, 1), nb(q.nmr_db, 1)) + ", " + T("trames au-dessus du seuil : {0} %", nb(q.rdf_pct, 1)) + ".");
  }
  if (S.test) fig("test", (S.externe ? [S.P[S.externe].nom] : S.vueTest === "surimpression" ? [T("Surimpression")] : []).concat((piste("test").libelles || []).map(loc)).join(", ") + ".");
  if (S.puces) fig("lu", T("Fragments du message lus dans « {0} » : {1} % justes.", NOM[S.lu.k], nb(S.puces.justes_pct, 1)));
  if (S.lu) {
    const v = verdict(S.lu.r, S.lu.k), l = [[T("Résultat"), v.t + ". " + v.d]];
    if (S.lu.r.attendu) l.push([T("Inséré"), el("code", {text: S.lu.r.attendu})]);
    if (S.lu.r.message) l.push([T("Lu"), el("code", {text: S.lu.r.message})]);
    if (S.lu.r.z_pilotes != null) l.push([T("z des pilotes"), nb(S.lu.r.z_pilotes, 1) + ", " + T("seuil de détection : {0}", nb(S.lu.r.seuil_z || 7, 0))]);
    f.append(el("h2", {text: T("Message lu")}), el("table", {}, el("tbody", {}, l.map(([a, b]) => el("tr", {}, el("th", {text: a}), el("td", {}, b))))));
  }
  if (B.methodes.length) f.append(el("h2", {text: T("Banc d'essai")}), el("table", {}, el("thead", {}, el("tr", {}, el("th", {text: T("Attaque")}), B.methodes.map(m => el("th", {}, nomMethode(m), qualite(m))))),
    el("tbody", {}, B.attaques.map(a => el("tr", {}, el("td", {text: loc(preselection(a).libelle)}), B.methodes.map(m => { const r = (B.res[a] || {})[m]; return el("td", {text: !r || r === "cours" ? "" : (r.echec || verdict(r, "test").t) + (r.z_pilotes != null ? ", z " + nb(r.z_pilotes, 0) : "")}); })))),
    el("tfoot", {}, el("tr", {}, el("th", {text: T("Messages retrouvés")}), B.methodes.map(m => el("th", {text: score(m) + "/" + B.attaques.length}))))));
  f.append(el("p", {class: "f-note", text: T("Résultats sur un seul son. NMR : estimation inspirée de PEAQ, pas un test d'écoute.")}));
  document.body.append(f);
  document.documentElement.dataset.theme = nuit;
  lireEncres();
  const fin = () => { f.remove(); removeEventListener("afterprint", fin); };
  addEventListener("afterprint", fin);
  setTimeout(() => window.print(), 60);
}
export function lierBanc() {
  for (const id of ["b-methodes", "b-attaques"]) $(id).addEventListener("change", prevoir);
  for (const b of tous("[data-bsel]")) b.addEventListener("click", () => { for (const i of tous("input[value]", $("b-attaques"))) i.checked = b.dataset.bsel === "tout" || (b.dataset.bsel === "rapport" && (i.closest("[data-g]").dataset.g === "rapport" || i.value === "aucune")); prevoir(); });
  $("b-banc").addEventListener("click", lancer);
  $("b-choisir").addEventListener("click", () => { const on = $("listes").classList.toggle("montre"); $("b-choisir").setAttribute("aria-expanded", String(on)); });
  $("b-stop").addEventListener("click", () => { S.banc.arret = true; });
  $("b-csv").addEventListener("click", csv);
  $("b-fiche").addEventListener("click", fiche);
  document.addEventListener("banc", () => { if (!S.banc.court) prevoir(); $("b-fiche").disabled = !S.orig; });
  ETROIT.addEventListener("change", montrerBanc);
}
