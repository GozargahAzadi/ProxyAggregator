"""Real through-proxy health testing, batched through Xray-core.

One Xray process serves a batch of configs (one SOCKS inbound + one
outbound per config, routed by inbound tag), so testing ~550 configs
costs ~14 short-lived processes instead of 550. Single round, tight
timeouts, overall time budget. Failures are always reported, never
silently swallowed.
"""
from __future__ import annotations

import json
import os
import socket
import struct
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from .parse import Config

TEST_HOST = os.environ.get("AGG_TEST_HOST", "cp.cloudflare.com")
TEST_PORT = int(os.environ.get("AGG_TEST_PORT", "80"))
TEST_PATH = os.environ.get("AGG_TEST_PATH", "/generate_204")
_SS_METHODS = {"aes-128-gcm", "aes-256-gcm", "chacha20-poly1305",
               "xchacha20-poly1305", "2022-blake3-aes-128-gcm",
               "2022-blake3-aes-256-gcm", "2022-blake3-chacha20-poly1305",
               "none", "plain"}


def _stream(p: dict, transport: str, security: str, host: str) -> dict:
    net = {"raw": "tcp", "h2": "http", "splithttp": "xhttp"}.get(
        transport, transport or "tcp")
    if net not in ("tcp", "ws", "grpc", "httpupgrade", "xhttp", "http",
                   "kcp", "quic"):
        net = "tcp"
    stream: dict = {"network": net}
    path = p.get("path") or "/"
    host_hdr = p.get("host") or ""
    if net == "ws":
        stream["wsSettings"] = {"path": path,
                                "headers": {"Host": host_hdr} if host_hdr else {}}
    elif net == "httpupgrade":
        stream["httpupgradeSettings"] = {
            "path": path, "host": host_hdr or host}
    elif net == "xhttp":
        xh = {"path": path, "host": host_hdr or host,
              "mode": p.get("mode") or "auto"}
        if p.get("extra"):
            try:
                xh["extra"] = json.loads(p["extra"])
            except Exception:
                pass
        stream["xhttpSettings"] = xh
    elif net == "grpc":
        stream["grpcSettings"] = {
            "serviceName": p.get("serviceName") or p.get("path", "").strip("/"),
            "authority": host_hdr}
    elif net == "http":
        stream["httpSettings"] = {"path": path,
                                  "host": [host_hdr] if host_hdr else [host]}
    elif net == "kcp":
        stream["kcpSettings"] = {"header": {"type": p.get("headerType")
                                            or p.get("type") or "none"}}
    elif net == "tcp" and (p.get("headerType") == "http"):
        stream["tcpSettings"] = {"header": {
            "type": "http",
            "request": {"path": [path],
                        "headers": {"Host": [host_hdr] if host_hdr else [host]}}}}
    if security == "tls":
        tls = {"serverName": p.get("sni") or host_hdr or host,
               "allowInsecure": str(p.get("allowInsecure", "")).lower()
               in ("1", "true")}
        if p.get("fp"):
            tls["fingerprint"] = p["fp"]
        if p.get("alpn"):
            tls["alpn"] = [a.strip() for a in p["alpn"].split(",") if a.strip()]
        stream["security"] = "tls"
        stream["tlsSettings"] = tls
    elif security == "reality":
        stream["security"] = "reality"
        stream["realitySettings"] = {
            "serverName": p.get("sni") or host,
            "publicKey": p.get("pbk", ""),
            "shortId": p.get("sid", ""),
            "spiderX": p.get("spx", ""),
            "fingerprint": p.get("fp") or "chrome",
        }
    return stream


