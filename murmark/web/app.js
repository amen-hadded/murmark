/* Murmark : mise en route, lignes ouvertes ou repliées, clavier, langue, papier.
   Chaque module tient une partie de la page : partition (images au fil du temps), son (lecture), insertion, attaques,
   lecture (message lu), banc, aveugle (test ABX), principe (schémas), chaine (recalcul en direct).
   Aucune bibliothèque externe. */
import * as O from "./outils.js";
import {S, piste, toutRendre, NOM} from "./donnees.js";
import {lireEncres} from "./encre.js";
import * as P from "./partition.js";
import * as A from "./son.js";
import * as I from "./insertion.js";
import * as Q from "./attaques.js";
import * as L from "./lecture.js";
import * as B from "./banc.js";
import {montrerPrincipe} from "./principe.js";
import {lierAveugle, relireAveugle} from "./aveugle.js";
import {relancer} from "./chaine.js";

const {$, T, tous} = O, LIGNES = ["orig", "marque", "test", "lecture", "banc"];

// ---------------------------------------------------------------- lignes
function ouvrir(k) {                                         // null : tout replier, les sonagrammes se partagent la hauteur
  S.ouverte = k;
  for (const x of LIGNES) { const l = $("l-" + x); l.classList.toggle("ouverte", x === k); l.querySelector(".nom").setAttribute("aria-expanded", String(x === k)); }
  $("banc").classList.toggle("egal", !k);
  P.redessiner(); P.preciser(320);
  if (k === "marque") requestAnimationFrame(I.redessinerBits);
  if (k === "lecture") requestAnimationFrame(L.montrerLecture);
  if (O.ETROIT.matches && S.cat) (k ? $("l-" + k) : document.body).scrollIntoView({behavior: O.CALME.matches ? "auto" : "smooth", block: "start"});
}
function representation(m) { S.mode = m; O.choisir($("c-mode"), m); $("plage").disabled = m === "onde"; P.redessiner(); P.preciser(); }
function vueMarque(v) { S.vueMarque = v; O.choisir($("c-vue-marque"), v); if (v !== "filigrane" && S.ecoute === "residu") A.ecouter("marque"); I.legendeMarque(); A.afficher(); P.redessiner(); P.preciser(60); }
function vueTest(v) { S.vueTest = v; O.choisir($("c-vue-test"), v); Q.legendeTest(); P.redessiner(); P.preciser(60); }
function bande() { S.bande = !S.bande; $("b-bande").setAttribute("aria-pressed", String(S.bande)); P.redessiner(); }

// ---------------------------------------------------------------- papier et langue
function papier(nuit) {
  document.documentElement.dataset.theme = nuit ? "nuit" : "jour";
  $("b-nuit").setAttribute("aria-pressed", String(nuit));
  $("b-nuit").textContent = nuit ? T("Jour") : T("Nuit");
  O.retenir("wm3-papier", nuit ? "nuit" : "jour");
  lireEncres();
  if (!S.cat) return;
  P.redessiner(); I.redessinerBits(); I.legendeMarque(); Q.legendeTest(); L.montrerLecture(); B.montrerBanc();
}
const nuit = () => document.documentElement.dataset.theme === "nuit";
function langue(l) {
  if (l === O.LANG) return;
  O.retenir("wm-lang", l);
  O.mettreLangue(l);
  $("bulle").hidden = true;
  toutRelire();
  O.etat(l === "fr" ? "Page en français." : "Page in English.");
}
function toutRelire() {                                      // textes fabriqués par les modules, refaits dans la langue choisie
  I.planche(); I.legendeSource(); I.methodes(); I.legendeMarque(); I.composer(true);
  Q.menuAjout(); Q.baie(); Q.legendeTest();
  L.cibles(); L.montrerLecture(); L.passees();
  B.listes(); B.montrerBanc();
  A.afficher(); P.nommer(); papier(nuit()); boutonsVoir(); liensWav();
  if ($("d-journal").open) O.montrerJournal();
  if ($("d-principe").open) montrerPrincipe();
  relireAveugle();
}
function boutonsVoir() { for (const b of tous("[data-voir]")) { const c = $(b.dataset.voir).type === "text"; b.textContent = c ? T("Cacher") : T("Montrer"); b.setAttribute("aria-pressed", String(c)); } }
function liensWav() {
  for (const a of tous("[data-wav]")) {
    const k = a.dataset.wav === "marque" && S.vueMarque === "filigrane" ? "residu" : a.dataset.wav, p = piste(k);
    a.hidden = !p;
    if (!p) continue;
    a.href = "/audio/" + p.id + ".wav?dl=1&lang=" + O.LANG;
    a.setAttribute("download", O.loc(p.telecharger) || "audio.wav");
    O.bulle(a, T("Enregistrer « {0} » en WAV", NOM[k]));
    a.setAttribute("aria-label", a.dataset.bulle);
  }
  for (const b of tous("[data-png]")) b.hidden = !piste(b.dataset.png);
}
function png(k) {                                            // la feuille ouverte, telle qu'affichée, avec son titre
  const b = document.querySelector(`[data-bande="${k}"] canvas`), axe = $("l-" + k).querySelector(".axe"), d = O.densite(), tete = Math.round(30 * d), c = document.createElement("canvas"), x = c.getContext("2d"), s = getComputedStyle(document.documentElement);
  c.width = b.width + axe.width; c.height = b.height + tete;
  x.fillStyle = s.getPropertyValue("--papier"); x.fillRect(0, 0, c.width, c.height);
  x.fillStyle = s.getPropertyValue("--encre"); x.font = `${15 * d}px ${s.getPropertyValue("--police")}`; x.textBaseline = "middle";
  x.fillText(`${piste("orig").nom}, ${NOM[k]}, ${O.instant(S.vue.t0, 2)} – ${O.instant(S.vue.t1, 2)}`, 8 * d, tete / 2);
  x.drawImage(b, 0, tete); x.drawImage(axe, b.width, tete);
  c.toBlob(f => { if (f) O.enregistrer(f, O.racine(piste("orig").nom) + "_" + O.racine(NOM[k]).toLowerCase() + ".png"); });
}

