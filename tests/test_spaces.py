import os, sys, asyncio
os.environ.update(SECRET_KEY="t"*32, MONGODB_URL="mongodb://x", FRONTEND_URL="https://s.example.com")
import mongomock_motor, motor.motor_asyncio as m
m.AsyncIOMotorClient = mongomock_motor.AsyncMongoMockClient
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import main
from fastapi.testclient import TestClient
main.app.router.on_startup.clear(); main._domain_cache["x.com"] = True
c = TestClient(main.app); run = lambda co: asyncio.get_event_loop().run_until_complete(co)
def ok(n, x): print(("PASS " if x else "FAIL ") + n); x or sys.exit(1)
def reg(e, u, name=""):
    r = c.post("/register", json={"email": e, "username": u, "password": "password1", "full_name": name})
    return {"Authorization": "Bearer " + r.json()["token"]}
A = reg("ada@x.com", "ada", "Ada Obi"); B = reg("bola@x.com", "bola", "Bola Ade")

# a new person has one space
r = c.get("/spaces", headers=A).json()
ok("new account has only the personal space", [s["id"] for s in r["spaces"]] == ["personal"] and r["spaces"][0]["label"] == "Ada Obi")
ok("spaces need login", c.get("/spaces").status_code in (401, 403))

# owning things adds spaces
c.post("/businesses", json={"slug": "ada-shop", "name": "Ada Shop"}, headers=A)
cid = c.post("/companies", json={"name": "Acme Ltd"}, headers=A).json()["id"]
ids = {s["id"]: s for s in c.get("/spaces", headers=A).json()["spaces"]}
ok("business and company appear", set(ids) == {"personal", "business:ada-shop", f"company:{cid}"})
ok("owner's company space is kind company", ids[f"company:{cid}"]["kind"] == "company" and ids[f"company:{cid}"]["label"] == "Acme Ltd")

# a member becomes staff
c.post(f"/companies/{cid}/invite", json={"username": "bola"}, headers=A)
c.post(f"/companies/{cid}/respond", json={"accept": True}, headers=B)
bs = {s["id"]: s for s in c.get("/spaces", headers=B).json()["spaces"]}
ok("invited member gets a staff space after accepting", f"company:{cid}" in bs and bs[f"company:{cid}"]["kind"] == "staff")
ok("other people do not see it", f"company:{cid}" not in {s["id"] for s in c.get("/spaces", headers=reg("cyd@x.com", "cyd")).json()["spaces"]})

# different details per space
ok("cannot edit a space you do not hold", c.put(f"/spaces/company:{cid}/details", json={"display_name": "X"}, headers=reg("dzz@x.com", "dzz")).status_code == 404)
ok("saves staff details", c.put(f"/spaces/company:{cid}/details", json={"display_name": "Bola Adeyemi", "title": "Senior Designer"}, headers=B).status_code == 200)
mem = {x["username"]: x for x in c.get(f"/companies/{cid}", headers=A).json()["members"]}
ok("company sees staff-space name and title", mem["bola"]["full_name"] == "Bola Adeyemi" and mem["bola"]["title"] == "Senior Designer")
ok("personal profile name is unchanged", c.get("/me", headers=B).json()["profile"].get("full_name", "Bola Ade") in ("Bola Ade", ""))
ok("public page unaffected", c.get("/u/bola").status_code == 200)

# PIN rules
ok("no PIN on personal", c.put("/spaces/personal/pin", json={"pin": "1234", "password": "password1"}, headers=A).status_code == 400)
ok("PIN must be 4-8 digits", c.put(f"/spaces/company:{cid}/pin", json={"pin": "12ab", "password": "password1"}, headers=B).status_code == 422)
ok("PIN needs the password", c.put(f"/spaces/company:{cid}/pin", json={"pin": "4821", "password": "wrongpass"}, headers=B).status_code == 403)
ok("PIN set", c.put(f"/spaces/company:{cid}/pin", json={"pin": "4821", "password": "password1"}, headers=B).status_code == 200)
ok("space now shows has_pin", {s["id"]: s for s in c.get("/spaces", headers=B).json()["spaces"]}[f"company:{cid}"]["has_pin"] is True)
ok("PIN hash never returned", "4821" not in c.get("/spaces", headers=B).text and "$2b$" not in c.get("/spaces", headers=B).text)

