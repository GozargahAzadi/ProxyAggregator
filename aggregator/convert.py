"""Convert healthy entries to Clash (mihomo) YAML and sing-box JSON.

Stdlib only; YAML is emitted by hand with JSON-quoted scalars.
Entries that cannot be expressed are skipped (and counted by caller
via the returned lists' lengths).
"""
from __future__ import annotations

import json

from .parse import parse_config


def _truthy(v) -> bool:
    return str(v).lower() in ("1", "true", "yes")


def _clash_proxy(name: str, cfg) -> dict | None:
    p = cfg.params
    base = {"name": name, "server": cfg.host, "port": cfg.port, "udp": True}
    transport = cfg.transport or "tcp"
    if cfg.protocol == "vless":
        base.update(type="vless", uuid=p["uuid"])
        if p.get("flow"):
            base["flow"] = p["flow"]
    elif cfg.protocol == "vmess":
        base.update(type="vmess", uuid=p["uuid"],
                    alterId=int(p.get("aid") or 0),
                    cipher=p.get("scy") or "auto")
    elif cfg.protocol == "trojan":
        base.update(type="trojan", password=p["password"])
    elif cfg.protocol == "shadowsocks":
        if p.get("plugin"):
            return None
        base.update(type="ss", cipher=p["method"], password=p["password"])
        return base
    elif cfg.protocol == "socks":
        base.update(type="socks5")
        if p.get("user"):
            base["username"] = p["user"]
            base["password"] = p.get("pass", "")
        return base
    else:
        return None

    sni = p.get("sni") or p.get("host") or ""
    if cfg.security in ("tls", "reality"):
        base["tls"] = True
        if sni:
            base["servername"] = sni
        if p.get("fp"):
            base["client-fingerprint"] = p["fp"]
        if _truthy(p.get("allowInsecure")):
            base["skip-cert-verify"] = True
        if p.get("alpn"):
            base["alpn"] = [a for a in p["alpn"].split(",") if a]
    if cfg.security == "reality":
        if not p.get("pbk"):
            return None
        base["reality-opts"] = {"public-key": p["pbk"],
                                "short-id": p.get("sid", "")}
    if transport == "ws":
        base["network"] = "ws"
        opts = {"path": p.get("path") or "/"}
        if p.get("host"):
            opts["headers"] = {"Host": p["host"]}
        base["ws-opts"] = opts
    elif transport == "grpc":
        base["network"] = "grpc"
        base["grpc-opts"] = {
            "grpc-service-name": p.get("serviceName") or p.get("path", "")}
    elif transport in ("tcp", "raw", "none", ""):
        pass
    else:
        return None  # xhttp/h2 etc. not expressed here
    return base


def _yaml_scalar(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    return json.dumps(str(v), ensure_ascii=False)


def _yaml_lines(obj, indent: int) -> list[str]:
    pad = "  " * indent
    lines = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(v, (dict, list)) and v:
                lines.append(f"{pad}{k}:")
                lines.extend(_yaml_lines(v, indent + 1))
            elif isinstance(v, list):
                lines.append(f"{pad}{k}: []")
            else:
                lines.append(f"{pad}{k}: {_yaml_scalar(v)}")
    elif isinstance(obj, list):
        for item in obj:
            if isinstance(item, dict):
                sub = _yaml_lines(item, indent + 1)
                lines.append(f"{pad}- " + sub[0].strip())
                lines.extend(sub[1:])
            else:
                lines.append(f"{pad}- {_yaml_scalar(item)}")
    return lines


def to_clash_yaml(named_entries: list[tuple[str, dict]]) -> str:
    proxies, names = [], []
    for name, entry in named_entries:
        cfg = parse_config(entry["link"])
        if not cfg:
            continue
        proxy = _clash_proxy(name, cfg)
        if proxy:
            proxies.append(proxy)
            names.append(name)
    doc = {
        "mixed-port": 7890,
        "allow-lan": False,
        "mode": "rule",
        "log-level": "info",
        "proxies": proxies,
        "proxy-groups": [
            {"name": "GozargahAzadi", "type": "url-test",
             "url": "http://www.gstatic.com/generate_204",
             "interval": 300, "proxies": names},
            {"name": "PROXY", "type": "select",
             "proxies": ["GozargahAzadi"] + names},
        ],
        "rules": ["MATCH,PROXY"],
    }
    return "\n".join(_yaml_lines(doc, 0)) + "\n"


def _singbox_outbound(name: str, cfg) -> dict | None:
    p = cfg.params
    base = {"tag": name, "server": cfg.host, "server_port": cfg.port}
    transport = cfg.transport or "tcp"
    if cfg.protocol == "vless":
        base.update(type="vless", uuid=p["uuid"])
        if p.get("flow"):
            base["flow"] = p["flow"]
    elif cfg.protocol == "vmess":
        base.update(type="vmess", uuid=p["uuid"],
                    security=p.get("scy") or "auto",
                    alter_id=int(p.get("aid") or 0))
    elif cfg.protocol == "trojan":
        base.update(type="trojan", password=p["password"])
    elif cfg.protocol == "shadowsocks":
        if p.get("plugin"):
            return None
        base.update(type="shadowsocks", method=p["method"],
                    password=p["password"])
        return base
    elif cfg.protocol == "socks":
        base.update(type="socks", version="5")
        if p.get("user"):
            base["username"] = p["user"]
            base["password"] = p.get("pass", "")
        return base
    else:
        return None

    if cfg.security in ("tls", "reality"):
        tls = {"enabled": True,
               "server_name": p.get("sni") or p.get("host") or cfg.host,
               "insecure": _truthy(p.get("allowInsecure"))}
        if p.get("alpn"):
            tls["alpn"] = [a for a in p["alpn"].split(",") if a]
        if p.get("fp"):
            tls["utls"] = {"enabled": True, "fingerprint": p["fp"]}
        if cfg.security == "reality":
            if not p.get("pbk"):
                return None
            tls["reality"] = {"enabled": True, "public_key": p["pbk"],
                              "short_id": p.get("sid", "")}
        base["tls"] = tls
    if transport == "ws":
        tr = {"type": "ws", "path": p.get("path") or "/"}
        if p.get("host"):
            tr["headers"] = {"Host": p["host"]}
        base["transport"] = tr
    elif transport == "grpc":
        base["transport"] = {
            "type": "grpc",
            "service_name": p.get("serviceName") or p.get("path", "")}
    elif transport in ("tcp", "raw", "none", ""):
        pass
    else:
        return None
    return base


def to_singbox_json(named_entries: list[tuple[str, dict]]) -> str:
    outbounds, names = [], []
    for name, entry in named_entries:
        cfg = parse_config(entry["link"])
        if not cfg:
            continue
        ob = _singbox_outbound(name, cfg)
        if ob:
            outbounds.append(ob)
            names.append(name)
    doc = {
        "log": {"level": "info"},
        "inbounds": [{"type": "mixed", "tag": "mixed-in",
                      "listen": "127.0.0.1", "listen_port": 2080}],
        "outbounds": [
            {"type": "selector", "tag": "PROXY",
             "outbounds": ["auto"] + names, "default": "auto"},
            {"type": "urltest", "tag": "auto", "outbounds": names,
             "url": "http://www.gstatic.com/generate_204",
             "interval": "5m"},
            *outbounds,
            {"type": "direct", "tag": "direct"},
        ],
        "route": {"final": "PROXY"},
    }
    return json.dumps(doc, ensure_ascii=False, indent=2) + "\n"