// ---------------------------------------------------------------- clavier
function touche(e) {
  if (e.defaultPrevented || e.ctrlKey || e.metaKey || e.altKey || document.querySelector("dialog[open]")) return;
  const c = e.target.closest ? e.target : document.body, champ = c.closest("input:not([type=range]):not([type=checkbox]), textarea, select");
  if (champ) return;
  const curseur = c.closest('input[type="range"]'), n = /^(?:Digit|Numpad)([0-4])$/.exec(e.code || "");
  if (n) {
    const k = [null, "orig", "marque", "test", "residu"][+n[1]];
    if (!k) P.toutVoir(); else if (piste(k)) { if (k === "residu" && S.vueMarque !== "filigrane") vueMarque("filigrane"); if (k === "marque" && S.vueMarque === "filigrane") vueMarque("marque"); A.ecouter(k); }
    return e.preventDefault();
  }
  const t = e.key.length === 1 ? e.key.toLowerCase() : e.key;
  if (curseur && t.startsWith("Arrow")) return;
  if (t === " " && c.closest("button, a, [role=radio], input, summary") && c !== document.body && !c.closest("#b-lire")) return;   // l'espace actionne le bouton visé
  const actions = {
    " ": A.basculer, ArrowLeft: () => A.aller(S.t - (e.shiftKey ? 5 : 1)), ArrowRight: () => A.aller(S.t + (e.shiftKey ? 5 : 1)), Home: () => A.aller(S.boucle && S.sel ? S.sel.a : 0),
    l: A.boucler, z: P.zoomSelection, "+": () => P.zoomCentre(0.6), "=": () => P.zoomCentre(0.6), "-": () => P.zoomCentre(1 / 0.6),
    m: () => representation({sona: "onde", onde: "deux", deux: "sona"}[S.mode]), b: bande, n: () => papier(!nuit()),
    t: () => { if (S.marque) { ouvrir("marque"); vueMarque(S.vueMarque === "transparence" ? "marque" : "transparence"); } },
    o: () => { if (S.test && !S.externe) { ouvrir("test"); vueTest(S.vueTest === "surimpression" ? "test" : "surimpression"); } },
    Escape: () => { if (S.sel) P.deselectionner(); }, "?": () => $("d-aide").showModal(),
  };
  if (!actions[t] || (t === " " && !S.orig)) return;
  e.preventDefault();
  actions[t]();
}

