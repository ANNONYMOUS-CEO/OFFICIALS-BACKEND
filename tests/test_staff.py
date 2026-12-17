import os, sys, asyncio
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
A = reg("ada@x.com", "ada"); B = reg("bola@x.com", "bola"); D = reg("dee@x.com", "dee"); E = reg("eve@x.com", "eve"); F = reg("fay@x.com", "fay")
cid = c.post("/companies", json={"name": "Acme Works Ltd"}, headers=A).json()["id"]
for u, H, role in (("bola", B, "member"), ("dee", D, "hr"), ("fay", F, "member")):
    c.post(f"/companies/{cid}/invite", json={"username": u}, headers=A); c.post(f"/companies/{cid}/respond", json={"accept": True}, headers=H)
    if role == "hr": c.put(f"/companies/{cid}/members/dee/role", json={"role": "hr"}, headers=A)
c.post(f"/companies/{cid}/invite", json={"username": "eve"}, headers=A)   # invited only
S = f"/companies/{cid}/staff"

# directory
d = c.get(S, headers=B).json()
ok("member sees active staff only, with staff numbers", sorted(x["username"] for x in d["items"]) == ["ada", "bola", "dee", "fay"] and all(x["staff_no"].startswith("AWL-") for x in d["items"]))
ok("staff numbers unique", len({x["staff_no"] for x in d["items"]}) == 4)
ok("plain member gets no card info", all("card" not in x for x in d["items"]) and d["can_edit"] is False)
ok("outsider blocked", c.get(S, headers=E).status_code == 404)
ok("numbers stay the same on the next load", {x["username"]: x["staff_no"] for x in c.get(S, headers=A).json()["items"]} == {x["username"]: x["staff_no"] for x in d["items"]})

# edit
ok("plain member cannot edit", c.put(f"{S}/bola", json={"position": "Engineer"}, headers=B).status_code == 403)
ok("hr edits position, department, manager", c.put(f"{S}/bola", json={"position": "Engineer", "department": "Works", "manager": "ada", "joined": "2024-03-01"}, headers=D).status_code == 200)
ok("manager must be staff", c.put(f"{S}/bola", json={"manager": "eve"}, headers=D).status_code == 404)
ok("no self reporting", c.put(f"{S}/bola", json={"manager": "bola"}, headers=D).status_code == 422)
c.put(f"{S}/fay", json={"position": "Intern", "manager": "bola"}, headers=D)
ok("no reporting loops", c.put(f"{S}/ada", json={"position": "CEO", "manager": "fay"}, headers=D).status_code == 422)
ok("bad date refused", c.put(f"{S}/bola", json={"joined": "1/2/2024"}, headers=D).status_code == 422)
r = {x["username"]: x for x in c.get(S, headers=B).json()["items"]}
ok("directory shows the saved details", r["bola"]["position"] == "Engineer" and r["bola"]["manager"] == "ada" and r["bola"]["joined"] == "2024-03-01" and r["fay"]["manager"] == "bola")

# cards
ok("plain member cannot issue", c.post(f"{S}/bola/card", json={}, headers=B).status_code == 403)
ok("cannot issue to someone only invited", c.post(f"{S}/eve/card", json={}, headers=A).status_code == 404)
ok("past expiry refused", c.post(f"{S}/bola/card", json={"expires": "2020-01-01"}, headers=A).status_code == 422)
k = c.post(f"{S}/bola/card", json={}, headers=D).json()
ok("card issued with token, number and a year of life", len(k["token"]) >= 12 and k["staff_no"] == r["bola"]["staff_no"] and k["expires"] > (date.today() + timedelta(days=360)).isoformat())
v = c.get(f"/verify/card/{k['token']}").json()          # no login
ok("anyone can verify a good card", v["valid"] and v["company"] == "Acme Works Ltd" and v["position"] == "Engineer" and v["department"] == "Works" and v["staff_no"] == k["staff_no"])
ok("unknown token is not valid", c.get("/verify/card/nothing").json() == {"valid": False, "reason": "not_found"})
ok("managers see card state", {x["username"]: x["card"] for x in c.get(S, headers=A).json()["items"]}["bola"] == "active")
k2 = c.post(f"{S}/bola/card", json={}, headers=A).json()
ok("new card replaces old", c.get(f"/verify/card/{k['token']}").json()["reason"] == "revoked" and c.get(f"/verify/card/{k2['token']}").json()["valid"])
v = c.get(f"/verify/card/{k['token']}").json()
ok("revoked card leaks no personal details", "name" not in v and "photo" not in v and "position" not in v)
ok("revoke", c.post(f"{S}/bola/card/revoke", headers=D).status_code == 200 and c.get(f"/verify/card/{k2['token']}").json()["reason"] == "revoked")
ok("revoke with no card is 404", c.post(f"{S}/bola/card/revoke", headers=D).status_code == 404)
k3 = c.post(f"{S}/bola/card", json={}, headers=A).json()
run(main.db.id_cards.update_one({"token": k3["token"]}, {"$set": {"expires": "2020-01-01"}}))
ok("expired card is not valid", c.get(f"/verify/card/{k3['token']}").json()["reason"] == "expired")
k4 = c.post(f"{S}/bola/card", json={}, headers=A).json()
c.delete(f"/companies/{cid}/members/bola", headers=A)
ok("card stops working when the person is removed", c.get(f"/verify/card/{k4['token']}").json() == {**c.get(f"/verify/card/{k4['token']}").json(), "valid": False, "reason": "revoked"} and "name" not in c.get(f"/verify/card/{k4['token']}").json())
c.post(f"/companies/{cid}/invite", json={"username": "bola"}, headers=A); c.post(f"/companies/{cid}/respond", json={"accept": True}, headers=B)

# bulk
b = c.post(f"/companies/{cid}/cards/bulk", headers=D).json()["items"]
ok("bulk gives every active member a card", sorted(x["username"] for x in b) == ["ada", "bola", "dee", "fay"] and all(x["token"] for x in b))
b2 = c.post(f"/companies/{cid}/cards/bulk", headers=D).json()["items"]
ok("bulk again reuses valid cards", {x["username"]: x["token"] for x in b} == {x["username"]: x["token"] for x in b2})
ok("plain member cannot bulk", c.post(f"/companies/{cid}/cards/bulk", headers=B).status_code == 403)
ok("audit has card actions", run(main.db.audit.count_documents({"space": f"company:{cid}", "action": "card_issue"})) >= 7)
ok("account delete removes records and cards", c.request("DELETE", "/me", json={"password": "password1"}, headers=A).status_code in (200, 204) and run(main.db.id_cards.count_documents({"company": main.ObjectId(cid)})) == 0 and run(main.db.company_staff.count_documents({"company": main.ObjectId(cid)})) == 0)
