import os, sys, asyncio, base64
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
A = reg("ada@x.com", "ada"); B = reg("bola@x.com", "bola"); D = reg("dee@x.com", "dee"); F = reg("fay@x.com", "fay"); G = reg("gus@x.com", "gus")
PDF = "data:application/pdf;base64," + base64.b64encode(b"%PDF-1.4 " + b"0" * 40).decode()
cid = c.post("/companies", json={"name": "Abuja Traders Association"}, headers=A).json()["id"]
c.post(f"/companies/{cid}/invite", json={"username": "dee"}, headers=A); c.post(f"/companies/{cid}/respond", json={"accept": True}, headers=D)
L = f"/companies/{cid}/links"
uid = lambda n: run(main.db.users.find_one({"username": n}))["_id"]
notes = lambda n, pat: run(main.db.notifications.count_documents({"user": uid(n), "text": {"$regex": pat}}))

c.put(f"/companies/{cid}/members/dee/role", json={"role": "hr"}, headers=A)
ok("plain staff cannot invite", c.post(L, json={"username": "bola", "type": "member"}, headers=reg("hal@x.com", "hal")).status_code == 404)
ok("unknown user refused", c.post(L, json={"username": "nobody", "type": "member"}, headers=A).status_code == 404)
ok("bad type refused", c.post(L, json={"username": "bola", "type": "boss"}, headers=A).status_code == 422)
ok("cannot invite yourself", c.post(L, json={"username": "ada", "type": "member"}, headers=A).status_code == 422)
i1 = c.post(L, json={"username": "bola", "type": "member", "label": "Gold"}, headers=D).json()["id"]
i2 = c.post(L, json={"username": "fay", "type": "partner", "label": "Supplier", "org": "Fay Cement Ltd"}, headers=A).json()["id"]
ok("invitees are notified", notes("bola", "invited you to be a member") == 1 and notes("fay", "invited you to be a partner") == 1)
ok("no double invitation", c.post(L, json={"username": "bola", "type": "member"}, headers=A).status_code == 409)
ok("one person can be member and partner both", c.post(L, json={"username": "bola", "type": "partner", "org": "Bola Works"}, headers=A).status_code == 200)
mine = c.get("/links/mine", headers=B).json()
ok("invited person sees invitations with numbers", sorted((x["type"], x["status"]) for x in mine) == [("member", "invited"), ("partner", "invited")] and next(x for x in mine if x["type"] == "member")["number"] == "ATA-M0001")
ok("invited person has no space yet", [s["id"] for s in c.get("/spaces", headers=B).json()["spaces"]] == ["personal"])
ok("only the invited person answers", c.post(f"/links/{i1}/respond", json={"accept": True}, headers=F).status_code == 404 and c.post(f"/links/{i1}/home", headers=B).status_code == 405)
ok("home needs an active link", c.get(f"/links/{i1}/home", headers=B).status_code == 403)
ok("accept", c.post(f"/links/{i1}/respond", json={"accept": True}, headers=B).status_code == 200 and c.post(f"/links/{i1}/respond", json={"accept": True}, headers=B).status_code == 409)
c.post(f"/links/{i2}/respond", json={"accept": True}, headers=reg("zed@x.com", "zed"))
ok("accepting tells the company owner", notes("ada", "bola accepted as member") == 1)
ok("decline", c.post(f"/links/{i2}/respond", json={"accept": False}, headers=F).status_code == 200 and c.get("/links/mine", headers=F).json() == [])
sp = {s["id"]: s for s in c.get("/spaces", headers=B).json()["spaces"]}
ok("member gets a space; no PIN for it", f"member:{cid}" in sp and sp[f"member:{cid}"]["kind"] == "member" and sp[f"member:{cid}"]["label"] == "Abuja Traders Association" and sp[f"member:{cid}"]["link_id"] == i1 and f"partner:{cid}" not in sp)
ok("PIN refused for member space", c.put(f"/spaces/member:{cid}/pin", json={"pin": "1234", "password": "password1"}, headers=B).status_code == 400)
ok("how I appear can still be set", c.put(f"/spaces/member:{cid}/details", json={"display_name": "Bola E."}, headers=B).status_code == 200)
ok("re-invite after decline works", c.post(L, json={"username": "fay", "type": "partner", "org": "Fay Cement Ltd"}, headers=A).status_code == 200)
j = c.get("/links/mine", headers=F).json()[0]["id"]; c.post(f"/links/{j}/respond", json={"accept": True}, headers=F)

