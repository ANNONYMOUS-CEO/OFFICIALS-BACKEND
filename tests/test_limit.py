import os, sys
os.environ.update(SECRET_KEY="t"*32, MONGODB_URL="mongodb://x", FRONTEND_URL="http://localhost:3000")
import mongomock_motor, motor.motor_asyncio as m
m.AsyncIOMotorClient = mongomock_motor.AsyncMongoMockClient
sys.path.insert(0,os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import main
from fastapi.testclient import TestClient
main.app.router.on_startup.clear()
c=TestClient(main.app)
def ok(n,cond): print(("PASS " if cond else "FAIL ")+n); cond or sys.exit(1)
A={"x-forwarded-for":"1.1.1.1, 9.9.9.9"}; B={"x-forwarded-for":"1.1.1.1, 8.8.8.8"}
codes=[c.post("/login",json={"email":"a@b.co","password":"wrongpass"},headers=A).status_code for _ in range(22)]
ok("20 wrong logins answered 401, then 429",codes[:20]==[401]*20 and codes[20:]==[429,429])
ok("another address is not blocked",c.post("/login",json={"email":"a@b.co","password":"wrongpass"},headers=B).status_code==401)
ok("a fake left-hand address cannot dodge the limit",c.post("/login",json={"email":"a@b.co","password":"x"},headers={"x-forwarded-for":"5.5.5.5, 9.9.9.9"}).status_code==429)
r=c.post("/login",json={"email":"a@b.co","password":"x"},headers=A); ok("message is plain",r.json()["detail"].startswith("Too many tries"))
regs=[c.post("/register",json={"email":f"u{i}@x.com","username":f"user{i}","password":"password1"},headers=B).status_code for i in range(22)]
ok("register limited to 20 per hour",regs[:20]==[200]*20 and regs[20]==429)
ok("normal use unaffected (feed)",c.get("/feed",headers=A).status_code==200)
print("LIMITS OK")
