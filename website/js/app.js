const THEMA_KEY = "groeneweide_thema";


const VERBLIJVEN = [
  { id: "tent",   naam: "Tent- of caravanplaats", foto: "tent-heinsen",      veld: "Kampeerveld",    aantal: 40, prijs: 24, maxPersonen: 6,
    omschrijving: "Ruime plek op het kampeerveld, vlak bij het sanitairgebouw. Stroom optioneel." },
  { id: "camper", naam: "Camperplaats",           foto: "caravan-ottendorf", veld: "Camperveld",     aantal: 12, prijs: 30, maxPersonen: 4,
    omschrijving: "Plek op het camperveld met stroompaal en een servicepunt voor water en afvoer." },
  { id: "safari", naam: "Safaritent",             foto: "safaritent",        veld: "Achterste veld", aantal: 8,  prijs: 79, maxPersonen: 5,
    omschrijving: "Ingerichte tent op een houten vlonder, met bedden en keukentje. Op het rustige achterste veld." }
];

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

const LOGO_SVG = `<svg viewBox="0 0 32 32" aria-hidden="true"><circle cx="16" cy="16" r="15" fill="#e3d5a5"/><path d="M7 23 16 8l9 15Z" fill="#0f2419"/><path d="M16 23v-7" stroke="#e3d5a5" stroke-width="2"/><circle cx="23" cy="10" r="1.6" fill="#0f2419"/></svg>`;

const WIEK = `<line x1="75" y1="56" x2="75" y2="17" stroke-width="2.4"/>
  <rect x="76.5" y="19" width="9" height="31" fill="rgba(251,248,241,.6)" stroke-width="1.3"/>
  ${[25, 31, 37, 43].map(y => `<line x1="76.5" y1="${y}" x2="85.5" y2="${y}" stroke-width=".9"/>`).join("")}`;

function stempelHtml(href = "reserveren.html", tekst = "Reserveer nu") {
  const uid = "c" + Math.random().toString(36).slice(2, 8);
  return `<a class="stempel" href="${href}" aria-label="Reserveer nu">
    <svg class="molen" viewBox="0 0 150 150" aria-hidden="true">
      <defs><path id="${uid}" d="M24,92 A52,52 0 0,0 126,92"/></defs>
      <path d="M69,62 L81,62 L85,108 L65,108 Z" fill="currentColor"/>
      <path d="M66,64 Q75,47 84,64 Z" fill="currentColor"/>
      <path d="M72,108 v-8 a3,3 0 0 1 6,0 v8 Z" style="fill:var(--lime)"/>
      <rect x="73.5" y="76" width="3" height="5" rx=".8" style="fill:var(--lime)"/>
      <line x1="58" y1="108" x2="92" y2="108" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>
      <g class="wieken" stroke="currentColor" fill="none">
        ${[0, 90, 180, 270].map(h => `<g transform="rotate(${h} 75 56)">${WIEK}</g>`).join("")}
        <circle cx="75" cy="56" r="3.6" fill="currentColor"/>
      </g>
      <text><textPath href="#${uid}" startOffset="50%" text-anchor="middle">${tekst}</textPath></text>
    </svg>
  </a>`;
}

const PRIJS_PER_PERSOON = 4.5;
const TOERISTENBELASTING = 1.25;
const TOTAAL_PLEKKEN = VERBLIJVEN.reduce((s, v) => s + v.aantal, 0);
const BOEKING_KEY = "groeneweide_laatste_boeking";

