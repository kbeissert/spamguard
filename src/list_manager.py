"""
White-/Blacklist-Prüfung und Verwaltung der externen Blacklists.

Priorität: Whitelist > Blacklist. Externe Listen werden zwischengespeichert und
nach Ablauf des Update-Intervalls neu geladen.
"""

import json
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from ipaddress import IPv4Network, IPv6Network, ip_address, ip_network
from pathlib import Path
from typing import Any

import requests
import yaml

import list_store
from config import BLACKLIST_SOURCES_FILE, EXTERNAL_LISTS_DIR, LIST_UPDATE_INTERVAL
from constants import EXTERNAL_LIST_DOWNLOAD_TIMEOUT

_REQUIRED_FIELDS = ("url", "type", "description")
_VALID_TYPES = ("ip", "ip_cidr", "domain", "email")


def _source_error(source: Any) -> str | None:
    """Fehlertext für eine Quellen-Konfiguration, None wenn sie gültig ist."""
    if not isinstance(source, dict):
        return "kein Dictionary"
    if missing := [name for name in _REQUIRED_FIELDS if name not in source]:
        return f"fehlende Felder: {', '.join(missing)}"
    if not str(source["url"]).startswith(("http://", "https://")):
        return "URL muss mit http:// oder https:// beginnen"
    if source["type"] not in _VALID_TYPES:
        return f"ungültiger Typ '{source['type']}' (erlaubt: {', '.join(_VALID_TYPES)})"
    if not isinstance(source.get("enabled", True), bool):
        return "'enabled' muss true oder false sein"
    return None


def load_blacklist_sources(path: Path = BLACKLIST_SOURCES_FILE) -> dict[str, dict[str, Any]]:
    """Liefert alle gültigen, aktivierten Quellen aus blacklists.yaml."""
    if not path.exists():
        print(f"ℹ️  {path.name} fehlt, externe Blacklists sind aus (Vorlage: {path.name}.example)")
        return {}
    try:
        sources = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as e:
        logging.error(f"YAML-Fehler in {path.name}: {e}")
        print(f"❌ YAML-Fehler in {path.name}, externe Blacklists werden nicht geladen:\n   {e}")
        return {}

    valid = {}
    for name, source in sources.items():
        if error := _source_error(source):
            logging.warning(f"Blacklist-Quelle '{name}' übersprungen: {error}")
            print(f"⚠️  Blacklist-Quelle '{name}' übersprungen: {error}")
        elif source.get("enabled", True):
            valid[name] = source
    return valid


@dataclass
class _ListData:
    emails: set[str] = field(default_factory=set)
    domains: set[str] = field(default_factory=set)
    ips: set[str] = field(default_factory=set)
    networks: list[IPv4Network | IPv6Network] = field(default_factory=list)

    def find_sender(self, address: str) -> str | None:
        """Passender Eintrag für eine Adresse: exakt, Domain oder übergeordnete Domain."""
        if address in self.emails:
            return address
        parts = address.rpartition("@")[2].split(".")
        for start in range(len(parts) - 1):  # die reine TLD wird nie geprüft
            domain = ".".join(parts[start:])
            if domain in self.domains:
                return f"@{domain}"
        return None


