"""Export healthy configs to subscription files, by protocol and country."""
from __future__ import annotations

import base64
import json
import os
import shutil

from .parse import REMARK, rewrite_remark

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
    index["subscription"] = f"{RAW_BASE}/sub.txt"
    _write(os.path.join(out_dir, "index.json"),
           json.dumps(index, indent=2, ensure_ascii=False) + "\n")
