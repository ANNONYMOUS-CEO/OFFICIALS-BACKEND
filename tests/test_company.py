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
A = reg("ada@x.com", "ada"); B = reg("bola@x.com", "bola"); D = reg("dee@x.com", "dee"); E = reg("eve@x.com", "eve")
PNG = "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 40).decode()
PDF = "data:application/pdf;base64," + base64.b64encode(b"%PDF-1.4 " + b"0" * 40).decode()
cid = c.post("/companies", json={"name": "Acme Ltd"}, headers=A).json()["id"]
c.post(f"/companies/{cid}/invite", json={"username": "bola"}, headers=A); c.post(f"/companies/{cid}/respond", json={"accept": True}, headers=B)
c.post(f"/companies/{cid}/invite", json={"username": "dee"}, headers=A); c.post(f"/companies/{cid}/respond", json={"accept": True}, headers=D)
c.put(f"/companies/{cid}/members/dee/role", json={"role": "hr"}, headers=A)
cid2 = c.post("/companies", json={"name": "Other Co"}, headers=E).json()["id"]
P = f"/companies/{cid}/profile"

# profile
p = c.get(P, headers=B).json()
ok("member reads empty profile", p["name"] == "Acme Ltd" and p["public"] is False and p["leaders"] == [] and p["can_edit"] is False)
ok("outsider cannot read", c.get(P, headers=E).status_code == 404)
ok("plain member cannot edit", c.put(P, json={"tagline": "x"}, headers=B).status_code == 403)
ok("public needs an address", c.put(P, json={"public": True}, headers=A).status_code == 422)
ok("bad address refused", c.put(P, json={"slug": "A b!"}, headers=A).status_code == 422)
ok("bad year refused", c.put(P, json={"founded": "19"}, headers=A).status_code == 422)
ok("bad size refused", c.put(P, json={"size": "huge"}, headers=A).status_code == 422)
ok("fake logo refused", c.put(P, json={"logo": "data:image/png;base64,AAAA"}, headers=A).status_code == 422)
full = {"slug": "Acme-Ltd", "public": True, "tagline": "We build", "about": "Builders in Abuja", "founded": "2019", "industry": "Construction", "size": "11-50",
        "rc_number": "RC 1234567", "city": "Abuja", "state": "FCT", "phone": "0800", "email": "hi@acme.ng", "logo": PNG,
        "leaders": [{"name": "Ada Obi", "role": "CEO"}], "services": [{"title": "Roads", "text": "Tarring"}], "projects": [{"title": "Wuse bridge", "client": "FCTA", "year": "2022"}],
        "awards": [{"title": "Best builder"}], "clients": ["FCTA", " ", "NNPC"]}
ok("hr saves profile", c.put(P, json=full, headers=D).status_code == 200)
p = c.get(P, headers=A).json()
ok("profile read back, slug lowercased, blank clients dropped", p["slug"] == "acme-ltd" and p["clients"] == ["FCTA", "NNPC"] and p["leaders"][0]["role"] == "CEO" and p["logo"])
ok("address is unique", c.put(f"/companies/{cid2}/profile", json={"slug": "acme-ltd"}, headers=E).status_code == 409)
ok("same company can keep its address", c.put(P, json=full, headers=A).status_code == 200)
ok("too many leaders refused", c.put(P, json={**full, "leaders": [{"name": "x"}] * 21}, headers=A).status_code == 422)

# public page
pub = c.get("/c/acme-ltd").json()
ok("public page needs no login and shows profile", pub["name"] == "Acme Ltd" and pub["rc_number"] == "RC 1234567" and pub["projects"][0]["title"] == "Wuse bridge" and pub["verified"] is False)
ok("unknown page is 404", c.get("/c/nope-co").status_code == 404)
ok("search finds it", [x["slug"] for x in c.get("/c?q=constr").json()] == ["acme-ltd"] and c.get("/c?city=lagos").json() == [])
ok("search hides private details", "about" not in c.get("/c?q=acme").json()[0])
c.put(P, json={**full, "public": False}, headers=A)
ok("private profile is not public", c.get("/c/acme-ltd").status_code == 404 and c.get("/c?q=acme").json() == [])
c.put(P, json=full, headers=A)

ok("public page carries brand colours, default if none set", pub["look"] == {"primary": "#0f6b56", "secondary": "#c99a2e", "font": "DM Sans"})
c.put(f"/brand/company:{cid}", json={"name": "Acme", "primary": "#112233", "secondary": "#445566", "font": "Fraunces"}, headers=A)
ok("brand colours follow the company brand kit", c.get("/c/acme-ltd").json()["look"] == {"primary": "#112233", "secondary": "#445566", "font": "Fraunces"})

