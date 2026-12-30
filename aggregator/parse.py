"""Parsing, fingerprinting and remark rewriting for proxy config links.

Stdlib only. Supported: vless, vmess, trojan, shadowsocks (ss),
hysteria2 (hy2), tuic, socks/socks5.
"""
from __future__ import annotations

import base64
import hashlib
import json
import re
import urllib.parse
from dataclasses import dataclass, field

REMARK = "GozargahAzadi"

SCHEME_MAP = {
    "vless": "vless",
    "vmess": "vmess",
    "trojan": "trojan",
    "ss": "shadowsocks",
    "shadowsocks": "shadowsocks",
    "hysteria2": "hysteria2",
    "hy2": "hysteria2",
    "hysteria": "hysteria2",
    "hy": "hysteria2",
    "tuic": "tuic",
    "socks": "socks",
    "socks5": "socks",
}

# Protocols we can really test through Xray-core.
TESTABLE = {"vless", "vmess", "trojan", "shadowsocks", "socks"}

_DUMMY = ("example.com", "your-server", "replace me", "this is a dummy",
          "app not supported", "invalid config", "127.0.0.1", "localhost")
_UUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")


@dataclass
class Config:
    link: str                      # original link (remark not yet rewritten)
    protocol: str                  # canonical protocol name
    host: str
    port: int
    fingerprint: str
    params: dict = field(default_factory=dict)   # connection params (for Xray)
    security: str = "none"         # reality | tls | none
    transport: str = "tcp"

    @property
    def testable(self) -> bool:
        return self.protocol in TESTABLE and not self.params.get("plugin")


def _b64decode_loose(text: str) -> bytes:
    text = text.strip().replace("-", "+").replace("_", "/")
    text += "=" * (-len(text) % 4)
    return base64.b64decode(text, validate=False)


def _fingerprint(protocol: str, host: str, port: int, params: dict) -> str:
    canon = {k: params[k] for k in sorted(params)
             if k not in ("remark", "ps") and params[k] not in ("", None)}
    raw = f"{protocol}|{host.lower()}|{port}|" + json.dumps(
        canon, sort_keys=True, ensure_ascii=True, default=str)
    return hashlib.sha256(raw.encode()).hexdigest()[:20]


def _valid_host_port(host: str, port) -> bool:
    if not host or len(host) > 253 or " " in host:
        return False
    low = host.lower()
    if any(d in low for d in _DUMMY):
        return False
    try:
        port = int(port)
    except (TypeError, ValueError):
        return False
    return 1 <= port <= 65535


def _query(parsed) -> dict:
    return {k: v[0] for k, v in urllib.parse.parse_qs(parsed.query).items()}


def _split_userinfo(parsed):
    """Return (userinfo, host, port) handling IPv6 brackets."""
    netloc = parsed.netloc
    userinfo = ""
    if "@" in netloc:
        userinfo, netloc = netloc.rsplit("@", 1)
    host, port = netloc, None
    if netloc.startswith("["):
        end = netloc.find("]")
        host = netloc[1:end]
        rest = netloc[end + 1:]
        if rest.startswith(":"):
            port = rest[1:]
    elif ":" in netloc:
        host, port = netloc.rsplit(":", 1)
    return urllib.parse.unquote(userinfo), host, port


def parse_config(link: str) -> Config | None:
    link = link.strip().strip('"').strip("'")
    if "://" not in link or len(link) < 12:
        return None
    scheme = link.split("://", 1)[0].lower()
    protocol = SCHEME_MAP.get(scheme)
    if not protocol:
        return None
    low = urllib.parse.unquote(link).lower()
    if any(d in low for d in _DUMMY[:6]):
        return None
    try:
        if protocol == "vmess":
            return _parse_vmess(link)
        if protocol == "shadowsocks":
            return _parse_ss(link)
        return _parse_uri_style(link, protocol)
    except Exception:
        return None


def _parse_uri_style(link: str, protocol: str) -> Config | None:
    parsed = urllib.parse.urlparse(link)
    userinfo, host, port = _split_userinfo(parsed)
    q = _query(parsed)
    if not _valid_host_port(host, port):
        return None
    port = int(port)
    params: dict = {}
    security = (q.get("security") or "none").lower()
    transport = (q.get("type") or "tcp").lower()

    if protocol == "vless":
        if not _UUID_RE.match(userinfo):
            return None
        params = {"uuid": userinfo.lower(), "flow": q.get("flow", ""),
                  "encryption": q.get("encryption", "none"),
                  "security": security, "type": transport,
                  "path": q.get("path", ""), "host": q.get("host", ""),
                  "sni": q.get("sni", ""), "alpn": q.get("alpn", ""),
                  "fp": q.get("fp", ""), "pbk": q.get("pbk", ""),
                  "sid": q.get("sid", ""), "spx": q.get("spx", ""),
                  "serviceName": q.get("serviceName", ""),
                  "headerType": q.get("headerType", ""),
                  "mode": q.get("mode", ""), "extra": q.get("extra", ""),
                  "allowInsecure": q.get("allowInsecure", q.get("insecure", ""))}
        if security == "reality" and not params["pbk"]:
            return None
    elif protocol == "trojan":
        if not userinfo:
            return None
        if security == "none":
            security = "tls"  # trojan is TLS by definition
        params = {"password": userinfo, "security": security,
                  "type": transport, "path": q.get("path", ""),
                  "host": q.get("host", ""), "sni": q.get("sni", ""),
                  "alpn": q.get("alpn", ""), "fp": q.get("fp", ""),
                  "pbk": q.get("pbk", ""), "sid": q.get("sid", ""),
                  "serviceName": q.get("serviceName", ""),
                  "headerType": q.get("headerType", ""),
                  "allowInsecure": q.get("allowInsecure", q.get("insecure", ""))}
    elif protocol in ("hysteria2", "tuic"):
        if not userinfo:
            return None
        params = {"auth": userinfo, "sni": q.get("sni", ""),
                  "insecure": q.get("insecure", ""), "alpn": q.get("alpn", ""),
                  "obfs": q.get("obfs", ""),
                  "obfs-password": q.get("obfs-password", ""),
                  "congestion_control": q.get("congestion_control", ""),
                  "udp_relay_mode": q.get("udp_relay_mode", "")}
        security = "tls"
    elif protocol == "socks":
        user, _, pw = userinfo.partition(":")
        params = {"user": user, "pass": pw}
        security, transport = "none", "tcp"
    else:
        return None

    return Config(link=link, protocol=protocol, host=host.lower(), port=port,
                  fingerprint=_fingerprint(protocol, host, port, params),
                  params=params, security=security, transport=transport)


