"""ProxyAggregator pipeline.

fetch sources -> parse/dedup -> merge into persistent state pool ->
geo (cached) -> score (proximity to Iran first) -> batch Xray health
test of top candidates + previous healthy -> publish ONLY configs that
passed a fresh real through-proxy test.

Never-empty guard: if testing fails entirely or yields too few healthy
configs and a previous sub.txt exists, previous outputs are kept
untouched and the error is recorded in health.json.
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

from .export import export_all
from .geo import lookup_countries, resolve_hosts
from .parse import Config, extract_links, parse_config
from .score import final_score, pretest_score
from .xraytest import test_configs

TTL_SEC = 72 * 3600            # drop configs unseen this long
HEALTHY_FRESH_SEC = 6 * 3600   # published test result must be this fresh
MAX_CANDIDATES = 550           # configs health-tested per run
MAX_GEO_POOL = 1200            # configs geo-resolved per run
MIN_HEALTHY = 20               # below this, keep previous output
MAX_SOURCE_BYTES = 15_000_000
MAX_PER_SOURCE = 8000          # parsed configs taken from one source


def load_sources(path: str) -> list[dict]:
    sources = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split()
            url = parts[0]
            weight = float(parts[1]) if len(parts) > 1 else 5.0
            name = parts[2] if len(parts) > 2 else url.split("/")[3]
            sources.append({"url": url, "weight": weight, "name": name})
    return sources


def fetch_source(src: dict) -> tuple[dict, list[Config], str]:
    try:
        req = urllib.request.Request(
            src["url"], headers={"User-Agent": "ProxyAggregator/2.0"})
        with urllib.request.urlopen(req, timeout=25) as resp:
            raw = resp.read(MAX_SOURCE_BYTES + 1)
        text = raw[:MAX_SOURCE_BYTES].decode("utf-8", "replace")
    except Exception as exc:
        return src, [], f"{type(exc).__name__}: {exc}"[:160]
    configs, seen = [], set()
    for link in extract_links(text):
        cfg = parse_config(link)
        if cfg and cfg.fingerprint not in seen:
            seen.add(cfg.fingerprint)
            configs.append(cfg)
            if len(configs) >= MAX_PER_SOURCE:
                break
    return src, configs, ""


def load_state(path: str) -> dict:
    if os.path.isfile(path):
        try:
            with open(path, encoding="utf-8") as f:
                state = json.load(f)
            state.setdefault("configs", {})
            state.setdefault("sources", {})
            state.setdefault("geo_cache", {})
            state.setdefault("host_cache", {})
            return state
        except Exception:
            pass
    return {"configs": {}, "sources": {}, "geo_cache": {}, "host_cache": {}}


def save_json(path: str, data: dict) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))


def run(out_dir: str, sources_path: str, xray_bin: str,
        max_candidates: int = MAX_CANDIDATES) -> dict:
    started = time.monotonic()
    now = time.time()
    stage_times: dict[str, float] = {}
    state_path = os.path.join(out_dir, "state.json")
    state = load_state(state_path)
    pool: dict[str, dict] = state["configs"]

    # ── 1. Fetch + parse sources ──────────────────────────────────────
    t0 = time.monotonic()
    sources = load_sources(sources_path)
    source_report = []
    with ThreadPoolExecutor(max_workers=12) as pool_exec:
        futures = [pool_exec.submit(fetch_source, s) for s in sources]
        fetched = [f.result() for f in as_completed(futures)]
    fetched.sort(key=lambda r: -r[0]["weight"])
    total_parsed = 0
    for src, configs, error in fetched:
        total_parsed += len(configs)
        sstate = state["sources"].setdefault(src["url"], {})
        if error or not configs:
            sstate["fail_streak"] = sstate.get("fail_streak", 0) + 1
        else:
            sstate["fail_streak"] = 0
            sstate["last_ok"] = now
        sstate.update({"name": src["name"], "weight": src["weight"],
                       "last_count": len(configs), "last_error": error,
                       "last_fetch": now})
        source_report.append({"name": src["name"], "url": src["url"],
                              "weight": src["weight"],
                              "configs": len(configs), "error": error})
        for cfg in configs:
            entry = pool.get(cfg.fingerprint)
            if entry is None:
                entry = {"link": cfg.link, "protocol": cfg.protocol,
                         "host": cfg.host, "port": cfg.port,
                         "security": cfg.security,
                         "transport": cfg.transport,
                         "first_seen": now, "sources": [],
                         "max_weight": 0.0, "country": None, "ip": None,
                         "last_test_at": None, "last_test_ok": False,
                         "latency_ms": None, "score": 0.0}
                pool[cfg.fingerprint] = entry
            entry["last_seen"] = now
            entry["link"] = cfg.link
            if src["name"] not in entry["sources"]:
                entry["sources"] = (entry["sources"] + [src["name"]])[-8:]
            entry["max_weight"] = max(entry["max_weight"], src["weight"])
    stage_times["fetch_parse"] = round(time.monotonic() - t0, 2)

    # ── 2. Prune stale pool entries ───────────────────────────────────
    pool = {fp: e for fp, e in pool.items()
            if now - e.get("last_seen", 0) < TTL_SEC
            or (e.get("last_test_ok")
                and now - (e.get("last_test_at") or 0) < HEALTHY_FRESH_SEC)}
    state["configs"] = pool

    # ── 3. Pre-score, geo-resolve the promising slice, final score ────
    t0 = time.monotonic()
    parsed_pool = {fp: parse_config(e["link"]) for fp, e in pool.items()}
    testable = {fp: e for fp, e in pool.items()
                if parsed_pool[fp] is not None and parsed_pool[fp].testable}
    untestable_count = len(pool) - len(testable)
    for e in testable.values():
        e["score"] = pretest_score(
            country=e.get("country"), max_source_weight=e["max_weight"],
            source_count=len(e["sources"]), last_seen=e["last_seen"],
            now=now, security=e["security"], protocol=e["protocol"])
    ranked = sorted(testable.items(), key=lambda kv: -kv[1]["score"])
    geo_slice = ranked[:MAX_GEO_POOL]
    hosts = sorted({e["host"] for _, e in geo_slice if not e.get("country")})
    host_ip = resolve_hosts(hosts, state["host_cache"], now)
    ips = sorted({ip for ip in host_ip.values() if ip})
    ip_cc = lookup_countries(ips, state["geo_cache"], now)
    for _, e in geo_slice:
        if not e.get("country"):
            ip = host_ip.get(e["host"]) or e.get("ip")
            e["ip"] = ip
            e["country"] = ip_cc.get(ip) if ip else None
        e["score"] = pretest_score(
            country=e.get("country"), max_source_weight=e["max_weight"],
            source_count=len(e["sources"]), last_seen=e["last_seen"],
            now=now, security=e["security"], protocol=e["protocol"])
    ranked = sorted(testable.items(), key=lambda kv: -kv[1]["score"])
    stage_times["geo_score"] = round(time.monotonic() - t0, 2)

    # ── 4. Health-test top candidates + previous healthy (retest) ─────
    t0 = time.monotonic()
    prev_healthy = [fp for fp, e in ranked
                    if e.get("last_test_ok")
                    and now - (e.get("last_test_at") or 0)
                    < HEALTHY_FRESH_SEC * 2]
    candidate_fps: list[str] = []
    for fp in prev_healthy[:200] + [fp for fp, _ in ranked]:
        if fp not in candidate_fps:
            candidate_fps.append(fp)
        if len(candidate_fps) >= max_candidates:
            break
    candidates = [parsed_pool[fp] for fp in candidate_fps]
    candidates = [c for c in candidates if c is not None]
    results, fatal = test_configs(xray_bin, candidates)
    passed = 0
    for cfg in candidates:
        res = results.get(cfg.fingerprint,
                          {"ok": False, "latency_ms": None,
                           "error": "no-result"})
        entry = pool[cfg.fingerprint]
        entry["last_test_at"] = now
        entry["last_test_ok"] = bool(res["ok"])
        entry["latency_ms"] = res["latency_ms"]
        entry["last_test_error"] = res["error"]
        if res["ok"]:
            passed += 1
            entry["score"] = final_score(entry["score"], res["latency_ms"])
    stage_times["health_test"] = round(time.monotonic() - t0, 2)

    healthy = [e for e in pool.values()
               if e.get("last_test_ok")
               and now - (e.get("last_test_at") or 0) < HEALTHY_FRESH_SEC]
    healthy.sort(key=lambda e: -e["score"])

    health = {
        "updated_at": datetime.datetime.now(
            datetime.timezone.utc).isoformat(),
        "sources": sorted(source_report, key=lambda s: -s["configs"]),
        "total_parsed": total_parsed,
        "unique_in_pool": len(pool),
        "testable_in_pool": len(testable),
        "untestable_excluded": untestable_count,
        "tested": len(candidates),
        "passed": passed,
        "pass_rate": round(passed / len(candidates), 3) if candidates else 0,
        "healthy_published": len(healthy),
        "test_fatal_error": fatal,
        "stage_times_sec": stage_times,
        "elapsed_sec": round(time.monotonic() - started, 2),
    }

    # ── 5. Never-empty guard ──────────────────────────────────────────
    prev_sub = os.path.join(out_dir, "sub.txt")
    if (fatal or len(healthy) < MIN_HEALTHY) and os.path.isfile(prev_sub) \
            and os.path.getsize(prev_sub) > 0:
        health["kept_previous_output"] = True
        health["error"] = fatal or \
            f"only {len(healthy)} healthy (< {MIN_HEALTHY}); kept previous"
        save_json(os.path.join(out_dir, "health.json"), health)
        state["updated_at"] = now
        save_json(state_path, state)
        print(f"WARNING: {health['error']}", file=sys.stderr)
        return health
    health["kept_previous_output"] = False
    if fatal:
        health["error"] = fatal

    index = {
        "updated_at": health["updated_at"],
        "healthy": len(healthy),
        "tested": len(candidates),
        "passed": passed,
    }
    export_all(out_dir, healthy, index)
    save_json(os.path.join(out_dir, "health.json"), health)
    state["updated_at"] = now
    save_json(state_path, state)
    print(f"parsed={total_parsed} pool={len(pool)} tested={len(candidates)} "
          f"passed={passed} healthy={len(healthy)} "
          f"elapsed={health['elapsed_sec']}s")
    return health


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="ProxyAggregator")
    parser.add_argument("--out", default=".")
    parser.add_argument("--sources", default="sources.txt")
    parser.add_argument("--xray", default=os.environ.get(
        "XRAY_BIN", ".cache/xray"))
    parser.add_argument("--max-candidates", type=int, default=MAX_CANDIDATES)
    args = parser.parse_args(argv)
    health = run(args.out, args.sources, args.xray, args.max_candidates)
    if health.get("test_fatal_error") and not health.get("kept_previous_output"):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
