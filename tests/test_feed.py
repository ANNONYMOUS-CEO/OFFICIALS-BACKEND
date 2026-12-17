import os, sys, base64
os.environ.update(SECRET_KEY="t"*32, MONGODB_URL="mongodb://x", FRONTEND_URL="http://localhost:3000")
import mongomock_motor, motor.motor_asyncio as m
m.AsyncIOMotorClient = mongomock_motor.AsyncMongoMockClient
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import main
from fastapi.testclient import TestClient
from datetime import datetime, timezone, timedelta
from bson import ObjectId
main.indexes = lambda: None
main.app.router.on_startup.clear()
c = TestClient(main.app)
ok = lambda name, cond: print(("PASS " if cond else "FAIL ") + name) or (cond or sys.exit(1))

def reg(u, t="individual", name=""):
    r = c.post("/register", json={"email": f"{u}@x.com", "username": u, "password": "password1", "account_type": t, "full_name": name})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["token"]}
A = reg("ada", "business", "Ada Obi"); B = reg("bola", "individual"); C = reg("chi", "company")
ok("account type saved", c.get("/me", headers=A).json()["account_type"] == "business")
ok("full name saved", c.get("/me", headers=A).json()["profile"]["full_name"] == "Ada Obi")
ok("bad account type 422", c.post("/register", json={"email":"z@x.com","username":"zzz","password":"password1","account_type":"admin"}).status_code == 422)
# business pages: ada has 3, bola has 1
for slug, name, cat, city in [("ada-plumb","Ada Plumbing","plumber","Abuja"),("ada-clean","Ada Cleaning","cleaner","Abuja"),("ada-cars","Ada Cars","car dealer","Lagos")]:
    c.post("/businesses", json={"slug":slug,"name":name}, headers=A)
    c.put(f"/businesses/{slug}", json={"name":name,"category":cat,"city":city,"description":f"{cat} services"}, headers=A)
c.post("/businesses", json={"slug":"bola-carp","name":"Bola Carpentry"}, headers=B)
c.put("/businesses/bola-carp", json={"name":"Bola Carpentry","category":"carpenter","city":"Abuja","lat":9.07,"lng":7.4}, headers=B)
# person opt-in
r = c.get("/feed?kind=person"); ok("unlisted people hidden", r.json()["items"] == [])
c.put("/me", json={"headline":"Civil engineer","bio":"Roads","skills":"autocad","location":"Kano","listed":True}, headers=B)
r = c.get("/feed?kind=person").json()["items"]; ok("listed person shown", len(r)==1 and r[0]["title"]=="bola")
ok("hidden location not leaked", r[0]["place"]=="")
# company + job
cid = c.post("/companies", json={"name":"Acme Ltd"}, headers=C).json()
cid = cid.get("id") or cid.get("_id")
jr = c.post(f"/companies/{cid}/jobs", json={"title":"Site supervisor","description":"Supervise building sites daily","city":"Abuja","type":"full-time"}, headers=C)
ok("job posted", jr.status_code==200)
allr = c.get("/feed?seed=s1&limit=30").json()
kinds = sorted({i["kind"] for i in allr["items"]}); ok("feed mixes kinds "+str(kinds), kinds==["business","job","person"])
# diversity: owner ada has 3 businesses; they must not be consecutive at top when others exist
owners = [i["id"] for i in allr["items"]]
ada = [k for k,i in enumerate(allr["items"]) if i["id"].startswith("ada-")]
ok("owner diversity (ada not 3 in a row)", not (ada[1]==ada[0]+1 and ada[2]==ada[1]+1))
# seed stability + pagination without duplicates
p1=c.get("/feed?seed=s1&limit=2&skip=0").json(); p2=c.get("/feed?seed=s1&limit=2&skip=2").json()
ids=[(i["kind"],i["id"]) for i in p1["items"]+p2["items"]]
ok("no duplicates across pages", len(ids)==len(set(ids)))
ok("same seed same order", [i["id"] for i in c.get("/feed?seed=s1&limit=30").json()["items"]]==owners)
ok("next cursor", p1["next"]==2 and allr["next"] is None)
# search
r=c.get("/feed?q=plumber").json()["items"]; ok("search filters", [i["id"] for i in r]==["ada-plumb"])
r=c.get("/feed?q=regex.*(").json()["items"]; ok("regex chars safe", r==[])
r=c.get("/feed?q=supervisor&kind=job").json()["items"]; ok("job search", len(r)==1)
# near me boost
near=c.get("/feed?kind=business&lat=9.07&lng=7.4&seed=zz").json()["items"]
ok("nearest business first + distance", near[0]["id"]=="bola-carp" and near[0]["distance_km"]==0.0)
# recency: new beats old
old=ObjectId.from_datetime(datetime.now(timezone.utc)-timedelta(days=60))
main.db.businesses.insert_one  # keep
import asyncio
asyncio.get_event_loop().run_until_complete(main.db.businesses.insert_one({"_id":old,"owner":ObjectId(),"slug":"old-one","name":"Old Shop","category":"","description":"","city":"","state":"","items":[]}))
r=[i["id"] for i in c.get("/feed?kind=business&seed=q&limit=30").json()["items"]]
first_round=r[:3]; ok("old post is last of the first round", first_round[-1]=="old-one")
ok("old post behind every fresh owner's best", r.index("old-one")>r.index("bola-carp"))
# an owner with only old posts vs fresh posts of the same owner: fresh first

