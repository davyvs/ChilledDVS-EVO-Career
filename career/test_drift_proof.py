"""Issue 13 step 1 (2026-12-20): a drift run carries a proof made with the player's token, never the token itself.
`verify` is how the website checks it (step 2): rebuild the token's second half for pk, recompute the mac, and accept
only a fresh ts."""
import hashlib
import hmac
import io
import json
import contextlib
import unittest
from unittest import mock

import evo_drift as ed

KEY = b"site-secret-for-this-test"


def site_mac(pk):                      # what the website keeps: the token's second half for a player key
    return hmac.new(KEY, ("evo-drag:" + pk).encode("ascii"), hashlib.sha256).hexdigest()[:32]


def verify(body, now, max_age=600):
    p = body.get("proof")
    if not isinstance(p, dict) or abs(now - int(p.get("ts", 0))) > max_age:
        return None
    msg = f"drift|{body['player']}|{int(body['score'])}|{int(p['ts'])}".encode("utf-8")
    good = hmac.new(site_mac(p["pk"]).encode("ascii"), msg, hashlib.sha256).hexdigest()[:32]
    return p["pk"] if hmac.compare_digest(good, str(p.get("mac", ""))) else None


PK = "0123456789abcdef0123456789abcdef"
TOKEN = PK + site_mac(PK)


class Web:
    def __init__(self):
        self.data = None

    def __call__(self, req, timeout=None):
        self.data = req.data
        return contextlib.nullcontext(io.BytesIO(b'{"ok": true, "pb": false, "best": 1}'))


class ProofTest(unittest.TestCase):
    def send(self, c, score=5000):
        web = Web()
        with mock.patch.object(ed.urllib.request, "urlopen", web), contextlib.redirect_stdout(io.StringIO()):
            ed.submit_to_relay(c, {"score": score, "max_angle": 40.0, "max_speed": 90.0, "max_mult": 2.0})
        return web.data.decode("utf-8"), json.loads(web.data)

    def cfg(self, token):
        return {"relay_url": "https://example.test/webhook/drift", "relay_secret": "s", "driver_name": "Chilled DVS",
                "drag_token": token}

    def test_signed_in_run_is_proven_and_never_carries_the_token(self):
        raw, body = self.send(self.cfg(TOKEN))
        self.assertNotIn(TOKEN, raw)
        self.assertNotIn(TOKEN[32:], raw)          # the secret half never travels
        self.assertNotIn("drag_token", raw)
        self.assertEqual(verify(body, body["proof"]["ts"]), PK)

    def test_a_changed_score_or_name_or_old_proof_fails(self):
        _, body = self.send(self.cfg(TOKEN))
        ts = body["proof"]["ts"]
        self.assertIsNone(verify(dict(body, score=body["score"] + 1), ts))
        self.assertIsNone(verify(dict(body, player="Someone Else"), ts))
        self.assertIsNone(verify(body, ts + 3600))
        fake = dict(body, proof=dict(body["proof"], pk="f" * 32))
        self.assertIsNone(verify(fake, ts))

    def test_not_signed_in_sends_no_proof(self):
        for tok in ("", None, "not-a-token", "g" * 64, "a" * 63):
            _, body = self.send(self.cfg(tok))
            self.assertIsNone(body["proof"], tok)


if __name__ == "__main__":
    unittest.main()
