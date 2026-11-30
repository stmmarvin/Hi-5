"""AVG: kentekens wissen van bezoekers van wie de vertrekdatum voorbij is.

Eenmalig:          python -m kenteken.opruimen
Datum simuleren:   python -m kenteken.opruimen --datum 2026-08-01
Elk uur (Docker):  python -m kenteken.opruimen --elk-uur
"""
from __future__ import annotations

import argparse
import sys
import time
from datetime import date, datetime

from kenteken.database import verbinding, verwijder_verlopen_kentekens


def _ruim_op(dag: date) -> None:
    with verbinding() as conn:
        aantal = verwijder_verlopen_kentekens(conn, dag)
    print(f"[{datetime.now():%Y-%m-%d %H:%M}] {aantal} kenteken(s) verwijderd.", flush=True)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Verwijder kentekens na de vertrekdatum.")
    p.add_argument("--datum", type=date.fromisoformat, default=None, help="simuleer een andere datum")
    p.add_argument("--elk-uur", action="store_true", help="blijf draaien en ruim elk uur op (binnen 24 uur)")
    args = p.parse_args(argv)

    if not args.elk_uur:
        _ruim_op(args.datum or date.today())
        return 0
    while True:
        try:
            _ruim_op(date.today())
        except Exception as e:  # database even niet bereikbaar: volgend uur opnieuw
            print(f"Opruimen mislukt: {e}", file=sys.stderr, flush=True)
        time.sleep(3600)


if __name__ == "__main__":
    sys.exit(main())
