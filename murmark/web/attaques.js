/* Ligne « Attaqué » : une baie d'attaques en série, réglées en direct, et la recherche du point de rupture. */
import {$, T, LANG, el, loc, borne, nb, suivi, court, hz, envoyer, echec, glyphe, choisir, groupe, bulle} from "./outils.js";
import {S, piste, typeAttaque, preselection, bandeActuelle} from "./donnees.js";
import {definirPoignees, texteAttente} from "./partition.js";
import {C} from "./encre.js";
import {demandeLecture, resumeLecture} from "./lecture.js";
import {relancer} from "./chaine.js";

let numero = 0, recherche = null;
const actives = (sauf) => S.baie.filter(a => a.actif || a === sauf);
const pourServeur = a => (a.preset ? {preset: a.preset} : {type: a.type, params: Object.assign({}, a.params)});
export const attaquesActives = () => actives().map(pourServeur);
export const dureeCoupee = () => actives().reduce((s, a) => s + (a.type === "coupe" ? a.params.s : a.preset === "coupe_debut" ? 1.37 : 0), 0);
const nomAttaque = a => loc(a.preset ? preselection(a.preset).libelle : typeAttaque(a.type).libelle);

// ---------------------------------------------------------------- échelle d'un réglage : position 0..1 <-> valeur
const decimales = p => (String(p.pas).split(".")[1] || "").length;
function echelle(p) {
  if (p.type === "choix") { const n = p.valeurs.length - 1; return {cran: 1 / n, u: v => p.valeurs.findIndex(x => String(x) === String(v)) / n, v: u => p.valeurs[Math.round(borne(u, 0, 1) * n)]}; }
  const lg = p.unite === "Hz" && p.max / p.min >= 10, rond = v => +(Math.round(borne(v, p.min, p.max) / p.pas) * p.pas).toFixed(decimales(p));
  return {cran: 0.001, u: v => (lg ? Math.log(v / p.min) / Math.log(p.max / p.min) : (v - p.min) / (p.max - p.min)), v: u => rond(lg ? p.min * (p.max / p.min) ** u : p.min + (p.max - p.min) * u)};
}
export function valeur(p, v) {
  if (p.unite === "Hz") return v < 1000 ? hz(v) : court(nb(v / 1000, 3)) + " kHz";      // valeur exacte : 22,05 kHz
  if (typeof v !== "number") return loc((p.etiquettes || {})[v] || v);
  return (p.type === "choix" ? String(v) : court(nb(v, decimales(p)))) + (!p.unite ? "" : p.unite === "%" && LANG === "en" ? "%" : " " + p.unite);
}

