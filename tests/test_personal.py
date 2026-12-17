import os, sys, asyncio, base64
from datetime import date, timedelta
os.environ.update(SECRET_KEY="t"*32, MONGODB_URL="mongodb://x", FRONTEND_URL="https://s.example.com")
import mongomock_motor, motor.motor_asyncio as m
m.AsyncIOMotorClient = mongomock_motor.AsyncMongoMockClient
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import main
from fastapi.testclient import TestClient
main.app.router.on_startup.clear(); main._domain_cache["x.com"] = True
c = TestClient(main.app); run = lambda co: asyncio.get_event_loop().run_until_complete(co)
def ok(n, x): print(("PASS " if x else "FAIL ") + n); x or sys.exit(1)
def reg(e, u):
    r = c.post("/register", json={"email": e, "username": u, "password": "password1"}); return {"Authorization": "Bearer " + r.json()["token"]}
A = reg("ada@x.com", "ada"); B = reg("bola@x.com", "bola")
PNG = "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 40).decode()
PDF = "data:application/pdf;base64," + base64.b64encode(b"%PDF-1.4 " + b"0" * 40).decode()

# portfolio
ok("needs login", c.get("/me/portfolio").status_code in (401, 403))
ok("empty at first", c.get("/me/portfolio", headers=A).json() == [])
ok("short title refused", c.post("/me/portfolio", json={"title": "x"}, headers=A).status_code == 422)
ok("http link refused", c.post("/me/portfolio", json={"title": "Site", "link": "http://x.com"}, headers=A).status_code == 422)
ok("script link refused", c.post("/me/portfolio", json={"title": "Site", "link": "javascript:alert(1)"}, headers=A).status_code == 422)
ok("bad year refused", c.post("/me/portfolio", json={"title": "Site", "year": "20"}, headers=A).status_code == 422)
ok("fake picture refused", c.post("/me/portfolio", json={"title": "Site", "images": ["data:image/png;base64,AAAA"]}, headers=A).status_code == 422)
ok("pdf is not a picture", c.post("/me/portfolio", json={"title": "Site", "images": [PDF]}, headers=A).status_code == 422)
ok("more than 3 pictures refused", c.post("/me/portfolio", json={"title": "Site", "images": [PNG] * 4}, headers=A).status_code == 422)
p1 = c.post("/me/portfolio", json={"title": "Shop website", "text": "Built for a client", "year": "2024", "link": "https://shop.example.com", "images": [PNG, PNG]}, headers=A).json()["id"]
p2 = c.post("/me/portfolio", json={"title": "Private draft", "public": False}, headers=A).json()["id"]
mine = c.get("/me/portfolio", headers=A).json()
ok("owner sees both with settings", len(mine) == 2 and mine[1]["title"] == "Shop website" and len(mine[1]["images"]) == 2 and mine[0]["public"] is False)
pub = c.get("/u/ada/portfolio").json()
ok("public sees only public pieces, no login", [x["title"] for x in pub] == ["Shop website"] and "public" not in pub[0])
ok("other users do not see mine", c.get("/me/portfolio", headers=B).json() == [])
ok("others cannot edit or delete", c.put(f"/me/portfolio/{p1}", json={"title": "Hacked"}, headers=B).status_code == 404 and c.delete(f"/me/portfolio/{p1}", headers=B).status_code == 404)
ok("edit and drop a picture", c.put(f"/me/portfolio/{p1}", json={"title": "Shop website v2", "images": [PNG], "year": "2025"}, headers=A).status_code == 200 and len([x for x in c.get("/me/portfolio", headers=A).json() if x["id"] == p1][0]["images"]) == 1)
ok("make public later", c.put(f"/me/portfolio/{p2}", json={"title": "Private draft", "public": True}, headers=A).status_code == 200 and len(c.get("/u/ada/portfolio").json()) == 2)
run(main.db.users.update_one({"username": "ada"}, {"$set": {"hidden": True}}))
ok("hidden profile hides the portfolio", c.get("/u/ada/portfolio").status_code == 404)
run(main.db.users.update_one({"username": "ada"}, {"$set": {"hidden": False}}))
ok("unknown user 404", c.get("/u/nobody/portfolio").status_code == 404)
ok("delete piece", c.delete(f"/me/portfolio/{p2}", headers=A).status_code == 200 and len(c.get("/me/portfolio", headers=A).json()) == 1)
run(main.db.limits.delete_many({}))
ok("20 piece limit", all(c.post("/me/portfolio", json={"title": f"Piece {i}"}, headers=A).status_code == 200 for i in range(19)) and c.post("/me/portfolio", json={"title": "Too many"}, headers=A).status_code == 409)