# what members and partners see
P = f"/companies/{cid}/posts"
p_all = c.post(P, json={"kind": "announcement", "title": "AGM next month", "body": "All welcome", "to_members": True}, headers=A).json()
p_part = c.post(P, json={"kind": "memo", "title": "Supplier terms", "body": "Pay in 30 days", "to_partners": True}, headers=A).json()
p_staff = c.post(P, json={"kind": "memo", "title": "Staff only", "body": "secret"}, headers=A).json()
ok("members and partners are told only for their posts", notes("bola", "AGM next month") == 1 and notes("bola", "Supplier terms") == 0 and notes("bola", "Staff only") == 0 and notes("fay", "Supplier terms") == 1 and notes("fay", "AGM") == 0)
V = f"/companies/{cid}/vault"
dm = c.post(V, json={"title": "Constitution", "visibility": "members", "file": PDF}, headers=A).json()["id"]
dp = c.post(V, json={"title": "Price list", "visibility": "partners", "file": PDF}, headers=A).json()["id"]
dprivate = c.post(V, json={"title": "Payroll", "visibility": "private", "file": PDF}, headers=A).json()["id"]
dstaff = c.post(V, json={"title": "Handbook", "visibility": "staff"}, headers=A).json()["id"]
h = c.get(f"/links/{i1}/home", headers=B).json()
ok("member home: number, tier, company, only member posts and docs", h["number"] == "ATA-M0001" and h["label"] == "Gold" and h["company_name"] == "Abuja Traders Association" and [x["title"] for x in h["posts"]] == ["AGM next month"] and [x["title"] for x in h["docs"]] == ["Constitution"] and "file" not in h["docs"][0])
fh = c.get(f"/links/{j}/home", headers=F).json()
ok("partner home: firm, partner posts and docs", fh["org"] == "Fay Cement Ltd" and [x["title"] for x in fh["posts"]] == ["Supplier terms"] and [x["title"] for x in fh["docs"]] == ["Price list"])
ok("member opens member doc, not partner or staff docs", c.get(f"/links/{i1}/docs/{dm}", headers=B).json()["file"] == PDF and c.get(f"/links/{i1}/docs/{dp}", headers=B).status_code == 404 and c.get(f"/links/{i1}/docs/{dprivate}", headers=B).status_code == 404 and c.get(f"/links/{i1}/docs/{dstaff}", headers=B).status_code == 404)
ok("partner cannot open member doc", c.get(f"/links/{j}/docs/{dm}", headers=F).status_code == 404 and c.get(f"/links/{j}/docs/{dp}", headers=F).status_code == 200)
ok("someone else cannot use my link", c.get(f"/links/{i1}/home", headers=F).status_code == 404 and c.get(f"/links/{i1}/docs/{dm}", headers=F).status_code == 404)
ok("members get no staff access", c.get(f"/companies/{cid}/posts", headers=B).status_code == 404 and c.get(f"/companies/{cid}/staff", headers=B).status_code == 404 and c.get(f"/companies/{cid}/vault", headers=B).status_code == 404)
c.post(f"/companies/{cid}/invite", json={"username": "gus"}, headers=A); c.post(f"/companies/{cid}/respond", json={"accept": True}, headers=G)
ok("ordinary staff cannot list or open members-only docs", [x["title"] for x in c.get(V, headers=G).json()["items"]] == ["Handbook"] and c.get(f"{V}/{dm}", headers=G).status_code == 403)
c.post(f"/links/{i1}/posts/{p_all['id']}/read", headers=B)
ok("member confirms reading; cannot read other posts", c.get(f"/links/{i1}/home", headers=B).json()["posts"][0]["read"] is True and c.post(f"/links/{i1}/posts/{p_staff['id']}/read", headers=B).status_code == 404)

# dues
ok("member cannot set dues", c.put(f"{L}/{i1}", json={"label": "Gold", "dues": "paid"}, headers=B).status_code in (404, 403))
ok("dues set by manager, member told", c.put(f"{L}/{i1}", json={"label": "Gold", "dues": "owing", "dues_until": "2027-01-31"}, headers=D).status_code == 200 and notes("bola", "dues are now marked owing") == 1)
ok("member sees dues", c.get(f"/links/{i1}/home", headers=B).json()["dues"] == "owing" and c.get(f"/links/{i1}/home", headers=B).json()["dues_until"] == "2027-01-31")
ok("bad dues refused", c.put(f"{L}/{i1}", json={"label": "Gold", "dues": "maybe"}, headers=A).status_code == 422)
ok("partner dues ignored", c.put(f"{L}/{j}", json={"label": "Supplier", "org": "Fay Cement", "dues": "owing"}, headers=A).status_code == 200 and c.get(f"/links/{j}/home", headers=F).json()["dues"] == "none")
ok("manager lists links", len(c.get(L, headers=D).json()) == 3 and len(c.get(L + "?type=partner", headers=A).json()) == 2)
ok("plain staff cannot list links", c.get(L, headers=G).status_code == 403)

# leaving and removal
ok("partner leaves; space disappears", c.delete(f"/links/{j}", headers=F).status_code == 200 and f"partner:{cid}" not in [s["id"] for s in c.get("/spaces", headers=F).json()["spaces"]] and c.get(f"/links/{j}/home", headers=F).status_code == 403)
ok("manager removes a member; they are told and lose access", c.delete(f"{L}/{i1}", headers=D).status_code == 200 and notes("bola", "ended your member access") == 1 and c.get(f"/links/{i1}/home", headers=B).status_code == 404)
ok("account delete clears links", c.request("DELETE", "/me", json={"password": "password1"}, headers=A).status_code in (200, 204) and run(main.db.company_links.count_documents({"company": main.ObjectId(cid)})) == 0)