# vault
V = f"/companies/{cid}/vault"
today = date.today()
soon = (today + timedelta(days=10)).isoformat(); past = (today - timedelta(days=3)).isoformat(); far = (today + timedelta(days=400)).isoformat()
ok("plain member cannot add", c.post(V, json={"title": "CAC", "file": PDF}, headers=B).status_code == 403)
ok("bad file refused", c.post(V, json={"title": "CAC", "file": "data:application/pdf;base64,AAAA"}, headers=A).status_code == 422)
ok("exe refused", c.post(V, json={"title": "CAC", "file": "data:application/zip;base64,AAAA"}, headers=A).status_code == 422)
ok("bad date refused", c.post(V, json={"title": "CAC", "expires": "31/12/2026"}, headers=A).status_code == 422)
ok("bad kind refused", c.post(V, json={"title": "CAC", "kind": "secret"}, headers=A).status_code == 422)
ok("too big refused", c.post(V, json={"title": "CAC", "file": "data:application/pdf;base64," + "A" * 2_700_000}, headers=A).status_code == 422)
d1 = c.post(V, json={"title": "CAC certificate", "kind": "cac_certificate", "visibility": "public", "number": "RC1", "file": PDF, "expires": far}, headers=A).json()["id"]
d2 = c.post(V, json={"title": "Tax clearance", "kind": "tax_clearance", "visibility": "private", "file": PNG, "expires": soon}, headers=D).json()["id"]
d3 = c.post(V, json={"title": "Staff handbook", "visibility": "staff"}, headers=A).json()["id"]
d4 = c.post(V, json={"title": "Old licence", "kind": "operating_licence", "visibility": "private", "expires": past}, headers=A).json()["id"]
L = {x["title"]: x for x in c.get(V, headers=A).json()["items"]}
ok("admin sees all four with statuses", len(L) == 4 and L["Tax clearance"]["status"] == "soon" and L["Old licence"]["status"] == "expired" and L["CAC certificate"]["status"] == "ok" and L["Staff handbook"]["status"] == "none")
ok("list never carries files", all("file" not in x for x in L.values()) and L["CAC certificate"]["has_file"] and L["CAC certificate"]["file_type"] == "application/pdf")
ok("member sees staff and public only", sorted(x["title"] for x in c.get(V, headers=B).json()["items"]) == ["CAC certificate", "Staff handbook"])
ok("member cannot open private doc", c.get(f"{V}/{d2}", headers=B).status_code == 403)
ok("member opens staff doc and public doc", c.get(f"{V}/{d3}", headers=B).status_code == 200 and c.get(f"{V}/{d1}", headers=B).json()["file"] == PDF)
ok("hr opens private doc", c.get(f"{V}/{d2}", headers=D).json()["file"] == PNG)
ok("outsider blocked", c.get(V, headers=E).status_code == 404 and c.get(f"{V}/{d1}", headers=E).status_code == 404)
ok("other company's doc id does not leak", c.get(f"/companies/{cid2}/vault/{d1}", headers=E).status_code == 404)
ok("member cannot edit or delete", c.put(f"{V}/{d1}", json={"title": "xx"}, headers=B).status_code == 403 and c.delete(f"{V}/{d1}", headers=B).status_code == 403)

# reminders: once each
def notes(): return [n["text"] for n in run(main.db.notifications.find({"link": f"/company/{cid}/profile"}).to_list(100))]
n1 = notes()
ok("admin told about soon and expired", any("Tax clearance expires in 10 days" in t for t in n1) and any("Old licence has expired" in t for t in n1))
ok("hr told too", len(run(main.db.notifications.find({"user": run(main.db.users.find_one({"username": "dee"}))["_id"], "link": f"/company/{cid}/profile"}).to_list(100))) == 2)
c.get(V, headers=A); c.get(V, headers=D)
ok("no repeat alerts", len(notes()) == len(n1) == 4)
ok("plain member gets no alerts", run(main.db.notifications.count_documents({"user": run(main.db.users.find_one({"username": "bola"}))["_id"], "link": f"/company/{cid}/profile"})) == 0)
ok("renewed date can warn again", c.put(f"{V}/{d4}", json={"title": "Old licence", "kind": "operating_licence", "expires": soon}, headers=A).status_code == 200)
c.get(V, headers=A)
ok("renewal alerts once more", len(notes()) == 6 or any("Old licence expires in 10" in t for t in notes()))
ok("edit without file keeps the file", c.put(f"{V}/{d2}", json={"title": "Tax clearance 2026", "kind": "tax_clearance", "expires": soon}, headers=A).status_code == 200 and c.get(f"{V}/{d2}", headers=A).json()["file"] == PNG)
ok("visibility change takes effect", c.put(f"{V}/{d2}", json={"title": "Tax clearance 2026", "visibility": "staff", "expires": soon}, headers=A).status_code == 200 and c.get(f"{V}/{d2}", headers=B).status_code == 200)

# public documents
ps = c.get("/c/acme-ltd").json()["documents"]
ok("public page lists only public docs, no files", [x["title"] for x in ps] == ["CAC certificate"] and "file" not in ps[0] and "days_left" not in ps[0])
ok("public doc downloads without login", c.get(f"/c/acme-ltd/docs/{d1}").json()["file"] == PDF)
ok("non-public doc is not downloadable", c.get(f"/c/acme-ltd/docs/{d3}").status_code == 404 and c.get(f"/c/acme-ltd/docs/{d2}").status_code == 404)
ok("audit logs vault actions", run(main.db.audit.count_documents({"space": f"company:{cid}", "action": "vault_add"})) == 4)
ok("delete doc", c.delete(f"{V}/{d3}", headers=A).status_code == 200 and c.get(f"{V}/{d3}", headers=A).status_code == 404)
run(main.db.limits.delete_many({}))
ok("100 document limit", all(c.post(V, json={"title": f"Doc {i}"}, headers=A).status_code == 200 for i in range(97)) and c.post(V, json={"title": "one too many"}, headers=A).status_code == 409)
run(main.db.limits.delete_many({}))
ok("account delete removes the vault", c.request("DELETE", "/me", json={"password": "password1"}, headers=A).status_code in (200, 204) and run(main.db.company_docs.count_documents({"company": main.ObjectId(cid)})) == 0)
