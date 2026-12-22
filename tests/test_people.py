import os, sys, asyncio
os.environ.update(SECRET_KEY="t"*32, MONGODB_URL="mongodb://x", FRONTEND_URL="https://s.example.com")
import mongomock_motor, motor.motor_asyncio as m
m.AsyncIOMotorClient = mongomock_motor.AsyncMongoMockClient
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import main
from fastapi.testclient import TestClient
main.app.router.on_startup.clear(); main._domain_cache["x.com"] = True
c = TestClient(main.app)
def ok(n, x): print(("PASS " if x else "FAIL ") + n); x or sys.exit(1)
def reg(e, u, name=""):
    r = c.post("/register", json={"email": e, "username": u, "password": "password1", "full_name": name}); return {"Authorization": "Bearer " + r.json()["token"]}
A = reg("ada@x.com", "ada", "Ada Obi"); B = reg("bola@x.com", "bola", "Bola Musa")
c.post("/companies", json={"name": "Zenith Works Ltd"}, headers=B)
r = c.get("/people/search?q=bola", headers=A).json()
ok("find by username", [x["username"] for x in r] == ["bola"])
ok("find by full name", [x["username"] for x in c.get("/people/search?q=musa", headers=A).json()] == ["bola"])
r = c.get("/people/search?q=zenith", headers=A).json()
ok("find by company name", r and r[0]["username"] == "bola" and "Company: Zenith Works Ltd" in r[0]["about"])
ok("not myself", c.get("/people/search?q=ada", headers=A).json() == [])
ok("no email or phone shown", all("email" not in x and "phone" not in x for x in c.get("/people/search?q=bola", headers=A).json()))
ok("needs sign-in", c.get("/people/search?q=bola").status_code in (401, 403))
o = c.post("/conversations/open", json={"username": "bola"}, headers=A); ok("open a chat with no first message", o.status_code == 200)
o2 = c.post("/conversations/open", json={"username": "bola"}, headers=B if False else A); ok("same chat reopens", o2.json()["id"] == o.json()["id"])
ok("send first message", c.post(f"/conversations/{o.json()['id']}/messages", json={"text": "Hello"}, headers=A).status_code == 200)
ok("other side sees chat", len(c.get("/conversations", headers=B).json()) == 1)
ok("cannot message myself", c.post("/conversations/open", json={"username": "ada"}, headers=A).status_code == 422)
ok("unknown name", c.post("/conversations/open", json={"username": "nobody"}, headers=A).status_code == 404)
print("ALL PASS")