def build_outbound(cfg: Config, tag: str) -> dict | None:
    """Xray outbound for a config, or None if not testable via Xray."""
    p = cfg.params
    if cfg.protocol == "vless":
        flow = p.get("flow", "")
        if cfg.transport not in ("tcp", "raw", "") or \
                cfg.security not in ("tls", "reality"):
            flow = ""
        return {"protocol": "vless", "tag": tag,
                "settings": {"vnext": [{"address": cfg.host, "port": cfg.port,
                                        "users": [{"id": p["uuid"],
                                                   "flow": flow,
                                                   "encryption": p.get(
                                                       "encryption",
                                                       "none") or "none"}]}]},
                "streamSettings": _stream(p, cfg.transport, cfg.security,
                                          cfg.host)}
    if cfg.protocol == "vmess":
        try:
            aid = int(p.get("aid") or 0)
        except ValueError:
            aid = 0
        vp = dict(p)
        vp["serviceName"] = p.get("path", "")
        return {"protocol": "vmess", "tag": tag,
                "settings": {"vnext": [{"address": cfg.host, "port": cfg.port,
                                        "users": [{"id": p["uuid"],
                                                   "alterId": aid,
                                                   "security": p.get(
                                                       "scy") or "auto"}]}]},
                "streamSettings": _stream(vp, cfg.transport, cfg.security,
                                          cfg.host)}
    if cfg.protocol == "trojan":
        return {"protocol": "trojan", "tag": tag,
                "settings": {"servers": [{"address": cfg.host,
                                          "port": cfg.port,
                                          "password": p["password"]}]},
                "streamSettings": _stream(p, cfg.transport, cfg.security,
                                          cfg.host)}
    if cfg.protocol == "shadowsocks":
        method = p["method"].lower()
        if method not in _SS_METHODS or p.get("plugin"):
            return None
        return {"protocol": "shadowsocks", "tag": tag,
                "settings": {"servers": [{"address": cfg.host,
                                          "port": cfg.port,
                                          "method": "none" if method == "plain"
                                          else method,
                                          "password": p["password"]}]}} 
    if cfg.protocol == "socks":
        server = {"address": cfg.host, "port": cfg.port}
        if p.get("user"):
            server["users"] = [{"user": p["user"], "pass": p.get("pass", "")}]
        return {"protocol": "socks", "tag": tag,
                "settings": {"servers": [server]}}
    return None  # hysteria2 / tuic: QUIC, Xray cannot test them


def _free_ports(n: int) -> list[int]:
    socks, ports = [], []
    try:
        for _ in range(n):
            s = socket.socket()
            s.bind(("127.0.0.1", 0))
            ports.append(s.getsockname()[1])
            socks.append(s)
    finally:
        for s in socks:
            s.close()
    return ports


def _http_through_socks5(port: int, timeout: float) -> tuple[bool, str]:
    """Plain-HTTP GET through the local SOCKS5 inbound. (ok, error)"""
    deadline = time.monotonic() + timeout
    try:
        with socket.create_connection(("127.0.0.1", port),
                                      timeout=timeout) as sock:
            sock.settimeout(max(0.1, deadline - time.monotonic()))
            sock.sendall(b"\x05\x01\x00")
            resp = sock.recv(2)
            if len(resp) < 2 or resp[1] != 0x00:
                return False, "socks-handshake"
            host_b = TEST_HOST.encode()
            sock.sendall(b"\x05\x01\x00\x03" + bytes([len(host_b)]) + host_b
                         + struct.pack(">H", TEST_PORT))
            reply = sock.recv(4)
            if len(reply) < 4 or reply[1] != 0x00:
                return False, f"socks-connect-{reply[1] if len(reply) > 1 else '?'}"
            atyp = reply[3]
            if atyp == 0x01:
                sock.recv(4)
            elif atyp == 0x03:
                sock.recv(sock.recv(1)[0])
            elif atyp == 0x04:
                sock.recv(16)
            sock.recv(2)  # bound port
            sock.settimeout(max(0.1, deadline - time.monotonic()))
            sock.sendall(f"GET {TEST_PATH} HTTP/1.1\r\nHost: {TEST_HOST}\r\n"
                         f"User-Agent: ProxyAggregator-Test/2.0\r\n"
                         f"Connection: close\r\n\r\n".encode())
            buf = b""
            while b"\r\n" not in buf and len(buf) < 4096:
                chunk = sock.recv(1024)
                if not chunk:
                    break
                buf += chunk
            if not buf:
                return False, "no-response"
            status = buf.split(b" ", 2)[1:2]
            code = int(status[0]) if status and status[0].isdigit() else 0
            return (200 <= code < 400), ("" if 200 <= code < 400
                                         else f"http-{code}")
    except Exception as exc:
        return False, f"{type(exc).__name__}"