try { localStorage.removeItem("groeneweide_reserveringen_v2"); } catch {}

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
  if (!(antwoord.headers.get("Content-Type") || "").includes("application/json"))
    throw new ApiFout("Deze pagina is niet via de website-server geopend (bijv. via Live Server). Start website.bat en open http://localhost:8000" + location.pathname.replace(/^.*\//, "/"), antwoord.status);
  let inhoud = {};
  try { inhoud = await antwoord.json(); } catch {}
  if (!antwoord.ok) throw new ApiFout(inhoud.fout || `Er ging iets mis (${antwoord.status}).`, antwoord.status, inhoud.fouten);
  return inhoud;
}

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

const KENTEKEN_LANDEN = [
  ["NL", "Nederland"], ["B", "België"], ["D", "Duitsland"], ["F", "Frankrijk"], ["L", "Luxemburg"],
  ["A", "Oostenrijk"], ["CH", "Zwitserland"], ["DK", "Denemarken"], ["GB", "Verenigd Koninkrijk"],
  ["PL", "Polen"], ["CZ", "Tsjechië"], ["E", "Spanje"], ["I", "Italië"]
];
const KENTEKEN_PATRONEN = {
  B: [/^[0-9][A-Z]{2,3}[0-9]{3}$/, /^[A-Z]{3}[0-9]{3}$/, /^[0-9]{3}[A-Z]{3}$/],
  D: [/^(?=[A-Z0-9]{3,9}$)[A-Z]{2,5}[1-9][0-9]{0,3}[EH]?$/],
  F: [/^[A-Z]{2}[0-9]{3}[A-Z]{2}$/, /^[0-9]{1,4}[A-Z]{1,3}[0-9]{2}$/]
};
const KENTEKEN_VOORBEELD = { NL: "AB-123-C", B: "1-ABC-123", D: "M-AB 1234", F: "AB-123-CD" };

function kentekenHtml(k, land = "") {
  if (!k) return `<span class="kentekenplaat leeg-plaat" data-land=""><span>verwijderd</span></span>`;
  if (!land && isGeldigKenteken(k)) land = "NL";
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
      <li><button class="thema-knop" type="button" aria-label="Donkere modus aan of uit" title="Licht / donker"><svg class="maan" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8Z"/></svg><svg class="zon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="4.5"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg></button></li>
      <li><a href="reserveren.html" class="nav-cta">Reserveer nu →</a></li>
    </ul>`;
  document.body.prepend(nav);

  const themaKnop = nav.querySelector(".thema-knop");
  const zetKnopLabel = () => themaKnop.setAttribute("aria-pressed", String(document.documentElement.dataset.thema === "donker"));
  zetKnopLabel();
  themaKnop.addEventListener("click", () => {
    const nieuw = document.documentElement.dataset.thema === "donker" ? "licht" : "donker";
    document.documentElement.dataset.thema = nieuw;
    try { localStorage.setItem(THEMA_KEY, nieuw); } catch {}
    zetKnopLabel();
  });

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
        <span>Het hele jaar open</span>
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

const RUSTIG = matchMedia("(prefers-reduced-motion: reduce)").matches;

function eiMelding(tekst, ms = 3800, boven = false) {
  document.querySelector(".ei-melding")?.remove();
  const m = document.createElement("div");
  m.className = "ei-melding" + (boven ? " boven" : "");
  m.setAttribute("role", "status");
  m.textContent = tekst;
  document.body.append(m);
  requestAnimationFrame(() => m.classList.add("zichtbaar"));
  setTimeout(() => { m.classList.remove("zichtbaar"); setTimeout(() => m.remove(), 400); }, ms);
}

function loei() {
  try {
    const ctx = new (window.AudioContext || window.webkitAudioContext)();
    const t0 = ctx.currentTime, duur = 1.5;
    const toon = ctx.createOscillator(); toon.type = "sawtooth";
    toon.frequency.setValueAtTime(128, t0);
    toon.frequency.linearRampToValueAtTime(152, t0 + .35);
    toon.frequency.linearRampToValueAtTime(104, t0 + duur);
    const trilling = ctx.createOscillator(); trilling.frequency.value = 5.5;
    const trilDiepte = ctx.createGain(); trilDiepte.gain.value = 3;
    trilling.connect(trilDiepte).connect(toon.frequency);
    const filter = ctx.createBiquadFilter(); filter.type = "lowpass";
    filter.frequency.setValueAtTime(380, t0);
    filter.frequency.linearRampToValueAtTime(900, t0 + .4);
    filter.frequency.linearRampToValueAtTime(420, t0 + duur);
    filter.Q.value = 6;
    const volume = ctx.createGain();
    volume.gain.setValueAtTime(0, t0);
    volume.gain.linearRampToValueAtTime(.22, t0 + .15);
    volume.gain.setValueAtTime(.22, t0 + duur - .35);
    volume.gain.linearRampToValueAtTime(0, t0 + duur);
    toon.connect(filter).connect(volume).connect(ctx.destination);
    [toon, trilling].forEach(o => { o.start(t0); o.stop(t0 + duur + .05); });
    setTimeout(() => ctx.close(), (duur + .3) * 1000);
  } catch {  }
}

const KOE_SVG = `<svg viewBox="0 0 160 160" aria-hidden="true">
  <path d="M44 38 C30 30 22 16 26 6 C34 16 42 24 54 30Z M116 38 C130 30 138 16 134 6 C126 16 118 24 106 30Z" fill="#efe6cf" stroke="#13201a" stroke-width="3" stroke-linejoin="round"/>
  <ellipse cx="22" cy="58" rx="22" ry="11" transform="rotate(-18 22 58)" fill="#fff" stroke="#13201a" stroke-width="3"/>
  <ellipse cx="138" cy="58" rx="22" ry="11" transform="rotate(18 138 58)" fill="#fff" stroke="#13201a" stroke-width="3"/>
  <ellipse cx="80" cy="78" rx="50" ry="58" fill="#fff" stroke="#13201a" stroke-width="3"/>
  <path d="M42 44 C52 30 72 34 70 50 C68 64 48 66 42 56Z" fill="#13201a"/>
  <path d="M104 30 C118 34 128 46 124 60 C114 58 104 48 104 30Z" fill="#13201a"/>
  <circle cx="62" cy="68" r="7" fill="#13201a"/><circle cx="98" cy="68" r="7" fill="#13201a"/>
  <circle cx="64.5" cy="65.5" r="2.2" fill="#fff"/><circle cx="100.5" cy="65.5" r="2.2" fill="#fff"/>
  <ellipse cx="80" cy="114" rx="40" ry="26" fill="#f0b9ae" stroke="#13201a" stroke-width="3"/>
  <ellipse cx="66" cy="112" rx="5" ry="7" fill="#8c4a40"/><ellipse cx="94" cy="112" rx="5" ry="7" fill="#8c4a40"/>
  <path d="M70 128 Q80 133 90 128" stroke="#8c4a40" stroke-width="3" fill="none" stroke-linecap="round"/>
</svg>`;

function koeKijktOm() {
  if (document.querySelector(".ei-koe")) return;
  const koe = document.createElement("div");
  koe.className = "ei-koe";
  koe.innerHTML = `${KOE_SVG}<span class="ei-wolkje">Boeeeee!</span>`;
  document.body.append(koe);
  loei();
  requestAnimationFrame(() => requestAnimationFrame(() => koe.classList.add("op")));
  setTimeout(() => koe.classList.remove("op"), 2600);
  setTimeout(() => koe.remove(), 3400);
}

const TREKKER_SVG = `<svg viewBox="0 0 240 150" aria-hidden="true">
  <rect x="58" y="36" width="7" height="34" rx="2" fill="#3b3b3b"/>
  <g class="ei-rook"><circle cx="61" cy="30" r="6"/><circle cx="61" cy="30" r="8"/><circle cx="61" cy="30" r="7"/></g>
  <path d="M24 74 h104 v34 H24 Q18 108 18 100 V82 Q18 74 24 74Z" fill="#b5452f"/>
  <rect x="24" y="80" width="40" height="4" rx="2" fill="#8d3322"/><rect x="24" y="90" width="40" height="4" rx="2" fill="#8d3322"/>
  <path d="M122 28 h70 v80 h-70Z" fill="#b5452f"/>
  <rect x="117" y="22" width="80" height="9" rx="3" fill="#13201a"/>
  <rect x="130" y="38" width="54" height="34" rx="3" fill="#cfe3ea"/>
  <ellipse cx="160" cy="47" rx="17" ry="4" fill="#e3c46e"/><rect x="152" y="38" width="16" height="9" rx="4" fill="#e3c46e"/>
  <circle cx="160" cy="55" r="8" fill="#e9b996"/>
  <circle cx="157" cy="54" r="1.2" fill="#13201a"/>
  <path d="M152 64 h16 v8 h-16Z" fill="#2c5a3f"/>
  <g class="ei-wiel" style="transform-origin:174px 106px"><circle cx="174" cy="106" r="38" fill="#1c1c1c" stroke="#8a8a8a" stroke-width="2.5"/>
    <circle cx="174" cy="106" r="30" fill="none" stroke="#3a3a3a" stroke-width="6" stroke-dasharray="6 6"/>
    <circle cx="174" cy="106" r="15" fill="#e3d5a5"/><path d="M174 92 v28 M160 106 h28" stroke="#b5452f" stroke-width="4"/></g>
  <g class="ei-wiel" style="transform-origin:48px 120px"><circle cx="48" cy="120" r="24" fill="#1c1c1c" stroke="#8a8a8a" stroke-width="2.5"/>
    <circle cx="48" cy="120" r="18" fill="none" stroke="#3a3a3a" stroke-width="5" stroke-dasharray="5 5"/>
    <circle cx="48" cy="120" r="9" fill="#e3d5a5"/><path d="M48 112 v16 M40 120 h16" stroke="#b5452f" stroke-width="3"/></g>
</svg>`;

function bertRijdtLangs() {
  if (document.querySelector(".ei-trekker")) return;
  eiMelding("Daar komt Boer Bert! Even zwaaien 👋", 4200, true);
  if (RUSTIG) return;
  const t = document.createElement("div");
  t.className = "ei-trekker";
  t.innerHTML = TREKKER_SVG;
  document.body.append(t);
  t.addEventListener("animationend", () => t.remove());
}

function storm() {
  if (document.documentElement.classList.contains("ei-storm")) return;
  document.documentElement.classList.add("ei-storm");
  eiMelding("Storm op het erf! Bert zet de koeien binnen.", 4500);
  if (!RUSTIG) {
    const kleuren = ["#c9a14a", "#b9775a", "#8a9a5b", "#d4c48d"];
    for (let i = 0; i < 26; i++) {
      const b = document.createElement("i");
      b.className = "ei-blad";
      b.style.cssText = `top:${Math.random() * 90}vh;background:${kleuren[i % 4]};animation-delay:${Math.random() * 2.5}s;animation-duration:${2.2 + Math.random() * 2}s`;
      document.body.append(b);
      b.addEventListener("animationend", () => b.remove());
    }
  }
  setTimeout(() => document.documentElement.classList.remove("ei-storm"), 6500);
}

const WIJSHEDEN = [
  "Wie zijn tent naast de koeien zet, hoeft geen wekker te zetten.",
  "Als de molen draait, waait het. Daar heb je geen app voor nodig.",
  "Het gras is aan de overkant niet groener. Ik heb het nagemeten.",
  "Mest stinkt niet. Het ruikt naar werk.",
  "Kampvuur aan, telefoon uit.",
  "Een koe heeft vier magen en nog nooit haast gehad.",
  "Regen is gewoon gratis douchen voor het weiland.",
  "Vroeg op is niet erg. Vroeg op en geen koffie, dát is erg.",
];
let wijsheidNr = Math.floor(Math.random() * WIJSHEDEN.length);

const KENTEKEN_EIEREN = {
  BERT: "Hé, dat is mijn kenteken! Wel een mooie wagen hè. – Boer Bert",
  KOE: "Koeien hebben geen kenteken nodig, die lopen gewoon door de wei. 🐄",
  TREKKER: "Trekkers mogen achterom, via het hek bij de oude melkstal. 🚜",
  TRACTOR: "Trekkers mogen achterom, via het hek bij de oude melkstal. 🚜",
  MOLEN: "Mooi geprobeerd, maar een molen past echt niet onder de slagboom door.",
};

function vuurvliegjes() {
  const hero = document.querySelector(".hero");
  if (!hero || RUSTIG) return;
  const laag = document.createElement("div");
  laag.className = "ei-vliegjes";
  laag.setAttribute("aria-hidden", "true");
  for (let i = 0; i < 18; i++) {
    const v = document.createElement("i");
    v.style.cssText = `left:${Math.random() * 100}%;top:${20 + Math.random() * 75}%;` +
      `--dx:${(Math.random() * 120 - 60).toFixed(0)}px;--dy:${(Math.random() * -90 - 20).toFixed(0)}px;` +
      `animation-duration:${(7 + Math.random() * 7).toFixed(1)}s,${(1.8 + Math.random() * 2.4).toFixed(1)}s;` +
      `animation-delay:-${(Math.random() * 10).toFixed(1)}s,-${(Math.random() * 3).toFixed(1)}s`;
    laag.append(v);
  }
  hero.prepend(laag);
}

function startPaaseieren() {
  console.log(
    "%c      \\  |  /\n    ---- ✦ ----\n      /  |  \\\n        /_\\\n       |_▫_|\n" +
    "%cHoi nieuwsgierige! Je kijkt onder de motorkap van De Groene Weide.\n" +
    "Tip: typ eens \"boe\" of \"storm\" op de site. En ken je de Konami-code? – Boer Bert",
    "color:#b9775a;font:bold 14px monospace", "color:#2c5a3f;font:13px sans-serif");

  const KONAMI = ["arrowup", "arrowup", "arrowdown", "arrowdown", "arrowleft", "arrowright", "arrowleft", "arrowright", "b", "a"];
  let getypt = "", reeks = [];
  document.addEventListener("keydown", e => {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    const k = (e.key || "").toLowerCase();
    reeks = [...reeks, k].slice(-KONAMI.length);
    if (reeks.join() === KONAMI.join()) { reeks = []; bertRijdtLangs(); return; }
    if (e.target.closest("input, textarea, select, [contenteditable]")) return;
    if (k.length !== 1) return;
    getypt = (getypt + k).slice(-10);
    if (getypt.endsWith("boe")) { getypt = ""; koeKijktOm(); }
    else if (getypt.endsWith("storm")) { getypt = ""; storm(); }
  });

  document.querySelectorAll(".handtekening").forEach(h => {
    h.classList.add("ei-klikbaar");
    h.title = "Boer Bert heeft wat te zeggen…";
    h.addEventListener("click", () => {
      eiMelding(`“${WIJSHEDEN[wijsheidNr]}” – Boer Bert`, 5000);
      wijsheidNr = (wijsheidNr + 1) % WIJSHEDEN.length;
    });
  });

  const kenteken = document.getElementById("kenteken");
  if (kenteken) {
    let vorige = "";
    kenteken.addEventListener("input", () => {
      const k = normaliseerKenteken(kenteken.value);
      if (KENTEKEN_EIEREN[k] && k !== vorige) eiMelding(KENTEKEN_EIEREN[k], 4500);
      vorige = k;
    });
  }

  vuurvliegjes();
}

document.addEventListener("DOMContentLoaded", () => { renderLayout(); startReveal(); startPaaseieren(); });
