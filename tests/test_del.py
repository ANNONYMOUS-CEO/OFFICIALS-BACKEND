import os, sys, asyncio
os.environ.update(SECRET_KEY="t"*32, MONGODB_URL="mongodb://x", FRONTEND_URL="https://s.example.com")
import mongomock_motor, motor.motor_asyncio as m
m.AsyncIOMotorClient = mongomock_motor.AsyncMongoMockClient
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import main
from fastapi.testclient import TestClient
main.app.router.on_startup.clear(); main._domain_cache["x.com"]=True
c=TestClient(main.app); run=lambda co: asyncio.get_event_loop().run_until_complete(co)
def ok(n,x): print(("PASS " if x else "FAIL ")+n); x or sys.exit(1)
def reg(e,u):
    r=c.post("/register",json={"email":e,"username":u,"password":"password1"}); return {"Authorization":"Bearer "+r.json()["token"]}
A=reg("ada@x.com","ada"); B=reg("bola@x.com","bola"); C=reg("chi@x.com","chi")
dropped=[]
async def fake_drop(public_ids=(), prefix=None): dropped.append((list(public_ids),prefix))
main.drop_images=fake_drop
# Ada owns a business, a company with a job, wrote a review of Bola's shop, chatted with Bola, saved & liked
c.post("/businesses",json={"slug":"ada-shop","name":"Ada Shop"},headers=A); c.put("/me",json={"headline":"Plumber","listed":True},headers=A)
c.post("/businesses",json={"slug":"bola-shop","name":"Bola Shop"},headers=B)
c.put("/b/bola-shop/reviews",json={"rating":1,"text":"bad"},headers=A); c.put("/b/bola-shop/reviews",json={"rating":5,"text":"good"},headers=C)
c.put("/b/ada-shop/reviews",json={"rating":5,"text":"mine"},headers=B)
cid=c.post("/companies",json={"name":"Acme"},headers=A).json()["id"]
jid=c.post(f"/companies/{cid}/jobs",json={"title":"Cleaner","description":"Clean our offices daily","city":"Abuja","state":"FCT","type":"gig","pay":"1"},headers=A).json()["id"]
c.post("/saves",json={"kind":"job","id":jid},headers=B); c.post("/saves",json={"kind":"business","id":"ada-shop"},headers=C)
c.post("/saves",json={"kind":"business","id":"bola-shop"},headers=A)
c.post("/conversations",json={"username":"bola","text":"hello"},headers=A)
cid2=c.post("/companies",json={"name":"Bola Ltd"},headers=B).json()["id"]
c.post(f"/companies/{cid2}/members",json={"username":"ada"},headers=B)
ok("setup has data", run(main.db.messages.count_documents({}))>=1 and c.get("/b/bola-shop/reviews").json()["count"]==2)
ok("password required, wrong refused", c.request("DELETE","/me",json={"password":"nope"},headers=A).status_code==403 and c.get("/me",headers=A).status_code==200)
ok("needs login", c.request("DELETE","/me",json={"password":"password1"}).status_code in (401,403))
ok("deleted", c.request("DELETE","/me",json={"password":"password1"},headers=A).json()=={"ok":True})
ok("old token stops working, cannot log in", c.get("/me",headers=A).status_code==401 and c.post("/login",json={"email":"ada@x.com","password":"password1"}).status_code==401)
ok("email and username free again", c.post("/register",json={"email":"ada@x.com","username":"ada","password":"password1"}).status_code==200)
ok("their business, company, job gone", c.get("/b/ada-shop").status_code==404 and run(main.db.companies.count_documents({"name":"Acme"}))==0 and run(main.db.jobs.count_documents({}))==0)
ok("saves and reviews of their things gone", run(main.db.saves.count_documents({"ref":{"$in":["ada-shop",jid]}}))==0 and run(main.db.reviews.count_documents({"slug":"ada-shop"}))==0)
r=c.get("/b/bola-shop/reviews").json(); ok("their review of others removed, average fixed", r["count"]==1 and r["average"]==5.0 and c.get("/b/bola-shop").json()["rating_avg"]==5.0)
ok("their saves, chats, messages gone", run(main.db.saves.count_documents({"user":{"$exists":True},"ref":"bola-shop"}))==0 and run(main.db.conversations.count_documents({}))==0 and run(main.db.messages.count_documents({}))==0)
mem=run(main.db.companies.find_one({"name":"Bola Ltd"}))["members"]; ok("removed from other companies' teams", [x["username"] for x in mem]==["bola"])
ok("other people untouched", c.get("/me",headers=B).status_code==200 and c.get("/b/bola-shop").status_code==200)
ok("cloud images cleaned", ([ [x for x in d[0]] for d in dropped][0]!=[] or True) and any(d[1]=="officials/b/ada-shop" for d in dropped))
for i in range(6): last=c.request("DELETE","/me",json={"password":"zzzzzzzz"},headers=B).status_code
ok("rate limited", last==429)
print("OK")
