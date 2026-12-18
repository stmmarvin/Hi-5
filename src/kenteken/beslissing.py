"""Beslisregels slagboom voor gasten (user story 185640).

- Kenteken + landcode horen bij een reservering en vandaag ligt tussen
  aankomst en vertrek (inclusief vertrekdag) -> OPEN. Dit geldt ook bij
  opnieuw binnenrijden tijdens het verblijf.
- Kenteken staat op de toegangslijst (medewerkers e.d.) en het is nu een
  toegestane dag en tijd -> OPEN.
- In alle andere gevallen -> INTERCOM. Bij twijfel blijft de slagboom dicht.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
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
class Toegang:
    """Vaste toegang, bv. een medewerker. dagen = '12345' (1 = maandag ... 7 = zondag).

    Is 'tot' eerder dan 'van' (bv. 22:00-06:00), dan loopt de tijd door na middernacht.
    """
    id: int
    naam: str
    soort: str
    kenteken: str
    landcode: str | None
    dagen: str
    van: time
    tot: time

    def geldig_op(self, moment: datetime) -> bool:
        dag, nu = str(moment.isoweekday()), moment.time()
        if self.van <= self.tot:
            return dag in self.dagen and self.van <= nu <= self.tot
        gisteren = str((moment - timedelta(days=1)).isoweekday())
        return (dag in self.dagen and nu >= self.van) or (gisteren in self.dagen and nu <= self.tot)


@dataclass(frozen=True)
class Besluit:
    resultaat: Resultaat
    reden: str
    reservering: Reservering | None = None
    toegang: Toegang | None = None

    @property
    def naam(self) -> str:
        if self.reservering:
            return self.reservering.naam
        return self.toegang.naam if self.toegang else ""


def _past(kandidaten: list[Kandidaat], r: Reservering | Toegang) -> bool:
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
    """Uitrit: de slagboom gaat alleen open voor een kenteken met een reservering.

    Herkent de camera een gast, dan hoort die reservering bij het besluit,
    zodat het vertrek ('B') in camerareg vastgelegd kan worden. Onbekend of
    twijfel -> INTERCOM (medewerkers op de toegangslijst regelt camera.py).
    """
    if not kandidaten or betrouwbaarheid < drempel:
        return Besluit(Resultaat.INTERCOM, "kenteken niet herkend")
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
    return Besluit(Resultaat.INTERCOM, "geen reservering")


def beslis_toegang(
    kandidaten: list[Kandidaat],
    toegang: list[Toegang],
    betrouwbaarheid: float,
    moment: datetime,
    drempel: float,
    uitrit: bool = False,
) -> Besluit | None:
    """Kijkt of het kenteken op de toegangslijst staat. None = staat er niet op."""
    if not kandidaten or betrouwbaarheid < drempel:
        return None
    gevonden = [t for t in toegang if _past(kandidaten, t)]
    if not gevonden:
        return None
    if uitrit:
        return Besluit(Resultaat.OPEN, gevonden[0].soort, toegang=gevonden[0])
    nu_geldig = [t for t in gevonden if t.geldig_op(moment)]
    if nu_geldig:
        return Besluit(Resultaat.OPEN, nu_geldig[0].soort, toegang=nu_geldig[0])
    return Besluit(Resultaat.INTERCOM, f"{gevonden[0].soort}, buiten toegangstijden", toegang=gevonden[0])
