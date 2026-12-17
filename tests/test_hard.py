import os, sys, asyncio, base64
os.environ.update(SECRET_KEY="t"*32, MONGODB_URL="mongodb://x", FRONTEND_URL="https://s.example.com")
for k in ("CLOUDINARY_URL",): os.environ.pop(k,None)
import mongomock_motor, motor.motor_asyncio as m
m.AsyncIOMotorClient = mongomock_motor.AsyncMongoMockClient
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import main
from fastapi.testclient import TestClient
main.app.router.on_startup.clear(); main._domain_cache["x.com"]=True
c=TestClient(main.app)
run=lambda co: asyncio.get_event_loop().run_until_complete(co)
def ok(n,x): print(("PASS " if x else "FAIL ")+n); x or sys.exit(1)
r=c.post("/register",json={"email":"a@x.com","username":"abc","password":"password1"}); H={"Authorization":"Bearer "+r.json()["token"]}
b64=lambda b: base64.b64encode(b).decode()
JPG="data:image/jpeg;base64,"+b64(b"\xff\xd8\xff\xe0"+b"0"*50); PNGD="data:image/png;base64,"+b64(b"\x89PNG\r\n\x1a\n"+b"0"*50)
ok("real jpeg accepted", c.put("/me/photo",json={"data":JPG},headers=H).status_code==200)
ok("text labelled as jpeg refused", c.put("/me/photo",json={"data":"data:image/jpeg;base64,"+b64(b"<script>alert(1)</script>")},headers=H).status_code==422)
ok("png bytes labelled jpeg refused", c.put("/me/photo",json={"data":"data:image/jpeg;base64,"+PNGD.split(",")[1]},headers=H).status_code==422)
ok("broken base64 refused", c.put("/me/photo",json={"data":"data:image/jpeg;base64,@@@@"},headers=H).status_code==422)
ok("business logo checked too", c.post("/businesses",json={"slug":"shop","name":"Shop"},headers=H).status_code==200 and c.put("/businesses/shop",json={"name":"Shop","logo":"data:image/jpeg;base64,"+b64(b"hello world")},headers=H).status_code==422 and c.put("/businesses/shop",json={"name":"Shop","logo":JPG},headers=H).status_code==200)
ok("item photo checked", c.put("/businesses/shop",json={"name":"Shop","items":[{"title":"x","photo":"data:image/jpeg;base64,"+b64(b"nope")}]},headers=H).status_code==422)
ok("signature must be a real png", c.put("/me/signature",json={"data":PNGD},headers=H).status_code==200 and c.put("/me/signature",json={"data":"data:image/png;base64,"+b64(b"<html>")},headers=H).status_code==422 and c.put("/me/signature",json={"data":JPG.replace("jpeg","png")},headers=H).status_code==422)
# shared limits
main._hits.clear(); run(main.db.limits.delete_many({}))
codes=[c.post("/login",json={"email":"zz@x.com","password":"wrongpass1"}).status_code for _ in range(22)]
ok("limit works from the database", codes.count(401)==20 and codes[-1]==429)
main._hits.clear()
ok("restart (memory wiped) does not reset the limit", c.post("/login",json={"email":"zz@x.com","password":"wrongpass1"}).status_code==429)
ok("counters stored with expiry for cleanup", run(main.db.limits.count_documents({"expires":{"$exists":True}}))>=1)
class Boom:
    async def find_one_and_update(self,*a,**k): raise RuntimeError("db down")
real=main.db.limits; main.db.__class__  # swap collection
import types
orig=main.db; main.db=types.SimpleNamespace(limits=Boom(), users=orig.users)
ok("database trouble falls back to memory, never blocks everyone", main.db is not orig and asyncio.get_event_loop().run_until_complete(main.limit("t",5,60).dependency(types.SimpleNamespace(headers={},client=types.SimpleNamespace(host="1.1.1.1"))))is None)
main.db=orig
print("OK")
