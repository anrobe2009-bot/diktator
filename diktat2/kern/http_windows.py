"""HTTPS-Anfragen ohne curl und ohne memfd (Windows), nur mit der Standardbibliothek.

Der Schlüssel steht nur im Kopf der Anfrage im Speicher: nie in einer Befehlszeile, nie
in einer Datei und nie im Protokoll. Das Ziel ist immer ein fester Host über HTTPS, ohne
Weiterleitungen. Die Gesamtdauer ist begrenzt (Frist je Socket-Aktion plus Gesamtfrist).
"""

import http.client
import logging
import ssl
import threading
from uuid import uuid4

logger = logging.getLogger("diktat2.http_windows")
MAX_ANTWORT = 4_000_000


def formular(felder, datei=None):
    """(Inhaltstyp, Körper) für multipart/form-data. `datei` = (feld, name, typ, bytes)."""
    grenze = uuid4().hex
    teile = []
    for name, wert in felder:
        teile.append(f'--{grenze}\r\nContent-Disposition: form-data; name="{name}"'
                     f'\r\n\r\n{wert}\r\n'.encode("utf-8"))
    if datei is not None:
        feld, dateiname, typ, inhalt = datei
        teile.append(f'--{grenze}\r\nContent-Disposition: form-data; name="{feld}"; '
                     f'filename="{dateiname}"\r\nContent-Type: {typ}\r\n\r\n'.encode("ascii"))
        teile.extend((inhalt, b"\r\n"))
    teile.append(f"--{grenze}--\r\n".encode("ascii"))
    return f"multipart/form-data; boundary={grenze}", b"".join(teile)


def senden(host, pfad, kopf, inhalt_typ=None, koerper=None, frist=8, verbindung=None):
    """Sendet GET oder POST; gibt (Status, Antwortbytes) zurück oder wirft OSError.

    `frist` begrenzt die gesamte Anfrage, nicht nur einzelne Socket-Aktionen: nach Ablauf
    wird die Verbindung von einem Zeitgeber geschlossen.
    """
    verbindung = verbindung or http.client.HTTPSConnection(
        host, timeout=frist, context=ssl.create_default_context())
    zeitgeber = threading.Timer(frist, verbindung.close)
    zeitgeber.daemon = True
    zeitgeber.start()
    try:
        kopfzeilen = dict(kopf)
        if inhalt_typ:
            kopfzeilen["Content-Type"] = inhalt_typ
        verbindung.request("POST" if koerper is not None else "GET", pfad,
                           body=koerper, headers=kopfzeilen)
        with verbindung.getresponse() as antwort:
            return antwort.status, antwort.read(MAX_ANTWORT)
    except (http.client.HTTPException, ssl.SSLError, ValueError) as fehler:
        raise OSError(type(fehler).__name__) from None
    finally:
        zeitgeber.cancel()
        verbindung.close()
