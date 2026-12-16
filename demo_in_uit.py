"""Doet de ingang- en uitrit-camera na met een foto, en toont wie er op het terrein is."""
import sys
from datetime import date
import cv2
from kenteken.camera import _beslis_en_log
from kenteken.database import verbinding
from kenteken.pipeline import laad_modellen, lees_kenteken
from kenteken.reserveringen import uitrijoverzicht

def op_terrein():
    with verbinding() as conn:
        lijst = uitrijoverzicht(conn, date.today())["op_terrein"]
    print("   Op het terrein:", [f"{r['naam']} ({r['kenteken']})" for r in lijst] or "niemand")

laad_modellen()
lezing = lees_kenteken(cv2.imread(sys.argv[1]))
print("0. Begin"); op_terrein()
b = _beslis_en_log(lezing, date.today(), True, uitrit=False)
print(f"1. INGANG-camera: {b.resultaat.name} ({b.reden})"); op_terrein()
import time; time.sleep(1.1)  # tijdstip van uitrit moet later zijn dan aankomst
b = _beslis_en_log(lezing, date.today(), True, uitrit=True)
print(f"2. UITRIT-camera: {b.resultaat.name} ({b.reden})"); op_terrein()
