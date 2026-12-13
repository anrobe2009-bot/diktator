"""Gerätefreie Messung der erzeugten Töne und der Pipe-Schreibstrecke."""

import logging
import math

from . import klang, wiedergabe

logger = logging.getLogger("diktat2.ton.messung")


def haupt():
    try:
        for name, erzeugen in (("START", klang.werte_start), ("FERTIG", klang.werte_fertig)):
            proben = erzeugen()
            frequenz = sum(a < 0 <= b for a, b in zip(proben, proben[1:])) * klang.ABTASTRATE / len(proben)
            # Spektrale Suche unabhängig von der Sollfrequenz, ohne Zusatzpakete.
            def energie(hz):
                winkel = 2 * math.pi * hz / klang.ABTASTRATE
                faktor = 2 * math.cos(winkel)
                a = b = 0.0
                for probe in proben:
                    a, b = probe + faktor * a - b, a
                return a * a + b * b - faktor * a * b
            dominant = max(range(300, 1301), key=energie)
            print(f"{name}: {len(proben) / klang.ABTASTRATE:.3f} s, "
                  f"dominant {dominant} Hz, Nulldurchgänge {frequenz:.1f} Hz, "
                  f"Spitze {max(map(abs, proben)) / 32767:.6f}, "
                  f"größter Schritt {max(abs(b-a) for a,b in zip(proben, proben[1:]))}, "
                  f"Ränder {proben[0]}/{proben[-1]}; PCM s16le mono {klang.ABTASTRATE} Hz")

        class TeilPipe:
            def __init__(self):
                self.daten = bytearray()

            def write(self, daten):
                anzahl = min(31, len(daten))
                self.daten.extend(daten[:anzahl])
                return anzahl

        pipe = TeilPipe()
        erwartet = bytes(range(256)) * 4
        schreiben = getattr(wiedergabe, "vollstaendig_schreiben", lambda ziel, daten: ziel.write(daten))
        schreiben(pipe, erwartet)
        print(f"Teil-Schreibmessung: {len(pipe.daten)}/{len(erwartet)} Bytes, "
              f"unverändert vollständig: {pipe.daten == erwartet}")
        return 0
    except Exception:
        logger.exception("Tonmessung fehlgeschlagen")
        return 1


if __name__ == "__main__":
    raise SystemExit(haupt())
