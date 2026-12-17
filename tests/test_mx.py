import os, sys
os.environ.update(SECRET_KEY="t"*32, MONGODB_URL="mongodb://x", FRONTEND_URL="https://s.example.com")
import mongomock_motor, motor.motor_asyncio as m
m.AsyncIOMotorClient = mongomock_motor.AsyncMongoMockClient
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import main, dns.resolver as R
from fastapi.testclient import TestClient
main.app.router.on_startup.clear(); c = TestClient(main.app)
def ok(n,x): print(("PASS " if x else "FAIL ")+n); x or sys.exit(1)
class Ans: pass
world={"good.com":{"MX"}, "gmail.com":{"MX"}}
broken=[False]
def fake(name,kind,lifetime=3):
    if broken[0]: raise R.LifetimeTimeout() if hasattr(R,"LifetimeTimeout") else TimeoutError()
    if kind in world.get(name,()): return Ans()
    if name in world: raise R.NoAnswer()
    raise R.NXDOMAIN()
R.resolve=fake
reg=lambda e,u: c.post("/register",json={"email":e,"username":u,"password":"password1"})
r=reg("a@nodomain.zz","abc"); ok("missing domain refused, clear message", r.status_code==422 and "check the spelling" in r.json()["detail"])
ok("domain with a mail server accepted", reg("a@good.com","bcd").status_code==200)
broken[0]=True; main._domain_cache.clear()
ok("DNS outage never blocks people", reg("z@whatever.org","cde").status_code==200)
broken[0]=False; main._domain_cache.clear(); world["gmail.com"]=set()
ok("if our own DNS looks broken (control fails) let through", reg("q@other.net","def").status_code==200)
print("OK")
