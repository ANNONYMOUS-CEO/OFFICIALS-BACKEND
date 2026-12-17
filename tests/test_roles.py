import os, sys
os.environ.update(SECRET_KEY="t"*32, MONGODB_URL="mongodb://x", FRONTEND_URL="http://localhost:3000")
import mongomock_motor, motor.motor_asyncio as m
m.AsyncIOMotorClient = mongomock_motor.AsyncMongoMockClient
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import main
from fastapi.testclient import TestClient
main.app.router.on_startup.clear()
c = TestClient(main.app)
def ok(n, cond): print(("PASS " if cond else "FAIL ")+n); cond or sys.exit(1)
def reg(u):
    return {"Authorization":"Bearer "+c.post("/register",json={"email":f"{u}@x.com","username":u,"password":"password1"}).json()["token"]}
OWN,HR,APP,MEM,OUT,APL=[reg(u) for u in ("owner","hrperson","approver","member1","outsider","applicant")]
cid=c.post("/companies",json={"name":"Acme"},headers=OWN).json()["id"]
def invite(u,role="member",h=OWN): return c.post(f"/companies/{cid}/invite",json={"username":u,"role":role},headers=h)
def accept(h): return c.post(f"/companies/{cid}/respond",json={"accept":True},headers=h)
ok("owner invites HR with role",invite("hrperson","hr").status_code==200); accept(HR)
ok("owner invites approver",invite("approver","approver").status_code==200); accept(APP)
ok("owner invites member",invite("member1").status_code==200); accept(MEM)
g=lambda h: c.get(f"/companies/{cid}",headers=h).json()
ok("my_role correct",[g(h)["my_role"] for h in (OWN,HR,APP,MEM)]==["admin","hr","approver","member"])
ok("members show roles",{x["username"]:x["role"] for x in g(OWN)["members"]}=={"owner":"admin","hrperson":"hr","approver":"approver","member1":"member"})
ok("outsider cannot see company",c.get(f"/companies/{cid}",headers=OUT).status_code==404)
# invitations by HR
ok("HR can invite plain member",invite("outsider","member",HR).status_code==200)
c.post(f"/companies/{cid}/respond",json={"accept":False},headers=OUT)
ok("HR cannot invite someone as HR",invite("outsider","hr",HR).status_code==403)
ok("plain member cannot invite",invite("outsider","member",MEM).status_code==403)
ok("approver cannot invite",invite("outsider","member",APP).status_code==403)
ok("bad role 422",invite("outsider","boss").status_code==422)
# role changes
rc=lambda u,r,h=OWN: c.put(f"/companies/{cid}/members/{u}/role",json={"role":r},headers=h)
ok("HR cannot change roles",rc("member1","hr",HR).status_code==403)
ok("member cannot change roles",rc("member1","hr",MEM).status_code==403)
ok("admin role cannot be changed",rc("owner","member").status_code==409)
ok("unknown member 404",rc("nobody","hr").status_code==404)
ok("admin promotes member to HR",rc("member1","hr").status_code==200 and g(MEM)["my_role"]=="hr")
ok("promotion notifies",any("HR" in n["text"] for n in c.get("/notifications",headers=MEM).json()))
rc("member1","member")
# jobs: HR yes, approver/member no
job={"title":"Site supervisor","description":"Supervise building sites daily","city":"Abuja"}
ok("member cannot post job",c.post(f"/companies/{cid}/jobs",json=job,headers=MEM).status_code==403)
ok("approver cannot post job",c.post(f"/companies/{cid}/jobs",json=job,headers=APP).status_code==403)
jr=c.post(f"/companies/{cid}/jobs",json=job,headers=HR); ok("HR posts job",jr.status_code==200); jid=jr.json()["id"]
ok("HR lists company jobs",c.get(f"/companies/{cid}/jobs",headers=HR).status_code==200)
ok("member cannot list company jobs",c.get(f"/companies/{cid}/jobs",headers=MEM).status_code==403)
ok("HR closes job",c.put(f"/jobs/{jid}/open",json={"open":False},headers=HR).status_code==200)
ok("member cannot reopen",c.put(f"/jobs/{jid}/open",json={"open":True},headers=MEM).status_code==404)
c.put(f"/jobs/{jid}/open",json={"open":True},headers=HR)
# applications
ok("applicant applies",c.post(f"/jobs/{jid}/apply",json={"message":"hello"},headers=APL).status_code==200)
n=lambda h:[x["text"] for x in c.get("/notifications",headers=h).json()]
ok("owner and HR both notified",any("applied" in t for t in n(OWN)) and any("applied" in t for t in n(HR)))
ok("approver/member not notified",not any("applied" in t for t in n(APP)+n(MEM)))
apps=c.get(f"/jobs/{jid}/applications",headers=HR); ok("HR sees applicants",apps.status_code==200 and len(apps.json())==1)
aid=apps.json()[0]["id"]
ok("member cannot see applicants",c.get(f"/jobs/{jid}/applications",headers=MEM).status_code==404)
ok("outsider cannot see applicants",c.get(f"/jobs/{jid}/applications",headers=OUT).status_code==404)
ok("HR shortlists",c.post(f"/applications/{aid}/status",json={"status":"shortlisted"},headers=HR).status_code==200)
ok("HR hires -> invitation",c.post(f"/applications/{aid}/hire",headers=HR).json()=={"invited":True})
ok("hire creates plain member",[x for x in g(OWN)["members"] if x["username"]=="applicant"][0]["role"]=="member")
# stamp + letters
png="data:image/png;base64,iVBORw0KGgo="
ok("HR cannot save stamp",c.put(f"/companies/{cid}/stamp",json={"data":png},headers=HR).status_code==403)
ok("admin saves stamp",c.put(f"/companies/{cid}/stamp",json={"data":png},headers=OWN).status_code==200)
for h in (APP,): c.put("/me/signature",json={"data":png},headers=h)
c.put("/me/signature",json={"data":png},headers=HR)
def letter(to): 
    return c.post(f"/companies/{cid}/letters",json={"to":to,"subject":"Leave request","body":"Please approve my leave"},headers=MEM).json()["id"]
l1=letter("approver"); l2=letter("hrperson")
gl=lambda lid,h: c.get(f"/companies/{cid}/letters/{lid}",headers=h).json()
ok("approver sees can_stamp",gl(l1,APP)["can_stamp"] is True)
ok("HR does not get can_stamp",gl(l2,HR)["can_stamp"] is False)
ok("HR cannot stamp (403)",c.post(f"/companies/{cid}/letters/{l2}/decide",json={"approve":True,"stamp":True},headers=HR).status_code==403)
ok("HR can approve without stamp",c.post(f"/companies/{cid}/letters/{l2}/decide",json={"approve":True,"stamp":False},headers=HR).status_code==200)
ok("approver stamps",c.post(f"/companies/{cid}/letters/{l1}/decide",json={"approve":True,"stamp":True},headers=APP).status_code==200)
ok("stamp stored on letter",gl(l1,MEM)["stamp"]==png)
ok("verify page still safe",set(c.get(f"/verify/{gl(l1,MEM)['ref']}").json())=={"ref","company_name","status","decided_by","decided_at","created"})
mine=c.get("/companies/mine",headers=HR).json()["companies"][0]; ok("mine reports role",mine["role"]=="hr" and not mine["is_admin"])
ok("member removal still admin-only",c.delete(f"/companies/{cid}/members/member1",headers=HR).status_code==403)
ok("admin removes member",c.delete(f"/companies/{cid}/members/member1",headers=OWN).status_code==200)
print("ALL ROLE TESTS PASSED")
