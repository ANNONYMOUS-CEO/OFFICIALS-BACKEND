import os
import re
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from dotenv import load_dotenv
from bson import ObjectId
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.security import HTTPBearer
from motor.motor_asyncio import AsyncIOMotorClient
from pydantic import BaseModel, EmailStr, Field, HttpUrl, field_validator, model_validator
from pymongo.errors import DuplicateKeyError

load_dotenv()  # local runs read backend/.env; hosts like Render set real variables, which win
SECRET = os.environ["SECRET_KEY"]
db = AsyncIOMotorClient(os.environ["MONGODB_URL"], tz_aware=True)[os.getenv("DB_NAME", "officials")]
app = FastAPI(title="Officials API")
app.add_middleware(GZipMiddleware, minimum_size=800)  # smaller replies, faster on phones
app.add_middleware(CORSMiddleware, allow_origins=[u.strip().rstrip("/") for u in os.environ["FRONTEND_URL"].split(",") if u.strip()],
                   allow_methods=["*"], allow_headers=["*"])


@app.get("/health")
async def health():
    """Cheap check for uptime monitors; also keeps a sleeping Render service awake."""
    return {"ok": True}


@app.on_event("startup")
async def seed_if_asked():
    """Optional: set SEED_TEST_DATA=1 on Render to load the test users, =remove to delete them. Leave it empty in real use."""
    if (os.environ.get("SEED_TEST_DATA") or "").strip():
        import asyncio, seed_test_data
        print("[seed]", await asyncio.to_thread(seed_test_data.run_from_env))


@app.on_event("startup")
async def indexes():
    await db.users.create_index("email", unique=True)
    await db.users.create_index("username", unique=True)
    await db.businesses.create_index("slug", unique=True)
    await db.businesses.create_index("owner")
    await db.businesses.create_index([("location", "2dsphere")])
    await db.company_letters.create_index("ref", unique=True)
    await db.company_letters.create_index([("company", 1), ("to", 1)])
    await db.company_letters.create_index([("company", 1), ("from", 1)])
    await db.companies.create_index("members.user")
    await db.jobs.create_index("company")
    await db.jobs.create_index("owner")
    await db.jobs.create_index([("status", 1), ("_id", -1)])
    await db.applications.create_index([("job", 1), ("applicant", 1)], unique=True)
    await db.applications.create_index("applicant")
    await db.notifications.create_index([("user", 1), ("_id", -1)])
    await db.conversations.create_index("key", unique=True)
    await db.conversations.create_index([("members", 1), ("last_at", -1)])
    await db.messages.create_index([("conv", 1), ("_id", 1)])
    await db.devices.create_index("token", unique=True)
    await db.devices.create_index("user")
    await db.likes.create_index([("user", 1), ("kind", 1), ("ref", 1)], unique=True)
    await db.saves.create_index([("user", 1), ("kind", 1), ("ref", 1)], unique=True)
    await db.reviews.create_index([("slug", 1), ("user", 1)], unique=True)
    await db.reviews.create_index([("slug", 1), ("at", -1)])
    await db.users.create_index([("profile.listed", 1)])
    await db.resets.create_index("expires", expireAfterSeconds=0)
    await db.limits.create_index("expires", expireAfterSeconds=0)
    await db.resets.create_index("hash", unique=True)
    await db.audit.create_index([("user", 1), ("at", -1)])
    await db.trust_requests.create_index([("status", 1), ("at", 1)])
    await db.trust_requests.create_index([("kind", 1), ("ref", 1)])
    await db.requests.create_index([("slug", 1), ("status", 1)])
    await db.requests.create_index([("customer", 1), ("at", -1)])
    await db.designs.create_index([("space", 1), ("updated", -1)])
    await db.company_docs.create_index([("company", 1), ("created", -1)])
    await db.company_staff.create_index([("company", 1), ("user", 1)])
    await db.follows.create_index([("slug", 1), ("user", 1)])
    await db.portfolio.create_index([("user", 1), ("created", -1)])
    await db.company_links.create_index([("company", 1), ("user", 1), ("type", 1)])
    await db.company_links.create_index("user")
    await db.calls.create_index([("caller", 1), ("status", 1)])
    await db.listings.create_index([("status", 1), ("type", 1), ("_id", -1)])
    await db.listings.create_index("owner")
    await db.listing_comments.create_index([("listing", 1), ("_id", -1)])
    await db.cv_events.create_index([("owner", 1), ("_id", -1)])
    await db.users.create_index([("cv_public", 1)])
    await db.calls.create_index([("callee", 1), ("status", 1)])
    await db.calls.create_index([("conv", 1), ("_id", -1)])
    await db.personal_docs.create_index([("user", 1), ("created", -1)])
    await db.company_posts.create_index([("company", 1), ("created", -1)])
    await db.post_reads.create_index([("post", 1), ("user", 1)])
    await db.company_channels.create_index([("company", 1), ("created", 1)])
    await db.channel_msgs.create_index([("channel", 1), ("at", -1)])
    await db.meetings.create_index([("company", 1), ("start", -1)])
    await db.announcements.create_index([("slug", 1), ("at", -1)])
    await db.biz_docs.create_index([("slug", 1), ("created", -1)])
    await db.biz_docs.create_index("request")
    await db.id_cards.create_index("token", unique=True)
    await db.id_cards.create_index([("company", 1), ("user", 1)])
    await db.companies.create_index("profile.slug")
    await db.brands.create_index("space")


def norm_phone(raw: str) -> str:
    """Nigerian numbers become 234XXXXXXXXXX, so 0803 123 4567 and +234 803 123 4567 are the same person."""
    d = re.sub(r"\D", "", raw or "")
    if d.startswith("00"):
        d = d[2:]
    if d.startswith("0") and len(d) == 11:
        d = "234" + d[1:]
    return d


class Register(BaseModel):
    email: EmailStr | None = None
    phone: str | None = Field(None, max_length=20)
    username: str = Field(pattern=r"^[a-z0-9_]{3,30}$")
    password: str = Field(min_length=8, max_length=72)
    account_type: str = Field("individual", pattern="^(individual|business|company)$")
    full_name: str = Field("", max_length=100)
    remember: bool = False

    @model_validator(mode="after")
    def one_contact(self):
        if bool(self.email) == bool(self.phone):
            raise ValueError("Use either your email or your phone number, not both")
        if self.phone and not 10 <= len(norm_phone(self.phone)) <= 15:
            raise ValueError("That phone number does not look right")
        return self


class Login(BaseModel):
    email: str = Field(max_length=120)  # email, phone number or username
    password: str = Field(max_length=72)
    remember: bool = False


class Profile(BaseModel):
    full_name: str = Field("", max_length=100)
    headline: str = Field("", max_length=120)
    bio: str = Field("", max_length=1000)
    skills: str = Field("", max_length=500)
    location: str = Field("", max_length=100)
    phone: str = Field("", max_length=20)
    website: HttpUrl | None = None
    whatsapp: str = Field("", max_length=20, pattern=r"^[0-9+ ]*$")
    instagram: str = Field("", max_length=40, pattern=r"^[A-Za-z0-9_.]*$")
    facebook: str = Field("", max_length=60, pattern=r"^[A-Za-z0-9_.\-]*$")
    tiktok: str = Field("", max_length=40, pattern=r"^[A-Za-z0-9_.]*$")
    linkedin: str = Field("", max_length=60, pattern=r"^[A-Za-z0-9_.\-]*$")
    x: str = Field("", max_length=30, pattern=r"^[A-Za-z0-9_]*$")
    show_location: bool = False
    show_phone: bool = False
    listed: bool = False  # opt in to appear in the public feed


# ---------- Rate limits (counted in MongoDB so they are shared and survive restarts) ----------
from collections import defaultdict, deque
from fastapi import Request
from pymongo import ReturnDocument

_hits = defaultdict(deque)  # only used if the database cannot be reached


