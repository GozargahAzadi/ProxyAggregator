import base64
import json
import os
import sys
import tempfile
import time
import unittest
import urllib.parse

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from aggregator.export import export_all
from aggregator.geo import distance_to_tehran_km, proximity_score
from aggregator.parse import REMARK, extract_links, parse_config, rewrite_remark
from aggregator.score import pretest_score
from aggregator.xraytest import build_outbound

UUID = "11111111-2222-3333-4444-555555555555"
VLESS = (f"vless://{UUID}@de.example-host.com:443?security=reality"
         f"&type=tcp&flow=xtls-rprx-vision&pbk=abc123&sid=01"
         f"&sni=www.microsoft.com&fp=chrome#Old%20Name")
VLESS_WS = (f"vless://{UUID}@cdn.example-host.com:8443?security=tls"
            f"&type=ws&path=%2Fws&host=cdn.example-host.com"
            f"&sni=cdn.example-host.com#x")
VMESS_JSON = {"v": "2", "ps": "old remark", "add": "tr.example-host.com",
              "port": "443", "id": UUID, "aid": "0", "scy": "auto",
              "net": "ws", "type": "none", "host": "tr.example-host.com",
              "path": "/vm", "tls": "tls", "sni": "tr.example-host.com"}
VMESS = "vmess://" + base64.b64encode(json.dumps(VMESS_JSON).encode()).decode()
TROJAN = "trojan://secretpass@nl.example-host.com:443?security=tls&sni=nl.example-host.com#old"
SS_SIP002 = "ss://" + base64.b64encode(b"aes-256-gcm:mypassword").decode() \
    + "@fi.example-host.com:8388#old"
SS_LEGACY = "ss://" + base64.b64encode(
    b"chacha20-poly1305:pw123@se.example-host.com:443").decode() + "#old"
HY2 = "hysteria2://authpass@de.example-host.com:443?sni=de.example-host.com#old"
TUIC = f"tuic://{UUID}:pass@de.example-host.com:443?sni=de.example-host.com#old"
SOCKS = "socks://user:pass@pl.example-host.com:1080#old"


class TestParse(unittest.TestCase):
    def test_protocols(self):
        cases = [(VLESS, "vless", "de.example-host.com", 443),
                 (VMESS, "vmess", "tr.example-host.com", 443),
                 (TROJAN, "trojan", "nl.example-host.com", 443),
                 (SS_SIP002, "shadowsocks", "fi.example-host.com", 8388),
                 (SS_LEGACY, "shadowsocks", "se.example-host.com", 443),
                 (HY2, "hysteria2", "de.example-host.com", 443),
                 (TUIC, "tuic", "de.example-host.com", 443),
                 (SOCKS, "socks", "pl.example-host.com", 1080)]
        for link, proto, host, port in cases:
            cfg = parse_config(link)
            self.assertIsNotNone(cfg, link)
            self.assertEqual((cfg.protocol, cfg.host, cfg.port),
                             (proto, host, port))

    def test_invalid(self):
        for bad in ["vless://not-a-uuid@host.com:443#x",
                    "vless://%s@example.com:443#x" % UUID,
                    "trojan://@host.com:99999#x",
                    "https://example.com/sub", "garbage", ""]:
            self.assertIsNone(parse_config(bad), bad)

    def test_reality_requires_pbk(self):
        link = f"vless://{UUID}@h.example-host.com:443?security=reality#x"
        self.assertIsNone(parse_config(link))

    def test_fingerprint_ignores_remark_but_not_path(self):
        a = parse_config(VLESS_WS)
        b = parse_config(VLESS_WS.split("#")[0] + "#totally-different")
        c = parse_config(VLESS_WS.replace("%2Fws", "%2Fother"))
        self.assertEqual(a.fingerprint, b.fingerprint)
        self.assertNotEqual(a.fingerprint, c.fingerprint)

    def test_fingerprint_alias_normalized(self):
        a = parse_config(SS_SIP002)
        b = parse_config("shadowsocks://" + SS_SIP002.split("://", 1)[1])
        self.assertEqual(a.fingerprint, b.fingerprint)
        h1 = parse_config(HY2)
        h2 = parse_config("hy2://" + HY2.split("://", 1)[1])
        self.assertEqual(h1.fingerprint, h2.fingerprint)

    def test_extract_plain_and_base64(self):
        plain = f"# comment\n{VLESS}\n{TROJAN}\n"
        self.assertEqual(len(extract_links(plain)), 2)
        encoded = base64.b64encode(plain.encode()).decode()
        self.assertEqual(len(extract_links(encoded)), 2)
        nested = base64.b64encode(encoded.encode()).decode()
        self.assertEqual(len(extract_links(nested)), 2)


class TestRemark(unittest.TestCase):
    def test_remark_exact_all_protocols(self):
        self.assertEqual(REMARK, "GozargahAzadi")
        for link in [VLESS, VMESS, TROJAN, SS_SIP002, SS_LEGACY, HY2, TUIC,
                     SOCKS]:
            cfg = parse_config(link)
            out = rewrite_remark(link, cfg.protocol)
            if cfg.protocol == "vmess":
                data = json.loads(base64.b64decode(out.split("://", 1)[1]))
                self.assertEqual(data["ps"], "GozargahAzadi")
                # connection params untouched
                for k in ("add", "port", "id", "net", "path", "tls"):
                    self.assertEqual(data[k], VMESS_JSON[k])
            else:
                self.assertTrue(out.endswith("#GozargahAzadi"), out)
                self.assertEqual(out.split("#")[0], link.split("#")[0])
            # Re-parsing the rewritten link gives the same fingerprint.
            self.assertEqual(parse_config(out).fingerprint, cfg.fingerprint)


