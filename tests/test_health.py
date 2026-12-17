import os, sys
os.environ.update(SECRET_KEY="t"*32, MONGODB_URL="mongodb://x", FRONTEND_URL="https://s.example.com")
import mongomock_motor, motor.motor_asyncio as m
m.AsyncIOMotorClient = mongomock_motor.AsyncMongoMockClient
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import main
from fastapi.testclient import TestClient
main.app.router.on_startup.clear()
c = TestClient(main.app)
def ok(n, x): print(("PASS " if x else "FAIL ") + n); x or sys.exit(1)
r = c.get("/health")
ok("health returns ok without login", r.status_code == 200 and r.json() == {"ok": True})
