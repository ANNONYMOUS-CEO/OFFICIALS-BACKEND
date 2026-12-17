import os, sys, asyncio
os.environ.update(SECRET_KEY="t"*32, MONGODB_URL="mongodb://x", FRONTEND_URL="https://s.example.com")
import mongomock_motor, motor.motor_asyncio as m
m.AsyncIOMotorClient = mongomock_motor.AsyncMongoMockClient
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import main
from datetime import timedelta
from fastapi.testclient import TestClient
main.app.router.on_startup.clear(); main._domain_cache["x.com"] = True
c = TestClient(main.app); run = lambda co: asyncio.get_event_loop().run_until_complete(co)
def ok(n, x): print(("PASS " if x else "FAIL ") + n); x or sys.exit(1)
def reg(e, u):
    r = c.post("/register", json={"email": e, "username": u, "password": "password1"}); return {"Authorization": "Bearer " + r.json()["token"]}
A = reg("ada@x.com", "ada"); B = reg("bola@x.com", "bola"); D = reg("dee@x.com", "dee")
conv = c.post("/conversations", json={"username": "bola", "text": "hi"}, headers=A).json()
cid = conv.get("id") or conv.get("conversation")
SDP = "v=0 o=- 1 1 IN IP4 127.0.0.1 s=- t=0 0"
uid = lambda n: run(main.db.users.find_one({"username": n}))["_id"]
msgs = lambda: [x["text"] for x in run(main.db.messages.find({"conv": main.oid(cid)}).to_list(100))]

ok("config has a STUN server and no relay by default", c.get("/calls/config", headers=A).json()["relay"] is False)
os.environ.update(TURN_URLS="turn:t.example.com:3478", TURN_USERNAME="u", TURN_CREDENTIAL="p")
ok("config adds TURN when set", c.get("/calls/config", headers=A).json()["relay"] is True)
ok("needs login", c.get("/calls/config").status_code in (401, 403))
ok("stranger cannot call into a chat", c.post(f"/conversations/{cid}/call", json={"kind": "audio", "sdp": SDP}, headers=D).status_code == 404)
ok("bad kind refused", c.post(f"/conversations/{cid}/call", json={"kind": "hologram", "sdp": SDP}, headers=A).status_code == 422)
ok("huge sdp refused", c.post(f"/conversations/{cid}/call", json={"kind": "audio", "sdp": "x" * 40000}, headers=A).status_code == 422)
r = c.post(f"/conversations/{cid}/call", json={"kind": "video", "sdp": SDP}, headers=A); ok("call starts", r.status_code == 200)
k = r.json()["id"]
ok("callee notified", run(main.db.notifications.count_documents({"user": uid("bola"), "text": {"$regex": "Incoming video call from"}})) == 1)
ok("callee sees it ringing", c.get("/calls/incoming", headers=B).json()["call"]["kind"] == "video")
ok("caller does not see own call as incoming", c.get("/calls/incoming", headers=A).json()["call"] is None)
ok("callee gets the offer, caller does not", c.get(f"/calls/{k}", headers=B).json()["offer"] == SDP and c.get(f"/calls/{k}", headers=A).json()["offer"] is None)
ok("caller cannot start a second call", c.post(f"/conversations/{cid}/call", json={"kind": "audio", "sdp": SDP}, headers=A).status_code == 409)
ok("callee busy for others", c.post(f"/conversations/{cid}/call", json={"kind": "audio", "sdp": SDP}, headers=B).status_code == 409)
ok("outsider cannot read the call", c.get(f"/calls/{k}", headers=D).status_code == 404)
ok("caller cannot answer own call", c.post(f"/calls/{k}/answer", json={"sdp": SDP}, headers=A).status_code == 403)
ok("caller ice stored", c.post(f"/calls/{k}/ice", json={"candidate": {"candidate": "c1"}}, headers=A).status_code == 200)
ok("callee gets only the callers ice, with a cursor", c.get(f"/calls/{k}?ice=0", headers=B).json()["ice"] == [{"candidate": "c1"}] and c.get(f"/calls/{k}?ice=1", headers=B).json()["ice"] == [])
ok("answer works", c.post(f"/calls/{k}/answer", json={"sdp": SDP + "A"}, headers=B).status_code == 200)
ok("cannot answer twice", c.post(f"/calls/{k}/answer", json={"sdp": SDP}, headers=B).status_code == 409)
st = c.get(f"/calls/{k}", headers=A).json(); ok("caller sees active and the answer", st["status"] == "active" and st["answer"] == SDP + "A")
ok("no longer ringing for callee", c.get("/calls/incoming", headers=B).json()["call"] is None)
run(main.db.calls.update_one({"_id": main.oid(k)}, {"$set": {"answered": main.datetime.now(main.timezone.utc) - timedelta(seconds=125)}}))
ok("hang up", c.post(f"/calls/{k}/end", headers=B).status_code == 200)
ok("duration logged in chat", "Video call · 2:05" in msgs())
ok("ended call refuses ice", c.post(f"/calls/{k}/ice", json={"candidate": {"a": 1}}, headers=A).status_code == 409)
ok("end twice is harmless", c.post(f"/calls/{k}/end", headers=A).status_code == 200 and msgs().count("Video call · 2:05") == 1)

