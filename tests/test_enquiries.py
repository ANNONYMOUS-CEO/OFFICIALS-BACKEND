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
def reg(e, u, name):
    r = c.post("/register", json={"email": e, "username": u, "password": "password1", "full_name": name}); return {"Authorization": "Bearer " + r.json()["token"]}
A = reg("a@x.com", "amaka", "Amaka Obi"); B = reg("b@x.com", "bola", "Bola Ade")
E = {"to_user": "amaka", "name": "Visitor Vee", "contact": "08031234567", "text": "Can you design a logo for me?"}
ok("visitor can write to a person without an account", c.post("/enquiries", json=E).status_code == 200)
ok("email contact accepted", c.post("/enquiries", json={**E, "contact": "vee@example.com"}).status_code == 200)
ok("no way to reach the visitor is refused", c.post("/enquiries", json={**E, "contact": "hello"}).status_code == 422)
ok("bad email refused", c.post("/enquiries", json={**E, "contact": "a@b"}).status_code == 422)
ok("both targets refused", c.post("/enquiries", json={**E, "to_business": "x"}).status_code == 422)
ok("no target refused", c.post("/enquiries", json={k: v for k, v in E.items() if k != "to_user"}).status_code == 422)
ok("unknown person 404", c.post("/enquiries", json={**E, "to_user": "nobody"}).status_code == 404)
ok("robot box filled is silently dropped", c.post("/enquiries", json={**E, "website": "http://spam"}).status_code == 200)
r = c.get("/me/enquiries", headers=A).json()
ok("owner sees exactly the two real enquiries", len(r["items"]) == 2 and r["unread"] == 2)
ok("each carries the safety warning", all("Be careful" in i["warning"] for i in r["items"]) and "Be careful" in r["warning"])
ok("other users see none", c.get("/me/enquiries", headers=B).json()["items"] == [])
ok("anonymous cannot read the inbox", c.get("/me/enquiries").status_code in (401, 403))
ok("owner got a notification", run(main.db.notifications.count_documents({"link": "/enquiries"})) == 2)
eid = r["items"][0]["id"]
ok("someone else cannot mark it read", c.post(f"/me/enquiries/{eid}/read", headers=B).status_code == 404)
ok("owner marks read", c.post(f"/me/enquiries/{eid}/read", headers=A).status_code == 200 and c.get("/me/enquiries", headers=A).json()["unread"] == 1)
ok("someone else cannot delete it", c.delete(f"/me/enquiries/{eid}", headers=B).status_code == 404)
ok("owner deletes", c.delete(f"/me/enquiries/{eid}", headers=A).status_code == 200 and len(c.get("/me/enquiries", headers=A).json()["items"]) == 1)
# business target
run(main.db.users.update_one({"username": "bola"}, {"$set": {"email_verified": True}}))
bz = c.post("/businesses", json={"slug": "bola-prints", "name": "Bola Prints", "city": "Abuja", "phone": "08030000000"}, headers=B)
slug = bz.json().get("slug")
ok("business created", bool(slug))
run(main.db.limits.delete_many({})); rr = c.post("/enquiries", json={"to_business": slug, "name": "Vee", "contact": "08031234567", "text": "Price for 100 flyers?"}); print(rr.status_code, rr.text[:200]); ok("visitor writes to a business", rr.status_code == 200)
ok("business owner receives it", c.get("/me/enquiries", headers=B).json()["items"][0]["about"] == "Bola Prints")
# message search
for u in ("amaka", "bola"): run(main.db.users.update_one({"username": u}, {"$set": {"email_verified": True}}))
r = c.post("/conversations", json={"username": "bola", "text": "Hello about the blue brochure"}, headers=A)
ok("chat started", r.status_code == 200)
ok("search finds by words inside a message", len(c.get("/conversations?q=brochure", headers=A).json()) == 1)
ok("search finds by the other person's name", len(c.get("/conversations?q=bola", headers=A).json()) == 1)
ok("search with no match is empty", c.get("/conversations?q=zebra", headers=A).json() == [])
ok("search is private to the member", c.get("/conversations?q=brochure", headers=reg("c@x.com", "carl", "Carl")).json() == [])
ok("empty search lists everything", len(c.get("/conversations", headers=A).json()) == 1)
ok("regex characters are safe", c.get("/conversations?q=.*(", headers=A).status_code == 200)
for _ in range(10): rl = c.post("/enquiries", json=E)
ok("a visitor cannot flood (rate limit)", rl.status_code == 429)
