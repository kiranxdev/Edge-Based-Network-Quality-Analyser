#!/usr/bin/env python3
"""
Edge-Based Internet Outage and Network Quality Analyzer (mini project)

Runs on any edge device (laptop, Raspberry Pi, home server). No root and no
third-party packages needed.

Usage:
    python netquality.py monitor --interval 5      # probe forever, Ctrl+C to stop
    python netquality.py report --minutes 60       # quality summary + outages
"""
import argparse
import os
import socket
import sqlite3
import statistics
import time
import urllib.request

DB_PATH = os.environ.get("NQ_DB", "netquality.db")
TCP_TARGETS = [("cloudflare", "1.1.1.1", 53), ("google", "8.8.8.8", 53), ("quad9", "9.9.9.9", 53)]
DNS_HOST = "example.com"
HTTP_URL = "http://connectivitycheck.gstatic.com/generate_204"
TIMEOUT = 2.0
FAIL_ROUNDS = 3  # consecutive bad rounds before declaring an outage


# ---------- storage ----------
def db():
    con = sqlite3.connect(DB_PATH)
    con.execute("CREATE TABLE IF NOT EXISTS probes(ts REAL, target TEXT, kind TEXT, ok INT, ms REAL)")
    con.execute("CREATE TABLE IF NOT EXISTS outages(start REAL, end REAL, cause TEXT)")
    return con


# ---------- probes ----------
def default_gateway():
    """Linux: read the default gateway from /proc. Returns None elsewhere."""
    try:
        with open("/proc/net/route") as f:
            next(f)
            for line in f:
                p = line.split()
                if p[1] == "00000000":
                    g = int(p[2], 16)
                    return socket.inet_ntoa(g.to_bytes(4, "little"))
    except Exception:
        pass
    return None


def tcp_probe(host, port, refused_ok=False):
    """TCP connect time in ms, or None. A refused connection still proves the host is alive."""
    t = time.perf_counter()
    try:
        with socket.create_connection((host, port), timeout=TIMEOUT):
            pass
    except ConnectionRefusedError:
        if not refused_ok:
            return None
    except OSError:
        return None
    return (time.perf_counter() - t) * 1000


def dns_probe():
    t = time.perf_counter()
    try:
        socket.getaddrinfo(DNS_HOST, 80)
    except OSError:
        return None
    return (time.perf_counter() - t) * 1000


def http_probe():
    t = time.perf_counter()
    try:
        with urllib.request.urlopen(HTTP_URL, timeout=TIMEOUT + 2) as r:
            r.read(1)
    except Exception:
        return None
    return (time.perf_counter() - t) * 1000


# ---------- detection ----------
def classify(gw_ok, tcp_ok, dns_ok, http_ok):
    """Return None if healthy, otherwise the likely failure layer."""
    if gw_ok is False:
        return "LAN/Wi-Fi (gateway unreachable)"
    if not tcp_ok and not http_ok:
        return "ISP/upstream (gateway ok, internet unreachable)"
    if tcp_ok and not dns_ok:
        return "DNS failure (IP reachable, names not resolving)"
    return None


