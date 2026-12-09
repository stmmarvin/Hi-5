"""Instellingen, uit omgevingsvariabelen en het bestand .env (zie .env.example)."""
import os
from pathlib import Path


def _laad_env_bestand(pad: str = ".env") -> None:
    """Leest .env als je buiten Docker draait (bijv. de camera-modus).
    Bestaande omgevingsvariabelen (zoals in Docker) gaan voor."""
    try:
        regels = Path(pad).read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    for regel in regels:
        regel = regel.strip()
        if not regel or regel.startswith("#") or "=" not in regel:
            continue
        sleutel, waarde = regel.split("=", 1)
        if sleutel.strip() == "TZ":
            # Alleen voor de containers. Windows begrijpt 'Europe/Amsterdam' niet
            # en rekent dan in UTC (tijdstip in camerareg een uur verkeerd).
            continue
        os.environ.setdefault(sleutel.strip(), waarde.strip().strip('"').strip("'"))


_laad_env_bestand()

IN_DOCKER = Path("/.dockerenv").exists()

DB_HOST = os.getenv("DB_HOST", "localhost")
DB_PORT = int(os.getenv("DB_PORT", "3306"))
if not IN_DOCKER and DB_HOST == "db":
    # Buiten Docker heet de test-database niet 'db' maar draait hij op je eigen pc.
    DB_HOST = "127.0.0.1"
    DB_PORT = int(os.getenv("DB_POORT_HOST", "3307"))
DB_NAME = os.getenv("DB_NAME", "camping")
DB_USER = os.getenv("DB_USER", "kenteken")
DB_PASSWORD = os.getenv("DB_PASSWORD", "")

MODEL_PAD = os.getenv("MODEL_PAD", "models/best.pt")

# Standaardcamera voor de camera-modus: nummer (0, 1, 2 ...) of adres (rtsp://...).
CAMERA = os.getenv("CAMERA", "0")

# Minimale zekerheid van YOLO dat er een kenteken in beeld is.
MIN_DETECTIE_CONF = float(os.getenv("MIN_DETECTIE_CONF", "0.40"))
# Minimale OCR-zekerheid om de slagboom te openen; daaronder -> intercom.
MIN_BETROUWBAARHEID = float(os.getenv("MIN_BETROUWBAARHEID", "0.80"))

# Kwaliteitscriterium: herkenning + openen binnen 3 seconden.
MAX_VERWERKINGSTIJD_S = 3.0

# camerareg.gebeurtenis: 'A' = aankomst, 'B' = vertrek.
# Er is geen uitgangscamera, dus deze user story schrijft alleen aankomsten.
GEBEURTENIS_AANKOMST = "A"

# Maximaal aantal kandidaat-lezingen dat in de database wordt opgezocht.
MAX_KANDIDATEN = 50

# Website (python -m kenteken.website). De camera meldt hier live wat hij ziet,
# zodat het beheer het toont. Leeg = niet melden.
WEBSITE_URL = os.getenv("WEBSITE_URL", "http://127.0.0.1:8000")
WEBSITE_POORT = int(os.getenv("WEBSITE_POORT", "8000"))
# Inloggen bij Beheer op de website. Zet in .env een eigen wachtwoord.
BEHEER_GEBRUIKER = os.getenv("BEHEER_GEBRUIKER", "bert")
BEHEER_WACHTWOORD = os.getenv("BEHEER_WACHTWOORD", "groeneweide")
