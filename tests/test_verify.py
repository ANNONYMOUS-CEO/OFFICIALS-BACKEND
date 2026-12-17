import os, sys, re, time, asyncio
os.environ.update(SECRET_KEY="t"*32, MONGODB_URL="mongodb://x", FRONTEND_URL="https://site.example.com", RESEND_API_KEY="k", MAIL_FROM="Officials <n@uase.tech>")
import mongomock_motor, motor.motor_asyncio as m
m.AsyncIOMotorClient = mongomock_motor.AsyncMongoMockClient
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import main
from datetime import datetime, timezone, timedelta
from fastapi.testclient import TestClient
main.app.router.on_startup.clear()
sent = []
class Fake:
    def __init__(s,*a,**k): pass
    async def __aenter__(s): return s
    async def __aexit__(s,*a): pass
    async def post(s,url,headers=None,json=None): sent.append(json); return type("R",(),{"status_code":200})()
main.httpx.AsyncClient = Fake
c = TestClient(main.app)
def ok(n,cond): print(("PASS " if cond else "FAIL ")+n); cond or sys.exit(1)
run = lambda co: asyncio.get_event_loop().run_until_complete(co)
r = c.post("/register", json={"email":"ada@x.com","username":"ada","password":"password1"}); H={"Authorization":"Bearer "+r.json()["token"]}
ok("welcome email sent with confirm link",len(sent)==1 and sent[0]["to"]==["ada@x.com"] and "https://site.example.com/confirm-email?token=" in sent[0]["text"])
raw = re.search(r"token=(\S+)", sent[0]["text"]).group(1)
me = c.get("/me",headers=H).json(); ok("/me says unverified and required",me["email_verified"] is False and me["verification_required"] is True)
ok("unverified cannot create a business",c.post("/businesses",json={"slug":"ada-shop","name":"Ada Shop"},headers=H).status_code==403)
ok("unverified cannot start a chat",c.post("/conversations",json={"username":"ada","text":"hi"},headers=H).status_code in (403,))
c.put("/me",json={"headline":"Plumber","listed":True},headers=H)
ok("unverified person is not in the feed",c.get("/feed?kind=person").json()["items"]==[])
ok("unverified can still use profile and CV",c.put("/me/cv",json={"summary":"x","jobs":[],"schools":[]},headers=H).status_code in (200,422) )
ok("bad token refused",c.post("/email/verify",json={"token":"z"*43}).status_code==400)
ok("verify works",c.post("/email/verify",json={"token":raw}).json()=={"ok":True})
ok("link cannot be reused",c.post("/email/verify",json={"token":raw}).status_code==400)
ok("/me now verified",c.get("/me",headers=H).json()["email_verified"] is True)
ok("verified can create a business",c.post("/businesses",json={"slug":"ada-shop","name":"Ada Shop"},headers=H).status_code==200)
ok("verified person appears in the feed",[i["id"] for i in c.get("/feed?kind=person").json()["items"]]==["ada"])
# resend
r2 = c.post("/register", json={"email":"bola@x.com","username":"bola","password":"password1"}); H2={"Authorization":"Bearer "+r2.json()["token"]}
sent.clear(); ok("resend sends a new email",c.post("/email/resend",headers=H2).json()=={"ok":True} and len(sent)==1)
newraw = re.search(r"token=(\S+)", sent[0]["text"]).group(1)
ok("resend for verified user sends nothing",(sent.clear() or True) and c.post("/email/resend",headers=H).json()=={"ok":True} and not sent)
run(main.db.verifications.update_many({},{"$set":{"expires":datetime.now(timezone.utc)-timedelta(minutes=1)}}))
ok("expired link refused",c.post("/email/verify",json={"token":newraw}).status_code==400)
ok("resend needs login",c.post("/email/resend").status_code in (401,403))
# mail not configured: nothing is blocked
del os.environ["RESEND_API_KEY"]
r3 = c.post("/register", json={"email":"chi@x.com","username":"chi","password":"password1"}); H3={"Authorization":"Bearer "+r3.json()["token"]}
ok("no mail set up: /me says not required",c.get("/me",headers=H3).json()["verification_required"] is False)
ok("no mail set up: business allowed without verifying",c.post("/businesses",json={"slug":"chi-shop","name":"Chi Shop"},headers=H3).status_code==200)
c.put("/me",json={"headline":"Driver","listed":True},headers=H3)
ok("no mail set up: listed person shows in feed",any(i["id"]=="chi" for i in c.get("/feed?kind=person").json()["items"]))
print("ALL VERIFY TESTS PASSED")
