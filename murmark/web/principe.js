/* Schémas des trois méthodes : ce qui est fait au signal et au message, à l'insertion puis à la lecture. */
import {$, T, sv, el, choisir, groupe} from "./outils.js";
import {S, nomMethode, nomCourt} from "./donnees.js";

let montre = null;
function schema(methode) {
  const opt = methode === "optimisee", s = sv("svg", {viewBox: "0 0 1000 " + (opt ? 292 : 300), role: "img", "aria-label": T("Schéma de la méthode {0}", nomMethode(methode))});
  s.append(sv("defs", {}, sv("marker", {id: "fl", viewBox: "0 0 10 10", refX: "9", refY: "5", markerWidth: "7", markerHeight: "7", orient: "auto"}, sv("path", {d: "M0 0L10 5L0 10z", class: "d-tip"}))));
  // textes des blocs : écrits en français ci-dessous, traduits ici
  const box = (x, y, w, t, sous, genre, titre, detail) => {
    const g = sv("g", {class: "d-box " + genre, tabindex: "0", "data-bulle": T(titre) + ". " + T(detail)});
    g.append(sv("rect", {x, y, width: w, height: 52}), sv("text", {x: x + w / 2, y: sous ? y + 23 : y + 31, "text-anchor": "middle", class: "d-t"}, T(t)));
    if (sous) g.append(sv("text", {x: x + w / 2, y: y + 40, "text-anchor": "middle", class: "d-s"}, T(sous)));
    s.append(g);
    return {x, y, w, r: x + w, b: y + 52, cx: x + w / 2};
  };
  const fleche = pts => s.append(sv("path", {d: "M" + pts.map(p => p.join(" ")).join(" L"), class: "d-a", "marker-end": "url(#fl)"}));
  const titre = (y, t) => s.append(sv("text", {x: 0, y, class: "d-h"}, T(t)));
  const rang = (y, pas, w, l) => { const b = l.map((q, i) => box(i * pas, y, w, ...q)); b.forEach((q, i) => { if (i) fleche([[b[i - 1].r, y + 26], [q.x - 2, y + 26]]); }); return b; };
  if (opt) {
    titre(14, "Insertion");
    const h = rang(26, 172, 138, [
      ["Son d'origine", "mélange mono", "sig", "Son d'origine", "L'insertion se fait sur le mélange mono ; le même filigrane est ensuite ajouté à chaque canal."],
      ["MDCT", "M = 1 024", "", "Transformée MDCT", "Trames de 2 × 1 024 échantillons, calculées à 44,1 kHz (rééchantillonnage interne si besoin)."],
      ["600 à 4 200 Hz", "bande porteuse", "", "Bande utilisée", "Seuls ces coefficients portent le message : une bande que les codecs et les filtres usuels conservent."],
      ["STDM-QIM", "Δ = 1,6 σ, SCS", "", "Modulation STDM-QIM", "Chaque bit déplace la projection d'un groupe de coefficients sur un vecteur secret (quantification avec étalement, compensation SCS). Des puces pilotes connues sont ajoutées."],
      ["IMDCT", "synthèse", "", "Synthèse", "Retour au temps par addition et recouvrement ; pas d'insertion dans les trames où l'énergie chute de plus de 6 dB."],
      ["Son marqué", "mêmes canaux", "sig", "Son marqué", "Le filigrane est ajouté à chaque canal, puis le signal est écrêté à ±1 si besoin."]]);
    const m = rang(110, 172, 138, [
      ["Message", "48 ou 80 octets", "msg", "Message", "Format compact auteur, date, empreinte sur 48 octets, sans perte, ou texte libre jusqu'à 80 octets."],
      ["CRC-32", "contrôle", "msg", "CRC-32", "32 bits de contrôle : un message n'est rendu que si le CRC correspond."],
      ["Turbo-code", "R = 1/5", "msg", "Turbo-code de rendement 1/5", "5 bits transmis par bit utile ; décodage itératif à la lecture."]]);
    const k = box(4 * 172, 110, 138, "Clé secrète", "vecteurs, pilotes", "key", "Clé secrète", "Fixe les vecteurs d'étalement, l'entrelacement et les pilotes : sans la bonne clé, rien n'est détecté.");
    fleche([[m[2].r, 136], [h[3].x + 34, 136], [h[3].x + 34, h[3].b + 2]]);
    fleche([[k.x, 136], [h[3].r - 34, 136], [h[3].r - 34, h[3].b + 2]]);
    titre(200, "Lecture du message");
    const x = rang(212, 146.6, 120, [
      ["Son reçu", "mono", "sig", "Son reçu", "N'importe quel fichier : converti en mono puis rééchantillonné à 44,1 kHz."],
      ["Synchronisation", "pilotes, FFT", "", "Synchronisation", "Recherche du décalage de grille (0 à 1 023 échantillons) et de la phase du cycle par corrélation FFT des pilotes."],
      ["MDCT", "M = 1 024", "", "MDCT", "Même découpage qu'à l'insertion, une fois la grille retrouvée."],
      ["Décision souple", "projections", "", "Décision souple", "Projection de chaque groupe sur son vecteur ; des valeurs pondérées (fiabilité estimée sur les pilotes) passent au décodeur."],
      ["Décodage turbo", "itératif", "msg", "Décodage turbo", "Si le CRC échoue, des passes guidées par la décision réestiment la fiabilité des puces."],
      ["CRC-32", "vérification", "msg", "CRC-32", "Le message n'est rendu que si le CRC est bon."],
      ["Message", "ou rien", "msg", "Message", "Sinon : filigrane perdu (z < 4), ou présent mais illisible (z ≥ 4, CRC en échec)."]]);
    s.append(sv("text", {x: x[1].x, y: 284, class: "d-s"}, T("décodage seulement si z ≥ 4")));
    return s;
  }
  const dwt = methode === "dwt_dct", pas = dwt ? 146.6 : 172, w = dwt ? 120 : 138;
  titre(14, "Insertion");
  const l = [["Son (mono)", "blocs de 2 048", "sig", "Son d'origine", "Converti en mono (pydub), découpé en segments de 2 048 échantillons ; chaque bit est placé dans un segment tiré au hasard (graine 42)."]];
  if (dwt) l.push(["Ondelette", "Haar, cA", "", "Ondelette de Haar, niveau 1", "Seule l'approximation cA (environ la moitié basse du spectre) est modifiée."]);
  l.push(["DCT", "par segment", "", "DCT", "Transformée en cosinus discrète du segment."],
    ["5 coefficients", "bande 33 à 66 %", "", "Choix des coefficients", dwt ? "5 coefficients tirés au hasard dans la bande 33 à 66 % du spectre du segment (environ 3,6 à 7,3 kHz à 44,1 kHz)." : "5 coefficients tirés au hasard dans la bande 33 à 66 % du spectre du segment (environ 7,3 à 14,5 kHz à 44,1 kHz)."],
    ["c ← c + α·b", "b = ±1", "", "Modulation", "Chaque coefficient reçoit ±α selon le bit. α part de 0,01 et augmente de 0,005 jusqu'à ce que la lecture redonne le texte (0,5 au plus)."],
    ["DCT inverse", "reconstruction", "", "Reconstruction", "Transformées inverses, segment par segment."],
    ["Son marqué", "", "sig", "Son marqué", "Exporté dans le format du fichier source."]);
  const h = rang(26, pas, w, l), mod = dwt ? 4 : 3;
  const m = rang(110, pas, w, [
    ["Texte", "80 caractères", "msg", "Message", "Texte ASCII complété par des espaces jusqu'à 80 caractères."],
    ["CRC-32", "4 octets", "msg", "CRC-32", "Ajouté au texte : 84 octets, soit 672 bits."],
    ["Hamming (7,4)", "1 176 bits", "msg", "Code de Hamming (7,4)", "Corrige une erreur par bloc de 7 bits ; le message codé est répété autant que la durée le permet."]]);
  const k = box((mod + 1) * pas, 110, w, "Graine 42", "positions", "key", "Graine fixe", "Positions des segments et des coefficients : la même pour tous les fichiers (pas de clé).");
  fleche([[m[2].r, 136], [h[mod].x + 30, 136], [h[mod].x + 30, h[mod].b + 2]]);
  fleche([[k.x, 136], [h[mod].r - 30, 136], [h[mod].r - 30, h[mod].b + 2]]);
  s.append(sv("text", {x: 0, y: 186, class: "d-s"}, T("Son de moins de 1 176 segments (54,6 s à 44,1 kHz) : mode direct, sans CRC ni Hamming, segments plus courts.")));
  titre(220, "Lecture du message");
  const x = [["Son reçu", "mono", "sig", "Son reçu", "Aucune recherche de synchronisation : les segments sont relus aux mêmes positions, un décalage casse l'alignement."], ["Segments", "2 048 éch.", "", "Segments", "Mêmes positions qu'à l'insertion (graine 42)."]];
  if (dwt) x.push(["Ondelette", "Haar, cA", "", "Ondelette de Haar, niveau 1", "Même décomposition qu'à l'insertion."]);
  x.push(["DCT", "par segment", "", "DCT", "Même transformée qu'à l'insertion."], ["Signe des 5", "vote par bit", "", "Décision", "Le bit vaut 1 si la majorité des 5 coefficients est positive."],
    ["Vote", "des copies", "msg", "Redondance", "Vote majoritaire entre les copies du message."], ["Hamming (7,4)", "correction", "msg", "Code de Hamming (7,4)", "Corrige une erreur par bloc de 7 bits."]);
  if (!dwt) x.push(["CRC-32", "puis texte", "msg", "CRC-32", "Le texte est rendu même si le CRC échoue (simple avertissement)."]);
  rang(232, 146.6, 120, x);
  return s;
}
export function montrerPrincipe(m) {
  montre = m || montre || S.methode;
  const c = $("c-principe");
  if (!c.children.length) { for (const k in S.cat.methodes) c.append(el("button", {type: "button", role: "radio", "data-v": k})); groupe(c, montrerPrincipe); }
  for (const b of c.children) b.textContent = nomCourt(b.dataset.v);
  choisir(c, montre);
  $("schema").replaceChildren(schema(montre));
  $("n-principe").textContent = T("Bleu : le son. Vert : le message. Pointillés : ce qui fixe les positions. Survolez ou touchez un bloc pour le détail.");
  for (const g of $("schema").querySelectorAll(".d-box")) {                  // texte plus long que son bloc : resserré
    const place = +g.querySelector("rect").getAttribute("width") - 8;
    for (const t of g.querySelectorAll("text")) if (t.getComputedTextLength() > place) { t.setAttribute("textLength", place); t.setAttribute("lengthAdjust", "spacingAndGlyphs"); }
  }
}
