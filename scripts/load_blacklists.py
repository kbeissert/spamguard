#!/usr/bin/env python3
"""Lädt alle aktivierten externen Blacklists neu (config/blacklists.yaml)."""

from list_manager import ListManager


def main() -> None:
    print("🌐 Lade externe Blacklists...")
    manager = ListManager()
    manager.load_external_blacklists(force_update=True)
    blacklist = manager.blacklist
    print(
        f"✅ Fertig: {len(blacklist.domains)} Domains, {len(blacklist.ips)} IPs, "
        f"{len(blacklist.networks)} Netze"
    )


if __name__ == "__main__":
    main()