def limit(name: str, count: int, seconds: int):
    async def check(request: Request):
        # Render adds the real address at the end of X-Forwarded-For, so that is the one to trust.
        fwd = request.headers.get("x-forwarded-for", "")
        ip = fwd.split(",")[-1].strip() or (request.client.host if request.client else "unknown")
        try:
            window = int(time.time() // seconds)
            doc = await db.limits.find_one_and_update(
                {"_id": f"{name}:{ip}:{window}"},
                {"$inc": {"n": 1}, "$setOnInsert": {"expires": datetime.now(timezone.utc) + timedelta(seconds=seconds * 2)}},
                upsert=True, return_document=ReturnDocument.AFTER)
            used = doc["n"]
        except Exception:
            q = _hits[(name, ip)]
            now = time.monotonic()
            while q and now - q[0] > seconds:
                q.popleft()
            q.append(now)
            used = len(q)
            if len(_hits) > 20000:
                for k in [k for k, v in _hits.items() if not v or now - v[-1] > seconds][:5000]:
                    _hits.pop(k, None)
        if used > count:
            raise HTTPException(429, "Too many tries. Please wait a few minutes and try again.")
    return Depends(check)


def token(user_id, remember: bool = False) -> dict:
    """One day by default; 30 days when the person asked to stay signed in on their own device."""
    now = datetime.now(timezone.utc)
    claims = {"sub": str(user_id), "iat": int(now.timestamp()), "exp": now + timedelta(days=30 if remember else 1)}
    return {"token": jwt.encode(claims, SECRET, "HS256")}


async def current_user(request: Request, cred=Depends(HTTPBearer())):
    try:
        claims = jwt.decode(cred.credentials, SECRET, algorithms=["HS256"])
        if claims.get("pv"):  # picture-preview links are not logins
            raise ValueError("preview token")
        user = await db.users.find_one({"_id": ObjectId(claims["sub"])})
        # Signing in again is required after the password changed.
        if user and claims.get("iat", 0) < user.get("pw_changed", 0):
            user = None
    except Exception:
        user = None
    if not user:
        raise HTTPException(401, "Log in again")
    user["_space_token"] = request.headers.get("x-space-token")  # proof that a PIN was entered for a space
    return user


def _has_mail_records(domain: str):
    """True/False when DNS gives a clear answer, None when DNS itself seems unreliable."""
    import dns.exception
    import dns.resolver
    def lookup(name, kind):
        try:
            dns.resolver.resolve(name, kind, lifetime=3)
            return True
        except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
            return False
    try:
        if lookup(domain, "MX") or lookup(domain, "A") or lookup(domain, "AAAA"):
            return True
        if not lookup("gmail.com", "MX"):  # control: if even this fails, our DNS is the problem, not their address
            return None
        return False
    except Exception:
        return None


_domain_cache: dict = {}


async def email_domain_ok(email: str) -> bool:
    """False only when the domain clearly cannot receive mail (it does not exist or has no mail server).
    Anything uncertain lets the person through; the confirmation email is the real test."""
    import asyncio
    domain = email.rsplit("@", 1)[-1].lower()
    if domain in _domain_cache:
        return _domain_cache[domain]
    try:
        res = await asyncio.wait_for(asyncio.to_thread(_has_mail_records, domain), 12)
    except Exception:
        return True
    if res is None:
        return True
    if len(_domain_cache) < 5000:
        _domain_cache[domain] = res
    return res


@app.post("/register", dependencies=[limit("register", 20, 3600)])
async def register(data: Register):
    phone = norm_phone(data.phone) if data.phone else None
    if data.email and not await email_domain_ok(data.email):
        raise HTTPException(422, "That email address looks wrong: its domain cannot receive mail. Please check the spelling.")
    hashed = bcrypt.hashpw(data.password.encode()[:72], bcrypt.gensalt())
    doc = {"password": hashed, "username": data.username, "account_type": data.account_type, "email_verified": False,
           "profile": {"full_name": data.full_name.strip()} if data.full_name.strip() else {}}
    if phone:  # phone-only accounts get a private placeholder address so every other feature keeps working
        doc.update({"email": f"p{phone}@phone.officials.invalid", "phone": phone, "phone_only": True})
        doc["profile"]["phone"] = phone
    else:
        doc["email"] = data.email.lower()
    try:
        result = await db.users.insert_one(doc)
    except DuplicateKeyError:
        raise HTTPException(409, "That phone number, email or username is already taken" if phone else "That email or username is already taken")
    if not phone:
        await issue_verification(result.inserted_id, doc["email"], data.username)
    return token(result.inserted_id, data.remember)


async def find_login(ident: str):
    ident = ident.strip()
    if "@" in ident:
        return await db.users.find_one({"email": ident.lower()})
    if re.fullmatch(r"[+0-9 \-]{8,20}", ident):
        return await db.users.find_one({"phone": norm_phone(ident)})
    return await db.users.find_one({"username": ident.lower()})


@app.post("/login", dependencies=[limit("login", 20, 300)])
async def login(data: Login):
    user = await find_login(data.email)
    if not user or not bcrypt.checkpw(data.password.encode()[:72], user["password"]):
        raise HTTPException(401, "Wrong email, phone number or password")
    return token(user["_id"], data.remember)


@app.get("/me")
async def me(user=Depends(current_user)):
    return {"username": user["username"], "profile": user["profile"], "is_admin": is_admin(user),
            "photo": user.get("photo"), "account_type": user.get("account_type", "individual"),
            "email_verified": bool(user.get("email_verified")), "verification_required": mail_enabled(),
            "verified": bool(user.get("verified")), "goals": user.get("goals", [])}


GOALS = ("work", "hire", "sell", "buy", "company")


class GoalsIn(BaseModel):
    goals: list[str] = Field(default_factory=list, max_length=5)


@app.put("/me/goals")
async def set_goals(data: GoalsIn, user=Depends(current_user)):
    """What the person came here to do. Only used to show the right tools first; nothing is locked."""
    clean = [g for i, g in enumerate(data.goals) if g in GOALS and g not in data.goals[:i]]
    await db.users.update_one({"_id": user["_id"]}, {"$set": {"goals": clean}})
    return {"goals": clean}


@app.put("/me")
async def save(data: Profile, user=Depends(current_user)):
    await db.users.update_one({"_id": user["_id"]},
                              {"$set": {"profile": data.model_dump(mode="json")}})
    return {"ok": True}


@app.get("/u/{username}")
async def public(username: str):
    user = await db.users.find_one_and_update({"username": username, "hidden": {"$ne": True}}, {"$inc": {"views": 1}})
    if not user:
        raise HTTPException(404, "No such page")
    p = dict(user["profile"])
    if not p.get("show_phone", False):
        p.pop("whatsapp", None)  # a WhatsApp number is a phone number: same privacy switch
    for field in ("phone", "location"):
        if not p.pop(f"show_{field}", False):
            p.pop(field, None)
    return {"username": username, "profile": p, "photo": user.get("photo"), "verified": bool(user.get("verified")),
            "cv_on": bool(user.get("cv_public")), "base_city": (user.get("base") or {}).get("city", "")}


# ---------- CV and letters ----------
class Job(BaseModel):
    role: str = Field("", max_length=100)
    company: str = Field("", max_length=100)
    period: str = Field("", max_length=50)
    details: str = Field("", max_length=1000)


class School(BaseModel):
    school: str = Field("", max_length=100)
    qualification: str = Field("", max_length=100)
    period: str = Field("", max_length=50)


class CV(BaseModel):
    experience: list[Job] = Field(default_factory=list, max_length=20)
    education: list[School] = Field(default_factory=list, max_length=20)


class Letter(BaseModel):
    title: str = Field(max_length=150)
    body: str = Field(max_length=10000)


@app.get("/me/cv")
async def get_cv(user=Depends(current_user)):
    return {"cv": user.get("cv", {"experience": [], "education": []}),
            "profile": user["profile"], "photo": user.get("photo")}


@app.put("/me/cv")
async def save_cv(data: CV, user=Depends(current_user)):
    await db.users.update_one({"_id": user["_id"]}, {"$set": {"cv": data.model_dump()}})
    return {"ok": True}


def letter_out(doc):
    return {"id": str(doc["_id"]), "title": doc["title"], "body": doc["body"]}


@app.get("/letters")
async def list_letters(user=Depends(current_user)):
    docs = db.letters.find({"owner": user["_id"]}).sort("_id", -1).limit(200)
    return [letter_out(d) async for d in docs]


@app.post("/letters")
async def add_letter(data: Letter, user=Depends(current_user)):
    result = await db.letters.insert_one({"owner": user["_id"], **data.model_dump()})
    return {"id": str(result.inserted_id)}


@app.get("/letters/{letter_id}")
async def get_letter(letter_id: str, user=Depends(current_user)):
    try:
        doc = await db.letters.find_one({"_id": ObjectId(letter_id), "owner": user["_id"]})
    except Exception:
        doc = None
    if not doc:
        raise HTTPException(404, "Letter not found")
    return letter_out(doc)


@app.delete("/letters/{letter_id}")
async def delete_letter(letter_id: str, user=Depends(current_user)):
    try:
        await db.letters.delete_one({"_id": ObjectId(letter_id), "owner": user["_id"]})
    except Exception:
        raise HTTPException(404, "Letter not found")
    return {"ok": True}


# ---------- Image storage (Cloudinary, with a database fallback) ----------
import hashlib
import logging
import time
from urllib.parse import urlparse


def cloud_conf():
    """(cloud, key, secret) from CLOUDINARY_* variables or CLOUDINARY_URL, or None when not set up."""
    cloud, key, secret = (os.getenv("CLOUDINARY_CLOUD_NAME"), os.getenv("CLOUDINARY_API_KEY"),
                          os.getenv("CLOUDINARY_API_SECRET"))
    url = os.getenv("CLOUDINARY_URL")
    if url and not (cloud and key and secret):
        u = urlparse(url)
        cloud, key, secret = u.hostname, u.username, u.password
    return (cloud, key, secret) if cloud and key and secret else None


def cloud_sign(params: dict, secret: str) -> str:
    base = "&".join(f"{k}={params[k]}" for k in sorted(params) if params[k] not in (None, ""))
    return hashlib.sha1((base + secret).encode()).hexdigest()


def is_our_url(v: str) -> bool:
    c = cloud_conf()
    return bool(c) and v.startswith(f"https://res.cloudinary.com/{c[0]}/image/")


async def cloud_post(path: str, data: dict):
    import httpx
    c = cloud_conf()
    async with httpx.AsyncClient(timeout=30) as client:
        r = await client.post(f"https://api.cloudinary.com/v1_1/{c[0]}/{path}", data=data)
    r.raise_for_status()
    return r.json()


async def store_image(value, public_id: str):
    """Returns what to keep in the database. A data URL is uploaded and replaced by its https link.
    Our own links pass through unchanged. Without Cloudinary the data URL is kept as it is."""
    if not value or value.startswith("https://") or not cloud_conf():
        return value
    c = cloud_conf()
    params = {"public_id": public_id, "overwrite": "true", "invalidate": "true", "timestamp": int(time.time())}
    try:
        res = await cloud_post("image/upload", {**params, "file": value, "api_key": c[1],
                                                 "signature": cloud_sign(params, c[2])})
        return res["secure_url"]
    except Exception:
        logging.getLogger("officials").exception("Cloudinary upload failed")
        raise HTTPException(502, "Could not save the photo. Please try again.")


async def drop_images(public_ids=(), prefix=None):
    """Best effort. A failure here never blocks the person."""
    c = cloud_conf()
    if not c:
        return
    import httpx
    try:
        async with httpx.AsyncClient(timeout=20, auth=(c[1], c[2])) as client:
            for pid in public_ids:
                params = {"public_id": pid, "invalidate": "true", "timestamp": int(time.time())}
                await client.post(f"https://api.cloudinary.com/v1_1/{c[0]}/image/destroy",
                                  data={**params, "api_key": c[1], "signature": cloud_sign(params, c[2])})
            if prefix:
                await client.delete(f"https://api.cloudinary.com/v1_1/{c[0]}/resources/image/upload",
                                    params={"prefix": prefix})
    except Exception:
        logging.getLogger("officials").warning("Cloudinary cleanup failed", exc_info=True)


def thumb(url: str, size: int = 120) -> str:
    """A small square version for lists, so the feed stays light."""
    return url.replace("/image/upload/", f"/image/upload/w_{size},h_{size},c_fill,f_auto,q_auto/", 1)


# ---------- Profile photo ----------
class Photo(BaseModel):
    data: str = Field(max_length=250_000)


@app.put("/me/photo")
async def save_photo(data: Photo, user=Depends(current_user)):
    try:
        real_image(data.data, "data:image/jpeg;base64,", b"\xff\xd8\xff", "JPEG")
    except ValueError as e:
        raise HTTPException(422, str(e))
    stored = await store_image(data.data, f"officials/u/{user['_id']}")
    await db.users.update_one({"_id": user["_id"]}, {"$set": {"photo": stored}})
    return {"ok": True, "photo": stored}


@app.delete("/me/photo")
async def remove_photo(user=Depends(current_user)):
    await db.users.update_one({"_id": user["_id"]}, {"$unset": {"photo": ""}})
    if str(user.get("photo", "")).startswith("https://"):
        await drop_images([f"officials/u/{user['_id']}"])
    return {"ok": True}


# ---------- Business and professional pages ----------
import math
import re

JPEG = "data:image/jpeg;base64,"
HANDLE = r"^[A-Za-z0-9._]{0,40}$"


def real_image(v: str, prefix: str, magic: bytes, what: str):
    """The text must start with the right data-URL header AND decode to a file that really is that image type."""
    import base64
    import binascii
    if not v.startswith(prefix):
        raise ValueError(f"Use a {what} image")
    try:
        raw = base64.b64decode(v[len(prefix):], validate=True)
    except (binascii.Error, ValueError):
        raise ValueError(f"That is not a valid {what} image")
    if not raw.startswith(magic):
        raise ValueError(f"That is not a valid {what} image")
    return v


def jpeg_only(v):
    if not v or is_our_url(v):
        return v
    if v.startswith("https://"):
        raise ValueError("Use JPEG photos")
    return real_image(v, JPEG, b"\xff\xd8\xff", "JPEG")


class Item(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    price: str = Field("", max_length=40)
    description: str = Field("", max_length=500)
    photo: str | None = Field(None, max_length=90_000)

    @field_validator("photo")
    @classmethod
    def _photo(cls, v):
        return jpeg_only(v)


class BusinessIn(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    category: str = Field("", max_length=60)
    description: str = Field("", max_length=2000)
    city: str = Field("", max_length=60)
    state: str = Field("", max_length=60)
    address: str = Field("", max_length=200)
    phone: str = Field("", max_length=20)
    whatsapp: str = Field("", pattern=r"^\d{0,15}$")
    email: EmailStr | None = None
    website: HttpUrl | None = None
    instagram: str = Field("", pattern=HANDLE)
    facebook: str = Field("", pattern=HANDLE)
    tiktok: str = Field("", pattern=HANDLE)
    x: str = Field("", pattern=HANDLE)
    logo: str | None = Field(None, max_length=60_000)
    offer: str = Field("products", pattern="^(products|services)$")
    service_modes: list[str] = Field(default_factory=list, max_length=3)
    items: list[Item] = Field(default_factory=list, max_length=12)
    lat: float | None = Field(None, ge=-90, le=90)
    lng: float | None = Field(None, ge=-180, le=180)

    @field_validator("logo")
    @classmethod
    def _logo(cls, v):
        return jpeg_only(v)


class NewBusiness(BaseModel):
    slug: str = Field(pattern=r"^[a-z0-9-]{3,40}$")
    name: str = Field(min_length=2, max_length=100)


class Report(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


def public_biz(doc):
    out = {k: v for k, v in doc.items() if k not in ("_id", "owner", "location")}
    loc = doc.get("location")
    if loc:
        out["lng"], out["lat"] = loc["coordinates"]
    return out


def km_between(lat1, lng1, lat2, lng2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (math.sin((p2 - p1) / 2) ** 2
         + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lng2 - lng1) / 2) ** 2)
    return 6371 * 2 * math.asin(math.sqrt(a))


@app.post("/businesses")
async def create_business(data: NewBusiness, user=Depends(current_user)):
    require_verified(user)
    if await db.businesses.count_documents({"owner": user["_id"]}) >= 5:
        raise HTTPException(409, "You can have up to 5 business pages")
    try:
        await db.businesses.insert_one({
            "owner": user["_id"], "slug": data.slug, "name": data.name,
            "category": "", "description": "", "city": "", "state": "", "address": "",
            "phone": "", "whatsapp": "", "email": None, "website": None,
            "instagram": "", "facebook": "", "tiktok": "", "x": "", "logo": None, "items": []})
    except DuplicateKeyError:
        raise HTTPException(409, "That page address is already taken")
    return {"slug": data.slug}


@app.get("/businesses/mine")
async def my_businesses(user=Depends(current_user)):
    docs = db.businesses.find({"owner": user["_id"]}, {"slug": 1, "name": 1, "verified": 1}).limit(10)
    return [{"slug": d["slug"], "name": d["name"], "verified": bool(d.get("verified"))} async for d in docs]


@app.put("/businesses/{slug}")
async def update_business(slug: str, data: BusinessIn, user=Depends(current_user)):
    from spaces import business_gate
    business_gate(user, slug)
    fields = data.model_dump(mode="json", exclude={"lat", "lng"})
    ops = {"$set": fields}
    fields["logo"] = await store_image(fields.get("logo"), f"officials/b/{slug}/logo")
    for it in fields["items"]:
        if it.get("photo") and not it["photo"].startswith("https://"):
            it["photo"] = await store_image(it["photo"], f"officials/b/{slug}/i{hashlib.sha1(it['photo'].encode()).hexdigest()[:16]}")
    if data.lat is not None and data.lng is not None:
        fields["location"] = {"type": "Point", "coordinates": [data.lng, data.lat]}
    else:
        ops["$unset"] = {"location": ""}
    result = await db.businesses.update_one({"slug": slug, "owner": user["_id"]}, ops)
    if not result.matched_count:
        raise HTTPException(404, "Page not found")
    return {"ok": True}


@app.delete("/businesses/{slug}")
async def delete_business(slug: str, user=Depends(current_user)):
    from spaces import business_gate
    business_gate(user, slug)
    result = await db.businesses.delete_one({"slug": slug, "owner": user["_id"]})
    if not result.deleted_count:
        raise HTTPException(404, "Page not found")
    await db.reviews.delete_many({"slug": slug})
    await db.requests.delete_many({"slug": slug})
    await db.trust_requests.delete_many({"kind": "b", "ref": slug})
    await db.designs.delete_many({"space": f"business:{slug}"})
    for coll in ("follows", "announcements", "biz_docs"):
        await db[coll].delete_many({"slug": slug})
    await db.brands.delete_many({"space": f"business:{slug}"})
    for lid in [x["_id"] async for x in db.listings.find({"business": slug}, {"_id": 1})]:
        await db.listing_comments.delete_many({"listing": lid})
        await drop_images(prefix=f"officials/l/{lid}")
    await db.listings.delete_many({"business": slug})
    await drop_images(prefix=f"officials/b/{slug}")
    return {"ok": True}


@app.get("/b/{slug}")
async def get_business(slug: str):
    doc = await db.businesses.find_one_and_update({"slug": slug, "hidden": {"$ne": True}}, {"$inc": {"views": 1}})
    if not doc:
        raise HTTPException(404, "No such page")
    return public_biz(doc)


@app.post("/b/{slug}/report", dependencies=[limit("report", 5, 3600)])
async def report_business(slug: str, data: Report):
    if not await db.businesses.find_one({"slug": slug}, {"_id": 1}):
        raise HTTPException(404, "No such page")
    await db.reports.insert_one({"kind": "b", "ref": slug, "reason": data.reason, "status": "open",
                                 "at": datetime.now(timezone.utc)})
    return {"ok": True}


# ---------- Reports and moderation ----------
TARGETS = {"b": ("businesses", "slug"), "u": ("users", "username"), "jobs": ("jobs", "_id"), "r": ("reviews", "_id"), "l": ("listings", "_id")}


def is_admin(user) -> bool:
    admins = {e.strip().lower() for e in os.getenv("ADMIN_EMAILS", "").split(",") if e.strip()}
    return user["email"].lower() in admins


async def admin_user(user=Depends(current_user)):
    if not is_admin(user):
        raise HTTPException(403, "Admins only")
    return user


def target_filter(kind: str, ref: str):
    if kind not in TARGETS:
        raise HTTPException(422, "Unknown kind")
    coll, field = TARGETS[kind]
    return db[coll], {field: oid(ref) if field == "_id" else ref}


class ReportIn(BaseModel):
    kind: str = Field(pattern="^(b|u|jobs|r|l)$")
    ref: str = Field(min_length=1, max_length=60)
    reason: str = Field(min_length=3, max_length=500)


@app.post("/reports", dependencies=[limit("reports", 20, 3600)])
async def create_report(data: ReportIn, user=Depends(current_user)):
    coll, flt = target_filter(data.kind, data.ref)
    target = await coll.find_one(flt)
    if not target:
        raise HTTPException(404, "Not found")
    if data.kind == "u" and target["_id"] == user["_id"]:
        raise HTTPException(422, "You cannot report yourself")
    if data.kind == "b" and target.get("owner") == user["_id"]:
        raise HTTPException(422, "You cannot report your own page")
    if data.kind == "r" and target["user"] == user["_id"]:
        raise HTTPException(422, "You cannot report your own review")
    if data.kind == "l" and target.get("owner") == user["_id"]:
        raise HTTPException(422, "You cannot report your own listing")
    await db.reports.update_one(
        {"kind": data.kind, "ref": data.ref, "by": user["_id"], "status": "open"},
        {"$setOnInsert": {"reason": data.reason, "at": datetime.now(timezone.utc)}}, upsert=True)
    return {"ok": True}


async def target_title(kind, doc):
    if kind == "b":
        return doc["name"]
    if kind == "u":
        return (doc.get("profile") or {}).get("full_name") or doc["username"]
    if kind == "l":
        return f"Listing: {doc['title']} (by {doc.get('by', '')})"
    if kind == "r":
        return f"{doc['rating']}★ review of {doc['slug']}: {doc['text'][:80]}"
    return f"{doc['title']} ({doc.get('company_name', '')})"


@app.get("/admin/reports")
async def admin_reports(admin=Depends(admin_user)):
    """Open reports grouped by what was reported, most reported first."""
    groups = {}
    async for r in db.reports.find({"status": "open"}).sort("_id", -1).limit(500):
        key = (r.get("kind", "b"), r.get("ref") or r.get("slug"))
        g = groups.setdefault(key, {"kind": key[0], "ref": key[1], "count": 0, "reasons": []})
        g["count"] += 1
        if len(g["reasons"]) < 5:
            g["reasons"].append(r["reason"])
    out = []
    for g in groups.values():
        try:
            coll, flt = target_filter(g["kind"], g["ref"])
        except HTTPException:
            continue
        t = await coll.find_one(flt)
        if t:
            out.append({**g, "title": await target_title(g["kind"], t), "hidden": bool(t.get("hidden"))})
    return sorted(out, key=lambda g: -g["count"])


class Decision(BaseModel):
    kind: str = Field(pattern="^(b|u|jobs|r|l)$")
    ref: str = Field(min_length=1, max_length=60)
    action: str = Field(pattern="^(dismiss|hide|restore)$")


@app.post("/admin/reports/decide")
async def admin_decide(data: Decision, admin=Depends(admin_user)):
    coll, flt = target_filter(data.kind, data.ref)
    target = await coll.find_one(flt)
    if not target:
        raise HTTPException(404, "Not found")
    if data.action == "hide":
        await coll.update_one({"_id": target["_id"]}, {"$set": {"hidden": True}})
    elif data.action == "restore":
        await coll.update_one({"_id": target["_id"]}, {"$unset": {"hidden": ""}})
    if data.kind == "r":
        await refresh_rating(target["slug"])
    await db.reports.update_many(
        {"kind": data.kind, "$or": [{"ref": data.ref}, {"slug": data.ref}], "status": "open"},
        {"$set": {"status": "closed", "decision": data.action, "decided_by": admin["_id"]}})
    return {"ok": True}


@app.get("/search")
async def search(q: str = Query("", max_length=60), city: str = Query("", max_length=60),
                 category: str = Query("", max_length=60),
                 lat: float | None = Query(None, ge=-90, le=90),
                 lng: float | None = Query(None, ge=-180, le=180),
                 radius_km: float = Query(25, gt=0, le=200)):
    def rx(text):
        return {"$regex": re.escape(text.strip()), "$options": "i"}

    conditions = []
    if q.strip():
        conditions.append({"$or": [{"name": rx(q)}, {"category": rx(q)},
                                   {"description": rx(q)}, {"items.title": rx(q)}]})
    if city.strip():
        conditions.append({"$or": [{"city": rx(city)}, {"state": rx(city)}]})
    if category.strip():
        conditions.append({"category": rx(category)})
    conditions.append({"hidden": {"$ne": True}})
    flt = {"$and": conditions}
    near = lat is not None and lng is not None
    if near:
        flt["location"] = {"$near": {
            "$geometry": {"type": "Point", "coordinates": [lng, lat]},
            "$maxDistance": radius_km * 1000}}
    cursor = db.businesses.find(flt, {"slug": 1, "name": 1, "category": 1, "city": 1,
                                      "state": 1, "logo": 1, "description": 1, "location": 1,
                                      "rating_avg": 1, "rating_count": 1, "verified": 1, "jobs_done": 1})
    if not near:
        cursor = cursor.sort("_id", -1)
    results = []
    async for d in cursor.limit(30):
        row = {"slug": d["slug"], "name": d["name"], "category": d.get("category", ""),
               "city": d.get("city", ""), "state": d.get("state", ""), "logo": d.get("logo"),
               "description": d.get("description", "")[:140], "distance_km": None,
               "rating": d.get("rating_avg"), "rating_count": d.get("rating_count", 0),
               "verified": bool(d.get("verified")), "jobs_done": d.get("jobs_done", 0)}
        if near and d.get("location"):
            dlng, dlat = d["location"]["coordinates"]
            row["distance_km"] = round(km_between(lat, lng, dlat, dlng), 1)
        results.append(row)
    return results


# ---------- Signature ----------
import secrets

PNG = "data:image/png;base64,"


class PngImage(BaseModel):
    data: str = Field(max_length=200_000)

    @field_validator("data")
    @classmethod
    def _png(cls, v):
        return real_image(v, PNG, b"\x89PNG\r\n\x1a\n", "PNG")


@app.get("/me/signature")
async def get_signature(user=Depends(current_user)):
    return {"signature": user.get("signature")}


@app.put("/me/signature")
async def save_signature(data: PngImage, user=Depends(current_user)):
    await db.users.update_one({"_id": user["_id"]}, {"$set": {"signature": data.data}})
    return {"ok": True}


@app.delete("/me/signature")
async def remove_signature(user=Depends(current_user)):
    await db.users.update_one({"_id": user["_id"]}, {"$unset": {"signature": ""}})
    return {"ok": True}


# ---------- Companies ----------
def oid(value: str):
    try:
        return ObjectId(value)
    except Exception:
        raise HTTPException(404, "Not found")


async def member_company(cid: str, user):
    company = await db.companies.find_one({
        "_id": oid(cid),
        "members": {"$elemMatch": {"user": user["_id"], "status": "active"}}})
    if not company:
        raise HTTPException(404, "Company not found")
    from spaces import company_gate  # PIN rules, see spaces.py
    company_gate(company, user)
    return company


def require_admin(company, user):
    if company["owner"] != user["_id"]:
        raise HTTPException(403, "Only the company admin can do this")


ROLE_PATTERN = "^(member|hr|approver)$"


def role_of(company, user):
    """admin (the owner), hr, approver or member. None if the person is not an active member."""
    if company["owner"] == user["_id"]:
        return "admin"
    m = next((m for m in company["members"] if m["user"] == user["_id"] and m["status"] == "active"), None)
    return m.get("role", "member") if m else None


def require_hr(company, user):
    if role_of(company, user) not in ("admin", "hr"):
        raise HTTPException(403, "Only the company admin or HR can do this")


def may_stamp(company, user):
    return role_of(company, user) in ("admin", "approver")


async def hr_company(company_id, user):
    c = await db.companies.find_one({"_id": company_id})
    return c if c and role_of(c, user) in ("admin", "hr") else None


class NewCompany(BaseModel):
    name: str = Field(min_length=2, max_length=100)


class Invite(BaseModel):
    username: str = Field(pattern=r"^[a-z0-9_]{3,30}$")
    role: str = Field("member", pattern=ROLE_PATTERN)


class RoleChange(BaseModel):
    role: str = Field(pattern=ROLE_PATTERN)


class Respond(BaseModel):
    accept: bool


@app.post("/companies")
async def create_company(data: NewCompany, user=Depends(current_user)):
    if await db.companies.count_documents({"owner": user["_id"]}) >= 3:
        raise HTTPException(409, "You can create up to 3 companies")
    result = await db.companies.insert_one({
        "name": data.name, "owner": user["_id"], "stamp": None,
        "members": [{"user": user["_id"], "username": user["username"], "status": "active"}]})
    return {"id": str(result.inserted_id)}


@app.get("/companies/mine")
async def my_companies(user=Depends(current_user)):
    out = {"companies": [], "invitations": []}
    async for c in db.companies.find({"members.user": user["_id"]}):
        mine = next(m for m in c["members"] if m["user"] == user["_id"])
        row = {"id": str(c["_id"]), "name": c["name"], "is_admin": c["owner"] == user["_id"],
               "role": role_of(c, user) if mine["status"] == "active" else None}
        out["companies" if mine["status"] == "active" else "invitations"].append(row)
    return out


@app.get("/companies/{cid}")
async def get_company(cid: str, user=Depends(current_user)):
    c = await member_company(cid, user)
    names, titles = {}, {}
    async for u in db.users.find({"_id": {"$in": [m["user"] for m in c["members"]]}}, {"profile.full_name": 1, "space_details": 1}):
        shown = (u.get("space_details") or {}).get(f"company:{cid}") or {}
        names[u["_id"]] = shown.get("display_name") or u.get("profile", {}).get("full_name", "")
        titles[u["_id"]] = shown.get("title", "")
    admin = c["owner"] == user["_id"]
    my_role = role_of(c, user)
    members = [{"username": m["username"], "full_name": names.get(m["user"], ""), "title": titles.get(m["user"], ""),
                "status": m["status"], "owner": m["user"] == c["owner"],
                "role": "admin" if m["user"] == c["owner"] else m.get("role", "member")}
               for m in c["members"] if my_role in ("admin", "hr") or m["status"] == "active"]
    return {"id": cid, "name": c["name"], "stamp": c.get("stamp"), "is_admin": admin, "verified": bool(c.get("verified")),
            "my_role": my_role, "can_hire": my_role in ("admin", "hr"),
            "can_stamp": may_stamp(c, user) and bool(c.get("stamp")), "members": members}


@app.post("/companies/{cid}/invite")
async def invite_member(cid: str, data: Invite, user=Depends(current_user)):
    c = await member_company(cid, user)
    require_hr(c, user)
    if data.role != "member":
        require_admin(c, user)
    target = await db.users.find_one({"username": data.username})
    if not target:
        raise HTTPException(404, "No one has that username")
    if any(m["user"] == target["_id"] for m in c["members"]):
        raise HTTPException(409, "Already invited or already a member")
    if len(c["members"]) >= 50:
        raise HTTPException(409, "A company can have up to 50 members")
    await db.companies.update_one({"_id": c["_id"]}, {"$push": {"members": {
        "user": target["_id"], "username": target["username"], "status": "invited",
        "role": data.role}}})
    await notify(target["_id"], f"You are invited to join {c['name']}", "/company")
    return {"ok": True}


@app.put("/companies/{cid}/members/{username}/role")
async def set_member_role(cid: str, username: str, data: RoleChange, user=Depends(current_user)):
    c = await member_company(cid, user)
    require_admin(c, user)
    target = next((m for m in c["members"] if m["username"] == username), None)
    if not target:
        raise HTTPException(404, "Member not found")
    if target["user"] == c["owner"]:
        raise HTTPException(409, "The admin's role cannot be changed")
    await db.companies.update_one({"_id": c["_id"], "members.user": target["user"]},
                                  {"$set": {"members.$.role": data.role}})
    if target["status"] == "active":
        label = {"member": "a member", "hr": "HR", "approver": "an approver"}[data.role]
        await notify(target["user"], f"You are now {label} at {c['name']}", f"/company/{c['_id']}")
    return {"ok": True}


@app.post("/companies/{cid}/respond")
async def respond_to_invite(cid: str, data: Respond, user=Depends(current_user)):
    c = await db.companies.find_one({
        "_id": oid(cid), "members": {"$elemMatch": {"user": user["_id"], "status": "invited"}}})
    if not c:
        raise HTTPException(404, "No invitation found")
    if data.accept:
        await db.companies.update_one({"_id": c["_id"], "members.user": user["_id"]},
                                      {"$set": {"members.$.status": "active"}})
        await notify(c["owner"], f"{display_name(user)} joined {c['name']}", f"/company/{c['_id']}")
    else:
        await db.companies.update_one({"_id": c["_id"]}, {"$pull": {"members": {"user": user["_id"]}}})
    return {"ok": True}


@app.delete("/companies/{cid}/members/{username}")
async def remove_member(cid: str, username: str, user=Depends(current_user)):
    c = await member_company(cid, user)
    if c["owner"] != user["_id"] and username != user["username"]:
        raise HTTPException(403, "Only the company admin can remove other members")
    target = next((m for m in c["members"] if m["username"] == username), None)
    if not target:
        raise HTTPException(404, "Member not found")
    if target["user"] == c["owner"]:
        raise HTTPException(409, "The admin cannot be removed")
    await db.companies.update_one({"_id": c["_id"]}, {"$pull": {"members": {"user": target["user"]}}})
    await db.id_cards.update_many({"company": c["_id"], "user": target["user"], "status": "active"}, {"$set": {"status": "revoked", "reason": "left"}})
    return {"ok": True}


@app.put("/companies/{cid}/stamp")
async def save_stamp(cid: str, data: PngImage, user=Depends(current_user)):
    c = await member_company(cid, user)
    require_admin(c, user)
    await db.companies.update_one({"_id": c["_id"]}, {"$set": {"stamp": data.data}})
    return {"ok": True}


# ---------- Letters for approval ----------
class CompanyLetter(BaseModel):
    to: str = Field(pattern=r"^[a-z0-9_]{3,30}$")
    subject: str = Field(min_length=2, max_length=150)
    body: str = Field(min_length=2, max_length=10000)


class Decision(BaseModel):
    approve: bool
    comment: str = Field("", max_length=500)
    sign: bool = True
    stamp: bool = False


def display_name(user):
    return user.get("profile", {}).get("full_name") or user["username"]


def letter_row(d):
    return {"id": str(d["_id"]), "ref": d["ref"], "subject": d["subject"], "status": d["status"],
            "from_name": d["from_name"], "from_username": d["from_username"],
            "to_name": d["to_name"], "to_username": d["to_username"],
            "created": d["created"].isoformat()}


@app.post("/companies/{cid}/letters")
async def send_company_letter(cid: str, data: CompanyLetter, user=Depends(current_user)):
    c = await member_company(cid, user)
    target = next((m for m in c["members"]
                   if m["username"] == data.to and m["status"] == "active"), None)
    if not target or target["user"] == user["_id"]:
        raise HTTPException(422, "Choose another member of this company")
    recipient = await db.users.find_one({"_id": target["user"]})
    ref = "OFF-" + secrets.token_hex(4).upper()
    result = await db.company_letters.insert_one({
        "company": c["_id"], "company_name": c["name"], "ref": ref,
        "from": user["_id"], "from_username": user["username"], "from_name": display_name(user),
        "to": recipient["_id"], "to_username": recipient["username"], "to_name": display_name(recipient),
        "subject": data.subject, "body": data.body, "status": "pending",
        "created": datetime.now(timezone.utc)})
    await notify(recipient["_id"], f"{display_name(user)} sent you a letter for approval: {data.subject}",
                 f"/company/{cid}/letter/{result.inserted_id}")
    return {"id": str(result.inserted_id), "ref": ref}


@app.get("/companies/{cid}/letters")
async def company_letters(cid: str, box: str = Query("inbox", pattern="^(inbox|sent)$"),
                          user=Depends(current_user)):
    c = await member_company(cid, user)
    key = "to" if box == "inbox" else "from"
    docs = db.company_letters.find({"company": c["_id"], key: user["_id"]},
                                   {"body": 0, "signature": 0, "stamp": 0}).sort("_id", -1).limit(100)
    return [letter_row(d) async for d in docs]


async def own_letter(cid: str, lid: str, user):
    c = await member_company(cid, user)
    d = await db.company_letters.find_one({
        "_id": oid(lid), "company": c["_id"],
        "$or": [{"from": user["_id"]}, {"to": user["_id"]}]})
    if not d:
        raise HTTPException(404, "Letter not found")
    return c, d


@app.get("/companies/{cid}/letters/{lid}")
async def get_company_letter(cid: str, lid: str, user=Depends(current_user)):
    c, d = await own_letter(cid, lid, user)
    pending = d["status"] == "pending"
    return {**letter_row(d), "body": d["body"], "company_name": d["company_name"],
            "comment": d.get("comment", ""), "decided_by": d.get("decided_by"),
            "decided_at": d["decided_at"].isoformat() if d.get("decided_at") else None,
            "signature": d.get("signature"), "stamp": d.get("stamp"),
            "can_decide": pending and d["to"] == user["_id"],
            "can_withdraw": pending and d["from"] == user["_id"],
            "can_stamp": may_stamp(c, user) and bool(c.get("stamp")),
            "has_signature": bool(user.get("signature"))}


@app.post("/companies/{cid}/letters/{lid}/decide")
async def decide_letter(cid: str, lid: str, data: Decision, user=Depends(current_user)):
    c, d = await own_letter(cid, lid, user)
    if d["to"] != user["_id"] or d["status"] != "pending":
        raise HTTPException(409, "This letter is not waiting for your decision")
    update = {"status": "approved" if data.approve else "rejected", "comment": data.comment,
              "decided_by": display_name(user), "decided_at": datetime.now(timezone.utc)}
    if data.approve and data.sign:
        if not user.get("signature"):
            raise HTTPException(422, "Add your signature first")
        update["signature"] = user["signature"]
    if data.approve and data.stamp:
        if not may_stamp(c, user):
            raise HTTPException(403, "Only the company admin or an approver can add the company stamp")
        if not c.get("stamp"):
            raise HTTPException(422, "Your company has no stamp yet")
        update["stamp"] = c["stamp"]
    result = await db.company_letters.update_one({"_id": d["_id"], "status": "pending"}, {"$set": update})
    if not result.matched_count:
        raise HTTPException(409, "This letter was already decided")
    await notify(d["from"], f"Your letter \"{d['subject']}\" was {update['status']}", f"/company/{cid}/letter/{lid}")
    return {"ok": True}


@app.post("/companies/{cid}/letters/{lid}/withdraw")
async def withdraw_letter(cid: str, lid: str, user=Depends(current_user)):
    c, d = await own_letter(cid, lid, user)
    if d["from"] != user["_id"] or d["status"] != "pending":
        raise HTTPException(409, "Only the sender can withdraw a letter that is still pending")
    await db.company_letters.update_one({"_id": d["_id"], "status": "pending"}, {"$set": {"status": "withdrawn"}})
    return {"ok": True}


@app.get("/verify/{ref}", dependencies=[limit("verify", 60, 60)])
async def verify_letter(ref: str):
    d = await db.company_letters.find_one({"ref": ref.upper()})
    if not d:
        raise HTTPException(404, "No letter has this reference")
    return {"ref": d["ref"], "company_name": d["company_name"], "status": d["status"],
            "decided_by": d.get("decided_by"),
            "decided_at": d["decided_at"].isoformat() if d.get("decided_at") else None,
            "created": d["created"].isoformat()}


# ---------- Jobs and hiring ----------
JOB_TYPES = "^(full-time|part-time|contract|internship|gig)$"


class JobIn(BaseModel):
    title: str = Field(min_length=3, max_length=100)
    description: str = Field(min_length=10, max_length=5000)
    city: str = Field("", max_length=60)
    state: str = Field("", max_length=60)
    type: str = Field("full-time", pattern=JOB_TYPES)
    pay: str = Field("", max_length=60)


class JobOpen(BaseModel):
    open: bool


class Apply(BaseModel):
    message: str = Field("", max_length=1500)
    share_contact: bool = True


class AppStatus(BaseModel):
    status: str = Field(pattern="^(new|shortlisted|rejected)$")


def job_out(j):
    return {"id": str(j["_id"]), "title": j["title"], "description": j["description"],
            "city": j["city"], "state": j["state"], "type": j["type"], "pay": j["pay"],
            "status": j["status"], "company_name": j["company_name"],
            "created": j["created"].isoformat(), "company_verified": bool(j.get("company_verified")),
            "poster": "person" if j.get("owner") else "company", "page": j.get("page")}


async def admin_job(jid: str, user):
    """The job and its company. A job posted by a person or business has no company: then the second value is None."""
    job = await db.jobs.find_one({"_id": oid(jid)})
    if job and job.get("owner") and job["owner"] == user["_id"]:
        return job, None
    company = job and job.get("company") and await hr_company(job["company"], user)
    if not job or not company:
        raise HTTPException(404, "Job not found")
    return job, company


async def admin_application(aid: str, user):
    app_doc = await db.applications.find_one({"_id": oid(aid)})
    job = app_doc and await db.jobs.find_one({"_id": app_doc["job"]}, {"owner": 1})
    if app_doc and job and job.get("owner") and job["owner"] == user["_id"]:
        return app_doc, None
    company = app_doc and app_doc.get("company") and await hr_company(app_doc["company"], user)
    if not app_doc or not company:
        raise HTTPException(404, "Application not found")
    return app_doc, company


@app.post("/companies/{cid}/jobs")
async def post_job(cid: str, data: JobIn, user=Depends(current_user)):
    c = await member_company(cid, user)
    require_hr(c, user)
    if await db.jobs.count_documents({"company": c["_id"], "status": "open"}) >= 20:
        raise HTTPException(409, "You can have up to 20 open jobs. Close one first.")
    result = await db.jobs.insert_one({
        **data.model_dump(), "company": c["_id"], "company_name": c["name"], "company_verified": bool(c.get("verified")),
        "status": "open", "created": datetime.now(timezone.utc)})
    return {"id": str(result.inserted_id)}


@app.get("/companies/{cid}/jobs")
async def company_jobs(cid: str, user=Depends(current_user)):
    c = await member_company(cid, user)
    require_hr(c, user)
    out = []
    async for j in db.jobs.find({"company": c["_id"]}).sort("_id", -1).limit(50):
        out.append({**job_out(j), "applicants": await db.applications.count_documents({"job": j["_id"]})})
    return out


@app.put("/jobs/{jid}/open")
async def set_job_open(jid: str, data: JobOpen, user=Depends(current_user)):
    job, _ = await admin_job(jid, user)
    await db.jobs.update_one({"_id": job["_id"]}, {"$set": {"status": "open" if data.open else "closed"}})
    return {"ok": True}


@app.get("/jobs")
async def search_jobs(q: str = Query("", max_length=60), city: str = Query("", max_length=60),
                      type: str = Query("", pattern="^(|full-time|part-time|contract|internship|gig)$")):
    def rx(text):
        return {"$regex": re.escape(text.strip()), "$options": "i"}

    conditions = [{"status": "open"}]
    if q.strip():
        conditions.append({"$or": [{"title": rx(q)}, {"description": rx(q)}, {"company_name": rx(q)}]})
    if city.strip():
        conditions.append({"$or": [{"city": rx(city)}, {"state": rx(city)}]})
    if type:
        conditions.append({"type": type})
    conditions.append({"hidden": {"$ne": True}})
    rows = []
    async for j in db.jobs.find({"$and": conditions}).sort("_id", -1).limit(30):
        row = job_out(j)
        row["description"] = row["description"][:160]
        rows.append(row)
    return rows


@app.get("/jobs/{jid}")
async def get_job(jid: str, request: Request):
    user = await optional_user(await _optional_bearer(request))
    job = await db.jobs.find_one_and_update({"_id": oid(jid), "hidden": {"$ne": True}}, {"$inc": {"views": 1}})
    if not job:
        raise HTTPException(404, "Job not found")
    out = job_out(job)
    out["mine"] = bool(user and job.get("owner") == user["_id"])
    out["applied"] = bool(user and await db.applications.find_one({"job": job["_id"], "applicant": user["_id"]}, {"_id": 1}))
    me = user and await db.users.find_one({"_id": user["_id"]}, {"cv": 1})
    cv = (me or {}).get("cv") or {}
    out["has_cv"] = bool(cv.get("experience") or cv.get("education"))
    return out


@app.post("/jobs/{jid}/apply")
async def apply_for_job(jid: str, data: Apply, user=Depends(current_user)):
    job = await db.jobs.find_one({"_id": oid(jid)})
    if not job:
        raise HTTPException(404, "Job not found")
    if job["status"] != "open":
        raise HTTPException(409, "This job is closed")
    if job.get("owner") == user["_id"]:
        raise HTTPException(409, "You cannot apply for your own job")
    if job.get("company") and await db.companies.find_one({"_id": job["company"], "members": {
            "$elemMatch": {"user": user["_id"], "status": "active"}}}):
        raise HTTPException(409, "You already belong to this company")
    p = user.get("profile", {})
    snapshot = {"username": user["username"], "full_name": p.get("full_name", ""),
                "headline": p.get("headline", ""), "bio": p.get("bio", ""),
                "skills": p.get("skills", ""), "location": p.get("location", ""),
                "photo": user.get("photo"),
                "cv": user.get("cv", {"experience": [], "education": []})}
    if data.share_contact:
        snapshot["phone"] = p.get("phone", "")
        snapshot["email"] = user["email"]
    try:
        await db.applications.insert_one({
            "job": job["_id"], "company": job["company"], "job_title": job["title"],
            "company_name": job["company_name"], "applicant": user["_id"],
            "message": data.message, "status": "new", "created": datetime.now(timezone.utc),
            "snapshot": snapshot})
    except DuplicateKeyError:
        raise HTTPException(409, "You have already applied for this job")
    if job.get("owner"):
        await notify(job["owner"], f"{display_name(user)} applied for {job['title']}", f"/jobs/mine/{job['_id']}")
    company = job.get("company") and await db.companies.find_one({"_id": job["company"]}, {"owner": 1, "members": 1})
    if company:
        hr = {company["owner"]} | {m["user"] for m in company["members"]
                                   if m["status"] == "active" and m.get("role") == "hr"}
        for person in hr - {user["_id"]}:
            await notify(person, f"{display_name(user)} applied for {job['title']}",
                         f"/company/{job['company']}/jobs/{job['_id']}")
    return {"ok": True}


@app.get("/applications/mine")
async def my_applications(user=Depends(current_user)):
    docs = db.applications.find({"applicant": user["_id"]}, {"snapshot": 0}).sort("_id", -1).limit(100)
    return [{"id": str(a["_id"]), "job_id": str(a["job"]), "job_title": a["job_title"],
             "company_name": a["company_name"], "status": a["status"],
             "created": a["created"].isoformat()} async for a in docs]


@app.delete("/applications/{aid}")
async def withdraw_application(aid: str, user=Depends(current_user)):
    a = await db.applications.find_one({"_id": oid(aid), "applicant": user["_id"]})
    if not a:
        raise HTTPException(404, "Application not found")
    if a["status"] == "hired":
        raise HTTPException(409, "You were hired for this job, so it cannot be withdrawn")
    await db.applications.delete_one({"_id": a["_id"]})
    return {"ok": True}


@app.get("/jobs/{jid}/applications")
async def job_applications(jid: str, user=Depends(current_user)):
    job, _ = await admin_job(jid, user)
    docs = db.applications.find({"job": job["_id"]}).sort("_id", -1).limit(200)
    return [{"id": str(a["_id"]), "message": a["message"], "status": a["status"],
             "created": a["created"].isoformat(), "applicant": a["snapshot"]} async for a in docs]


@app.post("/applications/{aid}/status")
async def set_application_status(aid: str, data: AppStatus, user=Depends(current_user)):
    a, _ = await admin_application(aid, user)
    if a["status"] == "hired":
        raise HTTPException(409, "This person is already hired")
    await db.applications.update_one({"_id": a["_id"]}, {"$set": {"status": data.status}})
    if data.status != "new":
        label = "shortlisted" if data.status == "shortlisted" else "not selected"
        await notify(a["applicant"], f"Your application for {a['job_title']}: {label}", "/applications")
    return {"ok": True}


@app.post("/applications/{aid}/hire")
async def hire_applicant(aid: str, user=Depends(current_user)):
    a, company = await admin_application(aid, user)
    if a["status"] == "hired":
        raise HTTPException(409, "This person is already hired")
    if company is None:  # a person or business hiring directly: no company to invite them to
        await db.applications.update_one({"_id": a["_id"]}, {"$set": {"status": "hired"}})
        await notify(a["applicant"], f"You were chosen for {a['job_title']} by {a['company_name']}. They will contact you.", "/applications")
        return {"invited": False}
    already = any(m["user"] == a["applicant"] for m in company["members"])
    if not already:
        if len(company["members"]) >= 50:
            raise HTTPException(409, "A company can have up to 50 members")
        person = await db.users.find_one({"_id": a["applicant"]})
        if not person:
            raise HTTPException(404, "This person no longer has an account")
        await db.companies.update_one({"_id": company["_id"]}, {"$push": {"members": {
            "user": person["_id"], "username": person["username"], "status": "invited"}}})
    await db.applications.update_one({"_id": a["_id"]}, {"$set": {"status": "hired"}})
    await notify(a["applicant"], f"You were hired for {a['job_title']} at {a['company_name']}. Accept your invitation.", "/company")
    return {"invited": not already}


# ---------- Notifications ----------
import asyncio
import json
import logging
from datetime import timedelta

import httpx

_background: set = set()


async def notify(user_id, text, link):
    try:
        await db.notifications.insert_one({"user": user_id, "text": text[:200], "link": link,
                                           "read": False, "created": datetime.now(timezone.utc)})
        task = asyncio.create_task(send_push(user_id, "Officials", text[:200], link))
        _background.add(task)
        task.add_done_callback(_background.discard)
    except Exception:
        logging.exception("Could not save a notification")


@app.get("/notifications")
async def list_notifications(user=Depends(current_user)):
    docs = db.notifications.find({"user": user["_id"]}).sort("_id", -1).limit(50)
    return [{"id": str(n["_id"]), "text": n["text"], "link": n["link"], "read": n["read"],
             "created": n["created"].isoformat()} async for n in docs]


@app.post("/notifications/read-all")
async def read_all_notifications(user=Depends(current_user)):
    await db.notifications.update_many({"user": user["_id"], "read": False}, {"$set": {"read": True}})
    return {"ok": True}


@app.get("/notifications/count")
async def unread_counts(user=Depends(current_user)):
    unread_messages = 0
    async for c in db.conversations.find({"members": user["_id"]}, {"unread": 1}):
        unread_messages += c.get("unread", {}).get(str(user["_id"]), 0)
    return {"notifications": await db.notifications.count_documents({"user": user["_id"], "read": False}),
            "messages": unread_messages}


# ---------- Messages ----------
class MessageIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


class NewConversation(BaseModel):
    username: str = Field(pattern=r"^[a-z0-9_]{3,30}$")
    text: str = Field(min_length=1, max_length=2000)


class BlockIn(BaseModel):
    block: bool


def pair_key(a, b):
    return ":".join(sorted([str(a), str(b)]))


async def get_or_create_conversation(user, partner, business=None):
    key = pair_key(user["_id"], partner["_id"])
    conv = await db.conversations.find_one({"key": key})
    if conv:
        if conv.get("blocked_by"):
            raise HTTPException(403, "You cannot message this person")
        if business and not conv.get("business"):
            await db.conversations.update_one({"_id": conv["_id"]}, {"$set": {"business": business}})
            conv["business"] = business
        return conv
    since = datetime.now(timezone.utc) - timedelta(hours=24)
    if await db.conversations.count_documents({"started_by": user["_id"], "created": {"$gt": since}}) >= 20:
        raise HTTPException(429, "You have started many conversations today. Try again tomorrow.")
    now = datetime.now(timezone.utc)
    doc = {"key": key, "members": [user["_id"], partner["_id"]], "started_by": user["_id"],
           "created": now, "last_message": "", "last_at": now, "unread": {}, "blocked_by": []}
    if business:
        doc["business"] = business
    try:
        result = await db.conversations.insert_one(doc)
    except DuplicateKeyError:
        return await db.conversations.find_one({"key": key})
    doc["_id"] = result.inserted_id
    return doc


async def post_message(conv, user, text):
    if conv.get("blocked_by"):
        raise HTTPException(403, "You cannot send messages in this conversation")
    other = next(m for m in conv["members"] if m != user["_id"])
    now = datetime.now(timezone.utc)
    await db.messages.insert_one({"conv": conv["_id"], "from": user["_id"], "text": text, "created": now})
    await db.conversations.update_one({"_id": conv["_id"]}, {
        "$set": {"last_message": text[:80], "last_at": now}, "$inc": {f"unread.{other}": 1}})


def conv_title(conv, user, partner_name):
    biz = conv.get("business")
    if biz and biz["owner"] != user["_id"]:
        return biz["name"]
    if biz:
        return f"{partner_name} (about {biz['name']})"
    return partner_name


async def my_conversation(cid: str, user):
    conv = await db.conversations.find_one({"_id": oid(cid), "members": user["_id"]})
    if not conv:
        raise HTTPException(404, "Conversation not found")
    return conv


async def partner_name(conv, user):
    pid = next(m for m in conv["members"] if m != user["_id"])
    p = await db.users.find_one({"_id": pid})
    return display_name(p) if p else "Deleted user"


@app.post("/conversations")
async def start_conversation(data: NewConversation, user=Depends(current_user)):
    require_verified(user)
    partner = await db.users.find_one({"username": data.username})
    if not partner:
        raise HTTPException(404, "No one has that username")
    if partner["_id"] == user["_id"]:
        raise HTTPException(422, "You cannot message yourself")
    conv = await get_or_create_conversation(user, partner)
    await post_message(conv, user, data.text)
    return {"id": str(conv["_id"])}


@app.get("/people/search")
async def people_search(q: str = Query(..., min_length=1, max_length=60), user=Depends(current_user)):
    """Anyone on the app, found by name, username, business or company name (like CARSTRIMS search-users).
    Only public things are returned: no email, no phone."""
    rx = {"$regex": re.escape(q.strip().lstrip("@")), "$options": "i"}
    me = user["_id"]
    found = {}

    def add(u, about=""):
        key = u["_id"]
        if key == me or u.get("hidden"):
            return
        row = found.setdefault(key, {"username": u["username"], "name": display_name(u),
                                     "kind": u.get("account_type", "individual"),
                                     "photo": u.get("photo"), "verified": bool(u.get("verified")), "about": []})
        if about and about not in row["about"]:
            row["about"].append(about)

    async for u in db.users.find({"$or": [{"username": rx}, {"profile.full_name": rx}, {"profile.headline": rx}]}).limit(20):
        add(u, (u.get("profile") or {}).get("headline", ""))
    async for b in db.businesses.find({"name": rx, "hidden": {"$ne": True}}, {"owner": 1, "name": 1}).limit(15):
        owner = await db.users.find_one({"_id": b["owner"]})
        if owner:
            add(owner, f"Business: {b['name']}")
    async for c in db.companies.find({"name": rx}, {"owner": 1, "name": 1}).limit(15):
        owner = await db.users.find_one({"_id": c["owner"]})
        if owner:
            add(owner, f"Company: {c['name']}")
    return list(found.values())[:25]


class OpenChat(BaseModel):
    username: str = Field(pattern=r"^[a-z0-9_]{3,30}$")


@app.post("/conversations/open")
async def open_conversation(data: OpenChat, user=Depends(current_user)):
    """Open (or find) a chat with anyone, without a first message, so they can just start typing."""
    partner = await db.users.find_one({"username": data.username, "hidden": {"$ne": True}})
    if not partner:
        raise HTTPException(404, "No one has that username")
    if partner["_id"] == user["_id"]:
        raise HTTPException(422, "You cannot message yourself")
    conv = await get_or_create_conversation(user, partner)
    return {"id": str(conv["_id"])}


@app.post("/b/{slug}/message")
async def message_business(slug: str, data: MessageIn, user=Depends(current_user)):
    biz = await db.businesses.find_one({"slug": slug}, {"owner": 1, "name": 1})
    if not biz:
        raise HTTPException(404, "No such page")
    if biz["owner"] == user["_id"]:
        raise HTTPException(422, "This is your own page")
    owner = await db.users.find_one({"_id": biz["owner"]})
    conv = await get_or_create_conversation(
        user, owner, {"slug": slug, "name": biz["name"], "owner": owner["_id"]})
    await post_message(conv, user, data.text)
    return {"id": str(conv["_id"])}


@app.get("/conversations")
async def list_conversations(q: str = Query("", max_length=60), user=Depends(current_user)):
    """My chats, newest first. With q, only chats whose name or any message contains the words (like CARSTRIMS)."""
    flt = {"members": user["_id"], "last_message": {"$ne": ""}}
    convs = [c async for c in db.conversations.find(flt).sort("last_at", -1).limit(100)]
    others = [next(m for m in c["members"] if m != user["_id"]) for c in convs]
    names = {u["_id"]: display_name(u) async for u in db.users.find({"_id": {"$in": others}})}
    rows = [(c, o, conv_title(c, user, names.get(o, "Deleted user"))) for c, o in zip(convs, others)]
    q = q.strip().lower()
    if q:
        hit = set()
        if convs:
            async for m in db.messages.find({"conv": {"$in": [c["_id"] for c in convs]},
                                             "text": {"$regex": re.escape(q), "$options": "i"}}, {"conv": 1}).limit(500):
                hit.add(m["conv"])
        rows = [(c, o, t) for c, o, t in rows if q in t.lower() or q in c["last_message"].lower() or c["_id"] in hit]
    return [{"id": str(c["_id"]), "title": t, "last_message": c["last_message"], "last_at": c["last_at"].isoformat(),
             "unread": c.get("unread", {}).get(str(user["_id"]), 0)} for c, o, t in rows]


@app.get("/conversations/{cid}")
async def get_conversation(cid: str, after: str = Query("", max_length=24), user=Depends(current_user)):
    conv = await my_conversation(cid, user)
    flt = {"conv": conv["_id"]}
    if after:
        flt["_id"] = {"$gt": oid(after)}
    rows = [m async for m in db.messages.find(flt).sort("_id", -1).limit(100)]
    rows.reverse()
    await db.conversations.update_one({"_id": conv["_id"]}, {"$set": {f"unread.{user['_id']}": 0}})
    return {"title": conv_title(conv, user, await partner_name(conv, user)),
            "blocked": bool(conv.get("blocked_by")), "i_blocked": user["_id"] in conv.get("blocked_by", []),
            "messages": [{"id": str(m["_id"]), "mine": m["from"] == user["_id"], "text": m["text"],
                          "created": m["created"].isoformat()} for m in rows]}


@app.post("/conversations/{cid}/messages")
async def send_message(cid: str, data: MessageIn, user=Depends(current_user)):
    conv = await my_conversation(cid, user)
    await post_message(conv, user, data.text)
    return {"ok": True}


@app.post("/conversations/{cid}/block")
async def block_conversation(cid: str, data: BlockIn, user=Depends(current_user)):
    conv = await my_conversation(cid, user)
    op = {"$addToSet": {"blocked_by": user["_id"]}} if data.block else {"$pull": {"blocked_by": user["_id"]}}
    await db.conversations.update_one({"_id": conv["_id"]}, op)
    return {"ok": True}


# ---------- Push notifications (Firebase Cloud Messaging) ----------
FCM_SCOPE = "https://www.googleapis.com/auth/firebase.messaging"
_fcm = None


def fcm_credentials():
    """Returns (credentials, project_id), or None when Firebase is not set up."""
    global _fcm
    raw = os.getenv("FIREBASE_SERVICE_ACCOUNT_JSON")
    if not raw:
        return None
    if _fcm is None:
        from google.oauth2 import service_account
        info = json.loads(raw)
        _fcm = (service_account.Credentials.from_service_account_info(info, scopes=[FCM_SCOPE]),
                info["project_id"])
    return _fcm


def fcm_access_token() -> str:
    from google.auth.transport.requests import Request
    creds, _ = fcm_credentials()
    if not creds.valid:
        creds.refresh(Request())
    return creds.token


async def send_push(user_id, title: str, body: str, link: str):
    try:
        if not fcm_credentials():
            return
        # Real Firebase tokens contain a colon. Raw iOS tokens do not, see MOBILE.md.
        devices = [d async for d in db.devices.find({"user": user_id}) if ":" in d["token"]]
        if not devices:
            return
        access = await asyncio.to_thread(fcm_access_token)
        project = fcm_credentials()[1]
        async with httpx.AsyncClient(timeout=10) as client:
            for d in devices:
                r = await client.post(
                    f"https://fcm.googleapis.com/v1/projects/{project}/messages:send",
                    headers={"Authorization": f"Bearer {access}"},
                    json={"message": {"token": d["token"],
                                      "notification": {"title": title, "body": body},
                                      "data": {"link": link}}})
                if r.status_code == 404 or "UNREGISTERED" in r.text:
                    await db.devices.delete_one({"token": d["token"]})
                elif r.status_code >= 400:
                    logging.warning("Push failed (%s): %s", r.status_code, r.text[:200])
    except Exception:
        logging.exception("Could not send a push notification")


class Device(BaseModel):
    token: str = Field(min_length=20, max_length=4096)
    platform: str = Field(pattern="^(android|ios)$")


class DeviceRemove(BaseModel):
    token: str = Field(min_length=20, max_length=4096)


@app.post("/devices")
async def register_device(data: Device, user=Depends(current_user)):
    await db.devices.update_one(
        {"token": data.token},
        {"$set": {"user": user["_id"], "platform": data.platform, "updated": datetime.now(timezone.utc)}},
        upsert=True)
    extra = [d["_id"] async for d in db.devices.find({"user": user["_id"]}).sort("updated", -1).skip(10)]
    if extra:
        await db.devices.delete_many({"_id": {"$in": extra}})
    return {"ok": True}


@app.post("/devices/remove")
async def remove_device(data: DeviceRemove, user=Depends(current_user)):
    await db.devices.delete_one({"token": data.token, "user": user["_id"]})
    return {"ok": True}


# ---------- Public feed (home page) ----------
import hashlib

from fastapi import Response
from fastapi.responses import RedirectResponse
from fastapi.security import HTTPBearer as _OptionalBearer

_optional_bearer = _OptionalBearer(auto_error=False)


async def optional_user(cred=Depends(_optional_bearer)):
    """The feed is public. If a valid token is sent we also report what the person liked."""
    if not cred:
        return None
    try:
        uid = jwt.decode(cred.credentials, SECRET, algorithms=["HS256"])["sub"]
        return await db.users.find_one({"_id": ObjectId(uid)}, {"_id": 1})
    except Exception:
        return None


def aware(dt):
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def feed_score(created, views, likes, seed, ref, matched_words, distance, radius):
    """Same idea as a social feed: brand-new posts jump to the top for 2 hours, then fade.
    Likes and views add to the score. A random nudge, fixed per visit by `seed`, keeps the
    order stable while scrolling but different every time the app is opened."""
    age_h = max(0.0, (datetime.now(timezone.utc) - aware(created)).total_seconds() / 3600)
    recency = 10000.0 if age_h <= 2 else 100.0 * math.exp(-0.008 * age_h)
    engagement = (views or 0) * 0.3 + (likes or 0) * 2.0
    h = hashlib.md5(f"{seed or 'default'}:{ref}".encode()).hexdigest()
    jitter = int(h[:8], 16) / 0xFFFFFFFF * 300
    bonus = 200.0 * matched_words
    near = 400.0 * (1 - distance / radius) if distance is not None and distance <= radius else 0.0
    return recency + engagement + jitter + bonus + near


def feed_item(kind, ref, owner, title, subtitle, text, place, image, created, views, likes, score,
              distance=None):
    return {"kind": kind, "id": ref, "title": title, "subtitle": subtitle, "text": text[:160],
            "place": place, "image": image, "likes": likes or 0, "views": views or 0,
            "liked": False, "saved": False, "distance_km": distance, "posted": aware(created).isoformat(),
            "_owner": owner, "_score": score}


def words_in(haystack, words):
    h = haystack.lower()
    return sum(1 for w in words if w in h)


@app.get("/feed")
async def feed(kind: str = Query("all", pattern="^(all|business|person|job)$"),
               q: str = Query("", max_length=60), seed: str = Query("", max_length=40),
               skip: int = Query(0, ge=0, le=600), limit: int = Query(12, ge=1, le=30),
               lat: float | None = Query(None, ge=-90, le=90),
               lng: float | None = Query(None, ge=-180, le=180),
               radius_km: float = Query(50, gt=0, le=500),
               user=Depends(optional_user)):
    words = [w for w in re.split(r"\s+", q.strip().lower()) if w][:6]

    def any_word(fields):
        return {"$or": [{f: {"$regex": re.escape(w), "$options": "i"}} for w in words for f in fields]}

    items = []
    if kind in ("all", "business"):
        flt = any_word(["name", "category", "description", "city", "state", "items.title"]) if words else {}
        flt = {"$and": [flt, {"hidden": {"$ne": True}}]}
        async for d in db.businesses.find(flt).sort("_id", -1).limit(300):
            place = ", ".join(x for x in (d.get("city"), d.get("state")) if x)
            hay = " ".join([d.get("name", ""), d.get("category", ""), d.get("description", ""), place,
                            " ".join(i.get("title", "") for i in d.get("items", []))])
            dist = None
            if lat is not None and lng is not None and d.get("location"):
                dlng, dlat = d["location"]["coordinates"]
                dist = round(km_between(lat, lng, dlat, dlng), 1)
            sc = feed_score(d["_id"].generation_time, d.get("views"), d.get("likes"), seed, d["slug"],
                            words_in(hay, words), dist, radius_km)
            items.append(feed_item("business", d["slug"], f"b:{d['owner']}", d["name"], d.get("category", ""),
                                   d.get("description", ""), place,
                                   feed_image(d.get("logo"), f"/img/b/{d['slug']}"),
                                   d["_id"].generation_time, d.get("views"), d.get("likes"), sc, dist))
            items[-1]["rating"] = d.get("rating_avg")
            items[-1]["rating_count"] = d.get("rating_count", 0)
            items[-1]["verified"] = bool(d.get("verified"))
            items[-1]["jobs_done"] = d.get("jobs_done", 0)
    if kind in ("all", "person"):
        flt = {"profile.listed": True, "profile.headline": {"$nin": ["", None]}, "hidden": {"$ne": True}}
        if mail_enabled():
            flt["email_verified"] = True  # people only show in the feed once their email is confirmed
        if words:
            flt = {"$and": [flt, any_word(["profile.full_name", "profile.headline", "profile.bio",
                                           "profile.skills", "username"])]}
        async for u in db.users.find(flt).sort("_id", -1).limit(300):
            p = u.get("profile", {})
            hay = " ".join([p.get("full_name", ""), p.get("headline", ""), p.get("bio", ""),
                            p.get("skills", ""), u["username"]])
            place = p.get("location", "") if p.get("show_location") else ""
            sc = feed_score(u["_id"].generation_time, u.get("views"), u.get("likes"), seed, u["username"],
                            words_in(hay, words), None, radius_km)
            items.append(feed_item("person", u["username"], f"u:{u['_id']}",
                                   p.get("full_name") or u["username"], p.get("headline", ""),
                                   p.get("bio", ""), place,
                                   feed_image(u.get("photo"), f"/img/u/{u['username']}"),
                                   u["_id"].generation_time, u.get("views"), u.get("likes"), sc))
            items[-1]["verified"] = bool(u.get("verified"))
    if kind in ("all", "job"):
        flt = {"status": "open", "hidden": {"$ne": True}}
        if words:
            flt = {"$and": [flt, any_word(["title", "description", "company_name", "city", "state"])]}
        async for j in db.jobs.find(flt).sort("_id", -1).limit(300):
            place = ", ".join(x for x in (j.get("city"), j.get("state")) if x)
            hay = " ".join([j["title"], j["description"], j["company_name"], place])
            sub = " · ".join(x for x in (j["company_name"], j.get("type"), j.get("pay")) if x)
            sc = feed_score(j["created"], j.get("views"), j.get("likes"), seed, str(j["_id"]),
                            words_in(hay, words), None, radius_km)
            items.append(feed_item("job", str(j["_id"]), f"c:{j['company']}", j["title"], sub,
                                   j["description"], place, None, j["created"], j.get("views"),
                                   j.get("likes"), sc))
            items[-1]["verified"] = bool(j.get("company_verified"))

    items.sort(key=lambda i: i["_score"], reverse=True)
    # Take turns between owners so one busy account cannot fill the whole screen.
    by_owner, order = {}, []
    for it in items:
        if it["_owner"] not in by_owner:
            by_owner[it["_owner"]] = []
            order.append(it["_owner"])
        by_owner[it["_owner"]].append(it)
    mixed = []
    while any(by_owner[o] for o in order):
        for o in order:
            if by_owner[o]:
                mixed.append(by_owner[o].pop(0))
    page = mixed[skip:skip + limit]

    if user and page:
        liked = {(l["kind"], l["ref"]) async for l in db.likes.find(
            {"user": user["_id"], "$or": [{"kind": i["kind"], "ref": i["id"]} for i in page]})}
        for it in page:
            it["liked"] = (it["kind"], it["id"]) in liked
        saved = {(l["kind"], l["ref"]) async for l in db.saves.find(
            {"user": user["_id"], "$or": [{"kind": i["kind"], "ref": i["id"]} for i in page]})}
        for it in page:
            it["saved"] = (it["kind"], it["id"]) in saved
    for it in page:
        it.pop("_owner"), it.pop("_score")
    return {"items": page, "total": len(mixed), "next": skip + limit if skip + limit < len(mixed) else None}


class LikeIn(BaseModel):
    kind: str = Field(pattern="^(business|person|job|listing)$")
    id: str = Field(min_length=1, max_length=60)


def like_target(kind, ref):
    if kind == "business":
        return db.businesses, {"slug": ref}
    if kind == "person":
        return db.users, {"username": ref, "$or": [{"profile.listed": True}, {"cv_public": True}]}
    if kind == "listing":
        return db.listings, {"_id": oid(ref), "status": "active"}
    return db.jobs, {"_id": oid(ref), "status": "open"}


@app.post("/feed/like")
async def feed_like(data: LikeIn, user=Depends(current_user)):
    coll, flt = like_target(data.kind, data.id)
    target = await coll.find_one(flt, {"likes": 1})
    if not target:
        raise HTTPException(404, "Not found")
    key = {"user": user["_id"], "kind": data.kind, "ref": data.id}
    if (await db.likes.delete_one(key)).deleted_count:
        liked, step = False, -1
    else:
        try:
            await db.likes.insert_one({**key, "at": datetime.now(timezone.utc)})
            liked, step = True, 1
        except DuplicateKeyError:
            liked, step = True, 0
    count = max(0, (target.get("likes") or 0) + step)
    await coll.update_one({"_id": target["_id"]}, {"$set": {"likes": count}})
    return {"liked": liked, "likes": count}


# ---------- Delete my account ----------
class DeleteMe(BaseModel):
    password: str = Field(max_length=72)


@app.delete("/me", dependencies=[limit("delete-account", 5, 3600)])
async def delete_account(data: DeleteMe, user=Depends(current_user)):
    """Removes the person and what they own. Needs their password, so a stolen session cannot do it."""
    if not bcrypt.checkpw(data.password.encode()[:72], user["password"]):
        raise HTTPException(403, "That password is not right")
    uid = user["_id"]
    # business pages and the reviews, saves and reports about them
    slugs = [b["slug"] async for b in db.businesses.find({"owner": uid}, {"slug": 1})]
    if slugs:
        await db.reviews.delete_many({"slug": {"$in": slugs}})
        await db.saves.delete_many({"kind": "business", "ref": {"$in": slugs}})
        await db.reports.delete_many({"kind": "b", "ref": {"$in": slugs}})
        await db.designs.delete_many({"space": {"$in": [f"business:{x}" for x in slugs]}})
        await db.brands.delete_many({"space": {"$in": [f"business:{x}" for x in slugs]}})
        await db.requests.delete_many({"slug": {"$in": slugs}})
        for coll in ("follows", "announcements", "biz_docs"):
            await db[coll].delete_many({"slug": {"$in": slugs}})
        await db.trust_requests.delete_many({"kind": "b", "ref": {"$in": slugs}})
        await db.businesses.delete_many({"owner": uid})
    # companies they own, with their jobs, applications and letters
    for c in [c async for c in db.companies.find({"owner": uid}, {"_id": 1})]:
        job_ids = [j["_id"] async for j in db.jobs.find({"company": c["_id"]}, {"_id": 1})]
        if job_ids:
            await db.applications.delete_many({"job": {"$in": job_ids}})
            await db.saves.delete_many({"kind": "job", "ref": {"$in": [str(j) for j in job_ids]}})
            await db.jobs.delete_many({"_id": {"$in": job_ids}})
        await db.company_letters.delete_many({"company": c["_id"]})
        await db.trust_requests.delete_many({"kind": "c", "ref": str(c["_id"])})
        await db.designs.delete_many({"space": f"company:{c['_id']}"})
        await db.company_docs.delete_many({"company": c["_id"]})
        await db.company_staff.delete_many({"company": c["_id"]})
        await db.company_links.delete_many({"company": c["_id"]})
        await db.id_cards.delete_many({"company": c["_id"]})
        pids = [p["_id"] async for p in db.company_posts.find({"company": c["_id"]}, {"_id": 1})]
        await db.post_reads.delete_many({"post": {"$in": pids}})
        for coll in ("company_posts", "company_channels", "channel_msgs", "meetings"):
            await db[coll].delete_many({"company": c["_id"]})
        await db.brands.delete_many({"space": f"company:{c['_id']}"})
        await db.companies.delete_one({"_id": c["_id"]})
    await db.companies.update_many({"members.user": uid}, {"$pull": {"members": {"user": uid}}})
    await db.company_staff.delete_many({"user": uid})
    await db.follows.delete_many({"user": uid})
    await db.portfolio.delete_many({"user": uid})
    await db.company_links.delete_many({"user": uid})
    await db.calls.delete_many({"$or": [{"caller": uid}, {"callee": uid}]})
    for lid in [x["_id"] async for x in db.listings.find({"owner": uid}, {"_id": 1})]:
        await db.listing_comments.delete_many({"listing": lid})
        await drop_images(prefix=f"officials/l/{lid}")
    await db.listings.delete_many({"owner": uid})
    await db.listing_comments.delete_many({"user": uid})
    await db.cv_files.delete_one({"_id": uid})
    await db.cv_events.delete_many({"$or": [{"owner": uid}, {"viewer": uid}]})
    await db.personal_docs.delete_many({"user": uid})
    await db.id_cards.delete_many({"user": uid})
    # reviews they wrote (and the averages they were part of)
    written = [r["slug"] async for r in db.reviews.find({"user": uid}, {"slug": 1})]
    await db.reviews.delete_many({"user": uid})
    for slug in set(written):
        await refresh_rating(slug)
    # chats, alerts and everything else tied to them
    conv_ids = [c["_id"] async for c in db.conversations.find({"members": uid}, {"_id": 1})]
    if conv_ids:
        await db.messages.delete_many({"conv": {"$in": conv_ids}})
        await db.conversations.delete_many({"_id": {"$in": conv_ids}})
    mine_jobs = [j["_id"] async for j in db.jobs.find({"owner": uid}, {"_id": 1})]
    if mine_jobs:
        await db.applications.delete_many({"job": {"$in": mine_jobs}})
        await db.saves.delete_many({"kind": "job", "ref": {"$in": [str(j) for j in mine_jobs]}})
        await db.jobs.delete_many({"_id": {"$in": mine_jobs}})
    await db.applications.delete_many({"applicant": uid})
    for coll in ("likes", "saves", "notifications", "devices", "resets", "verifications", "audit", "trust_requests"):
        await db[coll].delete_many({"user": uid})
    await db.requests.delete_many({"customer": uid})
    await db.designs.delete_many({"space": f"personal:{uid}"})
    await db.brands.delete_many({"space": f"personal:{uid}"})
    await db.reports.delete_many({"by": uid})
    await db.letters.delete_many({"owner": uid})
    await db.users.delete_one({"_id": uid})
    await drop_images([f"officials/u/{uid}"])
    await drop_images(prefix=f"officials/portfolio/{uid}")
    for slug in slugs:
        await drop_images(prefix=f"officials/b/{slug}")
    return {"ok": True}


# ---------- Reviews and ratings ----------
class ReviewIn(BaseModel):
    rating: int = Field(ge=1, le=5)
    text: str = Field("", max_length=500)


async def refresh_rating(slug: str):
    total = count = 0
    async for r in db.reviews.find({"slug": slug, "hidden": {"$ne": True}}, {"rating": 1}):
        total += r["rating"]
        count += 1
    ops = {"$set": {"rating_avg": round(total / count, 1), "rating_count": count}} if count \
        else {"$unset": {"rating_avg": "", "rating_count": ""}}
    await db.businesses.update_one({"slug": slug}, ops)


async def visible_business(slug: str):
    biz = await db.businesses.find_one({"slug": slug, "hidden": {"$ne": True}}, {"owner": 1})
    if not biz:
        raise HTTPException(404, "No such page")
    return biz


@app.get("/b/{slug}/reviews")
async def list_reviews(slug: str, skip: int = Query(0, ge=0, le=5000), user=Depends(optional_user)):
    biz = await db.businesses.find_one({"slug": slug, "hidden": {"$ne": True}}, {"rating_avg": 1, "rating_count": 1})
    if not biz:
        raise HTTPException(404, "No such page")
    rows = [r async for r in db.reviews.find({"slug": slug, "hidden": {"$ne": True}}).sort("at", -1).skip(skip).limit(20)]
    names = {u["_id"]: u async for u in db.users.find({"_id": {"$in": [r["user"] for r in rows]}}, {"username": 1, "profile.full_name": 1})}
    items = [{"id": str(r["_id"]), "rating": r["rating"], "text": r["text"], "at": r["at"].isoformat(),
              "edited": bool(r.get("edited")), "verified_job": bool(r.get("verified_job")), "name": display_name(names[r["user"]]) if r["user"] in names else "Former user",
              "mine": bool(user and r["user"] == user["_id"])} for r in rows]
    mine = None
    if user:
        m = await db.reviews.find_one({"slug": slug, "user": user["_id"]})
        if m:
            mine = {"id": str(m["_id"]), "rating": m["rating"], "text": m["text"], "hidden": bool(m.get("hidden"))}
    return {"average": biz.get("rating_avg"), "count": biz.get("rating_count", 0), "items": items, "mine": mine,
            "next": skip + 20 if len(rows) == 20 else None}


@app.put("/b/{slug}/reviews", dependencies=[limit("reviews", 20, 3600)])
async def save_review(slug: str, data: ReviewIn, user=Depends(current_user)):
    require_verified(user)
    biz = await visible_business(slug)
    if biz["owner"] == user["_id"]:
        raise HTTPException(422, "You cannot review your own page")
    now = datetime.now(timezone.utc)
    existing = await db.reviews.find_one({"slug": slug, "user": user["_id"]})
    if existing and existing.get("hidden"):
        raise HTTPException(403, "Your review was removed by a moderator")
    text = data.text.strip()
    # a review is marked "verified job" when the business marked this person's request as done
    verified_job = await db.requests.count_documents({"slug": slug, "customer": user["_id"], "status": "done"}) > 0
    if existing:
        await db.reviews.update_one({"_id": existing["_id"]}, {"$set": {"rating": data.rating, "text": text, "edited": True, "edited_at": now, "verified_job": verified_job}})
    else:
        await db.reviews.insert_one({"slug": slug, "user": user["_id"], "rating": data.rating, "text": text, "at": now, "verified_job": verified_job})
    await refresh_rating(slug)
    if not existing:
        await notify(biz["owner"], f"New {data.rating}★ review on your page", f"/b/{slug}")
    return {"ok": True}


@app.delete("/b/{slug}/reviews")
async def delete_review(slug: str, user=Depends(current_user)):
    res = await db.reviews.delete_one({"slug": slug, "user": user["_id"], "hidden": {"$ne": True}})
    if not res.deleted_count:
        raise HTTPException(404, "You have no review here")
    await refresh_rating(slug)
    return {"ok": True}


# ---------- Saved (bookmarks) ----------
async def saved_target(kind, ref):
    ok = {"hidden": {"$ne": True}}
    if kind == "business":
        return await db.businesses.find_one({"slug": ref, **ok})
    if kind == "person":
        return await db.users.find_one({"username": ref, **ok})
    if kind == "listing":
        return await db.listings.find_one({"_id": oid(ref), "status": "active"})
    return await db.jobs.find_one({"_id": oid(ref), "status": "open", **ok})


@app.post("/saves", dependencies=[limit("saves", 120, 3600)])
async def toggle_save(data: LikeIn, user=Depends(current_user)):
    if not await saved_target(data.kind, data.id):
        raise HTTPException(404, "Not found")
    key = {"user": user["_id"], "kind": data.kind, "ref": data.id}
    if (await db.saves.delete_one(key)).deleted_count:
        return {"saved": False}
    if await db.saves.count_documents({"user": user["_id"]}) >= 300:
        raise HTTPException(409, "Your saved list is full. Remove some first.")
    try:
        await db.saves.insert_one({**key, "at": datetime.now(timezone.utc)})
    except DuplicateKeyError:
        pass
    return {"saved": True}


@app.get("/saves")
async def my_saves(user=Depends(current_user)):
    out = []
    async for sv in db.saves.find({"user": user["_id"]}).sort("_id", -1).limit(300):
        t = await saved_target(sv["kind"], sv["ref"])
        if not t:
            continue  # removed, hidden or closed since it was saved
        if sv["kind"] == "business":
            row = {"title": t["name"], "subtitle": t.get("category", ""), "place": ", ".join(x for x in (t.get("city"), t.get("state")) if x),
                   "image": feed_image(t.get("logo"), f"/img/b/{t['slug']}")}
        elif sv["kind"] == "person":
            p = t.get("profile", {})
            row = {"title": p.get("full_name") or t["username"], "subtitle": p.get("headline", ""),
                   "place": p.get("location", "") if p.get("show_location") else "",
                   "image": feed_image(t.get("photo"), f"/img/u/{t['username']}")}
        else:
            row = {"title": t["title"], "subtitle": " · ".join(x for x in (t["company_name"], t.get("pay")) if x),
                   "place": ", ".join(x for x in (t.get("city"), t.get("state")) if x), "image": None}
        out.append({"kind": sv["kind"], "id": sv["ref"], **row, "saved": True})
    return out


def feed_image(stored, path, size: int = 120):
    if not stored:
        return None
    return thumb(stored, size) if stored.startswith("https://") else path


def image_response(data_url):
    if data_url and data_url.startswith("https://"):
        return RedirectResponse(data_url, status_code=302, headers={"Cache-Control": "public, max-age=300"})
    if not data_url or "," not in data_url:
        raise HTTPException(404, "No image")
    import base64
    head, body = data_url.split(",", 1)
    mime = head[5:].split(";")[0]
    if mime not in ("image/jpeg", "image/png"):
        raise HTTPException(404, "No image")
    return Response(base64.b64decode(body), media_type=mime,
                    headers={"Cache-Control": "public, max-age=300"})


@app.get("/img/b/{slug}")
async def business_image(slug: str):
    d = await db.businesses.find_one({"slug": slug}, {"logo": 1})
    return image_response(d and d.get("logo"))


@app.get("/img/u/{username}")
async def user_image(username: str):
    d = await db.users.find_one({"username": username}, {"photo": 1})
    return image_response(d and d.get("photo"))


# ---------- Link previews (name, text and picture for WhatsApp, Facebook, X ...) ----------
def og_image(stored, path):
    if not stored:
        return None
    if stored.startswith("https://"):
        return stored.replace("/image/upload/", "/image/upload/w_1200,h_630,c_fill,f_jpg,q_auto/", 1)
    return path


def clip(text, n=200):
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[:n - 1].rstrip() + "…"


@app.get("/preview/{kind}/{ref}", dependencies=[limit("preview", 600, 60)])
async def preview(kind: str, ref: str):
    """Public, tiny, and it does not count as a page view. Only what the public page already shows."""
    if kind == "b":
        d = await db.businesses.find_one({"slug": ref, "hidden": {"$ne": True}})
        if not d:
            raise HTTPException(404, "No such page")
        sub = " · ".join(x for x in (d.get("category"), d.get("city")) if x)
        return {"title": d["name"], "description": clip(d.get("description") or sub or "Business page on Officials"),
                "image": og_image(d.get("logo"), f"/img/b/{ref}")}
    if kind == "u":
        u = await db.users.find_one({"username": ref, "hidden": {"$ne": True}})
        if not u:
            raise HTTPException(404, "No such page")
        p = u.get("profile", {})
        return {"title": p.get("full_name") or ref,
                "description": clip(p.get("headline") or p.get("bio") or "Profile on Officials"),
                "image": og_image(u.get("photo"), f"/img/u/{ref}")}
    if kind == "jobs":
        j = await db.jobs.find_one({"_id": oid(ref), "hidden": {"$ne": True}})
        if not j or j.get("status") != "open":
            raise HTTPException(404, "Job not found")
        where = ", ".join(x for x in (j.get("city"), j.get("state")) if x)
        head = " · ".join(x for x in (j.get("company_name"), where, j.get("pay")) if x)
        return {"title": j["title"], "description": clip(head + (". " if head else "") + j.get("description", "")),
                "image": None}
    raise HTTPException(404, "Not found")


# ---------- Password reset and change ----------
class Forgot(BaseModel):
    email: EmailStr


class ResetIn(BaseModel):
    token: str = Field(min_length=20, max_length=100)
    password: str = Field(min_length=8, max_length=72)


class ChangePassword(BaseModel):
    current: str = Field(max_length=72)
    password: str = Field(min_length=8, max_length=72)


def hash_reset_token(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


_mail = {"broken": False}


async def send_email(to: str, subject: str, text: str):
    """Sends through Resend's web API (Render's free plan blocks normal email ports).
    If it is not set up, or fails, we only log. The person is never told whether an account exists."""
    key, sender = os.getenv("RESEND_API_KEY"), os.getenv("MAIL_FROM")
    if not key or not sender:
        logging.getLogger("officials").warning("Email is not set up (RESEND_API_KEY / MAIL_FROM); not sending.")
        return
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            r = await client.post("https://api.resend.com/emails",
                                  headers={"Authorization": f"Bearer {key}"},
                                  json={"from": sender, "to": [to], "subject": subject, "text": text})
        _mail["broken"] = r.status_code >= 300  # refused, e.g. the sending domain is not verified yet
        if r.status_code >= 300:
            logging.getLogger("officials").warning("Email provider refused the message: %s", r.status_code)
    except Exception:
        _mail["broken"] = True
        logging.getLogger("officials").warning("Email could not be sent", exc_info=True)


@app.post("/password/forgot", dependencies=[limit("forgot", 5, 3600)])
async def forgot_password(data: Forgot):
    user = await db.users.find_one({"email": data.email.lower()}, {"username": 1, "email": 1})
    if user:
        raw = secrets.token_urlsafe(32)
        await db.resets.delete_many({"user": user["_id"]})
        await db.resets.insert_one({"user": user["_id"], "hash": hash_reset_token(raw),
                                    "expires": datetime.now(timezone.utc) + timedelta(hours=1)})
        link = f"{os.environ['FRONTEND_URL'].split(',')[0].strip().rstrip('/')}/reset?token={raw}"
        await send_email(
            user["email"], "Reset your Officials password",
            f"Hello {user['username']},\n\nSomeone asked to reset the password for your Officials account. "
            f"Open this link within 1 hour to choose a new password:\n\n{link}\n\n"
            "If this was not you, ignore this email. Your password stays the same.\n\nOfficials")
    return {"ok": True}  # same answer whether or not the email has an account


@app.post("/password/reset", dependencies=[limit("reset", 10, 3600)])
async def reset_password(data: ResetIn):
    row = await db.resets.find_one_and_delete({"hash": hash_reset_token(data.token)})
    if not row or aware(row["expires"]) < datetime.now(timezone.utc):
        raise HTTPException(400, "This link has expired or was already used. Ask for a new one.")
    hashed = bcrypt.hashpw(data.password.encode()[:72], bcrypt.gensalt())
    await db.users.update_one({"_id": row["user"]},
                              {"$set": {"password": hashed, "email_verified": True,  # they just proved they own the inbox
                                       "pw_changed": int(datetime.now(timezone.utc).timestamp())}})
    await db.resets.delete_many({"user": row["user"]})
    return {"ok": True}


@app.put("/me/password", dependencies=[limit("chpw", 10, 3600)])
async def change_password(data: ChangePassword, user=Depends(current_user)):
    if not bcrypt.checkpw(data.current.encode()[:72], user["password"]):
        raise HTTPException(403, "Your current password is wrong")
    hashed = bcrypt.hashpw(data.password.encode()[:72], bcrypt.gensalt())
    now = int(datetime.now(timezone.utc).timestamp())
    await db.users.update_one({"_id": user["_id"]}, {"$set": {"password": hashed, "pw_changed": now}})
    return token(user["_id"])  # other devices must sign in again; this one keeps going


# ---------- Email verification ----------
def mail_enabled() -> bool:
    """Mail counts as working only while it is set up and the provider has not just refused our messages.
    If it is broken, nobody is made to confirm an email they can never receive."""
    return bool(os.getenv("RESEND_API_KEY") and os.getenv("MAIL_FROM")) and not _mail["broken"]


def require_verified(user):
    """Only enforced when we can actually send the email, so nobody is locked out before mail is set up."""
    if mail_enabled() and not user.get("email_verified") and not user.get("phone_only"):
        raise HTTPException(403, "Please confirm your email first. We sent you a link. You can ask for a new one on your account page.")


class VerifyIn(BaseModel):
    token: str = Field(min_length=20, max_length=100)


async def issue_verification(user_id, email: str, username: str):
    raw = secrets.token_urlsafe(32)
    await db.verifications.delete_many({"user": user_id})
    await db.verifications.insert_one({"user": user_id, "hash": hash_reset_token(raw),
                                       "expires": datetime.now(timezone.utc) + timedelta(hours=24)})
    link = f"{os.environ['FRONTEND_URL'].split(',')[0].strip().rstrip('/')}/confirm-email?token={raw}"
    await send_email(email, "Confirm your email for Officials",
                     f"Welcome to Officials, {username}.\n\nPlease confirm your email by opening this link within 24 hours:\n\n{link}\n\n"
                     "If you did not create this account, ignore this email.\n\nOfficials")


@app.post("/email/verify", dependencies=[limit("verify-email", 20, 3600)])
async def verify_email(data: VerifyIn):
    row = await db.verifications.find_one_and_delete({"hash": hash_reset_token(data.token)})
    if not row or aware(row["expires"]) < datetime.now(timezone.utc):
        raise HTTPException(400, "This link has expired or was already used. Ask for a new one from your account page.")
    await db.users.update_one({"_id": row["user"]}, {"$set": {"email_verified": True}})
    return {"ok": True}


@app.post("/email/resend", dependencies=[limit("resend-verify", 5, 3600)])
async def resend_verification(user=Depends(current_user)):
    if not user.get("email_verified"):
        await issue_verification(user["_id"], user["email"], user["username"])
    return {"ok": True}


# ---------- Shop and company pictures for the feed (code in showcase.py) ----------
from showcase import router as showcase_router  # noqa: E402
app.include_router(showcase_router)


# ---------- Documents as pictures (code in docs.py) ----------
from docs import router as docs_router  # noqa: E402
app.include_router(docs_router)
from aiwrite import router as aiwrite_router  # noqa: E402
app.include_router(aiwrite_router)
from cloudfiles import router as cloudfiles_router  # noqa: E402
app.include_router(cloudfiles_router)


# ---------- Enquiries from visitors without an account (code in enquiries.py) ----------
from enquiries import router as enquiries_router  # noqa: E402
app.include_router(enquiries_router)


# ---------- Spaces: one login, many accounts (code in spaces.py) ----------
from spaces import router as spaces_router  # noqa: E402  (must come last: it imports names from this file)
app.include_router(spaces_router)


# ---------- Trust: verified badges and work requests (code in trust.py) ----------
from trust import router as trust_router  # noqa: E402
app.include_router(trust_router)


# ---------- Studio: brand kit and saved designs (code in studio.py) ----------
from studio import router as studio_router  # noqa: E402
app.include_router(studio_router)

# ---------- Company profile and document vault (code in company.py) ----------
from company import router as company_router  # noqa: E402
app.include_router(company_router)

# ---------- Staff directory and ID cards (code in staff.py) ----------
from staff import router as staff_router  # noqa: E402
app.include_router(staff_router)

# ---------- Followers, announcements, quotes and invoices (code in bizplus.py) ----------
from bizplus import router as bizplus_router  # noqa: E402
app.include_router(bizplus_router)

# ---------- Company announcements, channels and meetings (code in comms.py) ----------
from comms import router as comms_router  # noqa: E402
app.include_router(comms_router)

# ---------- Portfolio and personal vault (code in personal.py) ----------
from personal import router as personal_router  # noqa: E402
app.include_router(personal_router)

# ---------- Member and partner spaces (code in links.py) ----------
from links import router as links_router  # noqa: E402
app.include_router(links_router)

# ---------- In-app calls (code in calls.py) ----------
from calls import router as calls_router  # noqa: E402
app.include_router(calls_router)

# ---------- Discover: CVs, listings and the new feed (code in discover.py) ----------
from discover import router as discover_router  # noqa: E402
app.include_router(discover_router)

# ---------- Hiring by people and businesses (code in hiring.py) ----------
from hiring import router as hiring_router  # noqa: E402
app.include_router(hiring_router)