class ListManager:
    """Hält alle Listen im Speicher und prüft Absender und IP-Adressen."""

    def __init__(
        self,
        cache_dir: Path = EXTERNAL_LISTS_DIR,
        update_interval_hours: int = LIST_UPDATE_INTERVAL,
    ) -> None:
        self.cache_dir = cache_dir
        self.update_interval = timedelta(hours=update_interval_hours)
        self.whitelist = _ListData()
        self.blacklist = _ListData()
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._metadata_file = self.cache_dir / "metadata.json"
        self._metadata = self._load_metadata()

    # --- Laden ---

    def load_all_lists(self, force_update: bool = False) -> None:
        """Lädt eigene Listen und externe Blacklists."""
        self.load_user_lists()
        self.load_external_blacklists(force_update=force_update)

    def load_user_lists(self) -> None:
        """Lädt nur die eigene White- und Blacklist (ohne Netzwerkzugriff)."""
        for list_type, target in (("whitelist", self.whitelist), ("blacklist", self.blacklist)):
            for entry in sorted(list_store.read_entries(list_type)):
                if error := list_store.validate(entry):
                    logging.warning(f"{list_type}: '{entry}' übersprungen: {error}")
                    print(f"⚠️  {list_type}: '{entry}' übersprungen: {error}")
                elif "@" in entry:
                    target.emails.add(entry)
                else:
                    target.domains.add(entry)

    def load_external_blacklists(self, force_update: bool = False) -> None:
        """Lädt aktivierte Quellen aus dem Cache oder, falls veraltet, aus dem Netz."""
        for name, source in load_blacklist_sources().items():
            cache_file = self.cache_dir / f"{name}.txt"
            if force_update or not cache_file.exists() or not self._is_fresh(name):
                self._download(name, source, cache_file)
            self._read_cache(cache_file, source["type"])

    def _download(self, name: str, source: dict[str, Any], cache_file: Path) -> None:
        print(f"   ⏳ {source['description']}: wird geladen...")
        try:
            response = requests.get(source["url"], timeout=EXTERNAL_LIST_DOWNLOAD_TIMEOUT)
            response.raise_for_status()
        except requests.RequestException as e:
            fallback = f"Stand vom {self._updated(name)}" if cache_file.exists() else "kein Cache"
            logging.error(f"Blacklist {name} nicht ladbar ({fallback}): {e}")
            print(f"   ⚠️  {source['description']}: nicht ladbar ({fallback})")
            return
        cache_file.write_text(response.text, encoding="utf-8")
        self._metadata[name] = {"last_update": datetime.now().isoformat(), "url": source["url"]}
        self._metadata_file.write_text(json.dumps(self._metadata, indent=2), encoding="utf-8")

    def _read_cache(self, cache_file: Path, list_type: str) -> None:
        entries = [entry.lower() for entry in list_store.read_lines(cache_file)]
        if list_type == "domain":
            self.blacklist.domains.update(entries)
        elif list_type == "email":
            self.blacklist.emails.update(entries)
        elif list_type == "ip":
            self.blacklist.ips.update(entries)
        else:
            for entry in entries:
                try:
                    self.blacklist.networks.append(ip_network(entry, strict=False))
                except ValueError:
                    logging.debug(f"Ungültiger CIDR-Eintrag in {cache_file.name}: {entry}")

    # --- Cache-Metadaten ---

    def _load_metadata(self) -> dict[str, dict[str, str]]:
        try:
            data = json.loads(self._metadata_file.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, json.JSONDecodeError) as e:
            logging.warning(f"Listen-Metadaten unlesbar, lade neu: {e}")
            return {}
        return data if isinstance(data, dict) else {}

    def _updated(self, name: str) -> str:
        return self._metadata.get(name, {}).get("last_update", "unbekannt")[:10]

    def _is_fresh(self, name: str) -> bool:
        try:
            updated = datetime.fromisoformat(self._metadata[name]["last_update"])
        except (KeyError, TypeError, ValueError):
            return False
        return datetime.now() - updated < self.update_interval

    # --- Prüfen ---

    def check_email(self, address: str, use_whitelist: bool = True) -> tuple[bool, str | None]:
        """(is_spam, Grund). Der Grund ist None, wenn der Absender auf keiner Liste steht."""
        address = address.lower().strip()
        if "@" not in address:
            return False, None
        if use_whitelist and (entry := self.whitelist.find_sender(address)):
            return False, f"Whitelist: {entry}"
        if entry := self.blacklist.find_sender(address):
            return True, f"Blacklist: {entry}"
        return False, None

    def check_ip(self, sender_ip: str) -> str | None:
        """Grund, falls die IP einzeln oder über ein Netz gesperrt ist, sonst None."""
        if sender_ip in self.blacklist.ips:
            return f"Blacklist IP: {sender_ip}"
        try:
            address = ip_address(sender_ip)
        except ValueError:
            return None
        for network in self.blacklist.networks:
            if address in network:
                return f"Blacklist CIDR: {sender_ip} ({network})"
        return None


def create_list_manager(force_update: bool = False) -> ListManager:
    """Erstellt einen ListManager mit allen Listen und meldet deren Umfang."""
    started = time.monotonic()
    manager = ListManager()
    manager.load_all_lists(force_update=force_update)
    white, black = manager.whitelist, manager.blacklist
    summary = (
        f"Whitelist {len(white.emails) + len(white.domains)}, "
        f"Blacklist {len(black.emails) + len(black.domains)} Absender, "
        f"{len(black.ips)} IPs, {len(black.networks)} Netze"
    )
    logging.info(f"Listen geladen in {time.monotonic() - started:.1f}s: {summary}")
    print(f"✅ Listen: {summary}")
    return manager