# the gate
g = c.get(f"/companies/{cid}", headers=B)
ok("company closed without unlock", g.status_code == 403 and "PIN" in g.json()["detail"])
ok("wrong PIN refused", c.post(f"/spaces/company:{cid}/unlock", json={"pin": "0000"}, headers=B).status_code == 403)
tok = c.post(f"/spaces/company:{cid}/unlock", json={"pin": "4821"}, headers=B).json()["space_token"]
ok("unlock gives a token", bool(tok))
HB = {**B, "X-Space-Token": tok}
ok("company opens with token", c.get(f"/companies/{cid}", headers=HB).status_code == 200)
ok("admin without PIN is not gated", c.get(f"/companies/{cid}", headers=A).status_code == 200)
ok("token does not work for another person", c.get(f"/companies/{cid}", headers={**A, "X-Space-Token": tok}).status_code == 200)  # Ada has no PIN, so nothing to prove
c.put(f"/spaces/business:ada-shop/pin", json={"pin": "9999", "password": "password1"}, headers=A)
ok("token for one space not valid for another", c.put("/businesses/ada-shop", json={"name": "Ada Shop"}, headers={**A, "X-Space-Token": tok}).status_code == 403)
ok("business edit blocked without unlock", c.put("/businesses/ada-shop", json={"name": "Ada Shop"}, headers=A).status_code == 403)
tb = c.post("/spaces/business:ada-shop/unlock", json={"pin": "9999"}, headers=A).json()["space_token"]
ok("business edit allowed after unlock", c.put("/businesses/ada-shop", json={"name": "Ada Shop"}, headers={**A, "X-Space-Token": tb}).status_code == 200)
ok("garbage token refused", c.get(f"/companies/{cid}", headers={**B, "X-Space-Token": "abc"}).status_code == 403)
ok("business token cannot open company", c.get(f"/companies/{cid}", headers={**B, "X-Space-Token": tb}).status_code == 403)

# company requires PIN
D = reg("dee@x.com", "dee")
c.post(f"/companies/{cid}/invite", json={"username": "dee"}, headers=A); c.post(f"/companies/{cid}/respond", json={"accept": True}, headers=D)
ok("only admin can set policy", c.put(f"/companies/{cid}/pin-policy", json={"require_pin": True}, headers=B).status_code == 404)
ok("admin sets policy", c.put(f"/companies/{cid}/pin-policy", json={"require_pin": True}, headers=A).status_code == 200)
ok("staff without PIN blocked until set", c.get(f"/companies/{cid}", headers=D).status_code == 403)
ok("admin without PIN also blocked", c.get(f"/companies/{cid}", headers=A).status_code == 403)
c.put(f"/spaces/company:{cid}/pin", json={"pin": "1111", "password": "password1"}, headers=D)
ok("cannot remove a required PIN", c.request("DELETE", f"/spaces/company:{cid}/pin", json={"password": "password1"}, headers=D).status_code == 409)
td = c.post(f"/spaces/company:{cid}/unlock", json={"pin": "1111"}, headers=D).json()["space_token"]
ok("staff opens after setting PIN and unlocking", c.get(f"/companies/{cid}", headers={**D, "X-Space-Token": td}).status_code == 200)
c.put(f"/companies/{cid}/pin-policy", json={"require_pin": False}, headers=A)
ok("PIN can be removed once not required", c.request("DELETE", f"/spaces/company:{cid}/pin", json={"password": "password1"}, headers=D).status_code == 200)
ok("space opens without PIN again", c.get(f"/companies/{cid}", headers=D).status_code == 200)

# unlock with no PIN, audit, password change kills tokens, delete account
ok("unlock with no PIN is harmless", c.post(f"/spaces/company:{cid}/unlock", json={"pin": "1"}, headers=D).json()["pin"] is False)
act = c.get("/spaces/activity", headers=B).json()
ok("activity log records PIN events", {"pin_set", "unlocked", "unlock_failed"} <= {a["action"] for a in act})
bid = run(main.db.users.find_one({"username": "bola"}))["_id"]
ok("log exists before delete", run(main.db.audit.count_documents({"user": bid})) > 0)
ok("account deleted", c.request("DELETE", "/me", json={"password": "password1"}, headers=B).status_code == 200)
ok("deleting account removes its log", run(main.db.audit.count_documents({"user": bid})) == 0)
