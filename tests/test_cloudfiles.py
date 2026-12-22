import os, sys, json
os.environ.update(SECRET_KEY="t"*32, MONGODB_URL="mongodb://x", FRONTEND_URL="https://s.example.com")
import mongomock_motor, motor.motor_asyncio as m
m.AsyncIOMotorClient = mongomock_motor.AsyncMongoMockClient
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import main, cloudfiles
from fastapi.testclient import TestClient
main.app.router.on_startup.clear(); main._domain_cache["x.com"] = True
c = TestClient(main.app)
def ok(n, x): print(("PASS " if x else "FAIL ") + n); x or sys.exit(1)
def reg(u): r = c.post("/register", json={"email": u + "@x.com", "username": u, "password": "password1", "full_name": u}); return {"Authorization": "Bearer " + r.json()["token"]}
A, B = reg("amaka"), reg("bola")
ok("anonymous cannot use the cloud", c.get("/cloud/files").status_code in (401, 403))
doc = json.dumps({"pages": ["<div>Hello</div>"] * 3})
r = c.put("/cloud/files/doc/abc123", json={"name": "Leave letter", "data": doc}, headers=A); ok("save a document", r.status_code == 200 and r.json()["size"] > 0)
r = c.get("/cloud/files", headers=A).json(); ok("it is listed with name, size, quota", len(r["items"]) == 1 and r["items"][0]["name"] == "Leave letter" and r["quota"] == 50 * 1024 * 1024 and r["used"] > 0)
ok("and comes back exactly", c.get("/cloud/files/doc/abc123", headers=A).json()["data"] == doc)
c.put("/cloud/files/doc/abc123", json={"name": "Leave letter v2", "data": doc + " "}, headers=A); ok("saving again updates, not duplicates", len(c.get("/cloud/files", headers=A).json()["items"]) == 1)
ok("another person cannot see it", c.get("/cloud/files", headers=B).json()["items"] == [] and c.get("/cloud/files/doc/abc123", headers=B).status_code == 404)
ok("bad kind or id refused", c.put("/cloud/files/virus/abc123", json={"name": "x", "data": "{}"}, headers=A).status_code == 422 and c.put("/cloud/files/doc/a!", json={"name": "x", "data": "{}"}, headers=A).status_code == 422)
cloudfiles.FREE_MB = 0
import random; big = "".join(random.choice("abcdefghijklmnopqrstuvwxyz0123456789") for _ in range(200000))
cloudfiles.FREE_MB = 1
for i in range(8): c.put(f"/cloud/files/clip/clip{i:03d}", json={"name": "p", "data": big * 1}, headers=A)
r = c.put("/cloud/files/clip/clipzzz", json={"name": "p", "data": big * 3}, headers=A); ok("over the free space says so (413)", r.status_code == 413 and "full" in r.json()["detail"])
ok("delete works", c.delete("/cloud/files/doc/abc123", headers=A).status_code == 200 and c.get("/cloud/files/doc/abc123", headers=A).status_code == 404)
print("ALL PASS")
