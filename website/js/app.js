
const VERBLIJVEN = [
  { id: "tent",   naam: "Tent- of caravanplaats", foto: "tent-heinsen",      veld: "Kampeerveld",    aantal: 40, prijs: 24, maxPersonen: 6,
    omschrijving: "Ruime plek op het kampeerveld, vlak bij het sanitairgebouw. Stroom optioneel." },
  { id: "camper", naam: "Camperplaats",           foto: "caravan-ottendorf", veld: "Camperveld",     aantal: 12, prijs: 30, maxPersonen: 4,
    omschrijving: "Plek op het camperveld met stroompaal en een servicepunt voor water en afvoer." },
  { id: "safari", naam: "Safaritent",             foto: "safaritent",        veld: "Achterste veld", aantal: 8,  prijs: 79, maxPersonen: 5,
    omschrijving: "Ingerichte tent op een houten vlonder, met bedden en keukentje. Op het rustige achterste veld." }
];

// Seizoen: false = het hele jaar boeken (nu, om te testen). true = alleen 1 april t/m 31 oktober.
// Gelijk houden met ALLEEN_IN_SEIZOEN in src/kenteken/reserveringen.py.
const ALLEEN_IN_SEIZOEN = false;
const SEIZOEN_TEKST = "1 april t/m 31 oktober";
function inSeizoen(iso) {
  if (!ALLEEN_IN_SEIZOEN) return true;
  const maand = Number(iso.slice(5, 7));
  return maand >= 4 && maand <= 10;
}
function eersteBoekbareDatum() {
  const morgen = vandaagISO(1);
  if (inSeizoen(morgen)) return morgen;
  const jaar = Number(morgen.slice(0, 4)) + (Number(morgen.slice(5, 7)) > 10 ? 1 : 0);
  return `${jaar}-04-01`;
}
// Aankomst en de laatste nacht moeten allebei in hetzelfde seizoen vallen
function seizoenFout(aankomst, vertrek) {
  if (!inSeizoen(aankomst)) return `De camping is alleen open van ${SEIZOEN_TEKST}.`;
  const laatsteNacht = plusDagen(vertrek, -1);
  if (!inSeizoen(laatsteNacht) || laatsteNacht.slice(0, 4) !== aankomst.slice(0, 4))
    return `Je verblijf moet binnen het seizoen vallen (${SEIZOEN_TEKST}).`;
  return "";
}

const fotoUrl = naam => `img/${naam}.jpg`;

const FOTO = {
  hero: "hero-kinderdijk",
  koeien: "koeien-kollum",
  erf: "boerderij-esrand",
  molen: "molen-weiland",
  trekker: "trekker",
  weiland: "weiland-drenthe",
  fietsen: "tent-langoed"
};

const LOGO_SVG = `<svg viewBox="0 0 32 32" aria-hidden="true"><circle cx="16" cy="16" r="15" fill="#a8e6b8"/><path d="M7 23 16 8l9 15Z" fill="#0f2419"/><path d="M16 23v-7" stroke="#a8e6b8" stroke-width="2"/><circle cx="23" cy="10" r="1.6" fill="#0f2419"/></svg>`;

function stempelHtml(href = "reserveren.html", tekst = "Reserveer nu · Reserveer nu · ") {
  const uid = "c" + Math.random().toString(36).slice(2, 8);
  return `<a class="stempel" href="${href}" aria-label="Reserveer nu">
    <svg class="ring" viewBox="0 0 150 150" aria-hidden="true">
      <defs><path id="${uid}" d="M75,75 m-58,0 a58,58 0 1,1 116,0 a58,58 0 1,1 -116,0"/></defs>
      <text><textPath href="#${uid}" textLength="362" lengthAdjust="spacing">${tekst}</textPath></text>
    </svg>
    <span class="midden">→</span>
  </a>`;
}

