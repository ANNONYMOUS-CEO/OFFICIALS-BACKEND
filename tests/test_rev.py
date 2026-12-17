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
A=reg("ada@x.com","ada"); B=reg("bola@x.com","bola"); C=reg("chi@x.com","chi"); BOSS=reg("boss@x.com","boss")
c.post("/businesses",json={"slug":"ada-shop","name":"Ada Shop"},headers=A)
P=lambda r,t="",h=B,s="ada-shop": c.put(f"/b/{s}/reviews",json={"rating":r,"text":t},headers=h)
ok("empty at first", c.get("/b/ada-shop/reviews").json()["count"]==0 and c.get("/b/ada-shop/reviews").json()["average"] is None)
ok("needs login", c.put("/b/ada-shop/reviews",json={"rating":5}).status_code in (401,403))
ok("owner cannot review self", P(5,"great",A).status_code==422)
ok("bad ratings refused", P(0).status_code==422 and P(6).status_code==422 and P(3,"x"*501).status_code==422)
ok("no such page", P(5,"x",B,"nope").status_code==404)
ok("review saved", P(5,"Fast and honest").json()=={"ok":True})
P(2,"Late",C)
r=c.get("/b/ada-shop/reviews",headers=B).json()
ok("average and count", r["average"]==3.5 and r["count"]==2)
ok("owner told about new review", any("5★" in n["text"] for n in run(main.db.notifications.find({"user":run(main.db.users.find_one({"username":"ada"}))["_id"]}).to_list(10))))
ok("items newest first, own flagged", [i["name"] for i in r["items"]]==["chi","bola"] and [i["mine"] for i in r["items"]]==[False,True] and r["mine"]["rating"]==5)
ok("logged-out view has no mine", c.get("/b/ada-shop/reviews").json()["mine"] is None)
ok("editing replaces, no duplicate", P(4,"Okay after update").json()=={"ok":True} and c.get("/b/ada-shop/reviews").json()["count"]==2 and c.get("/b/ada-shop/reviews").json()["average"]==3.0)
ok("edited flag", [i["edited"] for i in c.get("/b/ada-shop/reviews").json()["items"]]==[False,True])
ok("business page, feed and search carry rating", c.get("/b/ada-shop").json()["rating_avg"]==3.0 and [i["rating"] for i in c.get("/feed").json()["items"] if i["kind"]=="business"]==[3.0] and c.get("/search").json()[0]["rating_count"]==2)
# report + hide a review
rid=[i["id"] for i in c.get("/b/ada-shop/reviews").json()["items"] if i["name"]=="chi"][0]
ok("cannot report own review", c.post("/reports",json={"kind":"r","ref":rid,"reason":"my own"},headers=C).status_code==422)
ok("owner reports abusive review", c.post("/reports",json={"kind":"r","ref":rid,"reason":"Abusive, fake customer"},headers=A).status_code==200)
rows=c.get("/admin/reports",headers=BOSS).json(); ok("admin sees it", rows[0]["kind"]=="r" and "Late" in rows[0]["title"])
ok("hide review", c.post("/admin/reports/decide",json={"kind":"r","ref":rid,"action":"hide"},headers=BOSS).status_code==200)
ok("hidden review gone and rating recomputed", c.get("/b/ada-shop/reviews").json()["count"]==1 and c.get("/b/ada-shop").json()["rating_avg"]==4.0)
ok("author cannot resubmit or delete a moderated review", P(5,"again",C).status_code==403 and c.delete("/b/ada-shop/reviews",headers=C).status_code==404)
ok("author sees it is hidden", c.get("/b/ada-shop/reviews",headers=C).json()["mine"]["hidden"] is True)
c.post("/admin/reports/decide",json={"kind":"r","ref":rid,"action":"restore"},headers=BOSS); ok("restore recomputes", c.get("/b/ada-shop/reviews").json()["count"]==2)
ok("delete own review", c.delete("/b/ada-shop/reviews",headers=B).json()=={"ok":True} and c.get("/b/ada-shop/reviews").json()["average"]==2.0)
c.delete("/b/ada-shop/reviews",headers=C); ok("last one removed clears rating", c.get("/b/ada-shop").json().get("rating_avg") is None and "rating" in c.get("/search").json()[0] and c.get("/search").json()[0]["rating"] is None)
P(5,"x",B); c.delete("/businesses/ada-shop",headers=A); ok("deleting business removes reviews", run(main.db.reviews.count_documents({}))==0)
# unverified reviewer when mail is on
main.mail_enabled=lambda: True
c.post("/businesses",json={"slug":"s2","name":"S2"},headers=A) 
ok("unverified account cannot review when mail is on", P(5,"x",B,"s2").status_code in (403,))
print("OK")
