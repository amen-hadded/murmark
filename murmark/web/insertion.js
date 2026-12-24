/* Ligne « Original » (choix du son) et ligne « Marqué » (message, clé, méthode, mesures). */
import {$, T, el, sv, tous, loc, enClair, sansEspace, borne, nb, pct, khz, hz, duree, poids, canaux, octetsUtf8, pref, retenir, envoyer, televerser, avis, etat, noter, echec, bulle, choisir, groupe} from "./outils.js";
import {S, piste, inscrire, rendre, nomMethode, nomCourt, bandeDe, dureeTotale} from "./donnees.js";
import {C, plafond, codeBits, rosace} from "./encre.js";
import * as P from "./partition.js";
import {brancher, arreter, afficher} from "./son.js";
import {relancer} from "./chaine.js";

const EXT = [".wav", ".mp3", ".flac", ".m4a", ".aac", ".ogg", ".opus", ".wma", ".aiff"];
let message = {genre: "fiche", charge: null, format: null, erreur: null}, essai = 0;

// ================================================================== source
export function planche() {
  const box = $("exemples");
  box.textContent = "";
  let titre = null, grille = null;
  S.cat.exemples.forEach((e, i) => {
    const d = loc(e.dossier);
    if (d !== titre) { titre = d; grille = el("div", {class: "planche"}); box.append(el("h3", {text: d}), grille); }
    const nom = e.nom.replace(/\.[^.]+$/, "").replace(/[_-]+/g, " ").replace(/ \d{5,}$/, "");
    const b = el("button", {type: "button", class: "ex", "data-cle": e.cle, "aria-pressed": String(e.cle === S.exemple), onclick: () => ouvrirExemple(e)},
      el("img", {src: `/api/vignette/${i}.png`, alt: "", loading: "lazy", width: 264, height: 60}), el("span", {}, el("b", {text: nom}), el("i", {text: duree(e.duree_s)})));
    b.dataset.bulle = e.nom + ", " + khz(e.sr) + ", " + canaux(e.canaux);
    grille.append(b);
  });
}
export async function ouvrirExemple(e) {
  etat(T("Ouverture de « {0} »", e.nom));
  $("l-orig").classList.add("calcul");
  if (!S.orig) P.texteAttente("orig", T("Ouverture de « {0} »", e.nom));
  try { await nouvelleSource(await envoyer("/api/charger", {exemple: e.cle}), e.cle); } catch (x) { echec(x); vides(); }
  $("l-orig").classList.remove("calcul");
}
export async function ouvrirFichier(f, role = "source") {
  if (!f) return null;
  const ext = (f.name.match(/\.[^.]+$/) || [""])[0].toLowerCase(), barre = $("envoi");
  if (!EXT.includes(ext)) return avis(T("Format non reconnu : {0}. Formats acceptés : {1}.", ext || f.name, EXT.map(x => x.slice(1)).join(", ")), true);
  if (f.size > S.cat.max_televersement_mo * 1048576) return avis(T("Fichier trop gros : {0}, pour {1} Mo au plus.", poids(f.size), S.cat.max_televersement_mo), true);
  barre.hidden = false;
  etat(T("Envoi de « {0} »", f.name));
  try {
    const t = await televerser(f, role, p => { barre.firstElementChild.style.width = p * 100 + "%"; });
    if (role === "source") await nouvelleSource(t, null);
    return t;
  } catch (x) { echec(x); return null; } finally { barre.hidden = true; }
}
export function vides() { S.attend = false; document.dispatchEvent(new Event("vides")); }    // plus rien n'arrive : dire ce qui manque
async function nouvelleSource(t, cle) {
  arreter();
  S.attend = true;
  inscrire(t);
  await P.charger(t.id);
  rendre(S.orig, S.externe, S.marque, S.residu, S.test);
  for (const k of ["marque", "residu", "test"]) { S[k] = null; brancher(k, null); }
  P.toutOublier(t.id);
  Object.assign(S, {orig: t.id, exemple: cle, externe: null, ins: null, lu: null, puces: null, hist: [], sel: null, boucle: false, ecoute: "orig", t: 0, cible: S.cible === "orig" ? "orig" : "auto", plafond: plafond(P.base(t.id))});
  S.banc = {methodes: [], attaques: [], res: {}, marques: {}, court: false, arret: false, dt: 0};
  S.dur = t.duree_s; S.vue = {t0: 0, t1: t.duree_s};
  brancher("orig", t.id);
  for (const b of tous(".ex")) b.setAttribute("aria-pressed", String(b.dataset.cle === cle));
  if (!$("m-date").value) maintenant();
  legendeSource(); methodes(); composer(true); afficher(); P.nommer(); P.redessiner(); P.imprimer("orig"); P.preciser(700);
  noter(() => T("Son ouvert : {0}, {1}, {2}, {3}", t.nom, duree(t.duree_s), khz(t.sr), canaux(t.canaux)));
  document.dispatchEvent(new Event("banc"));
  await relancer("insertion", {neuf: true});
  if (!S.marque) vides();
}
export function legendeSource() {
  const t = piste("orig"), g = $("g-orig");
  g.textContent = "";
  $("s-orig").textContent = t ? t.nom : "";
  if (t || !S.attend) P.texteAttente("orig", ...(t ? [] : [T("Ouvrez un fichier audio pour commencer.")]));
  if (!t) return;
  const m = (a, b) => el("span", {class: "mes"}, a + " ", el("b", {text: b}));
  g.append(el("div", {class: "mesures"}, m(T("Durée"), duree(t.duree_s)), m(T("Échantillonnage"), khz(t.sr)), m(T("Canaux"), canaux(t.canaux)), m(T("Taille"), poids(t.octets)),
    el("span", {class: "mes long"}, T("Empreinte SHA-1") + " ", el("span", {class: "empreinte", text: t.sha1}), " ", el("button", {type: "button", class: "lien", text: T("Copier"), onclick: async () => {
      try { await navigator.clipboard.writeText(t.sha1); etat(T("Empreinte copiée.")); } catch (_) { avis(T("Ce navigateur refuse la copie."), true); }
    }}))));
}

