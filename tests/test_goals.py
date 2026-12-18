import os, sys
os.environ.update(SECRET_KEY="t"*32, MONGODB_URL="mongodb://x", FRONTEND_URL="https://s.example.com")
import mongomock_motor, motor.motor_asyncio as m
m.AsyncIOMotorClient = mongomock_motor.AsyncMongoMockClient
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import main
from fastapi.testclient import TestClient
main.app.router.on_startup.clear()
M = main
c = TestClient(main.app)
bad = 0
def ck(n, ok):
    global bad
    print(("PASS " if ok else "FAIL ") + n); bad += (not ok)
r = c.post("/register", json={"email": "g@x.co", "password": "goodpass1", "username": "goal1"})
h = {"Authorization": "Bearer " + r.json()["token"]}
ck("new user has no goals", c.get("/me", headers=h).json()["goals"] == [])
r = c.put("/me/goals", headers=h, json={"goals": ["work", "buy", "work", "evil"]})
ck("unknown and duplicate goals dropped", r.json()["goals"] == ["work", "buy"])
ck("goals come back in /me", c.get("/me", headers=h).json()["goals"] == ["work", "buy"])
ck("empty list clears", c.put("/me/goals", headers=h, json={"goals": []}).json()["goals"] == [])
ck("needs login", c.put("/me/goals", json={"goals": ["work"]}).status_code in (401, 403))
sys.exit(1 if bad else 0)
