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
            continue
        os.environ.setdefault(sleutel.strip(), waarde.strip().strip('"').strip("'"))


_laad_env_bestand()

IN_DOCKER = Path("/.dockerenv").exists()

DB_HOST = os.getenv("DB_HOST", "localhost")
DB_PORT = int(os.getenv("DB_PORT", "3306"))
if not IN_DOCKER and DB_HOST == "db":
    DB_HOST = "127.0.0.1"
    DB_PORT = int(os.getenv("DB_POORT_HOST", "3307"))
DB_NAME = os.getenv("DB_NAME", "camping")
DB_USER = os.getenv("DB_USER", "kenteken")
DB_PASSWORD = os.getenv("DB_PASSWORD", "")

MODEL_PAD = os.getenv("MODEL_PAD", "models/best.pt")

CAMERA = os.getenv("CAMERA", "0")
CAMERA_RICHTING = os.getenv("CAMERA_RICHTING", "in")
CAMERA_UITRIT = os.getenv("CAMERA_UITRIT", "1")
# Infraroodcamera van de laptop: "auto" = vanzelf aan als het donker is, "uit" = nooit.
CAMERA_IR = os.getenv("CAMERA_IR", "auto").strip().lower()
# Helderheid (0-255) van de gewone camera: daaronder gaat IR aan, daarboven weer uit.
IR_AAN_ONDER = float(os.getenv("IR_AAN_ONDER", "50"))
IR_UIT_BOVEN = float(os.getenv("IR_UIT_BOVEN", "70"))

MIN_DETECTIE_CONF = float(os.getenv("MIN_DETECTIE_CONF", "0.40"))
# Gemiddelde helderheid (0-255) waaronder het beeld als 'donker' geldt en eerst opgehelderd wordt.
DONKER_DREMPEL = float(os.getenv("DONKER_DREMPEL", "85"))
MIN_BETROUWBAARHEID = float(os.getenv("MIN_BETROUWBAARHEID", "0.80"))

MAX_VERWERKINGSTIJD_S = 3.0

GEBEURTENIS_AANKOMST = "A"
GEBEURTENIS_VERTREK = "B"

MAX_KANDIDATEN = 50

WEBSITE_URL = os.getenv("WEBSITE_URL", "http://127.0.0.1:8000")
WEBSITE_POORT = int(os.getenv("WEBSITE_POORT", "8000"))
# IP-adressen van andere laptops met een camera (bijv. de uitrit), gescheiden door komma's.
# Alleen die mogen, naast deze computer, live meldingen sturen naar /api/camera.
CAMERA_LAPTOPS = [a.strip() for a in os.getenv("CAMERA_LAPTOPS", "").split(",") if a.strip()]
BEHEER_GEBRUIKER = os.getenv("BEHEER_GEBRUIKER", "bert")
BEHEER_WACHTWOORD = os.getenv("BEHEER_WACHTWOORD", "groeneweide")
