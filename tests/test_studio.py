import os, sys, asyncio, base64, json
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
A = reg("ada@x.com", "ada"); B = reg("bola@x.com", "bola"); D = reg("dee@x.com", "dee")
PNG = "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 40).decode()
page = json.dumps({"version": "6", "objects": [{"type": "Textbox", "text": "{{company}}"}]})
D1 = {"name": "Letterhead", "size": "a4", "w": 794, "h": 1123, "pages": [page], "thumb": "data:image/jpeg;base64,AAAA"}
c.post("/businesses", json={"slug": "ada-shop", "name": "Ada Shop"}, headers=A)
cid = c.post("/companies", json={"name": "Acme Ltd"}, headers=A).json()["id"]
c.post(f"/companies/{cid}/invite", json={"username": "bola"}, headers=A); c.post(f"/companies/{cid}/respond", json={"accept": True}, headers=B)
c.post(f"/companies/{cid}/invite", json={"username": "dee"}, headers=A); c.post(f"/companies/{cid}/respond", json={"accept": True}, headers=D)
c.put(f"/companies/{cid}/members/dee/role", json={"role": "hr"}, headers=A)

# brand kit
ok("needs login", c.get("/brand/personal").status_code in (401, 403))
b = c.get("/brand/personal", headers=A).json()
ok("default brand", b["primary"] == "#0f6b56" and b["font"] == "DM Sans" and b["logo"] is None)
ok("bad colour refused", c.put("/brand/personal", json={"primary": "green"}, headers=A).status_code == 422)
ok("bad font refused", c.put("/brand/personal", json={"font": "Comic Sans"}, headers=A).status_code == 422)
ok("fake logo refused", c.put("/brand/personal", json={"logo": "data:image/png;base64,AAAA"}, headers=A).status_code == 422)
ok("brand saved", c.put("/brand/personal", json={"name": "Ada Obi", "primary": "#112233", "logo": PNG, "phone": "0801"}, headers=A).status_code == 200)
b = c.get("/brand/personal", headers=A).json()
ok("brand read back", b["name"] == "Ada Obi" and b["primary"] == "#112233" and b["logo"])
ok("personal brand is private to each person", c.get("/brand/personal", headers=B).json()["name"] == "")
ok("cannot read another's business brand", c.get("/brand/business:ada-shop", headers=B).status_code == 404)
ok("owner saves business brand", c.put("/brand/business:ada-shop", json={"name": "Ada Shop"}, headers=A).status_code == 200)
ok("plain member cannot use company studio", c.get(f"/brand/company:{cid}", headers=B).status_code == 403)
ok("hr can use company studio", c.put(f"/brand/company:{cid}", json={"name": "Acme Ltd", "reg_no": "RC 1234567"}, headers=D).status_code == 200)
ok("admin reads what hr saved", c.get(f"/brand/company:{cid}", headers=A).json()["reg_no"] == "RC 1234567")
ok("unknown space refused", c.get("/brand/thing:1", headers=A).status_code == 404)

# designs
ok("bad design json refused", c.post("/designs?space=personal", json={**D1, "pages": ["not json"]}, headers=A).status_code == 422)
ok("thumb must be jpeg", c.post("/designs?space=personal", json={**D1, "thumb": "data:image/png;base64,AA"}, headers=A).status_code == 422)
ok("too many pages refused", c.post("/designs?space=personal", json={**D1, "pages": [page] * 21}, headers=A).status_code == 422)
ok("too big refused", c.post("/designs?space=personal", json={**D1, "pages": [json.dumps({"x": "a" * 4_100_000})]}, headers=A).status_code == 422)
did = c.post("/designs?space=personal", json=D1, headers=A).json()["id"]
ok("lists without page data", c.get("/designs?space=personal", headers=A).json()[0]["name"] == "Letterhead" and "pages" not in c.get("/designs?space=personal", headers=A).json()[0])
ok("list shows page count", c.get("/designs?space=personal", headers=A).json()[0]["pages_count"] == 1)
ok("opens with pages", c.get(f"/designs/{did}", headers=A).json()["pages"] == [page])
ok("personal designs are private", c.get("/designs?space=personal", headers=B).json() == [] and c.get(f"/designs/{did}", headers=B).status_code == 404)
ok("others cannot edit or delete", c.put(f"/designs/{did}", json=D1, headers=B).status_code == 404 and c.delete(f"/designs/{did}", headers=B).status_code == 404)
ok("update saves 2 pages", c.put(f"/designs/{did}", json={**D1, "name": "Letterhead v2", "pages": [page, page]}, headers=A).status_code == 200
   and c.get(f"/designs/{did}", headers=A).json()["pages_count"] == 2 and c.get("/designs?space=personal", headers=A).json()[0]["name"] == "Letterhead v2")
cd = c.post(f"/designs?space=company:{cid}", json=D1, headers=D).json()["id"]
ok("company design visible to admin", c.get(f"/designs?space=company:{cid}", headers=A).json()[0]["id"] == cd)
ok("plain member cannot list company designs", c.get(f"/designs?space=company:{cid}", headers=B).status_code == 403)
ok("member cannot open company design by id", c.get(f"/designs/{cd}", headers=B).status_code == 403)
ok("business designs", c.post("/designs?space=business:ada-shop", json=D1, headers=A).status_code == 200 and c.post("/designs?space=business:ada-shop", json=D1, headers=B).status_code == 404)
run(main.db.limits.delete_many({}))
for i in range(39): c.post("/designs?space=personal", json=D1, headers=A)
run(main.db.limits.delete_many({}))
ok("limit of 40 designs", c.post("/designs?space=personal", json=D1, headers=A).status_code == 409)
ok("delete design", c.delete(f"/designs/{did}", headers=A).status_code == 200 and c.get(f"/designs/{did}", headers=A).status_code == 404)

# PIN gate covers company studio
c.put(f"/spaces/company:{cid}/pin", json={"pin": "4821", "password": "password1"}, headers=D)
ok("company studio needs PIN once set", c.get(f"/brand/company:{cid}", headers=D).status_code == 403)
tk = c.post(f"/spaces/company:{cid}/unlock", json={"pin": "4821"}, headers=D).json()["space_token"]
ok("opens with token", c.get(f"/brand/company:{cid}", headers={**D, "X-Space-Token": tk}).status_code == 200)

# deletion
bid = run(main.db.users.find_one({"username": "ada"}))["_id"]
ok("owner deletes account", c.request("DELETE", "/me", json={"password": "password1"}, headers=A).status_code == 200)
ok("designs and brands removed", run(main.db.designs.count_documents({})) == 0 and run(main.db.brands.count_documents({})) == 0)