def monitor(interval, rounds):
    con = db()
    gw = default_gateway()
    print(f"Monitoring every {interval}s | gateway: {gw or 'unknown'} | DB: {DB_PATH}")
    bad_streak, outage_start, cause = 0, None, None
    n = 0
    try:
        while rounds is None or n < rounds:
            n += 1
            ts = time.time()
            rows = []
            gw_ms = tcp_probe(gw, 80, refused_ok=True) if gw else None
            if gw:
                rows.append((ts, gw, "gateway", gw_ms))
            tcp = [(name, tcp_probe(h, p)) for name, h, p in TCP_TARGETS]
            rows += [(ts, name, "tcp", ms) for name, ms in tcp]
            dns_ms, http_ms = dns_probe(), http_probe()
            rows += [(ts, DNS_HOST, "dns", dns_ms), (ts, "http204", "http", http_ms)]
            con.executemany(
                "INSERT INTO probes VALUES(?,?,?,?,?)",
                [(t, tg, k, int(ms is not None), ms) for t, tg, k, ms in rows],
            )

            problem = classify(
                None if not gw else gw_ms is not None,
                any(ms is not None for _, ms in tcp),
                dns_ms is not None,
                http_ms is not None,
            )
            bad_streak = bad_streak + 1 if problem else 0
            if problem and bad_streak >= FAIL_ROUNDS and outage_start is None:
                outage_start, cause = ts, problem
                print(f"[{time.strftime('%H:%M:%S')}] OUTAGE: {cause}")
            elif not problem and outage_start is not None:
                con.execute("INSERT INTO outages VALUES(?,?,?)", (outage_start, ts, cause))
                print(f"[{time.strftime('%H:%M:%S')}] RECOVERED after {ts - outage_start:.0f}s")
                outage_start = None
            con.commit()

            best = min((ms for _, ms in tcp if ms is not None), default=None)
            print(f"[{time.strftime('%H:%M:%S')}] "
                  f"rtt={'%.0fms' % best if best else 'FAIL'} "
                  f"dns={'%.0fms' % dns_ms if dns_ms else 'FAIL'} "
                  f"http={'%.0fms' % http_ms if http_ms else 'FAIL'}")
            time.sleep(interval)
    except KeyboardInterrupt:
        pass
    if outage_start is not None:  # still down when stopped
        con.execute("INSERT INTO outages VALUES(?,?,?)", (outage_start, time.time(), cause + " (ongoing)"))
        con.commit()
    print("Stopped.")


# ---------- analysis ----------
def pct(vals, p):
    s = sorted(vals)
    return s[min(len(s) - 1, int(len(s) * p))] if s else 0.0


def report(minutes):
    con = db()
    since = time.time() - minutes * 60
    rows = con.execute("SELECT ts,kind,ok,ms FROM probes WHERE ts>=? ORDER BY ts", (since,)).fetchall()
    if not rows:
        print("No data in this window. Run `monitor` first.")
        return
    tcp = [r for r in rows if r[1] == "tcp"]
    lat = [r[3] for r in tcp if r[2]]
    loss = 100 * (1 - len(lat) / len(tcp)) if tcp else 0
    jitter = statistics.mean(abs(a - b) for a, b in zip(lat, lat[1:])) if len(lat) > 1 else 0
    dns = [r[3] for r in rows if r[1] == "dns" and r[2]]
    dns_avg = statistics.mean(dns) if dns else 0
    http = [r for r in rows if r[1] == "http"]
    http_ok = 100 * sum(r[2] for r in http) / len(http) if http else 0
    p50, p95 = pct(lat, 0.5), pct(lat, 0.95)

    score = (100 - min(50, loss * 5) - min(25, max(0, (p95 - 50) / 8))
             - min(15, jitter / 2) - min(10, max(0, (dns_avg - 100) / 20)))
    score = max(0, round(score))
    grade = "Excellent" if score >= 90 else "Good" if score >= 75 else "Fair" if score >= 50 else "Poor"

    print(f"Network quality, last {minutes} min")
    print(f"  Score:        {score}/100 ({grade})")
    print(f"  Latency:      p50 {p50:.0f}ms | p95 {p95:.0f}ms")
    print(f"  Jitter:       {jitter:.1f}ms")
    print(f"  Packet loss:  {loss:.1f}% (TCP probes)")
    print(f"  DNS avg:      {dns_avg:.0f}ms")
    print(f"  HTTP success: {http_ok:.0f}%")

    outs = con.execute("SELECT start,end,cause FROM outages WHERE end>=? ORDER BY start", (since,)).fetchall()
    print(f"\nOutages: {len(outs)}")
    for s, e, c in outs:
        print(f"  {time.strftime('%H:%M:%S', time.localtime(s))} -> "
              f"{time.strftime('%H:%M:%S', time.localtime(e))} "
              f"({e - s:.0f}s) {c}")
    if outs:
        total = sum(e - s for s, e, _ in outs)
        print(f"  Total downtime: {total:.0f}s ({100 - 100 * total / (minutes * 60):.2f}% uptime)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("monitor")
    m.add_argument("--interval", type=float, default=5)
    m.add_argument("--rounds", type=int, default=None, help="stop after N rounds")
    r = sub.add_parser("report")
    r.add_argument("--minutes", type=int, default=60)
    a = ap.parse_args()
    monitor(a.interval, a.rounds) if a.cmd == "monitor" else report(a.minutes)