// ================================================================== message
export function methodes() {
  const c = $("c-methode");
  if (!c.children.length) for (const k in S.cat.methodes) c.append(el("button", {type: "button", role: "radio", "data-v": k}));
  for (const b of c.children) b.textContent = nomCourt(b.dataset.v);
  choisir(c, S.methode);
  const m = S.cat.methodes[S.methode], t = piste("orig"), [a, b] = bandeDe(S.methode, t ? t.sr : 44100);
  $("n-methode").textContent = enClair(m.detail) + ". " + T("Bande {0} à {1}.", hz(a), hz(b));
  const p = $("c-profil");
  if (!p.children.length) for (const k in S.cat.profils) p.append(el("button", {type: "button", role: "radio", "data-v": k}));
  for (const x of p.children) x.textContent = loc(S.cat.profils[x.dataset.v]);
  choisir(p, S.profil);
  for (const n of tous(".optimisee", $("r-marque"))) n.hidden = S.methode !== "optimisee";
}
function maintenant() { const d = new Date(); d.setMilliseconds(0); $("m-date").value = new Date(d - d.getTimezoneOffset() * 60000).toISOString().slice(0, 19); }
export function texteMessage() {
  if (message.genre === "libre") return $("m-texte").value;
  let a = $("m-auteur").value.replace(/[|\x00]/g, "").trim();
  const d = $("m-date").value.replace(/\D/g, "").padEnd(14, "0").slice(2, 14), t = piste("orig");
  return "A:" + a + "|D:" + d + "|H:" + (t ? t.sha1 : "");
}
export const messageValide = () => !message.erreur;
export function reglages() { return {methode: S.methode, texte: texteMessage(), cle: $("m-cle").value, format: $("m-format").value, profil: S.profil}; }
function verifier(txt) {
  if (S.methode !== "optimisee") return !txt.trim() ? T("Le message est vide.") : !/^[\x20-\x7E]*$/.test(txt) ? T("Cette méthode du rapport n'accepte que l'ASCII, sans accents.") : txt.length > 80 ? T("{0} caractères, pour 80 au plus.", txt.length) : null;
  if (!txt.trim()) return T("Le message est vide.");
  if (message.genre === "fiche" && !$("m-auteur").value.trim()) return T("Indiquez un auteur.");
  if (message.genre === "fiche" && octetsUtf8($("m-auteur").value.trim()) > 23) return T("Auteur trop long : 23 octets au plus.");
  return null;
}
export async function composer(tout) {                       // aperçu du message et de ses bits, à chaque frappe
  const txt = texteMessage(), n = ++essai;
  $("m-apercu").textContent = txt;
  $("m-apercu").classList.toggle("serre", sansEspace(txt));
  message.erreur = verifier(txt);
  if (!message.erreur) {
    if (S.methode === "optimisee") {
      try { const r = await envoyer("/api/charge", {texte: txt, format: $("m-format").value}); if (n !== essai) return; Object.assign(message, r); } catch (e) { if (n !== essai) return; message.erreur = e.message; }
    } else Object.assign(message, {charge: Array.from(txt.padEnd(80)).map(c => c.charCodeAt(0).toString(16).padStart(2, "0")).join(""), format: "ascii"});
  }
  if (message.erreur) message.charge = null;
  const o = message.charge ? message.charge.length / 2 : 0;
  $("n-message").textContent = message.erreur || (message.format === "compact" ? T("{0} octets, format compact : la date et l'empreinte sont codées en binaire.", o) : T("{0} octets de texte.", o));
  $("n-message").classList.toggle("erreur", !!message.erreur);
  $(message.genre === "libre" ? "m-texte" : "m-auteur").setAttribute("aria-invalid", String(!!message.erreur));
  $("b-inserer").disabled = !!message.erreur || !S.orig;
  codeBits($("m-bits"), message.charge);
  if (tout) rosace($("rosace-m"), $("m-cle").value);
}
export function redessinerBits() { if ($("m-bits").clientWidth) codeBits($("m-bits"), message.charge); }

