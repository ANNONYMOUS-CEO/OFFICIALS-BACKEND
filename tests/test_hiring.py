import os, sys, asyncio
os.environ.update(SECRET_KEY="t"*32, MONGODB_URL="mongodb://x", FRONTEND_URL="https://s.example.com")
import mongomock_motor, motor.motor_asyncio as m
m.AsyncIOMotorClient = mongomock_motor.AsyncMongoMockClient
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import main
from fastapi.testclient import TestClient
main.app.router.on_startup.clear(); main._domain_cache["x.com"] = True
c = TestClient(main.app); run = lambda co: asyncio.get_event_loop().run_until_complete(co)
def ok(n, x): print(("PASS " if x else "FAIL ") + n); x or sys.exit(1)
def reg(e, u, name):
    r = c.post("/register", json={"email": e, "username": u, "password": "password1", "full_name": name}); return {"Authorization": "Bearer " + r.json()["token"]}
run(main.db.applications.create_index([("job", 1), ("applicant", 1)], unique=True))
E = reg("emp@x.com", "employer", "Bello HR"); W = reg("w@x.com", "worker", "Wale Ade"); O = reg("o@x.com", "other", "Ola Other")
c.put("/me", json={"full_name": "Wale Ade", "headline": "Driver", "skills": "Driving"}, headers=W)
c.put("/me/cv", json={"experience": [{"role": "Driver", "company": "X", "period": "2020", "details": ""}], "education": []}, headers=W)
for u in ("employer", "worker", "other"):
    run(main.db.users.update_one({"username": u}, {"$set": {"email_verified": True}}))
J = {"title": "Driver needed", "description": "Drive our delivery van around Abuja", "city": "Abuja", "type": "full-time", "pay": "N120k"}
ok("anonymous cannot post", c.post("/me/jobs", json=J).status_code in (401, 403))
ok("bad job refused", c.post("/me/jobs", json={**J, "title": "x"}, headers=E).status_code == 422)
r = c.post("/me/jobs", json=J, headers=E); jid = r.json()["id"]
ok("person posts a job", r.status_code == 200)
ok("job shows in the public list, posted under the person's name", any(j["id"] == jid and j["company_name"] == "Bello HR" and j["poster"] == "person" for j in c.get("/jobs").json()))
ok("my jobs lists it with counts", c.get("/me/jobs", headers=E).json()[0]["applicants"] == 0)
ok("cannot post as someone else's business", c.post("/me/jobs", json={**J, "business": "nope"}, headers=E).status_code == 404)
ok("worker sees applied=false and has_cv", c.get(f"/jobs/{jid}", headers=W).json()["applied"] is False and c.get(f"/jobs/{jid}", headers=W).json()["has_cv"] is True)
ok("poster cannot apply to own job", c.post(f"/jobs/{jid}/apply", json={"message": "", "share_contact": True}, headers=E).status_code == 409)
ok("worker applies", c.post(f"/jobs/{jid}/apply", json={"message": "I can start Monday", "share_contact": True}, headers=W).status_code == 200)
ok("poster notified with a link to the applicants", run(main.db.notifications.count_documents({"user": run(main.db.users.find_one({"username": "employer"}))["_id"], "link": f"/jobs/mine/{jid}"})) == 1)
ok("applied flag now true", c.get(f"/jobs/{jid}", headers=W).json()["applied"] is True)
ok("second apply refused", c.post(f"/jobs/{jid}/apply", json={"message": "", "share_contact": False}, headers=W).status_code == 409)
ok("stranger cannot see applicants", c.get(f"/jobs/{jid}/applications", headers=O).status_code == 404)
apps = c.get(f"/jobs/{jid}/applications", headers=E).json()
ok("poster sees the applicant with CV", len(apps) == 1 and apps[0]["applicant"]["cv"]["experience"][0]["role"] == "Driver" and c.get("/me/jobs", headers=E).json()[0]["new"] == 1)
aid = apps[0]["id"]
ok("stranger cannot change status", c.post(f"/applications/{aid}/status", json={"status": "shortlisted"}, headers=O).status_code == 404)
ok("shortlist", c.post(f"/applications/{aid}/status", json={"status": "shortlisted"}, headers=E).status_code == 200)
r = c.post(f"/applications/{aid}/hire", headers=E)
ok("hire marks hired with no company invite", r.status_code == 200 and r.json() == {"invited": False} and c.get("/applications/mine", headers=W).json()[0]["status"] == "hired")
ok("close the job", c.put(f"/jobs/{jid}/open", json={"open": False}, headers=E).status_code == 200 and not any(j["id"] == jid for j in c.get("/jobs").json()))
ok("stranger cannot close", c.put(f"/jobs/{jid}/open", json={"open": True}, headers=O).status_code == 404)
for i in range(10): c.post("/me/jobs", json=J, headers=E)
ok("limit of open jobs", c.post("/me/jobs", json=J, headers=E).status_code == 409)
c.delete("/me", headers=E) if False else None