# vault
today = date.today(); soon = (today + timedelta(days=12)).isoformat(); past = (today - timedelta(days=2)).isoformat(); far = (today + timedelta(days=900)).isoformat()
ok("vault needs login", c.get("/me/vault").status_code in (401, 403))
ok("bad kind refused", c.post("/me/vault", json={"title": "Passport", "kind": "secret"}, headers=A).status_code == 422)
ok("bad file refused", c.post("/me/vault", json={"title": "Degree", "file": "data:application/pdf;base64,AAAA"}, headers=A).status_code == 422)
ok("bad date refused", c.post("/me/vault", json={"title": "Degree", "expires": "tomorrow"}, headers=A).status_code == 422)
d1 = c.post("/me/vault", json={"title": "BSc certificate", "kind": "degree", "file": PDF}, headers=A).json()["id"]
d2 = c.post("/me/vault", json={"title": "Driver licence", "kind": "licence", "file": PNG, "expires": soon}, headers=A).json()["id"]
d3 = c.post("/me/vault", json={"title": "Old permit", "kind": "licence", "expires": past}, headers=A).json()["id"]
d4 = c.post("/me/vault", json={"title": "Far away", "kind": "other", "expires": far}, headers=A).json()["id"]
L = {x["title"]: x for x in c.get("/me/vault", headers=A).json()}
ok("list shows status and never files", L["Driver licence"]["status"] == "soon" and L["Old permit"]["status"] == "expired" and L["BSc certificate"]["status"] == "none" and L["Far away"]["status"] == "ok" and all("file" not in x for x in L.values()))
ok("owner opens file", c.get(f"/me/vault/{d1}", headers=A).json()["file"] == PDF)
ok("nobody else can list, open, edit or delete", c.get("/me/vault", headers=B).json() == [] and c.get(f"/me/vault/{d1}", headers=B).status_code == 404 and c.put(f"/me/vault/{d1}", json={"title": "xx"}, headers=B).status_code == 404 and c.delete(f"/me/vault/{d1}", headers=B).status_code == 404)
uid = run(main.db.users.find_one({"username": "ada"}))["_id"]
n = lambda pat: run(main.db.notifications.count_documents({"user": uid, "text": {"$regex": pat}}))
ok("reminded once for soon and once for expired", n("Driver licence expires in 12 days") == 1 and n("Old permit has expired") == 1)
c.get("/me/vault", headers=A)
ok("no repeat reminders", n("Driver licence") == 1 and n("Old permit") == 1)
ok("renewal re-arms the reminder", c.put(f"/me/vault/{d3}", json={"title": "Old permit", "kind": "licence", "expires": soon}, headers=A).status_code == 200 and (c.get("/me/vault", headers=A) and n("Old permit expires in 12 days") == 1))
ok("edit without new file keeps old one", c.put(f"/me/vault/{d2}", json={"title": "Driver licence 2", "kind": "licence", "expires": soon}, headers=A).status_code == 200 and c.get(f"/me/vault/{d2}", headers=A).json()["file"] == PNG)
ok("delete", c.delete(f"/me/vault/{d4}", headers=A).status_code == 200 and c.get(f"/me/vault/{d4}", headers=A).status_code == 404)
run(main.db.limits.delete_many({}))
ok("60 document limit", all(c.post("/me/vault", json={"title": f"Doc {i}"}, headers=A).status_code == 200 for i in range(57)) and c.post("/me/vault", json={"title": "one too many"}, headers=A).status_code == 409)
ok("account delete clears both", c.request("DELETE", "/me", json={"password": "password1"}, headers=A).status_code in (200, 204) and run(main.db.portfolio.count_documents({"user": uid})) == 0 and run(main.db.personal_docs.count_documents({"user": uid})) == 0)