// ================================================================== mesures
export function echelleNmr(v) {                              // 0 dB : seuil de masquage estimé
  const x = d => 2 + ((borne(d, -30, 10) + 30) / 40) * 100;
  return sv("svg", {class: "nmr", viewBox: "0 0 104 18", role: "img", "aria-label": T("NMR estimé") + " " + nb(v, 1) + " dB"},
    sv("path", {d: `M2 13H${x(0)}`, stroke: C.encre, "stroke-width": 1.4}), sv("path", {d: `M${x(0)} 13H102`, stroke: C.test, "stroke-width": 1.4, "stroke-dasharray": "3 2"}),
    sv("path", {d: `M${x(0)} 8V17`, stroke: C.encre, "stroke-width": 1.4}), sv("path", {d: `M${x(v)} 12l-5 -9h10z`, fill: C.marque}));
}
export function legendeMarque() {
  const r = S.ins, g = $("g-marque"), s = $("s-marque");
  g.textContent = "";
  s.textContent = r ? T("SNR {0} dB, NMR {1} dB", nb(r.qualite.snr_db, 1), nb(r.qualite.nmr_db, 1)) : "";
  P.texteAttente("marque", ...(r ? [] : [S.attend ? "" : T("Le son marqué s'affichera ici.")]));
  if (!r) return;
  const q = r.qualite, i = r.infos, m = (a, b, t, ...fin) => { const n = el("span", {class: "mes"}, a + " ", el("b", {text: b}), ...fin); if (t) bulle(n, t); return n; };
  if (S.vueMarque !== "marque" && piste("residu")) g.append(el("span", {class: "mes"}, T("Filigrane amplifié de"), " ", el("b", {text: nb(piste("residu").gain_db, 0) + " dB"})));
  g.append(m("SNR", nb(q.snr_db, 1) + " dB", T("Niveau du son par rapport à celui du filigrane.")),
    m("NMR", nb(q.nmr_db, 1) + " dB", T("Filigrane par rapport au seuil de masquage estimé. À gauche du trait, il reste en moyenne inaudible."), echelleNmr(q.nmr_db)),
    m(T("Trames au-dessus du seuil"), pct(q.rdf_pct), T("Part des trames où le filigrane dépasse le seuil de masquage de plus de 1,5 dB dans au moins une bande.")),
    r.methode === "optimisee" ? m(T("Copies du message"), nb(i["répétitions_du_message"], 1), T("Le message est répété tout au long du son ; le lecteur additionne ses copies.")) : m("α", nb(i.alpha_final, 3), T("Force trouvée par la méthode du rapport, par essais successifs.")),
    m(T("Échantillons écrêtés"), nb(i["échantillons_écrêtés"] || 0, 0), T("Valeurs limitées à ±1 pour tenir dans le fichier WAV.")), m(T("Calcul"), nb(r.temps_s, 2) + " s"));
  if (r.aveugle) g.append(m(T("À l'aveugle"), T("{0} sur {1}", r.aveugle.k, r.aveugle.n)));
}
export function apresInsertion(r, demande, neuf) {           // le serveur a rendu le son marqué
  inscrire(r.marque); inscrire(r.residu);
  const vieux = [S.marque, S.residu];
  S.marque = r.marque.id; S.residu = r.residu.id;
  S.ins = Object.assign({}, r, demande);
  for (const v of vieux) if (v) P.oublier(v);
  rendre(...vieux);
  brancher("marque", S.marque); brancher("residu", S.residu);
  S.dur = dureeTotale();
  legendeMarque(); afficher();
  if (neuf) P.imprimer("marque");
  noter(() => T("Message inséré, {0} : SNR {1} dB, NMR {2} dB, {3} s", nomMethode(demande.methode), nb(r.qualite.snr_db, 1), nb(r.qualite.nmr_db, 1), nb(r.temps_s, 2)));
}

