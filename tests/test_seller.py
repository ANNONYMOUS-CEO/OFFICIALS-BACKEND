import os, sys, asyncio
os.environ.update(SECRET_KEY="t"*32, MONGODB_URL="mongodb://x", FRONTEND_URL="https://s.example.com", ADMIN_EMAILS="boss@x.com")
import mongomock_motor, motor.motor_asyncio as m
m.AsyncIOMotorClient = mongomock_motor.AsyncMongoMockClient
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import main
from fastapi.testclient import TestClient
main.app.router.on_startup.clear(); main._domain_cache["x.com"] = True
c = TestClient(main.app)
def ok(n, x): print(("PASS " if x else "FAIL ") + n); x or sys.exit(1)
def reg(e, u):
    r = c.post("/register", json={"email": e, "username": u, "password": "password1", "full_name": u}); return {"Authorization": "Bearer " + r.json()["token"]}
S = reg("sel@x.com", "seller"); B = reg("buy@x.com", "buyer"); ADM = reg("boss@x.com", "boss")
c.put("/me", json={"full_name": "Sam Seller", "headline": "Plumber", "phone": "08011112222", "whatsapp": "2348011112222", "instagram": "samplumb", "linkedin": "sam-s", "x": "samplumb", "show_phone": False}, headers=S)
p = c.get("/u/seller").json()
ok("socials shown on the public page", p["profile"]["instagram"] == "samplumb" and p["profile"]["linkedin"] == "sam-s")
ok("WhatsApp and phone stay private while the switch is off", "whatsapp" not in p["profile"] and "phone" not in p["profile"])
c.put("/me", json={"full_name": "Sam Seller", "headline": "Plumber", "phone": "08011112222", "whatsapp": "2348011112222", "show_phone": True}, headers=S)
p = c.get("/u/seller").json()
ok("both shown once the owner allows it", p["profile"]["whatsapp"] == "2348011112222" and p["profile"]["phone"] == "08011112222")
ok("bad social handle refused", c.put("/me", json={"full_name": "x", "instagram": "bad handle<script>"}, headers=S).status_code == 422)
r = c.post("/listings", json={"type": "service", "title": "Pipe repair", "price": "5000"}, headers=S); lid = r.json()["id"]
ok("listing visible", c.get(f"/listings/{lid}").status_code == 200 and len(c.get("/u/seller/listings").json()) == 1)
ok("cannot report own listing", c.post("/reports", json={"kind": "l", "ref": lid, "reason": "spam"}, headers=S).status_code == 422)
ok("anonymous cannot report", c.post("/reports", json={"kind": "l", "ref": lid, "reason": "spam"}).status_code in (401, 403))
ok("buyer can report a listing", c.post("/reports", json={"kind": "l", "ref": lid, "reason": "looks like a scam"}, headers=B).status_code == 200)
ok("unknown listing 404", c.post("/reports", json={"kind": "l", "ref": "0" * 24, "reason": "spam"}, headers=B).status_code == 404)
ok("admin sees it with a clear title", any(g["kind"] == "l" and "Pipe repair" in g["title"] for g in c.get("/admin/reports", headers=ADM).json()))
ok("admin hides it", c.post("/admin/reports/decide", json={"kind": "l", "ref": lid, "action": "hide"}, headers=ADM).status_code == 200)
ok("hidden listing is gone for the public", c.get(f"/listings/{lid}").status_code == 404 and c.get("/u/seller/listings").json() == [] and c.get("/discover?mode=service").json()["total"] == 0)
ok("owner still sees it to fix it", any(x["id"] == lid for x in c.get("/listings/mine", headers=S).json()))
c.post("/admin/reports/decide", json={"kind": "l", "ref": lid, "action": "restore"}, headers=ADM)
ok("restored listing is back", c.get(f"/listings/{lid}").status_code == 200)
