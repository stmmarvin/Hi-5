"""Receptie: verblijven bekijken en een verkeerd kenteken corrigeren.

    python -m kenteken.receptie lijst
    python -m kenteken.receptie wijzig-kenteken --bezoeker 3 --kenteken "1-XYZ-789" --land B
"""
from __future__ import annotations

import argparse
import sys
from datetime import date

from kenteken.database import lijst_verblijven, verbinding, wijzig_kenteken


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Receptie: verblijven en kentekens.")
    sub = p.add_subparsers(dest="actie", required=True)
    sub.add_parser("lijst", help="toon alle verblijven")
    w = sub.add_parser("wijzig-kenteken", help="verkeerd ingevoerd kenteken corrigeren")
    w.add_argument("--bezoeker", type=int, required=True, help="bezoeker_id")
    w.add_argument("--kenteken", required=True)
    w.add_argument("--land", required=True, help="landcode voor formaatcontrole, bijv. B, D, F, NL")
    args = p.parse_args(argv)

    try:
        with verbinding() as conn:
            if args.actie == "lijst":
                for v in lijst_verblijven(conn):
                    print(f"bezoeker {v['bezoeker_id']:<5} {v['naam']:<30} {v['kenteken'] or '(verwijderd)':<10} "
                          f"{v['aankomstdatum']} t/m {v['vertrekdatum']}")
            else:
                wijzig_kenteken(conn, args.bezoeker, args.kenteken, args.land, date.today())
                print(f"Kenteken van bezoeker {args.bezoeker} gewijzigd.")
    except ValueError as e:
        print(f"Fout: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
