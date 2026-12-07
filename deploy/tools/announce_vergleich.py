#!/usr/bin/env python3
"""Vergleich: Welche Ziele kennt rnsd (Pfadtabelle) und welche Announces hat Bindu MC gespeichert?

Nur lesend. Laeuft mit dem Python aus dem Bindu-Venv und als Benutzer, der die rnsd-Konfiguration lesen darf:

  sudo /opt/bindu-mc/venv/bin/python announce_vergleich.py [--config /etc/reticulum] [--db <database.db>]

Ohne --db wird die Datenbank von Bindu MC unter /var/lib/bindu-mc, /opt/bindu-mc und ~/.bindu-mc gesucht.
Hinweise: rnsd haelt Pfade nur begrenzte Zeit (Standard 7 Tage), Bindu MC speichert Announces dauerhaft.
Der Aspekt (lxmf.delivery, nomadnetwork.node ...) steht nicht im Announce. Fuer Ziele, die Bindu nicht kennt,
wird er aus der Identity zurueckgerechnet, soweit rnsd deren Schluessel kennt.
"""
import argparse
import base64
import glob
import os
import sqlite3
import sys
import time
from collections import Counter

import RNS

ASPECTS = ["lxmf.delivery", "nomadnetwork.node", "lxmf.propagation", "call.audio",
           "rnstransport.remote.management", "rnstransport.probe", "rncp.receive", "rnsh"]


def find_db():
    pats = ["/var/lib/bindu-mc/**/database.db", "/opt/bindu-mc/**/database.db",
            os.path.expanduser("~/.bindu-mc/**/database.db"), "/home/*/.bindu-mc/**/database.db"]
    found = []
    for p in pats:
        found += glob.glob(p, recursive=True)
    found = [f for f in found if "/node_modules/" not in f and "/venv/" not in f]
    return sorted(found, key=os.path.getmtime, reverse=True)


def name_of(aspect, app_data_b64):
    if not app_data_b64:
        return ""
    try:
        raw = base64.b64decode(app_data_b64)
        if aspect == "nomadnetwork.node":
            return raw.decode("utf-8", "replace")
        import LXMF
        return LXMF.display_name_from_app_data(raw) or ""
    except Exception:
        return ""


def guess_aspect(h):
    ident = RNS.Identity.recall(h)
    if ident is None:
        return "?"
    for a in ASPECTS:
        app, *rest = a.split(".")
        try:
            if RNS.Destination.hash(ident, app, *rest) == h:
                return a
        except Exception:
            pass
    return "?"


def ago(t):
    s = max(0, int(time.time() - t))
    return "%dh%02dm" % (s // 3600, s % 3600 // 60) if s >= 3600 else "%dm%02ds" % (s // 60, s % 60)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="/etc/reticulum")
    ap.add_argument("--db")
    args = ap.parse_args()

    dbs = [args.db] if args.db else find_db()
    if not dbs:
        sys.exit("Keine Bindu-Datenbank gefunden, bitte --db angeben.")
    if len(dbs) > 1 and not args.db:
        print("Mehrere Datenbanken gefunden, nehme die zuletzt geaenderte:")
        for d in dbs:
            print("   ", d)
    db = dbs[0]
    print("Bindu-Datenbank:", db)
    con = sqlite3.connect("file:%s?mode=ro" % db, uri=True)
    bindu = {}
    for h, aspect, app_data, upd in con.execute(
            "select destination_hash, aspect, app_data, updated_at from announces"):
        bindu[h] = (aspect, name_of(aspect, app_data), str(upd))
    print("Bindu kennt %d Announces: %s" % (len(bindu), dict(Counter(v[0] for v in bindu.values()))))

    r = RNS.Reticulum(configdir=args.config, loglevel=RNS.LOG_ERROR)
    table = r.get_path_table() or []
    rns_ = {e["hash"].hex(): e for e in table}
    print("rnsd kennt %d Pfade (Konfig %s, Shared Instance: %s)" % (
        len(rns_), args.config, r.is_connected_to_shared_instance))

    both = [h for h in rns_ if h in bindu]
    only_rns = [h for h in rns_ if h not in bindu]
    only_bindu = [h for h in bindu if h not in rns_]

    print("\n== In beiden: %d ==" % len(both))
    c = Counter(bindu[h][0] for h in both)
    print(dict(c))

    print("\n== Nur in rnsd (bei Bindu NICHT gelandet): %d ==" % len(only_rns))
    guessed = {}
    for h in sorted(only_rns, key=lambda x: -rns_[x]["timestamp"]):
        e = rns_[h]
        a = guess_aspect(bytes.fromhex(h))
        guessed[h] = a
        print("%s  %-32s hops=%s  vor %s  via %s" % (h, a, e.get("hops"), ago(e["timestamp"]), e.get("interface")))
    print("Zusammenfassung:", dict(Counter(guessed.values())))

    print("\n== Nur in Bindu (nicht mehr in der rnsd-Pfadtabelle): %d ==" % len(only_bindu))
    for h in sorted(only_bindu, key=lambda x: bindu[x][2], reverse=True)[:60]:
        a, n, upd = bindu[h]
        print("%s  %-22s %-24s zuletzt %s" % (h, a, n[:24], upd[:19]))

    print("\n== Nomadnet-Nodes in rnsd, mit Namen (soweit Bindu ihn kennt) ==")
    for h, e in sorted(rns_.items(), key=lambda kv: kv[1]["timestamp"], reverse=True):
        a = bindu[h][0] if h in bindu else guessed.get(h, "?")
        if a == "nomadnetwork.node":
            print("%s  %-24s hops=%s vor %s %s" % (
                h, (bindu[h][1] if h in bindu else "(unbekannt bei Bindu)")[:24], e.get("hops"),
                ago(e["timestamp"]), "" if h in bindu else "<-- NICHT bei Bindu"))


if __name__ == "__main__":
    main()
