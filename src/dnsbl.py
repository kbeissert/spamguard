"""DNS-Blocklisten: Ist die IP des Absenders gesperrt?"""

import logging
from functools import lru_cache

import dns.exception
import dns.resolver

from constants import DNSBL_SERVERS, DNSBL_TIMEOUT


@lru_cache(maxsize=4096)
def check_dnsbl(ip: str) -> str | None:
    """Name der ersten DNS-Blockliste, die die IPv4 führt, sonst None.

    Antworten aus 127.255.255.0/24 sind Fehlercodes (etwa bei Abfragen über
    öffentliche DNS-Server) und zählen nicht als Treffer.
    """
    reversed_ip = ".".join(reversed(ip.split(".")))
    for host, name in DNSBL_SERVERS:
        try:
            answers = dns.resolver.resolve(f"{reversed_ip}.{host}", "A", lifetime=DNSBL_TIMEOUT)
        except dns.exception.DNSException:
            continue  # nicht gelistet, Timeout oder DNS-Fehler
        codes = [str(answer) for answer in answers]
        if any(code.startswith("127.") and not code.startswith("127.255.255.") for code in codes):
            return name
        logging.warning(f"DNSBL {name} liefert Fehlercode {codes}, Ergebnis ignoriert")
    return None