k2 = c.post(f"/conversations/{cid}/call", json={"kind": "audio", "sdp": SDP}, headers=B).json()["id"]
ok("callee cannot end a ringing call", c.post(f"/calls/{k2}/end", headers=A).status_code == 409)
ok("decline", c.post(f"/calls/{k2}/decline", headers=A).status_code == 200 and "Voice call declined" in msgs())

k3 = c.post(f"/conversations/{cid}/call", json={"kind": "audio", "sdp": SDP}, headers=A).json()["id"]
ok("caller cancels while ringing", c.post(f"/calls/{k3}/end", headers=A).status_code == 200 and c.get(f"/calls/{k3}", headers=A).json()["status"] == "cancelled")

k4 = c.post(f"/conversations/{cid}/call", json={"kind": "audio", "sdp": SDP}, headers=A).json()["id"]
run(main.db.calls.update_one({"_id": main.oid(k4)}, {"$set": {"created": main.datetime.now(main.timezone.utc) - timedelta(seconds=60)}}))
ok("unanswered call becomes missed and nothing rings", c.get("/calls/incoming", headers=B).json()["call"] is None and c.get(f"/calls/{k4}", headers=A).json()["status"] == "missed")
ok("missed call notified once", run(main.db.notifications.count_documents({"user": uid("bola"), "text": {"$regex": "Missed voice call from"}})) == 1)
c.get(f"/calls/{k4}", headers=B)
ok("missed notice is not repeated", run(main.db.notifications.count_documents({"user": uid("bola"), "text": {"$regex": "Missed voice call from"}})) == 1 and msgs().count("Missed voice call") == 2)

h = c.get(f"/conversations/{cid}/calls", headers=A).json(); ok("history lists calls newest first", len(h) == 4 and h[0]["status"] == "missed" and h[0]["mine"] is True)
c.post(f"/conversations/{cid}/block", json={"block": True}, headers=B)
ok("blocked pair cannot call", c.post(f"/conversations/{cid}/call", json={"kind": "audio", "sdp": SDP}, headers=A).status_code == 403)
c.post(f"/conversations/{cid}/block", json={"block": False}, headers=B)
k5 = c.post(f"/conversations/{cid}/call", json={"kind": "audio", "sdp": SDP}, headers=A).json()["id"]
codes = [c.post(f"/calls/{k5}/ice", json={"candidate": {"n": i}}, headers=A).status_code for i in range(82)]
ok("ice candidates are capped", codes[:80] == [200] * 80 and codes[80] == 429)
c.post(f"/calls/{k5}/end", headers=A)
before = run(main.db.calls.count_documents({"callee": uid("bola")}))
r = c.request("DELETE", "/me", json={"password": "password1"}, headers=B)
ok("account delete clears that persons calls", before > 0 and r.status_code == 200 and run(main.db.calls.count_documents({"caller": {"$exists": True}, "$or": [{"caller": uid("ada")}]})) == 0)