# likes
ok("like needs login", c.post("/feed/like", json={"kind":"business","id":"ada-plumb"}).status_code in (401,403))
r=c.post("/feed/like", json={"kind":"business","id":"ada-plumb"}, headers=B).json(); ok("like on", r=={"liked":True,"likes":1})
r=c.post("/feed/like", json={"kind":"business","id":"ada-plumb"}, headers=C).json(); ok("second user likes=2", r["likes"]==2)
r=c.get("/feed?q=plumber", headers=B).json()["items"][0]; ok("liked flag for me", r["liked"] and r["likes"]==2)
r=c.get("/feed?q=plumber", headers=A).json()["items"][0]; ok("not liked for others", not r["liked"])
r=c.post("/feed/like", json={"kind":"business","id":"ada-plumb"}, headers=B).json(); ok("unlike", r=={"liked":False,"likes":1})
ok("like unknown 404", c.post("/feed/like", json={"kind":"business","id":"nope"}, headers=B).status_code==404)
ok("like unlisted person 404", c.post("/feed/like", json={"kind":"person","id":"ada"}, headers=B).status_code==404)
ok("bad kind 422", c.post("/feed/like", json={"kind":"x","id":"a"}, headers=B).status_code==422)
# views counted
c.get("/b/ada-plumb"); c.get("/b/ada-plumb")
ok("views counted", c.get("/feed?q=plumber").json()["items"][0]["views"]==2)
# images
jpg="data:image/jpeg;base64,"+base64.b64encode(b"\xff\xd8\xff\xe0fake").decode()
c.put("/businesses/ada-plumb", json={"name":"Ada Plumbing","category":"plumber","city":"Abuja","logo":jpg}, headers=A)
r=c.get("/img/b/ada-plumb"); ok("image served", r.status_code==200 and r.headers["content-type"]=="image/jpeg" and "max-age" in r.headers["cache-control"])
ok("no image 404", c.get("/img/b/ada-cars").status_code==404)
ok("feed has image url", c.get("/feed?q=plumber").json()["items"][0]["image"]=="/img/b/ada-plumb")
ok("feed small (no inline photos)", len(c.get("/feed?limit=30").text) < 20000)
ok("old register still works", c.post("/register", json={"email":"o@x.com","username":"oldie","password":"password1"}).status_code==200)
print("ALL PASSED")