def _parse_vmess(link: str) -> Config | None:
    payload = link.split("://", 1)[1].split("#", 1)[0].split("?", 1)[0]
    data = json.loads(_b64decode_loose(payload).decode("utf-8", "replace"))
    host, port = str(data.get("add", "")), data.get("port")
    uuid = str(data.get("id", ""))
    if not _valid_host_port(host, port) or not _UUID_RE.match(uuid):
        return None
    params = {
        "uuid": uuid.lower(), "aid": str(data.get("aid", "0")),
        "scy": str(data.get("scy", "auto")), "net": str(data.get("net", "tcp")),
        "type": str(data.get("type", "none")), "host": str(data.get("host", "")),
        "path": str(data.get("path", "")), "tls": str(data.get("tls", "")),
        "sni": str(data.get("sni", "")), "alpn": str(data.get("alpn", "")),
        "fp": str(data.get("fp", "")),
    }
    security = "tls" if params["tls"] in ("tls", "xtls") else "none"
    return Config(link=link, protocol="vmess", host=host.lower(),
                  port=int(port),
                  fingerprint=_fingerprint("vmess", host, int(port), params),
                  params=params, security=security,
                  transport=params["net"].lower())


def _parse_ss(link: str) -> Config | None:
    body = link.split("://", 1)[1]
    body_no_frag = body.split("#", 1)[0]
    method = password = host = port = plugin = ""
    if "@" in body_no_frag:
        # SIP002: ss://userinfo@host:port/?plugin=...
        parsed = urllib.parse.urlparse(link)
        userinfo, host, port = _split_userinfo(parsed)
        plugin = _query(parsed).get("plugin", "")
        if ":" in userinfo:
            method, password = userinfo.split(":", 1)
        else:
            decoded = _b64decode_loose(userinfo).decode("utf-8", "replace")
            if ":" not in decoded:
                return None
            method, password = decoded.split(":", 1)
    else:
        # Legacy: ss://base64(method:password@host:port)
        decoded = _b64decode_loose(body_no_frag.split("?", 1)[0]).decode(
            "utf-8", "replace")
        if "@" not in decoded:
            return None
        creds, hostport = decoded.rsplit("@", 1)
        if ":" not in creds or ":" not in hostport:
            return None
        method, password = creds.split(":", 1)
        host, port = hostport.rsplit(":", 1)
        host = host.strip("[]")
    if not method or not password or not _valid_host_port(host, port):
        return None
    params = {"method": method.lower(), "password": password,
              "plugin": plugin}
    return Config(link=link, protocol="shadowsocks", host=host.lower(),
                  port=int(port),
                  fingerprint=_fingerprint("shadowsocks", host, int(port),
                                           params),
                  params=params, security="none", transport="tcp")


def rewrite_remark(link: str, protocol: str, remark: str = REMARK) -> str:
    """Set the remark to exactly `remark` without touching connection params."""
    if protocol == "vmess":
        payload = link.split("://", 1)[1].split("#", 1)[0].split("?", 1)[0]
        data = json.loads(_b64decode_loose(payload).decode("utf-8", "replace"))
        data["ps"] = remark
        encoded = base64.b64encode(
            json.dumps(data, ensure_ascii=False,
                       separators=(",", ":")).encode()).decode()
        return f"vmess://{encoded}"
    base = link.split("#", 1)[0]
    return f"{base}#{urllib.parse.quote(remark)}"


def extract_links(text: str, max_links: int = 20000) -> list[str]:
    """Extract config links from plain or (nested) base64 subscription text."""
    links: list[str] = []
    seen_blobs = 0
    queue = [text]
    while queue and len(links) < max_links and seen_blobs < 4:
        blob = queue.pop(0)
        seen_blobs += 1
        found = re.findall(
            r"(?:vless|vmess|trojan|ss|shadowsocks|hysteria2|hy2|hysteria|"
            r"tuic|socks5|socks)://[^\s\"'<>\]]+", blob)
        if found:
            links.extend(found)
            continue
        # No links: maybe the whole blob is base64.
        stripped = re.sub(r"\s+", "", blob)
        if len(stripped) > 40 and re.fullmatch(r"[A-Za-z0-9+/=_-]+", stripped):
            try:
                decoded = _b64decode_loose(stripped).decode("utf-8", "replace")
            except Exception:
                continue
            if "://" in decoded or re.fullmatch(
                    r"[A-Za-z0-9+/=_\s-]+", decoded.strip()):
                queue.append(decoded)
    # Trim trailing punctuation that is never part of a link.
    return [l.rstrip(".,;)") for l in links[:max_links]]
