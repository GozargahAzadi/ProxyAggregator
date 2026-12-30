"""Light GeoIP: DNS resolve (cached) + ip-api.com batch lookup (cached).

Only new IPs are looked up, in batches of 100, capped per run so we stay
well inside the free rate limit. Any failure degrades to country=None.
"""
from __future__ import annotations

import ipaddress
import json
import math
import socket
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

TEHRAN = (35.6892, 51.3890)

# Country centroids (lat, lon) for proximity-to-Iran scoring.
CENTROIDS = {
    "IR": (32.4, 53.7), "TR": (39.0, 35.2), "AE": (24.2, 53.8),
    "IQ": (33.2, 43.7), "AZ": (40.1, 47.6), "AM": (40.3, 44.9),
    "GE": (42.3, 43.7), "TM": (39.1, 59.4), "AF": (33.9, 67.7),
    "PK": (30.4, 69.3), "QA": (25.4, 51.2), "KW": (29.3, 47.5),
    "OM": (21.5, 57.0), "BH": (26.0, 50.6), "SA": (24.6, 46.7),
    "JO": (31.2, 36.6), "LB": (33.9, 35.9), "IL": (31.0, 34.9),
    "CY": (35.0, 33.0), "UZ": (41.4, 64.6), "KZ": (48.0, 66.9),
    "KG": (41.2, 74.8), "TJ": (38.9, 71.3), "RU": (60.0, 90.0),
    "UA": (49.0, 31.5), "BY": (53.5, 28.0), "MD": (47.4, 28.4),
    "RO": (45.9, 25.0), "BG": (42.8, 25.5), "GR": (39.1, 22.0),
    "RS": (44.0, 20.8), "BA": (43.9, 17.7), "AL": (41.1, 20.1),
    "MK": (41.6, 21.7), "ME": (42.7, 19.4), "HR": (45.3, 16.4),
    "HU": (47.2, 19.5), "SK": (48.7, 19.7), "CZ": (49.8, 15.5),
    "PL": (51.9, 19.1), "LT": (56.0, 23.9), "LV": (56.9, 24.6),
    "EE": (58.6, 25.0), "FI": (63.2, 25.7), "SE": (62.0, 15.0),
    "NO": (64.5, 11.5), "DK": (56.3, 9.5), "DE": (51.2, 10.4),
    "NL": (52.2, 5.3), "BE": (50.6, 4.6), "LU": (49.8, 6.1),
    "FR": (46.6, 2.5), "GB": (54.0, -2.5), "IE": (53.2, -8.2),
    "CH": (46.8, 8.2), "AT": (47.6, 14.1), "IT": (42.8, 12.8),
    "ES": (40.2, -3.6), "PT": (39.6, -8.0), "IS": (65.0, -18.7),
    "MT": (35.9, 14.4), "EG": (26.8, 30.8), "MA": (31.8, -6.0),
    "DZ": (28.0, 2.0), "TN": (33.9, 9.6), "LY": (26.3, 17.2),
    "NG": (9.6, 7.5), "KE": (0.5, 37.9), "ZA": (-29.0, 24.7),
    "IN": (21.1, 78.4), "BD": (23.7, 90.4), "LK": (7.9, 80.8),
    "NP": (28.4, 84.1), "MM": (21.9, 96.0), "TH": (15.9, 101.0),
    "VN": (14.1, 108.3), "MY": (4.2, 102.0), "SG": (1.35, 103.8),
    "ID": (-2.2, 118.0), "PH": (12.9, 121.8), "HK": (22.3, 114.2),
    "TW": (23.7, 121.0), "CN": (35.0, 105.0), "JP": (36.2, 138.3),
    "KR": (36.5, 127.9), "AU": (-25.0, 133.8), "NZ": (-41.8, 172.8),
    "US": (39.8, -98.6), "CA": (56.1, -106.3), "MX": (23.6, -102.6),
    "BR": (-10.8, -52.9), "AR": (-38.4, -63.6), "CL": (-33.5, -70.7),
    "CO": (3.4, -73.0), "PE": (-9.2, -75.0),
}


