import os, sys, asyncio
os.environ.update(SECRET_KEY="t"*32, MONGODB_URL="mongodb://x", FRONTEND_URL="https://s.example.com", ADMIN_EMAILS="boss@x.com")
import mongomock_motor, motor.motor_asyncio as m
m.AsyncIOMotorClient = mongomock_motor.AsyncMongoMockClient
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import main
from fastapi.testclient import TestClient
main.app.router.on_startup.clear(); main._domain_cache["x.com"]=True
c=TestClient(main.app)
run=lambda co: asyncio.get_event_loop().run_until_complete(co)
def ok(n,x): print(("PASS " if x else "FAIL ")+n); x or sys.exit(1)
def reg(e,u):
    r=c.post("/register",json={"email":e,"username":u,"password":"password1"}); return {"Authorization":"Bearer "+r.json()["token"]}
A=reg("ada@x.com","ada"); B=reg("bola@x.com","bola"); BOSS=reg("boss@x.com","boss")
c.post("/businesses",json={"slug":"ada-shop","name":"Ada Shop"},headers=A); c.put("/businesses/ada-shop",json={"name":"Ada Shop","category":"Plumber","city":"Abuja"},headers=A)
c.put("/me",json={"full_name":"Ada O","headline":"Plumber","listed":True},headers=A)
rc=c.post("/companies",json={"name":"Acme"},headers=A); print(rc.status_code, rc.text); cid=rc.json()["id"]
jid=c.post(f"/companies/{cid}/jobs",json={"title":"Cleaner","description":"Clean our offices daily","city":"Abuja","state":"FCT","type":"gig","pay":"N5"},headers=A).json()["id"]
S=lambda k,i,h=B: c.post("/saves",json={"kind":k,"id":i},headers=h)
ok("needs login", c.post("/saves",json={"kind":"business","id":"ada-shop"}).status_code in (401,403))
ok("unknown 404, bad kind 422", S("business","nope").status_code==404 and S("thing","x").status_code==422 and S("job","zzz").status_code==404)
ok("save three kinds", all(S(k,i).json()=={"saved":True} for k,i in [("business","ada-shop"),("person","ada"),("job",jid)]))
l=c.get("/saves",headers=B).json()
ok("list newest first with details", [x["kind"] for x in l]==["job","person","business"] and l[0]["title"]=="Cleaner" and l[1]["title"]=="Ada O" and l[2]["subtitle"]=="Plumber" and l[2]["place"]=="Abuja")
ok("feed flags saved for me only", {i["kind"]:i["saved"] for i in c.get("/feed",headers=B).json()["items"]}=={"business":True,"person":True,"job":True} and not any(i["saved"] for i in c.get("/feed",headers=A).json()["items"]) and not any(i["saved"] for i in c.get("/feed").json()["items"]))
ok("others' lists are separate", c.get("/saves",headers=A).json()==[])
ok("toggle off", S("business","ada-shop").json()=={"saved":False} and len(c.get("/saves",headers=B).json())==2)
c.put(f"/jobs/{jid}/open",json={"open":False},headers=A)
ok("closed job drops out of list", [x["kind"] for x in c.get("/saves",headers=B).json()]==["person"])
c.post("/reports",json={"kind":"u","ref":"ada","reason":"fake fake"},headers=B)
c.post("/admin/reports/decide",json={"kind":"u","ref":"ada","action":"hide"},headers=BOSS)
ok("hidden person drops out and cannot be saved", c.get("/saves",headers=B).json()==[] and S("person","ada",BOSS).status_code==404)
(main._hits.clear(), run(main.db.limits.delete_many({})))
for i in range(125): last=S("business","ada-shop").status_code
ok("rate limited", last==429)
print("OK")