// ---------------------------------------------------------------- liaisons
function lier() {
  for (const k of LIGNES) $("l-" + k).querySelector(".nom").addEventListener("click", () => ouvrir(S.ouverte === k ? null : k));
  for (const b of tous("button.ecoute")) b.addEventListener("click", () => { const k = b.dataset.ecoute; A.ecouter(k === "marque" && S.vueMarque === "filigrane" ? "residu" : k, true); });
  O.groupe($("c-mode"), representation);
  O.groupe($("c-vue-marque"), v => { vueMarque(v); liensWav(); });
  O.groupe($("c-vue-test"), vueTest);
  $("plage").addEventListener("change", e => { S.plage = parseInt(e.target.value, 10); O.retenir("wm3-plage", S.plage); P.redessiner(); });
  $("b-bande").addEventListener("click", bande);
  $("b-moins").addEventListener("click", () => P.zoomCentre(1 / 0.6));
  $("b-plus").addEventListener("click", () => P.zoomCentre(0.6));
  $("b-tout").addEventListener("click", P.toutVoir);
  $("b-lire").addEventListener("click", A.basculer);
  $("b-debut").addEventListener("click", () => A.aller(S.boucle && S.sel ? S.sel.a : 0));
  $("b-boucle").addEventListener("click", A.boucler);
  $("volume").addEventListener("input", e => A.volume(e.target.value / 100));
  $("b-nuit").addEventListener("click", () => papier(!nuit()));
  O.groupe($("langues"), (_, b) => langue(b.dataset.lang));
  for (const b of tous("[data-voir]")) b.addEventListener("click", () => { const c = $(b.dataset.voir); c.type = c.type === "password" ? "text" : "password"; boutonsVoir(); });
  for (const b of tous("[data-png]")) b.addEventListener("click", () => png(b.dataset.png));
  for (const b of tous("[data-ouvre]")) b.addEventListener("click", () => { const d = $("d-" + b.dataset.ouvre); d.showModal(); if (b.dataset.ouvre === "principe") montrerPrincipe(S.methode); if (b.dataset.ouvre === "journal") O.montrerJournal(); });
  for (const d of tous("dialog")) d.addEventListener("click", e => { if (e.target === d || e.target.closest("[data-fermer]")) d.close(); });
  I.lierInsertion(); L.lierLecture(); B.lierBanc(); lierAveugle();
  document.addEventListener("aveugle", I.legendeMarque);
  document.addEventListener("vides", () => { I.legendeSource(); I.legendeMarque(); Q.legendeTest(); L.montrerLecture(); });
  document.addEventListener("ouvrir", e => ouvrir(e.detail));
  document.addEventListener("methode", e => { S.methode = e.detail; I.methodes(); I.composer().then(() => relancer("insertion")); });
  document.addEventListener("keydown", touche);
  addEventListener("pagehide", e => { if (!e.persisted) toutRendre(); });
  // après un clic de souris, Espace commande toujours la lecture ; au clavier, le bouton visé garde le focus
  document.addEventListener("click", e => { const b = e.detail && e.target.closest("button"); if (b && !b.closest("dialog")) b.blur(); });
  // déposer un fichier n'importe où : nouveau son, ou fichier à lire si « Message lu » est ouvert
  let prof = 0;
  const fichiers = e => e.dataTransfer && Array.from(e.dataTransfer.types || []).includes("Files"), voile = on => { $("depot").hidden = !on; };
  document.addEventListener("dragenter", e => { if (fichiers(e)) { prof++; voile(true); } });
  document.addEventListener("dragleave", e => { if (fichiers(e) && --prof <= 0) { prof = 0; voile(false); } });
  document.addEventListener("dragover", e => { if (fichiers(e)) e.preventDefault(); });
  document.addEventListener("drop", e => { if (!fichiers(e)) return; e.preventDefault(); prof = 0; voile(false); const f = e.dataTransfer.files[0]; if (S.ouverte === "lecture" && S.orig) L.lireExterne(f); else I.ouvrirFichier(f); });
  let larg = innerWidth, min = 0;
  addEventListener("resize", () => { if (innerWidth === larg) return; larg = innerWidth; clearTimeout(min); min = setTimeout(() => { I.redessinerBits(); L.redessinerLus(); }, 120); });
}

async function demarrer() {
  O.relever();
  O.mettreLangue(O.premiereLangue());
  O.initBulles();
  P.creer({aller: A.aller, change: A.afficher});
  P.surBattement(A.battre);
  S.plage = +O.pref("wm3-plage", "70") || 70;
  $("plage").value = S.plage + " dB";
  papier(O.pref("wm3-papier", "jour") === "nuit");
  lier();
  boutonsVoir();
  if (O.ETROIT.matches) ouvrir(null);                        // petit écran : d'abord la partition entière
  document.documentElement.classList.remove("attente");
  try { S.cat = await O.lire("/api/catalogue"); } catch (e) { return O.echec(e); }
  Q.ajouter({type: "mp3", params: {debit: 64}}, true);       // exemple travaillé : un MP3 64 kb/s, à changer ou à retirer
  toutRelire();
  new MutationObserver(liensWav).observe($("t-piste"), {childList: true, characterData: true, subtree: true});
  if (S.cat.exemples.length) await I.ouvrirExemple(S.cat.exemples[0]);
  else I.vides();
}
demarrer();