def distance_to_tehran_km(cc: str | None) -> float | None:
    if not cc or cc not in CENTROIDS:
        return None
    lat1, lon1 = map(math.radians, TEHRAN)
    lat2, lon2 = map(math.radians, CENTROIDS[cc])
    d = 2 * 6371 * math.asin(math.sqrt(
        math.sin((lat2 - lat1) / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2))
    return round(d)


def proximity_score(cc: str | None) -> float:
    """0..1, 1 = in/near Iran. Unknown country gets a low-neutral 0.25."""
    dist = distance_to_tehran_km(cc)
    if dist is None:
        return 0.25
    # ~0 km -> 1.0, 2000 km -> ~0.61, 4000 km -> ~0.37, 8000+ -> ~0.1
    return round(math.exp(-dist / 4000.0), 3)


def _is_ip(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return False


def resolve_hosts(hosts: list[str], cache: dict, now: float,
                  max_age: float = 7 * 86400, budget_sec: float = 20.0) -> dict:
    """host -> ip or None, using/updating cache {host: {ip, ts}}."""
    result: dict[str, str | None] = {}
    todo = []
    for h in hosts:
        if _is_ip(h):
            result[h] = h
        elif h in cache and now - cache[h].get("ts", 0) < max_age:
            result[h] = cache[h].get("ip")
        else:
            todo.append(h)
    if todo:
        def _resolve(h):
            try:
                infos = socket.getaddrinfo(h, None, socket.AF_INET,
                                           socket.SOCK_STREAM)
                return h, infos[0][4][0] if infos else None
            except Exception:
                return h, None
        pool = ThreadPoolExecutor(max_workers=50)
        futures = [pool.submit(_resolve, h) for h in todo]
        try:
            for fut in as_completed(futures, timeout=budget_sec):
                h, ip = fut.result()
                result[h] = ip
                cache[h] = {"ip": ip, "ts": now}
        except TimeoutError:
            pass
        pool.shutdown(wait=False, cancel_futures=True)
        for h in todo:
            result.setdefault(h, None)
    # Some sandboxes answer DNS with fake IPs (198.18.0.0/15); those are
    # useless for GeoIP, so re-resolve them over DNS-over-HTTPS.
    fake = [h for h, ip in result.items()
            if ip and ipaddress.ip_address(ip) in _FAKE_NET]
    if fake:
        doh = _resolve_doh(fake, budget_sec=budget_sec)
        for h in fake:
            result[h] = doh.get(h)
            cache[h] = {"ip": result[h], "ts": now}
    return result


_FAKE_NET = ipaddress.ip_network("198.18.0.0/15")


def _resolve_doh(hosts: list[str], budget_sec: float = 20.0) -> dict:
    def _one(h):
        try:
            req = urllib.request.Request(
                "https://cloudflare-dns.com/dns-query?name="
                + urllib.parse.quote(h) + "&type=A",
                headers={"accept": "application/dns-json",
                         "User-Agent": "ProxyAggregator/2.0"})
            with urllib.request.urlopen(req, timeout=8) as resp:
                data = json.loads(resp.read().decode())
            for ans in data.get("Answer", []):
                if ans.get("type") == 1:
                    return h, ans["data"]
        except Exception:
            pass
        return h, None
    out = {}
    pool = ThreadPoolExecutor(max_workers=40)
    futures = [pool.submit(_one, h) for h in hosts]
    try:
        for fut in as_completed(futures, timeout=budget_sec):
            h, ip = fut.result()
            out[h] = ip
    except TimeoutError:
        pass
    pool.shutdown(wait=False, cancel_futures=True)
    return out


def lookup_countries(ips: list[str], cache: dict, now: float,
                     max_new: int = 1000) -> dict:
    """ip -> country code or None, using/updating cache {ip: {cc, ts}}.

    ip-api.com batch endpoint (free, no key): 100 IPs/request.
    """
    result: dict[str, str | None] = {}
    todo = []
    for ip in ips:
        if ip in cache:
            result[ip] = cache[ip].get("cc")
        elif ip not in todo:
            todo.append(ip)
    todo = todo[:max_new]
    for i in range(0, len(todo), 100):
        batch = todo[i:i + 100]
        try:
            req = urllib.request.Request(
                "http://ip-api.com/batch?fields=status,countryCode,query",
                data=json.dumps(batch).encode(),
                headers={"Content-Type": "application/json",
                         "User-Agent": "ProxyAggregator/2.0"})
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode())
            for entry in data:
                ip = entry.get("query")
                cc = entry.get("countryCode") \
                    if entry.get("status") == "success" else None
                result[ip] = cc
                cache[ip] = {"cc": cc, "ts": now}
        except Exception:
            # Batch blocked/rate-limited: fall back to a few single GETs
            # (free limit 45/min), then degrade gracefully.
            for ip in batch[:40]:
                try:
                    req = urllib.request.Request(
                        f"http://ip-api.com/json/{ip}?fields=status,countryCode",
                        headers={"User-Agent": "ProxyAggregator/2.0"})
                    with urllib.request.urlopen(req, timeout=8) as resp:
                        entry = json.loads(resp.read().decode())
                    cc = entry.get("countryCode") \
                        if entry.get("status") == "success" else None
                    result[ip] = cc
                    cache[ip] = {"cc": cc, "ts": now}
                except Exception:
                    break
            for ip in batch:
                result.setdefault(ip, None)
            break
        if i + 100 < len(todo):
            time.sleep(0.5)
    for ip in ips:
        result.setdefault(ip, None)
    return result
