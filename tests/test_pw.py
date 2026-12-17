import os, sys, re, time
os.environ.update(SECRET_KEY="t"*32, MONGODB_URL="mongodb://x", FRONTEND_URL="https://site.example.com/", RESEND_API_KEY="re_test_123", MAIL_FROM="Officials <no-reply@uase.tech>")
import mongomock_motor, motor.motor_asyncio as m
m.AsyncIOMotorClient = mongomock_motor.AsyncMongoMockClient
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import main, httpx, asyncio
from datetime import datetime, timezone, timedelta
from fastapi.testclient import TestClient
main.app.router.on_startup.clear()
sent = []
class FakeClient:
    def __init__(self, *a, **k): pass
    async def __aenter__(self): return self
    async def __aexit__(self, *a): pass
    async def post(self, url, headers=None, json=None):
        sent.append((url, headers, json)); return type("R", (), {"status_code": 200})()
main.httpx.AsyncClient = FakeClient
c = TestClient(main.app)
def ok(n, cond): print(("PASS " if cond else "FAIL ") + n); cond or sys.exit(1)
tok = c.post("/register", json={"email": "ada@x.com", "username": "ada", "password": "oldpassword"}).json()["token"]
H = {"Authorization": "Bearer " + tok}
ok("register sent one verification email", len(sent)==1 and "confirm-email?token=" in sent[0][2]["text"]); sent.clear()
ok("unknown email: same answer, nothing sent", c.post("/password/forgot", json={"email": "nobody@x.com"}).json() == {"ok": True} and not sent)
ok("known email: same answer", c.post("/password/forgot", json={"email": "Ada@X.com"}).json() == {"ok": True})
ok("one email sent through Resend", len(sent) == 1 and sent[0][0] == "https://api.resend.com/emails")
url, hdr, body = sent[0]
ok("auth header, from and to correct", hdr["Authorization"] == "Bearer re_test_123" and body["from"] == "Officials <no-reply@uase.tech>" and body["to"] == ["ada@x.com"])
link = re.search(r"(https://\S+)", body["text"]).group(1)
ok("link points at the site /reset?token= (no double slash)", link.startswith("https://site.example.com/reset?token="))
raw = link.split("token=")[1]
ok("raw token is not stored in the database", asyncio.get_event_loop().run_until_complete(main.db.resets.find_one({"hash": raw})) is None)
ok("short password refused", c.post("/password/reset", json={"token": raw, "password": "short"}).status_code == 422)
ok("wrong token refused", c.post("/password/reset", json={"token": "x" * 43, "password": "newpassword1"}).status_code == 400)
ok("old session works before reset", c.get("/me", headers=H).status_code == 200)
time.sleep(1.1)
ok("reset works", c.post("/password/reset", json={"token": raw, "password": "newpassword1"}).json() == {"ok": True})
ok("token cannot be used twice", c.post("/password/reset", json={"token": raw, "password": "another1234"}).status_code == 400)
ok("old password no longer logs in", c.post("/login", json={"email": "ada@x.com", "password": "oldpassword"}).status_code == 401)
r = c.post("/login", json={"email": "ada@x.com", "password": "newpassword1"}); ok("new password logs in", r.status_code == 200)
ok("old session is signed out after reset", c.get("/me", headers=H).status_code == 401)
ok("reset also confirms the email", c.get("/me", headers={"Authorization": "Bearer " + r.json()["token"]}).json()["email_verified"] is True)
ok("new session works", c.get("/me", headers={"Authorization": "Bearer " + r.json()["token"]}).status_code == 200)
# expiry
sent.clear(); c.post("/password/forgot", json={"email": "ada@x.com"}); raw2 = re.search(r"token=(\S+)", sent[0][2]["text"]).group(1)
asyncio.get_event_loop().run_until_complete(main.db.resets.update_many({}, {"$set": {"expires": datetime.now(timezone.utc) - timedelta(minutes=1)}}))
ok("expired link refused", c.post("/password/reset", json={"token": raw2, "password": "newpassword2"}).status_code == 400)
# a new request replaces the older link
sent.clear(); c.post("/password/forgot", json={"email": "ada@x.com"}); a = re.search(r"token=(\S+)", sent[0][2]["text"]).group(1)
time.sleep(1.1)
c.post("/password/forgot", json={"email": "ada@x.com"}); b = re.search(r"token=(\S+)", sent[1][2]["text"]).group(1)
ok("older link stops working when a new one is asked for", c.post("/password/reset", json={"token": a, "password": "newpassword3"}).status_code == 400)
ok("newest link works", c.post("/password/reset", json={"token": b, "password": "newpassword3"}).status_code == 200)
# forgot limit: 5 per hour per address
codes = [c.post("/password/forgot", json={"email": f"x{i}@x.com"}).status_code for i in range(6)]
ok("forgot limited (429 after the allowance)", 429 in codes)
# change password (needs a fresh address because of limits)
HX = {"x-forwarded-for": "7.7.7.7"}
tk = c.post("/login", json={"email": "ada@x.com", "password": "newpassword3"}, headers=HX).json()["token"]; H2 = {"Authorization": "Bearer " + tk, **HX}
ok("change: wrong current refused", c.put("/me/password", json={"current": "nope12345", "password": "brandnew123"}, headers=H2).status_code == 403)
ok("change: short refused", c.put("/me/password", json={"current": "newpassword3", "password": "short"}, headers=H2).status_code == 422)
time.sleep(1.1)
r = c.put("/me/password", json={"current": "newpassword3", "password": "brandnew123"}, headers=H2); ok("change works and returns a fresh token", r.status_code == 200 and "token" in r.json())
ok("this device stays signed in", c.get("/me", headers={"Authorization": "Bearer " + r.json()["token"]}).status_code == 200)
ok("other devices signed out", c.get("/me", headers=H2).status_code == 401)
ok("change: needs login", c.put("/me/password", json={"current": "a", "password": "brandnew456"}).status_code in (401, 403))
# not configured
del os.environ["RESEND_API_KEY"]; sent.clear()
HY = {"x-forwarded-for": "6.6.6.6"}
ok("mail not set up: still answers ok, sends nothing, no crash", c.post("/password/forgot", json={"email": "ada@x.com"}, headers=HY).json() == {"ok": True} and not sent)
# provider failure
os.environ["RESEND_API_KEY"] = "k"
class Boom(FakeClient):
    async def post(self, *a, **k): raise RuntimeError("network")
main.httpx.AsyncClient = Boom
ok("provider down: still answers ok", c.post("/password/forgot", json={"email": "ada@x.com"}, headers=HY).json() == {"ok": True})
print("ALL PASSWORD TESTS PASSED")
