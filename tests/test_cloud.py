import os, sys, asyncio, hashlib
os.environ.update(SECRET_KEY="t"*32, MONGODB_URL="mongodb://x", FRONTEND_URL="https://site.example.com")
os.environ.pop("CLOUDINARY_URL", None)
import mongomock_motor, motor.motor_asyncio as m
m.AsyncIOMotorClient = mongomock_motor.AsyncMongoMockClient
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import main
from fastapi.testclient import TestClient
main.app.router.on_startup.clear()
c = TestClient(main.app)
def ok(n,cond): print(("PASS " if cond else "FAIL ")+n); cond or sys.exit(1)
run = lambda co: asyncio.get_event_loop().run_until_complete(co)
J = "data:image/jpeg;base64,/9j/AAAA"
r = c.post("/register", json={"email":"ada@x.com","username":"ada","password":"password1"}); H={"Authorization":"Bearer "+r.json()["token"]}
# 1. not configured: old behaviour
ok("not configured: photo kept as data url", c.put("/me/photo",json={"data":J},headers=H).status_code==200 and c.get("/me",headers=H).json()["photo"]==J)
ok("foreign url refused", c.put("/businesses/x",json={"name":"Shop","logo":"https://evil.com/a.jpg"},headers=H).status_code==422)
# 2. configured
os.environ.update(CLOUDINARY_CLOUD_NAME="demo", CLOUDINARY_API_KEY="key1", CLOUDINARY_API_SECRET="sec")
calls=[]; fail=[False]
async def fake_post(path,data):
    calls.append((path,data))
    if fail[0]: raise RuntimeError("down")
    return {"secure_url": f"https://res.cloudinary.com/demo/image/upload/v1/{data['public_id']}.jpg"}
main.cloud_post = fake_post
dropped=[]
async def fake_drop(public_ids=(), prefix=None): dropped.append((list(public_ids),prefix))
main.drop_images = fake_drop
uid = str(run(main.db.users.find_one({"username":"ada"}))["_id"])
r = c.put("/me/photo",json={"data":J},headers=H)
url = f"https://res.cloudinary.com/demo/image/upload/v1/officials/u/{uid}.jpg"
ok("photo uploaded and url stored", r.json().get("photo")==url and c.get("/me",headers=H).json()["photo"]==url)
p,d = calls[-1]
ok("upload params right", p=="image/upload" and d["public_id"]==f"officials/u/{uid}" and d["api_key"]=="key1" and d["overwrite"]=="true" and d["file"]==J)
exp = hashlib.sha1((f"invalidate=true&overwrite=true&public_id=officials/u/{uid}&timestamp={d['timestamp']}"+"sec").encode()).hexdigest()
ok("signature correct, secret not sent", d["signature"]==exp and "sec" not in d.values())
fail[0]=True
ok("cloud down gives 502, photo unchanged", c.put("/me/photo",json={"data":J[:-1]+"B"},headers=H).status_code==502 and c.get("/me",headers=H).json()["photo"]==url)
fail[0]=False
ok("non-jpeg still refused", c.put("/me/photo",json={"data":"data:image/png;base64,AA"},headers=H).status_code==422)
# business
c.post("/businesses",json={"slug":"ada-shop","name":"Ada Shop"},headers=H)
body={"name":"Ada Shop","logo":J,"items":[{"title":"Pipe","photo":J},{"title":"Tap"}]}
n=len(calls); ok("business saved", c.put("/businesses/ada-shop",json=body,headers=H).status_code==200)
b=c.get("/b/ada-shop").json()
ok("logo and item photo are urls", b["logo"].startswith("https://res.cloudinary.com/demo/") and b["items"][0]["photo"].startswith("https://res.cloudinary.com/demo/") and b["items"][1].get("photo") is None)
ok("two uploads made", len(calls)-n==2)
n=len(calls)
body2={"name":"Ada Shop","logo":b["logo"],"items":b["items"]}
ok("re-saving own urls works with no new upload", c.put("/businesses/ada-shop",json=body2,headers=H).status_code==200 and len(calls)==n)
ok("other cloud / host refused", c.put("/businesses/ada-shop",json={"name":"S","logo":"https://res.cloudinary.com/other/image/upload/a.jpg"},headers=H).status_code==422
   and c.put("/businesses/ada-shop",json={"name":"S","logo":"https://evil.com/a.jpg"},headers=H).status_code==422)
# feed + img
c.put("/me",json={"headline":"Plumber","listed":True},headers=H)
items=c.get("/feed").json()["items"]
imgs={i["kind"]:i["image"] for i in items}
ok("feed images are small cloud thumbnails", all("/image/upload/w_120,h_120,c_fill,f_auto,q_auto/" in v for v in imgs.values()) and len(imgs)>=2)
r=c.get("/img/b/ada-shop",follow_redirects=False); ok("/img redirects to cloud", r.status_code==302 and r.headers["location"]==b["logo"])
# delete
c.delete("/me/photo",headers=H)
ok("photo delete cleans cloud", dropped[-1]==([f"officials/u/{uid}"],None))
ok("business delete cleans prefix", c.delete("/businesses/ada-shop",headers=H).status_code==200 and dropped[-1][1]=="officials/b/ada-shop")
# url env
for k in ("CLOUDINARY_CLOUD_NAME","CLOUDINARY_API_KEY","CLOUDINARY_API_SECRET"): os.environ.pop(k)
os.environ["CLOUDINARY_URL"]="cloudinary://k2:s2@dkg4kdu6"
ok("CLOUDINARY_URL parsed", main.cloud_conf()==("dkg4kdu6","k2","s2"))
print("ALL OK")