// Gelijk houden met src/kenteken/reserveringen.py (de server rekent ook zelf na)
const PRIJS_PER_PERSOON = 4.5;
const TOERISTENBELASTING = 1.25;
// De database weet niet welk type plek een gast heeft: alle plekken worden samen geteld
const TOTAAL_PLEKKEN = VERBLIJVEN.reduce((s, v) => s + v.aantal, 0);
const BOEKING_KEY = "groeneweide_laatste_boeking";

// Oude reserveringen uit de browser opruimen (staan nu in de database)
try { localStorage.removeItem("groeneweide_reserveringen_v2"); } catch {}

// --- Server (python -m kenteken.website) ---------------------------------------
class ApiFout extends Error {
  constructor(melding, status, fouten) { super(melding); this.status = status; this.fouten = fouten || {}; }
}

async function api(pad, { methode = "GET", data, token } = {}) {
  if (location.protocol === "file:")
    throw new ApiFout("Start de website met website.bat (of python -m kenteken.website) en open http://localhost:8000.", 0);
  const headers = {};
  if (data !== undefined) headers["Content-Type"] = "application/json";
  if (token) headers["Authorization"] = `Bearer ${token}`;
  let antwoord;
  try {
    antwoord = await fetch(pad, { method: methode, headers, body: data === undefined ? undefined : JSON.stringify(data) });
  } catch {
    throw new ApiFout("De server is niet bereikbaar. Draait website.bat nog?", 0);
  }
  let inhoud = {};
  try { inhoud = await antwoord.json(); } catch {}
  if (!antwoord.ok) throw new ApiFout(inhoud.fout || `Er ging iets mis (${antwoord.status}).`, antwoord.status, inhoud.fouten);
  return inhoud;
}

// Hoeveel plekken er nog vrij zijn in een periode, per verblijftype.
// Elk type kan hooguit zijn eigen aantal plekken hebben, en nooit meer dan er in totaal vrij is.
async function haalBeschikbaarheid(aankomst, vertrek) {
  const b = await api(`/api/beschikbaarheid?aankomst=${aankomst}&vertrek=${vertrek}`);
  return {
    ...b,
    types: VERBLIJVEN.map(v => {
      const vrij = Math.min(v.aantal, b.vrij);
      return { ...v, vrij, bezet: v.aantal - vrij };
    })
  };
}

const euro = n => new Intl.NumberFormat("nl-NL", { style: "currency", currency: "EUR" }).format(n);

function datumNL(iso) {
  if (!iso) return "";
  const d = new Date(iso + "T00:00:00");
  return d.toLocaleDateString("nl-NL", { weekday: "short", day: "numeric", month: "short", year: "numeric" });
}

function isoLokaal(d) {
  const p = n => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}

function vandaagISO(offsetDagen = 0) {
  const d = new Date();
  d.setDate(d.getDate() + offsetDagen);
  return isoLokaal(d);
}

function plusDagen(iso, dagen) {
  const d = new Date(iso + "T00:00:00");
  d.setDate(d.getDate() + dagen);
  return isoLokaal(d);
}

function aantalNachten(aankomst, vertrek) {
  const a = new Date(aankomst + "T00:00:00");
  const v = new Date(vertrek + "T00:00:00");
  return Math.round((v - a) / 86400000);
}

function verblijfById(id) {
  return VERBLIJVEN.find(v => v.id === id);
}