// ---------------------------------------------------------------- la baie
export function baie() {
  const ol = $("baie");
  ol.textContent = "";
  S.baie.forEach((a, i) => ol.append(module(a, i)));
  poignees();
}
function module(a, i) {
  const t = a.preset ? null : typeAttaque(a.type), li = el("li", {class: a.actif ? "" : "off", "data-uid": a.uid});
  const coche = el("input", {type: "checkbox", checked: a.actif});
  coche.checked = a.actif;
  coche.addEventListener("change", () => { a.actif = coche.checked; li.classList.toggle("off", !a.actif); perimer(a); poignees(); relancer("attaques"); });
  const nom = el("label", {}, coche, el("span", {text: nomAttaque(a)}));
  bulle(nom, loc((a.preset ? preselection(a.preset) : t).description));
  const tete = el("div", {class: "att-t"}, nom);
  li.append(tete);
  const regles = t ? t.params.map(p => [p, reglage(a, t, p, li)]) : [];
  if (regles.length && regles[0][1].champ) tete.append(regles[0][1].champ);
  if (i) { const b = el("button", {type: "button", class: "att-x", text: "↑", onclick: () => { S.baie.splice(i - 1, 2, a, S.baie[i - 1]); perimer(); baie(); relancer("attaques"); }}); bulle(b, T("Appliquer avant la précédente")); b.setAttribute("aria-label", T("Appliquer avant la précédente")); tete.append(b); }
  const x = el("button", {type: "button", class: "att-x", onclick: () => { S.baie.splice(S.baie.indexOf(a), 1); perimer(); baie(); relancer("attaques"); }}, glyphe("fermer"));
  bulle(x, T("Retirer")); x.setAttribute("aria-label", T("Retirer « {0} »", nomAttaque(a)));
  tete.append(x);
  regles.forEach(([p, r], n) => { if (n && r.champ) li.append(el("div", {class: "att-t second"}, el("span", {class: "att-n", text: loc(p.libelle)}), r.champ)); li.append(r.corps); });
  if (t) li.append(el("p", {class: "note alerte", hidden: true}));
  alerte(a, li);
  return li;
}
function reglage(a, t, p, li) {
  const e = echelle(p), nom = loc(p.libelle);
  const changer = (v, vite) => { if (String(a.params[p.cle]) === String(v) && vite) return; a.params[p.cle] = v; montrer(); alerte(a, li); poignees(); perimer(a, p); relancer("attaques", {vite}); };
  if (p.type === "choix" && typeof p.valeurs[0] !== "number") {
    const c = el("div", {class: "choix", role: "radiogroup", "aria-label": nom}, p.valeurs.map(v => el("button", {type: "button", role: "radio", "data-v": v, text: valeur(p, v)})));
    const montrer = () => choisir(c, a.params[p.cle]);
    groupe(c, v => { a.params[p.cle] = v; montrer(); perimer(a); relancer("attaques"); });
    montrer();
    return {corps: c};
  }
  const r = el("input", {type: "range", min: 0, max: p.type === "choix" ? p.valeurs.length - 1 : 1000, step: 1, "aria-label": nomAttaque(a) + ", " + nom}), m = +r.max;
  let champ;
  if (p.type === "choix") champ = el("output", {class: "att-v"});
  else {
    const n = el("input", {type: "number", min: p.min, max: p.max, step: p.pas, inputmode: "decimal", "aria-label": nom});
    n.addEventListener("change", () => { const v = parseFloat(n.value); changer(e.v(e.u(borne(Number.isFinite(v) ? v : p.defaut, p.min, p.max))), false); });
    champ = el("span", {class: "att-v"}, n, el("span", {text: p.unite}));
  }
  const montrer = () => {
    const v = a.params[p.cle];
    r.value = Math.round(e.u(v) * m);
    r.setAttribute("aria-valuetext", valeur(p, v));
    if (p.type === "choix") { champ.textContent = ""; champ.append(el("b", {text: valeur(p, v)})); } else champ.firstChild.value = v;
  };
  r.addEventListener("input", () => changer(e.v(+r.value / m), true));
  r.addEventListener("change", () => changer(e.v(+r.value / m), false));
  a.montrer = Object.assign(a.montrer || {}, {[p.cle]: v => changer(v, true)});
  const ech = el("div", {class: "echelle"}), dire = el("p"), b = el("button", {type: "button", class: "lien", text: T("Chercher la limite")});
  bulle(b, T("Essaie toute la plage de ce réglage et marque où le message se perd."));
  const limite = () => {
    ech.textContent = "";
    const l = a.limite && a.limite[p.cle], pose = (u, n) => { n.style.setProperty("--u", u); return n; };
    ech.classList.toggle("ouvert", !!l);
    ech.append(pose(0, el("span", {class: "min", text: valeur(p, p.type === "choix" ? p.valeurs[0] : p.min)})), pose(1, el("span", {class: "max", text: valeur(p, p.type === "choix" ? p.valeurs[m] : p.max)})));
    for (const q of l ? l.points : []) { const n = pose(e.u(q.v), el("i", {class: q.lu ? "oui" : "non"})); n.style.setProperty("--z", borne(q.z / 40, 0.06, 1)); bulle(n, suivi(valeur(p, q.v), q.lu ? T("message lu") : T("message perdu")) + (q.z ? ", z " + nb(q.z, 1) : "")); ech.append(n); }
    dire.textContent = l ? l.phrase : "";
    b.textContent = l && l.cours ? T("Arrêter") : T("Chercher la limite");
  };
  b.addEventListener("click", () => (a.limite && a.limite[p.cle] && a.limite[p.cle].cours ? (recherche = null) : chercher(a, p, e, limite)));
  a.limites = Object.assign(a.limites || {}, {[p.cle]: limite});
  montrer(); limite();
  return {champ, corps: el("div", {class: "fader"}, r, ech, el("div", {class: "att-b"}, dire, b))};
}
function alerte(a, li) {
  const n = li.querySelector(".alerte"), b = bandeActuelle();
  if (!n || !b) return;
  const p = a.params, coupe = {passe_bas: () => p.fc < b[1], passe_haut: () => p.fc > b[0], passe_bande: () => p.bas > b[0] || p.haut < b[1], reech: () => p.sr / 2 < b[1]}[a.type];
  n.textContent = a.type === "vitesse" ? T("Hors du périmètre : aucune des méthodes ne compense un changement de vitesse.") : coupe && coupe() ? T("Ce réglage entame la bande du filigrane, de {0} à {1}.", hz(b[0]), hz(b[1])) : "";
  n.hidden = !n.textContent;
}
function poignees() {                                        // coupures des filtres, à saisir sur le sonagramme
  const l = [], coupures = {passe_bas: ["fc"], passe_haut: ["fc"], passe_bande: ["bas", "haut"]};
  for (const a of S.baie) if (a.actif && coupures[a.type]) for (const c of coupures[a.type]) {
    const p = typeAttaque(a.type).params.find(x => x.cle === c), e = echelle(p);
    l.push({id: a.uid + c, nom: a.type === "passe_bande" ? loc(p.libelle) : nomAttaque(a), f: a.params[c], min: p.min, max: p.max, regler: f => a.montrer[c](e.v(e.u(borne(f, p.min, p.max)))), pas: n => a.montrer[c](borne(a.params[c] + n * p.pas, p.min, p.max)), fin: () => relancer("attaques")});
  }
  definirPoignees(l);
}
export function ajouter(q, silencieux) {
  const a = {uid: "a" + ++numero, actif: true};
  if (q.preset) a.preset = q.preset;
  else { a.type = q.type; a.params = Object.assign(Object.fromEntries(typeAttaque(q.type).params.map(p => [p.cle, p.defaut])), q.params); }
  S.baie.push(a);
  if (silencieux) return;
  perimer(); baie();
  const li = $("baie").lastElementChild;
  if (li) li.scrollIntoView({block: "nearest"});
  relancer("attaques", {neuf: true});
}
export function remplacer(q) { S.baie = []; ajouter(q); }
export function menuAjout() {
  const box = $("ajout"), rang = (nom, items) => box.append(el("div", {class: "rang"}, el("span", {text: nom}), el("div", {class: "mots"}, items)));
  box.textContent = "";
  const mot = (q, lib, desc) => { const b = el("button", {type: "button", class: "touche", text: lib, onclick: () => ajouter(q)}); bulle(b, desc); return b; };
  box.append(el("h3", {text: T("Ajouter une attaque")}));
  for (const g in S.cat.groupes_types) rang(loc(S.cat.groupes_types[g]), S.cat.types.filter(t => t.groupe === g).map(t => mot({type: t.cle}, loc(t.libelle), loc(t.description))));
  rang(T("Du rapport"), S.cat.preselections.filter(p => p.groupe === "rapport").map(p => mot({preset: p.cle}, loc(p.libelle), loc(p.description))));
}

