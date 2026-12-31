"""Export healthy configs to subscription files, by protocol and country."""
from __future__ import annotations

import base64
import json
import os
import shutil

from .convert import to_clash_yaml, to_singbox_json
from .parse import REMARK, parse_config, rewrite_remark

REPO_URL = "https://github.com/GozargahAzadi/ProxyAggregator"
RAW_BASE = "https://raw.githubusercontent.com/GozargahAzadi/ProxyAggregator/main"

HIDDIFY_HEADER = (
    f"#profile-title: {REMARK}\n"
    "#profile-update-interval: 1\n"
    "#subscription-userinfo: upload=0; download=0; total=0; expire=0\n"
    f"#support-url: {REPO_URL}\n"
    f"#profile-web-page-url: {REPO_URL}\n"
)


def _write(path: str, content: str) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)


def _flag(cc: str) -> str:
    if len(cc) != 2 or not cc.isalpha():
        return "🌍"
    return "".join(chr(0x1F1E6 + ord(c) - ord("A")) for c in cc.upper())


def remark_for(entry: dict) -> str:
    """Remark with server location, e.g. 'GozargahAzadi 🇩🇪 DE'."""
    cc = (entry.get("country") or "").upper()
    if not cc or cc == "ZZ":
        return REMARK
    return f"{REMARK} {_flag(cc)} {cc}"


def _links(entries: list[dict]) -> list[str]:
    return [rewrite_remark(e["link"], e["protocol"], remark_for(e))
            for e in entries]


def _write_pair(out_dir: str, rel_base: str, entries: list[dict],
                header: bool = False) -> None:
    links = _links(entries)
    _write(os.path.join(out_dir, rel_base + ".txt"),
           "\n".join(links) + ("\n" if links else ""))
    body = (HIDDIFY_HEADER if header else "") + "\n".join(links)
    _write(os.path.join(out_dir, rel_base + "_base64.txt"),
           base64.b64encode(body.encode()).decode() + "\n")


def _named(entries: list[dict]) -> list[tuple[str, dict]]:
    return [(f"{remark_for(e)} #{i + 1}", e)
            for i, e in enumerate(entries)]


def _is_secure(entry: dict) -> bool:
    if entry.get("security") not in ("tls", "reality"):
        return False
    cfg = parse_config(entry["link"])
    if not cfg:
        return False
    return str(cfg.params.get("allowInsecure", "")).lower() not in (
        "1", "true", "yes")


def export_all(out_dir: str, healthy: list[dict], index: dict) -> None:
    """healthy: state entries sorted best-first, all health-tested OK."""
    # Main subscription: best ~300, base64 with Hiddify header.
    best = healthy[:300]
    body = HIDDIFY_HEADER + "\n".join(_links(best))
    _write(os.path.join(out_dir, "sub.txt"),
           base64.b64encode(body.encode()).decode() + "\n")
    _write(os.path.join(out_dir, "best.txt"),
           "\n".join(_links(healthy[:100])) + "\n")
    _write_pair(out_dir, "all", healthy, header=True)
    # verified/ = every healthy config, all formats.
    _write_pair(out_dir, "verified/configs", healthy, header=True)
    _write(os.path.join(out_dir, "verified", "clash.yaml"),
           to_clash_yaml(_named(healthy)))
    _write(os.path.join(out_dir, "verified", "singbox.json"),
           to_singbox_json(_named(healthy)))
    _write(os.path.join(out_dir, "clash.yaml"),
           to_clash_yaml(_named(best)))
    _write(os.path.join(out_dir, "singbox.json"),
           to_singbox_json(_named(best)))
    # Tiers: fast (measured latency) and secure (TLS/Reality, cert checked).
    fast = [e for e in healthy
            if e.get("latency_ms") is not None and e["latency_ms"] < 800]
    secure = [e for e in healthy if _is_secure(e)]
    _write_pair(out_dir, "fast/configs", fast, header=True)
    _write_pair(out_dir, "secure/configs", secure, header=True)

    # By protocol (+ reality as its own bucket).
    protocols: dict[str, list[dict]] = {}
    for e in healthy:
        protocols.setdefault(e["protocol"], []).append(e)
        if e.get("security") == "reality":
            protocols.setdefault("reality", []).append(e)
    for proto in ("vless", "vmess", "trojan", "shadowsocks", "socks",
                  "reality", "hysteria2"):  # hysteria2: legacy path, empty
        # (untestable via Xray -> never published, see README)
        _write_pair(out_dir, f"protocols/{proto}", protocols.get(proto, []))

    # By country; clear stale country files first.
    countries_dir = os.path.join(out_dir, "countries")
    if os.path.isdir(countries_dir):
        shutil.rmtree(countries_dir)
    countries: dict[str, list[dict]] = {}
    for e in healthy:
        countries.setdefault(e.get("country") or "ZZ", []).append(e)
    for cc, entries in sorted(countries.items()):
        _write_pair(out_dir, f"countries/{cc}", entries)
    _write(os.path.join(countries_dir, "index.json"),
           json.dumps({cc: {"count": len(v),
                            "txt": f"{RAW_BASE}/countries/{cc}.txt",
                            "base64": f"{RAW_BASE}/countries/{cc}_base64.txt"}
                       for cc, v in sorted(countries.items())},
                      indent=2) + "\n")

    # Legacy paths from the old repo, so old subscription links keep working.
    _write_pair(out_dir, "all/configs", healthy, header=True)
    # all/configs.txt + all/configs_base64.txt written above via _write_pair
    # (rel_base "all/configs"); also top100.txt.
    _write(os.path.join(out_dir, "top100.txt"),
           "\n".join(_links(healthy[:100])) + "\n")
    index = dict(index)
    index["protocols"] = {k: len(v) for k, v in sorted(protocols.items())}
    index["countries"] = {k: len(v) for k, v in sorted(
        countries.items(), key=lambda kv: -len(kv[1]))}
    index["tiers"] = {"verified": len(healthy), "fast": len(fast),
                      "secure": len(secure),
                      "best": min(100, len(healthy))}
    index["subscription"] = f"{RAW_BASE}/sub.txt"
    index["files"] = {
        name: f"{RAW_BASE}/{name}" for name in (
            "sub.txt", "best.txt", "all.txt", "all_base64.txt",
            "clash.yaml", "singbox.json", "verified/configs.txt",
            "verified/configs_base64.txt", "verified/clash.yaml",
            "verified/singbox.json", "fast/configs_base64.txt",
            "secure/configs_base64.txt", "top100.txt",
            "countries/index.json", "health.json")}
    index["mirror_jsdelivr"] = (
        "https://cdn.jsdelivr.net/gh/GozargahAzadi/ProxyAggregator@main")
    _write(os.path.join(out_dir, "index.json"),
           json.dumps(index, indent=2, ensure_ascii=False) + "\n")