function escapeHtml(s) {
  return String(s ?? "").replace(/[&<>"']/g, c =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function berekenPrijs(verblijfId, aankomst, vertrek, personen) {
  const v = verblijfById(verblijfId);
  const nachten = aantalNachten(aankomst, vertrek);
  if (!v || !(nachten > 0) || !(personen > 0)) return null;
  const verblijf = v.prijs * nachten;
  const personenKosten = PRIJS_PER_PERSOON * personen * nachten;
  const belasting = TOERISTENBELASTING * personen * nachten;
  return { nachten, verblijf, personenKosten, belasting, totaal: verblijf + personenKosten + belasting };
}

function normaliseerKenteken(k) {
  return String(k || "").toUpperCase().replace(/[ÄÖÜ]/g, c => ({ "Ä": "A", "Ö": "O", "Ü": "U" }[c])).replace(/[^A-Z0-9]/g, "");
}

function formatteerKenteken(k, land = "NL") {
  const s = normaliseerKenteken(k);
  if (land !== "NL") return s;
  const delen = s.match(/[A-Z]+|[0-9]+/g) || [];
  if (delen.length >= 3 || s.length !== 6) return delen.join("-");
  return s.match(/.{2}/g).join("-");
}

// Landen voor het kenteken (gelijk aan LANDCODES in src/kenteken/reserveringen.py)
const KENTEKEN_LANDEN = [
  ["NL", "Nederland"], ["B", "België"], ["D", "Duitsland"], ["F", "Frankrijk"], ["L", "Luxemburg"],
  ["A", "Oostenrijk"], ["CH", "Zwitserland"], ["DK", "Denemarken"], ["GB", "Verenigd Koninkrijk"],
  ["PL", "Polen"], ["CZ", "Tsjechië"], ["E", "Spanje"], ["I", "Italië"]
];
// Formaten per land (gelijk aan PATRONEN in src/kenteken/landcode.py)
const KENTEKEN_PATRONEN = {
  B: [/^[0-9][A-Z]{2,3}[0-9]{3}$/, /^[A-Z]{3}[0-9]{3}$/, /^[0-9]{3}[A-Z]{3}$/],
  D: [/^(?=[A-Z0-9]{3,9}$)[A-Z]{2,5}[1-9][0-9]{0,3}[EH]?$/],
  F: [/^[A-Z]{2}[0-9]{3}[A-Z]{2}$/, /^[0-9]{1,4}[A-Z]{1,3}[0-9]{2}$/]
};
const KENTEKEN_VOORBEELD = { NL: "AB-123-C", B: "1-ABC-123", D: "M-AB 1234", F: "AB-123-CD" };

// Kentekenplaat voor in een tabel of op de toegangskaart. land = "" als het onbekend is.
function kentekenHtml(k, land = "") {
  if (!k) return `<span class="kentekenplaat leeg-plaat" data-land=""><span>verwijderd</span></span>`;
  if (!land && isGeldigKenteken(k)) land = "NL"; // land onbekend: Nederlands formaat -> NL
  const tekst = land === "NL" ? formatteerKenteken(k) : normaliseerKenteken(k);
  return `<span class="kentekenplaat" data-land="${escapeHtml(land)}"><span>${escapeHtml(tekst)}</span></span>`;
}

function isGeldigKentekenVoorLand(k, land) {
  const s = normaliseerKenteken(k);
  if (land === "NL") return isGeldigKenteken(s);
  if (KENTEKEN_PATRONEN[land]) return KENTEKEN_PATRONEN[land].some(p => p.test(s));
  return s.length >= 2 && s.length <= 10;
}

function isGeldigKenteken(k) {
  const s = normaliseerKenteken(k);
  if (s.length !== 6) return false;
  const patronen = [
    /^[A-Z]{2}[0-9]{2}[0-9]{2}$/, /^[0-9]{2}[0-9]{2}[A-Z]{2}$/, /^[0-9]{2}[A-Z]{2}[0-9]{2}$/,
    /^[A-Z]{2}[0-9]{2}[A-Z]{2}$/, /^[A-Z]{2}[A-Z]{2}[0-9]{2}$/, /^[0-9]{2}[A-Z]{2}[A-Z]{2}$/,
    /^[0-9]{2}[A-Z]{3}[0-9]$/,    /^[0-9][A-Z]{3}[0-9]{2}$/,    /^[A-Z]{2}[0-9]{3}[A-Z]$/,
    /^[A-Z][0-9]{3}[A-Z]{2}$/,    /^[A-Z]{3}[0-9]{2}[A-Z]$/,    /^[0-9][A-Z]{2}[0-9]{3}$/,
    /^[A-Z][0-9]{2}[A-Z]{3}$/,    /^[0-9]{3}[A-Z]{2}[0-9]$/
  ];
  return patronen.some(p => p.test(s));
}

function renderLayout() {
  const pagina = location.pathname.split("/").pop() || "index.html";
  const links = [
    ["index.html#verblijven", "Verblijven"],
    ["index.html#te-doen", "Te doen"],
    ["beschikbaarheid.html", "Beschikbaarheid"],
    ["#contact", "Contact"],
    ["admin.html", "Beheer"]
  ];

  const nav = document.createElement("header");
  nav.className = "nav";
  nav.innerHTML = `
    <a class="logo" href="index.html">${LOGO_SVG} Groene Weide</a>
    <button class="nav-toggle" aria-label="Menu" aria-expanded="false">☰</button>
    <ul class="nav-links">
      ${links.map(([href, tekst]) =>
        `<li><a href="${href}" class="${href === pagina ? "actief" : ""}">${tekst}</a></li>`).join("")}
      <li><a href="reserveren.html" class="nav-cta">Reserveer nu →</a></li>
    </ul>`;
  document.body.prepend(nav);

  const toggle = nav.querySelector(".nav-toggle");
  const menu = nav.querySelector(".nav-links");
  toggle.addEventListener("click", () => {
    const open = menu.classList.toggle("open");
    toggle.setAttribute("aria-expanded", open);
    toggle.textContent = open ? "✕" : "☰";
  });
  addEventListener("scroll", () => nav.classList.toggle("gescrold", scrollY > 40), { passive: true });

  if (document.body.dataset.footer === "nee") return;

  const footer = document.createElement("footer");
  footer.className = "site-footer";
  footer.id = "contact";
  footer.innerHTML = `
    <div class="container">
      <div class="footer-grid">
        <div>
          <h4>Boerencamping sinds 1987</h4>
          <p class="citaat">“Hier ruik je ’s ochtends nog het gras.”</p>
          <p class="mono" style="margin-top:.8rem;color:rgba(244,238,226,.5)">— Boer Bert</p>
        </div>
        <div>
          <h4>Vind ons</h4>
          <ul>
            <li>Boer Bert · Weideweg 12</li>
            <li>Buitengebied, 4 km van het dorp</li>
            <li>1234 AB Groendorp</li>
            </ul>
        </div>
        <div>
          <h4>Contact</h4>
          <ul>
            <li><a href="tel:0123456789">012 – 345 67 89</a></li>
            <li><a href="mailto:info@degroeneweide.nl">info@degroeneweide.nl</a></li>
            <li>Receptie in het woonhuis, 09:00 – 18:00</li>
            <li><a href="https://www.facebook.com/" target="_blank" rel="noopener">Volg ons op Facebook</a></li>
          </ul>
        </div>
        <div>
          <h4>Snel naar</h4>
          <ul>
            <li><a href="beschikbaarheid.html">Beschikbaarheid</a></li>
            <li><a href="reserveren.html">Reserveren</a></li>
            <li><a href="admin.html">Beheer</a></li>
          </ul>
        </div>
      </div>
      <div class="woordmerk" aria-hidden="true">Groene <em>Weide</em></div>
      <div class="footer-onder mono">
        <span>© ${new Date().getFullYear()} Boerencamping De Groene Weide</span>
        <span>Open 1 april – 31 oktober</span>
      </div>
    </div>`;
  document.body.append(footer);
}

function startReveal() {
  const els = document.querySelectorAll(".reveal");
  if (!("IntersectionObserver" in window)) { els.forEach(e => e.classList.add("zichtbaar")); return; }
  const io = new IntersectionObserver(items => items.forEach(i => {
    if (i.isIntersecting) { i.target.classList.add("zichtbaar"); io.unobserve(i.target); }
  }), { threshold: .12 });
  els.forEach(e => io.observe(e));
}

document.addEventListener("DOMContentLoaded", () => { renderLayout(); startReveal(); });