class TestGeoScore(unittest.TestCase):
    def test_proximity_order(self):
        self.assertLess(distance_to_tehran_km("TR"),
                        distance_to_tehran_km("DE"))
        self.assertLess(distance_to_tehran_km("DE"),
                        distance_to_tehran_km("US"))
        self.assertGreater(proximity_score("AE"), proximity_score("DE"))
        self.assertGreater(proximity_score("DE"), proximity_score("US"))
        self.assertEqual(proximity_score(None), 0.25)
        self.assertEqual(proximity_score("ZZ"), 0.25)

    def test_near_beats_far_all_else_equal(self):
        now = time.time()
        kw = dict(max_source_weight=8, source_count=2, last_seen=now,
                  now=now, security="reality", protocol="vless")
        self.assertGreater(pretest_score(country="TR", **kw),
                           pretest_score(country="US", **kw))


class TestXrayOutbound(unittest.TestCase):
    def test_builds_for_testable(self):
        for link in [VLESS, VLESS_WS, VMESS, TROJAN, SS_SIP002, SS_LEGACY,
                     SOCKS]:
            cfg = parse_config(link)
            self.assertTrue(cfg.testable, link)
            self.assertIsNotNone(build_outbound(cfg, "out-0"), link)

    def test_hy2_tuic_untestable(self):
        for link in [HY2, TUIC]:
            cfg = parse_config(link)
            self.assertFalse(cfg.testable)
            self.assertIsNone(build_outbound(cfg, "out-0"))

    def test_vless_ws_transport_kept(self):
        ob = build_outbound(parse_config(VLESS_WS), "o")
        self.assertEqual(ob["streamSettings"]["network"], "ws")
        self.assertEqual(ob["streamSettings"]["wsSettings"]["path"], "/ws")
        self.assertEqual(
            ob["streamSettings"]["tlsSettings"]["serverName"],
            "cdn.example-host.com")

    def test_reality_flow_kept(self):
        ob = build_outbound(parse_config(VLESS), "o")
        user = ob["settings"]["vnext"][0]["users"][0]
        self.assertEqual(user["flow"], "xtls-rprx-vision")
        self.assertEqual(
            ob["streamSettings"]["realitySettings"]["publicKey"], "abc123")


class TestExport(unittest.TestCase):
    def test_export_tree_and_remark(self):
        now = time.time()
        entries = []
        for link, cc in [(VLESS, "DE"), (VMESS, "TR"), (TROJAN, "NL")]:
            cfg = parse_config(link)
            entries.append({"link": link, "protocol": cfg.protocol,
                            "security": cfg.security, "country": cc,
                            "score": 0.9, "last_test_ok": True,
                            "last_test_at": now})
        with tempfile.TemporaryDirectory() as d:
            export_all(d, entries, {"updated_at": "x", "healthy": 3})
            for rel in ["sub.txt", "best.txt", "all.txt", "all_base64.txt",
                        "top100.txt", "all/configs.txt",
                        "all/configs_base64.txt", "protocols/vless.txt",
                        "protocols/reality.txt", "countries/DE.txt",
                        "countries/TR_base64.txt", "index.json"]:
                self.assertTrue(os.path.isfile(os.path.join(d, rel)), rel)
            sub = base64.b64decode(
                open(os.path.join(d, "sub.txt")).read()).decode()
            self.assertIn("#profile-title: GozargahAzadi", sub)
            for line in open(os.path.join(d, "all.txt")):
                line = line.strip()
                if line.startswith("vmess://"):
                    data = json.loads(base64.b64decode(line[8:]))
                    self.assertEqual(data["ps"], "GozargahAzadi 🇹🇷 TR")
                else:
                    import urllib.parse
                    frag = urllib.parse.unquote(line.rsplit("#", 1)[1])
                    self.assertRegex(
                        frag, r"^GozargahAzadi .+ (DE|NL)$")
            index = json.load(open(os.path.join(d, "index.json")))
            self.assertEqual(index["countries"], {"DE": 1, "NL": 1, "TR": 1})
            self.assertEqual(index["protocols"]["reality"], 1)


class TestNeverEmptyGuard(unittest.TestCase):
    def test_keeps_previous_when_zero_healthy(self):
        from aggregator.main import run
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "sub.txt"), "w") as f:
                f.write("PREVIOUS-GOOD-SUB")
            src = os.path.join(d, "sources.txt")
            with open(src, "w") as f:
                f.write("https://invalid.example-host.invalid/sub 5 dead\n")
            health = run(d, src, xray_bin="/nonexistent/xray")
            self.assertTrue(health["kept_previous_output"])
            self.assertEqual(open(os.path.join(d, "sub.txt")).read(),
                             "PREVIOUS-GOOD-SUB")
            saved = json.load(open(os.path.join(d, "health.json")))
            self.assertIn("error", saved)


if __name__ == "__main__":
    unittest.main()
