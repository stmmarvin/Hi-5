"""Beslisregels slagboom voor gasten (user story 185640).

- Kenteken + landcode horen bij een reservering en vandaag ligt tussen
  aankomst en vertrek (inclusief vertrekdag) -> OPEN. Dit geldt ook bij
  opnieuw binnenrijden tijdens het verblijf.
- In alle andere gevallen -> INTERCOM. Bij twijfel blijft de slagboom dicht.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import Enum

from kenteken.landcode import Kandidaat


class Resultaat(str, Enum):
    OPEN = "OPEN"
    INTERCOM = "INTERCOM"


@dataclass(frozen=True)
class Reservering:
    id: int
    naam: str
    kenteken: str
    landcode: str | None
    aankomst: date
    vertrek: date

    def is_geldig_op(self, dag: date) -> bool:
        return self.aankomst <= dag <= self.vertrek


@dataclass(frozen=True)
class Besluit:
    resultaat: Resultaat
    reden: str
    reservering: Reservering | None = None


def _past(kandidaten: list[Kandidaat], r: Reservering) -> bool:
    return any(
        k.kenteken == r.kenteken and (r.landcode is None or k.landcode == r.landcode)
        for k in kandidaten
    )


def beslis(
    kandidaten: list[Kandidaat],
    reserveringen: list[Reservering],
    betrouwbaarheid: float,
    vandaag: date,
    drempel: float,
) -> Besluit:
    if not kandidaten:
        return Besluit(Resultaat.INTERCOM, "kenteken niet herkend")
    if betrouwbaarheid < drempel:
        return Besluit(
            Resultaat.INTERCOM,
            f"betrouwbaarheid {betrouwbaarheid:.2f} onder drempel {drempel:.2f}",
        )

    gevonden = [r for r in reserveringen if _past(kandidaten, r)]
    if not gevonden:
        return Besluit(Resultaat.INTERCOM, "geen reservering voor dit kenteken")

    geldig = [r for r in gevonden if r.is_geldig_op(vandaag)]
    if len(geldig) == 1:
        return Besluit(Resultaat.OPEN, "geldige reservering", geldig[0])
    if len(geldig) > 1:
        return Besluit(Resultaat.INTERCOM, "meerdere reserveringen mogelijk")
    return Besluit(Resultaat.INTERCOM, "buiten reserveringsperiode", gevonden[0])


def beslis_uitrit(
    kandidaten: list[Kandidaat],
    reserveringen: list[Reservering],
    betrouwbaarheid: float,
    vandaag: date,
    drempel: float,
) -> Besluit:
    """Uitrit: de slagboom gaat altijd open, niemand wordt opgesloten.

    Herkent de camera een gast, dan hoort die reservering bij het besluit,
    zodat het vertrek ('B') in camerareg vastgelegd kan worden.
    """
    if not kandidaten or betrouwbaarheid < drempel:
        return Besluit(Resultaat.OPEN, "kenteken niet herkend")
    gevonden = [r for r in reserveringen if _past(kandidaten, r)]
    lopend = [r for r in gevonden if r.is_geldig_op(vandaag)]
    if len(lopend) == 1:
        r = lopend[0]
        return Besluit(Resultaat.OPEN, "vertrekdag" if r.vertrek == vandaag else "even weg, komt terug", r)
    if len(lopend) > 1:
        return Besluit(Resultaat.OPEN, "meerdere reserveringen mogelijk")
    verlopen = sorted((r for r in gevonden if r.vertrek < vandaag), key=lambda r: r.vertrek)
    if verlopen:
        return Besluit(Resultaat.OPEN, "na de vertrekdatum", verlopen[-1])
    return Besluit(Resultaat.OPEN, "geen gast")