// ================================================================== liaisons
export function lierInsertion() {
  $("m-auteur").value = pref("wm-author", "Auteur Exemple");
  $("b-fichier").addEventListener("click", () => $("f-source").click());
  $("f-source").addEventListener("change", e => { const f = e.target.files[0]; e.target.value = ""; ouvrirFichier(f); });
  const refaire = () => { if (messageValide()) relancer("insertion"); };
  groupe($("c-methode"), v => { S.methode = v; methodes(); composer().then(refaire); });
  groupe($("c-profil"), v => { S.profil = v; methodes(); refaire(); });
  groupe($("c-message"), v => {
    if (v === "libre" && message.genre === "fiche" && !$("m-texte").value) $("m-texte").value = T("Extrait de test, copie de travail.");
    message.genre = v;
    choisir($("c-message"), v);
    for (const n of tous(".champ.fiche")) n.hidden = v !== "fiche";
    for (const n of tous(".champ.libre")) n.hidden = v !== "libre";
    composer().then(refaire);
  });
  for (const id of ["m-auteur", "m-date", "m-texte"]) $(id).addEventListener("input", () => composer());
  $("m-cle").addEventListener("input", () => rosace($("rosace-m"), $("m-cle").value));
  $("m-auteur").addEventListener("change", () => retenir("wm-author", $("m-auteur").value));
  for (const id of ["m-auteur", "m-date", "m-texte", "m-cle", "m-format"]) $(id).addEventListener("change", () => composer().then(refaire));
  $("b-maintenant").addEventListener("click", () => { maintenant(); composer().then(refaire); });
  $("r-marque").addEventListener("submit", e => { e.preventDefault(); composer().then(() => { if (messageValide()) relancer("insertion", {neuf: true}); }); });
}
