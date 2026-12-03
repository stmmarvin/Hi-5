"""ALLEEN VOOR TESTEN: zet een testgast met verblijf in de test-database.

Voegt alleen rijen toe aan de bestaande tabellen 'bezoekers' en 'verblijven';
de tabellen zelf worden niet aangepast.

    python -m kenteken.testgast --kenteken "M-AB 1234"
    python -m kenteken.testgast --kenteken "1-ABC-123" --aankomst 2026-12-01 --vertrek 2026-12-05
"""
from __future__ import annotations

import argparse
import sys
from datetime import date, timedelta

from kenteken.database import slot, verbinding
from kenteken.landcode import normaliseer


def main(argv: list[str] | None = None) -> int:
    vandaag = date.today()
    p = argparse.ArgumentParser(description="Voeg een testgast met verblijf toe (alleen voor testen).")
    p.add_argument("--kenteken", required=True)
    p.add_argument("--naam", default="Testgast")
    p.add_argument("--aankomst", type=date.fromisoformat, default=vandaag)
    p.add_argument("--vertrek", type=date.fromisoformat, default=vandaag + timedelta(days=3))
    args = p.parse_args(argv)

    if args.vertrek < args.aankomst:
        print("Fout: vertrek ligt voor aankomst.", file=sys.stderr)
        return 1

    kenteken = normaliseer(args.kenteken)
    # Zelfde slot als de website, zodat ze nooit hetzelfde nummer kiezen.
    with verbinding() as conn, slot(conn, "groeneweide_reserveren"), conn.cursor() as cur:
        # Zelfde kenteken in dezelfde periode? Dan niet nog een keer (1 kenteken per verblijf).
        cur.execute(
            "SELECT b.bezoeker_id, v.aankomstdatum, v.vertrekdatum FROM bezoekers b "
            "JOIN verblijven v ON v.bezoeker_id = b.bezoeker_id "
            "WHERE REGEXP_REPLACE(UPPER(b.kenteken), '[^A-Z0-9]', '') = %s "
            "AND v.aankomstdatum <= %s AND v.vertrekdatum >= %s",
            (kenteken, args.vertrek, args.aankomst),
        )
        bestaand = cur.fetchone()
        if bestaand:
            print(f"Kenteken {kenteken} staat al ingeschreven: bezoeker {bestaand['bezoeker_id']}, "
                  f"{bestaand['aankomstdatum']} t/m {bestaand['vertrekdatum']}. Niets toegevoegd.")
            return 0
        cur.execute("SELECT COALESCE(MAX(bezoeker_id), 0) + 1 AS id FROM bezoekers FOR UPDATE")
        bezoeker_id = cur.fetchone()["id"]
        cur.execute("SELECT COALESCE(MAX(verblijven_id), 0) + 1 AS id FROM verblijven FOR UPDATE")
        verblijf_id = cur.fetchone()["id"]
        cur.execute(
            "INSERT INTO bezoekers (bezoeker_id, naam, kenteken, email_bezoeker) VALUES (%s, %s, %s, %s)",
            (bezoeker_id, args.naam, normaliseer(args.kenteken), "test@example.com"),
        )
        cur.execute(
            "INSERT INTO verblijven (verblijven_id, bezoeker_id, aankomstdatum, vertrekdatum) VALUES (%s, %s, %s, %s)",
            (verblijf_id, bezoeker_id, args.aankomst, args.vertrek),
        )

    print(f"Testgast toegevoegd: bezoeker {bezoeker_id}, kenteken {normaliseer(args.kenteken)}, "
          f"{args.aankomst} t/m {args.vertrek}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
