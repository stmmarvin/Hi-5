"""Start de website in Docker, zonder de website zelf aan te passen.

De website neemt cameraberichten alleen aan van 'deze computer'. In Docker komt
een verzoek van de eigen pc binnen via de gateway van het Docker-netwerk. Die
telt hier ook mee; compose.yaml opent de poort alleen op 127.0.0.1.
"""
from __future__ import annotations

import sys
from pathlib import Path

from kenteken import website


def gateway(routes: str) -> str | None:
    """Adres van de gateway uit de inhoud van /proc/net/route (standaardroute)."""
    for regel in routes.splitlines()[1:]:
        velden = regel.split()
        if len(velden) > 2 and velden[1] == "00000000" and velden[2] != "00000000":
            return ".".join(str(b) for b in reversed(bytes.fromhex(velden[2])))
    return None


def main() -> int:
    adres = gateway(Path("/proc/net/route").read_text(encoding="ascii"))
    origineel = website._Handler._van_deze_computer
    website._Handler._van_deze_computer = lambda self: origineel(self) or self.client_address[0] == adres
    return website.main(["--host", "0.0.0.0", "--poort", "8000", "--geen-browser"])


if __name__ == "__main__":
    sys.exit(main())