def _test_batch_once(xray_bin: str, batch: list[Config],
                per_config_timeout: float) -> dict[str, dict]:
    """Test one batch in a single Xray process. fp -> result dict."""
    results: dict[str, dict] = {}
    entries = []  # (cfg, inbound_port)
    ports = _free_ports(len(batch))
    inbounds, outbounds, rules = [], [], []
    for i, cfg in enumerate(batch):
        outbound = build_outbound(cfg, f"out-{i}")
        if outbound is None:
            results[cfg.fingerprint] = {"ok": False, "latency_ms": None,
                                        "error": "untestable-xray"}
            continue
        inbounds.append({"listen": "127.0.0.1", "port": ports[i],
                         "protocol": "socks", "tag": f"in-{i}",
                         "settings": {"auth": "noauth", "udp": False}})
        outbounds.append(outbound)
        rules.append({"type": "field", "inboundTag": [f"in-{i}"],
                      "outboundTag": f"out-{i}"})
        entries.append((cfg, ports[i]))
    if not entries:
        return results
    config = {"log": {"loglevel": "error"}, "inbounds": inbounds,
              "outbounds": outbounds,
              "routing": {"domainStrategy": "AsIs", "rules": rules}}
    fd, path = tempfile.mkstemp(suffix=".json", prefix="xray-batch-")
    proc = None
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(config, f)
        err_file = tempfile.TemporaryFile(mode="w+")
        proc = subprocess.Popen([xray_bin, "run", "-c", path],
                                stdout=err_file,
                                stderr=err_file, text=True)
        # Wait until inbounds accept connections (or process dies).
        deadline = time.monotonic() + 5
        ready = False
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                break
            try:
                with socket.create_connection(
                        ("127.0.0.1", entries[0][1]), timeout=0.3):
                    ready = True
                    break
            except OSError:
                time.sleep(0.05)
        if not ready:
            err = ""
            if proc.poll() is not None:
                err_file.seek(0)
                err = (err_file.read() or "")[-300:]
            for cfg, _ in entries:
                results[cfg.fingerprint] = {
                    "ok": False, "latency_ms": None,
                    "error": f"xray-start-failed: {err.strip()}"}
            return results

        def _one(cfg_port):
            cfg, port = cfg_port
            t0 = time.monotonic()
            ok, err = _http_through_socks5(port, per_config_timeout)
            return cfg.fingerprint, {
                "ok": ok,
                "latency_ms": round((time.monotonic() - t0) * 1000)
                if ok else None,
                "error": err}
        with ThreadPoolExecutor(max_workers=len(entries)) as pool:
            for fut in as_completed([pool.submit(_one, e) for e in entries]):
                fp, res = fut.result()
                results[fp] = res
        return results
    finally:
        if proc and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
        try:
            os.remove(path)
        except OSError:
            pass


def test_configs(xray_bin: str, configs: list[Config], *,
                 batch_size: int = 40, parallel_batches: int = 4,
                 per_config_timeout: float = 5.0,
                 budget_sec: float = 75.0) -> tuple[dict[str, dict], str]:
    """Test all configs; returns (fp -> result, fatal_error_or_empty)."""
    if not os.path.isfile(xray_bin) or not os.access(xray_bin, os.X_OK):
        return {}, f"xray binary not found/executable: {xray_bin}"
    batches = [configs[i:i + batch_size]
               for i in range(0, len(configs), batch_size)]
    results: dict[str, dict] = {}
    start = time.monotonic()
    pool = ThreadPoolExecutor(max_workers=parallel_batches)
    futures = [pool.submit(_test_batch, xray_bin, b, per_config_timeout)
               for b in batches]
    try:
        for fut in as_completed(futures, timeout=budget_sec):
            results.update(fut.result())
    except TimeoutError:
        pass
    pool.shutdown(wait=False, cancel_futures=True)
    elapsed = time.monotonic() - start
    missing = [c for c in configs if c.fingerprint not in results]
    for cfg in missing:
        results[cfg.fingerprint] = {"ok": False, "latency_ms": None,
                                    "error": "test-budget-exceeded"}
    fatal = ""
    if configs and all(r["error"].startswith("xray-start-failed")
                       for r in results.values()):
        fatal = next(iter(results.values()))["error"]
    elif elapsed > budget_sec and missing:
        fatal = f"test stage exceeded budget {budget_sec}s " \
                f"({len(missing)} untested)"
    return results, fatal


def _test_batch(xray_bin: str, batch: list[Config],
                per_config_timeout: float) -> dict[str, dict]:
    """Batch test; if Xray refuses to start (one invalid config can poison
    a whole batch), bisect until the invalid configs are isolated."""
    results = _test_batch_once(xray_bin, batch, per_config_timeout)
    failed_start = [c for c in batch
                    if results.get(c.fingerprint, {}).get("error", "")
                    .startswith("xray-start-failed")]
    if not failed_start or len(failed_start) < len(batch):
        return results
    if len(batch) == 1:
        cfg = batch[0]
        results[cfg.fingerprint] = {
            "ok": False, "latency_ms": None,
            "error": "config-invalid: " +
                     results[cfg.fingerprint]["error"].split(":", 1)[-1]
                     .strip()[:200]}
        return results
    mid = len(batch) // 2
    merged = _test_batch(xray_bin, batch[:mid], per_config_timeout)
    merged.update(_test_batch(xray_bin, batch[mid:], per_config_timeout))
    return merged
