import os, sys, asyncio
os.environ.update(SECRET_KEY="t"*32, MONGODB_URL="mongodb://x", FRONTEND_URL="https://site.example.com/", RESEND_API_KEY="k", MAIL_FROM="Officials <n@uase.tech>")
import mongomock_motor, motor.motor_asyncio as m
m.AsyncIOMotorClient = mongomock_motor.AsyncMongoMockClient
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import main
from fastapi.testclient import TestClient
main.app.router.on_startup.clear()
main._domain_cache["x.com"] = True
status = {"code": 403}
class Fake:
    def __init__(s, *a, **k): pass
    async def __aenter__(s): return s
    async def __aexit__(s, *a): pass
    async def post(s, url, headers=None, json=None): return type("R", (), {"status_code": status["code"]})()
main.httpx.AsyncClient = Fake
c = TestClient(main.app)
asyncio.get_event_loop().run_until_complete(main.db.users.create_index("email", unique=True))
asyncio.get_event_loop().run_until_complete(main.db.users.create_index("username", unique=True))
n = [0]
def ck(name, cond): n[0] += 1; print(("PASS " if cond else "FAIL ") + name); cond or sys.exit(1)

# email or phone, never both, never neither
ck("both email and phone is refused", c.post("/register", json={"email": "a@x.com", "phone": "08031234567", "username": "both1", "password": "password1"}).status_code == 422)
ck("neither is refused", c.post("/register", json={"username": "none1", "password": "password1"}).status_code == 422)
ck("a short phone number is refused", c.post("/register", json={"phone": "0803", "username": "short1", "password": "password1"}).status_code == 422)

# phone sign-up works, and the person can start straight away
r = c.post("/register", json={"phone": "0803 123 4567", "username": "tola", "password": "password1", "full_name": "Tola"})
ck("phone sign-up gives a token", r.status_code == 200 and "token" in r.json())
H = {"Authorization": "Bearer " + r.json()["token"]}
ck("same number written another way is already taken", c.post("/register", json={"phone": "+234 803 123 4567", "username": "tola2", "password": "password1"}).status_code == 409)
me = c.get("/me", headers=H).json()
ck("/me works for a phone account", me["username"] == "tola" and me["profile"]["phone"] == "2348031234567")
ck("phone account is not stopped by email confirmation", c.post("/businesses", json={"slug": "tola-shop", "name": "Tola Shop"}, headers=H).status_code in (200, 201))

# sign in by phone (any style), by username and by email
for who in ("08031234567", "+2348031234567", "0803-123-4567", "tola"):
    ck(f"sign in with {who}", c.post("/login", json={"email": who, "password": "password1"}).status_code == 200)
ck("wrong password is refused", c.post("/login", json={"email": "tola", "password": "nope-nope"}).status_code == 401)
ck("unknown phone is refused", c.post("/login", json={"email": "08000000000", "password": "password1"}).status_code == 401)
c.post("/register", json={"email": "ada@x.com", "username": "adaa", "password": "password1"})
ck("sign in with email still works", c.post("/login", json={"email": "ADA@x.com", "password": "password1"}).status_code == 200)
ck("sign in with username works for email accounts", c.post("/login", json={"email": "adaa", "password": "password1"}).status_code == 200)

# a mail provider that refuses our messages must never lock people out
ck("mail was refused for the email sign-up", main._mail["broken"] is True)
r = c.post("/register", json={"email": "bola@x.com", "username": "bola", "password": "password1"}); HB = {"Authorization": "Bearer " + r.json()["token"]}
me = c.get("/me", headers=HB).json()
ck("with mail broken, confirmation is not required", me["verification_required"] is False)
ck("with mail broken, an unconfirmed person can create a business", c.post("/businesses", json={"slug": "bola-shop", "name": "Bola Shop"}, headers=HB).status_code in (200, 201))
status["code"] = 200
c.post("/register", json={"email": "ciro@x.com", "username": "ciro", "password": "password1"})
ck("when mail works again, confirmation is required again", main._mail["broken"] is False and c.get("/me", headers=HB).json()["verification_required"] is True)
ck("trailing slash in FRONTEND_URL is tolerated for CORS", any(mw.cls.__name__ == "CORSMiddleware" and "https://site.example.com" in mw.kwargs["allow_origins"] for mw in main.app.user_middleware))

import jwt as _jwt
def life(t): d = _jwt.decode(t, main.SECRET, algorithms=["HS256"]); return (d["exp"] - d["iat"]) / 86400
ck("a normal sign-in lasts a day", round(life(c.post("/login", json={"email": "adaa", "password": "password1"}).json()["token"])) == 1)
ck("staying signed in lasts 30 days", round(life(c.post("/login", json={"email": "adaa", "password": "password1", "remember": True}).json()["token"])) == 30)