// ---------------------------------------------------------------- recherche de la limite
export function perimer(a, p) {                              // les limites trouvées ne valent plus si le reste de la chaîne change
  for (const b of S.baie) if (b.limite) for (const k of Object.keys(b.limite)) if (!(a === b && p && p.cle === k)) { delete b.limite[k]; if (recherche && recherche.a === b) recherche = null; b.limites[k](); }
}
async function chercher(a, p, e, montrer) {
  const jeton = (recherche = {a}), l = {points: [], phrase: T("Recherche en cours"), cours: true}, depart = S.externe || S.marque;
  if (!depart) return;
  a.limite = Object.assign(a.limite || {}, {[p.cle]: l});
  montrer();
  const essayer = async v => {
    const liste = actives(a).map(b => { const q = pourServeur(b); if (b === a) q.params[p.cle] = v; return q; });
    const r = (await envoyer("/api/chaine", {piste: depart, attaques: liste, garder: false, extraire: Object.assign(demandeLecture(), {puces: false})})).extraction;
    const q = {v, z: r.z_pilotes || 0, lu: !!r.trouve && r.identique !== false && (r.crc == null || r.crc === "ok" || r.identique === true)};
    if (recherche !== jeton) return null;
    l.points.push(q);
    l.points.sort((x, y) => e.u(x.v) - e.u(y.v));
    montrer();
    return q;
  };
  try {
    const n = p.type === "choix" ? p.valeurs.length : 9;
    for (let i = 0; i < n; i++) if (!(await essayer(e.v(i / (n - 1))))) break;
    for (let tour = 0; p.type !== "choix" && tour < 3 && recherche === jeton; tour++) {       // dichotomie entre deux essais opposés
      const q = l.points, i = q.findIndex((x, j) => j && x.lu !== q[j - 1].lu);
      if (i < 1) break;
      const v = e.v((e.u(q[i].v) + e.u(q[i - 1].v)) / 2);
      if (q.some(x => x.v === v) || !(await essayer(v))) break;
    }
    if (recherche === jeton) l.phrase = conclure(l.points, p); else if (a.limite) l.phrase = l.points.length ? T("Recherche arrêtée") : "";
  } catch (x) { echec(x); l.phrase = ""; }
  l.cours = false;
  if (recherche === jeton) recherche = null;
  if (a.limite && a.limite[p.cle] === l) montrer();
}
function conclure(q, p) {
  const ok = q.filter(x => x.lu), a = q.findIndex(x => x.lu), b = q.length - 1 - [...q].reverse().findIndex(x => x.lu);
  if (!ok.length) return T("Message perdu sur toute la plage");
  if (ok.length === q.length) return T("Message lu sur toute la plage");
  if (ok.length !== b - a + 1) return T("Message lu pour {0} valeurs sur {1}", ok.length, q.length);
  if (a > 0 && b < q.length - 1) return T("Message lu de {0} à {1}", valeur(p, q[a].v), valeur(p, q[b].v));
  return a > 0 ? T("Message lu à partir de {0}", valeur(p, q[a].v)) : T("Message lu jusqu'à {0}", valeur(p, q[b].v));
}

// ---------------------------------------------------------------- légende
export function legendeTest() {
  const t = piste("test"), g = $("g-test"), l = t && t.libelles ? t.libelles.map(loc) : [];
  const nom = S.externe && t ? T("Autre fichier") : T("Attaqué");
  $("nom-test").textContent = nom;
  $("s-test").textContent = !t ? (S.marque ? T("aucune attaque") : "") : (S.externe ? [S.P[S.externe].nom] : []).concat(l).join(", ");
  $("c-vue-test").hidden = !!S.externe;
  g.textContent = "";
  if (!t) return texteAttente("test", S.marque ? T("Aucune attaque : le message est lu directement dans le son marqué.") : "");
  texteAttente("test");
  if (S.vueTest === "surimpression" && !S.externe) g.append(el("span", {class: "mes long"}, C.nuit ? T("Clair : inchangé. Bleu : perdu. Rouge : ajouté.") : T("Noir : inchangé. Bleu : perdu. Rouge : ajouté.")));
  g.append(resumeLecture());
  if (l.length) g.append(el("span", {class: "mes"}, T("Calcul") + " ", el("b", {text: nb(S.calcul, 2) + " s"})));
}
