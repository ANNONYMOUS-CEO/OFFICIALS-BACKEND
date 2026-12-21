"""Discover: the general feed, split into three modes, plus the pieces behind it.

  cv       people who switched their CV card on. An employer opens the CV, downloads it, and the owner is told who did
           (name, profile, time and the area the viewer shared). Viewers must be signed in.
  business things to buy: business pages that sell products, and product listings.
  service  people and businesses to hire: service listings (walk in, they come to you, or online) and service pages.

Listings are the cards: a title, price, up to 5 photos, a description, likes and comments, linked to the seller's page.
Where a person is: their base address (a Nigerian city picked in the app) and, separately, the phone's current position,
which stays on the phone and is only sent as lat/lng with a search. Imported by main.py at the very end.
"""
import hashlib
import re
from datetime import datetime, timedelta, timezone

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator

import main as M
from showcase import biz_cover, company_images, seller_pictures

router = APIRouter()
PDF = "data:application/pdf;base64,"
MODES = ("walk_in", "comes_to_you", "online")
MAX_LISTINGS = 40
NG = (3.5, 14.8, 2.5, 15.0)  # lat min, lat max, lng min, lng max: the box around Nigeria


def now():
    return datetime.now(timezone.utc)


def _in_ng(lat, lng):
    return NG[0] <= lat <= NG[1] and NG[2] <= lng <= NG[3]


# ---------- my CV card: switch, base address, files ----------
class BaseIn(BaseModel):
    state: str = Field("", max_length=40)
    city: str = Field(min_length=2, max_length=60)
    street: str = Field("", max_length=120)
    lat: float
    lng: float

    @field_validator("lng")
    @classmethod
    def _ng(cls, v, info):
        if not _in_ng(info.data.get("lat", 0), v):
            raise ValueError("Pick a place in Nigeria")
        return v


class CvOn(BaseModel):
    on: bool


class CvFiles(BaseModel):
    jpg: str | None = Field(None, max_length=900_000)
    pdf: str | None = Field(None, max_length=1_400_000)


@router.get("/me/cvcard")
async def my_card(user=Depends(M.current_user)):
    since = now() - timedelta(days=30)
    n = await M.db.cv_events.count_documents({"owner": user["_id"], "at": {"$gt": since}})
    return {"on": bool(user.get("cv_public")), "base": user.get("base"), "has_jpg": bool(user.get("cv_has_jpg")),
            "has_pdf": bool(user.get("cv_has_pdf")), "events_30d": n}


@router.put("/me/cvcard")
async def set_card(data: CvOn, user=Depends(M.current_user)):
    if data.on:
        M.require_verified(user)
        p = user.get("profile", {})
        if not (p.get("full_name") and p.get("headline")):
            raise HTTPException(422, "Add your name and a headline to your profile first")
    await M.db.users.update_one({"_id": user["_id"]}, {"$set": {"cv_public": data.on}})
    return {"on": data.on}


@router.put("/me/base")
async def set_base(data: BaseIn, user=Depends(M.current_user)):
    base = {"state": data.state.strip(), "city": data.city.strip(), "street": data.street.strip(),
            "lat": round(data.lat, 3), "lng": round(data.lng, 3)}
    await M.db.users.update_one({"_id": user["_id"]}, {"$set": {"base": base}})
    return {"base": base}


@router.put("/me/cv-files")
async def set_cv_files(data: CvFiles, user=Depends(M.current_user)):
    sent = data.model_fields_set
    sets, unsets, files = {}, {}, {}
    if "jpg" in sent:
        if data.jpg:
            try:
                M.real_image(data.jpg, M.JPEG, b"\xff\xd8\xff", "JPEG")
            except ValueError as e:
                raise HTTPException(422, str(e))
            files["jpg"] = await M.store_image(data.jpg, f"officials/cv/{user['_id']}")
            sets["cv_has_jpg"] = True
        else:
            unsets["jpg"] = ""
            sets["cv_has_jpg"] = False
            await M.drop_images([f"officials/cv/{user['_id']}"])
    if "pdf" in sent:
        if data.pdf:
            try:
                M.real_image(data.pdf, PDF, b"%PDF", "PDF")
            except ValueError as e:
                raise HTTPException(422, str(e))
            files["pdf"] = data.pdf
            sets["cv_has_pdf"] = True
        else:
            unsets["pdf"] = ""
            sets["cv_has_pdf"] = False
    if files or unsets:
        op = {}
        if files:
            op["$set"] = files
        if unsets:
            op["$unset"] = unsets
        await M.db.cv_files.update_one({"_id": user["_id"]}, op, upsert=True)
    if sets:
        await M.db.users.update_one({"_id": user["_id"]}, {"$set": sets})
    return {"has_jpg": sets.get("cv_has_jpg", bool(user.get("cv_has_jpg"))), "has_pdf": sets.get("cv_has_pdf", bool(user.get("cv_has_pdf")))}


# ---------- viewing a CV ----------
class Seen(BaseModel):
    place: str = Field("", max_length=80)
    lat: float | None = Field(None, ge=-90, le=90)
    lng: float | None = Field(None, ge=-180, le=180)


class Download(Seen):
    kind: str = Field(pattern="^(pdf|jpg|generated|call)$")


async def _owner(username, viewer):
    u = await M.db.users.find_one({"username": username, "hidden": {"$ne": True}})
    if not u or (not u.get("cv_public") and u["_id"] != viewer["_id"]):
        raise HTTPException(404, "This CV is not available")
    return u


async def _log(owner, viewer, kind, seen, label):
    if owner["_id"] == viewer["_id"]:
        return
    recent = await M.db.cv_events.find_one({"owner": owner["_id"], "viewer": viewer["_id"], "kind": kind, "at": {"$gt": now() - timedelta(hours=6)}}, {"_id": 1})
    ev = {"owner": owner["_id"], "viewer": viewer["_id"], "kind": kind, "at": now(), "place": seen.place.strip()}
    if seen.lat is not None and seen.lng is not None:
        ev["lat"], ev["lng"] = round(seen.lat, 2), round(seen.lng, 2)  # about 1 km: an area, not an address
    await M.db.cv_events.insert_one(ev)
    if not recent:
        who = M.display_name(viewer)
        where = f" from {ev['place']}" if ev["place"] else ""
        await M.notify(owner["_id"], f"{who} {label} your CV{where}", "/cvviews")


@router.post("/cv/{username}/open", dependencies=[M.limit("cvopen", 200, 3600)])
async def open_cv(username: str, seen: Seen, user=Depends(M.current_user)):
    M.require_verified(user)
    o = await _owner(username, user)
    await _log(o, user, "view", seen, "viewed")
    p = o.get("profile", {})
    return {"username": o["username"], "name": p.get("full_name") or o["username"], "headline": p.get("headline", ""),
            "bio": p.get("bio", ""), "skills": p.get("skills", ""), "photo": o.get("photo"), "verified": bool(o.get("verified")),
            "phone": p.get("phone") if p.get("show_phone") else None,
            "location": p.get("location") if p.get("show_location") else None,
            "base": ({"city": o["base"]["city"], "state": o["base"].get("state", "")} if o.get("base") else None),
            "experience": (o.get("cv") or {}).get("experience", []), "education": (o.get("cv") or {}).get("education", []),
            "has_jpg": bool(o.get("cv_has_jpg")), "has_pdf": bool(o.get("cv_has_pdf")), "mine": o["_id"] == user["_id"]}


@router.post("/cv/{username}/download", dependencies=[M.limit("cvdl", 100, 3600)])
async def download_cv(username: str, data: Download, user=Depends(M.current_user)):
    M.require_verified(user)
    o = await _owner(username, user)
    file = None
    if data.kind in ("pdf", "jpg"):
        doc = await M.db.cv_files.find_one({"_id": o["_id"]}) or {}
        file = doc.get(data.kind)
        if not file:
            raise HTTPException(404, "The owner has not uploaded that file")
    if data.kind == "call":
        await _log(o, user, "call", data, "tapped Call on")
    else:
        await _log(o, user, "download", data, "downloaded")
    return {"file": file, "kind": data.kind}


@router.get("/me/cv-activity")
async def cv_activity(user=Depends(M.current_user)):
    rows = [e async for e in M.db.cv_events.find({"owner": user["_id"]}).sort("_id", -1).limit(100)]
    ids = list({e["viewer"] for e in rows})
    people = {u["_id"]: u async for u in M.db.users.find({"_id": {"$in": ids}}, {"username": 1, "profile": 1, "verified": 1, "account_type": 1})}
    out = []
    for e in rows:
        v = people.get(e["viewer"])
        p = (v or {}).get("profile", {})
        out.append({"id": str(e["_id"]), "kind": e["kind"], "at": M.aware(e["at"]).isoformat(), "place": e.get("place", ""),
                    "lat": e.get("lat"), "lng": e.get("lng"),
                    "viewer": {"username": v["username"] if v else None, "name": (p.get("full_name") or v["username"]) if v else "Deleted user",
                               "headline": p.get("headline", ""), "verified": bool((v or {}).get("verified")), "account_type": (v or {}).get("account_type")}})
    return out


# ---------- listings ----------
class ListingIn(BaseModel):
    type: str = Field(pattern="^(product|service)$")
    title: str = Field(min_length=2, max_length=100)
    price: str = Field("", max_length=40)
    description: str = Field("", max_length=2000)
    category: str = Field("", max_length=40)
    photos: list[str] = Field(default_factory=list, max_length=5)
    modes: list[str] = Field(default_factory=list, max_length=3)
    business: str | None = Field(None, max_length=40)
    city: str = Field("", max_length=60)
    state: str = Field("", max_length=60)
    lat: float | None = Field(None, ge=-90, le=90)
    lng: float | None = Field(None, ge=-180, le=180)

    @field_validator("photos")
    @classmethod
    def _p(cls, v):
        for x in v:
            if len(x) > 130_000:
                raise ValueError("A photo is too big. Use a smaller picture")
            if re.fullmatch(r"keep:[0-4]", x):
                continue
            if not (M.is_our_url(x) or x.startswith(M.JPEG)):
                raise ValueError("Use JPEG photos")
            if x.startswith(M.JPEG):
                M.real_image(x, M.JPEG, b"\xff\xd8\xff", "JPEG")
        return v

    @field_validator("modes")
    @classmethod
    def _m(cls, v):
        if any(m not in MODES for m in v):
            raise ValueError("Unknown service mode")
        return list(dict.fromkeys(v))


async def _store_photos(lid, photos, old=()):
    """New pictures are stored; "keep:N" keeps the Nth picture the listing already has."""
    out = []
    for ph in photos:
        if ph.startswith("keep:"):
            n = int(ph[5:])
            if n < len(old):
                out.append(old[n])
        elif ph.startswith("https://"):
            out.append(ph)
        else:
            out.append(await M.store_image(ph, f"officials/l/{lid}/{hashlib.sha1(ph.encode()).hexdigest()[:12]}"))
    return out


async def _my_listing(lid, user):
    d = await M.db.listings.find_one({"_id": M.oid(lid), "owner": user["_id"]})
    if not d:
        raise HTTPException(404, "Listing not found")
    return d


async def _check_business(slug, user):
    if not slug:
        return
    from spaces import business_gate
    business_gate(user, slug)
    if not await M.db.businesses.find_one({"slug": slug, "owner": user["_id"]}, {"_id": 1}):
        raise HTTPException(404, "You do not own that business page")


def _fields(data, photos):
    f = data.model_dump(exclude={"lat", "lng", "photos"})
    f["photos"] = photos
    if data.lat is not None and data.lng is not None and _in_ng(data.lat, data.lng):
        f["location"] = {"type": "Point", "coordinates": [data.lng, data.lat]}
    if data.type == "product":
        f["modes"] = []
    return f


@router.post("/listings", dependencies=[M.limit("listing", 60, 3600)])
async def add_listing(data: ListingIn, user=Depends(M.current_user)):
    M.require_verified(user)
    await _check_business(data.business, user)
    if await M.db.listings.count_documents({"owner": user["_id"]}) >= MAX_LISTINGS:
        raise HTTPException(409, f"You can have up to {MAX_LISTINGS} listings")
    lid = ObjectId()
    f = _fields(data, await _store_photos(lid, data.photos))
    await M.db.listings.insert_one({"_id": lid, "owner": user["_id"], "by": user["username"], "status": "active", "likes": 0, "views": 0,
                                    "comments": 0, "created": now(), **f})
    return {"id": str(lid)}


@router.put("/listings/{lid}")
async def edit_listing(lid: str, data: ListingIn, user=Depends(M.current_user)):
    d = await _my_listing(lid, user)
    await _check_business(data.business, user)
    f = _fields(data, await _store_photos(d["_id"], data.photos, d.get("photos") or []))
    unset = {} if "location" in f else {"location": ""}
    await M.db.listings.update_one({"_id": d["_id"]}, {"$set": f, **({"$unset": unset} if unset else {})})
    return {"ok": True}


@router.delete("/listings/{lid}")
async def delete_listing(lid: str, user=Depends(M.current_user)):
    d = await _my_listing(lid, user)
    await M.db.listing_comments.delete_many({"listing": d["_id"]})
    await M.db.likes.delete_many({"kind": "listing", "ref": lid})
    await M.db.saves.delete_many({"kind": "listing", "ref": lid})
    await M.db.listings.delete_one({"_id": d["_id"]})
    await M.drop_images(prefix=f"officials/l/{d['_id']}")
    return {"ok": True}


@router.put("/listings/{lid}/status")
async def listing_status(lid: str, data: dict, user=Depends(M.current_user)):
    d = await _my_listing(lid, user)
    st = "active" if data.get("active") else "paused"
    await M.db.listings.update_one({"_id": d["_id"]}, {"$set": {"status": st}})
    return {"status": st}


def _row(d):
    return {"id": str(d["_id"]), "type": d["type"], "title": d["title"], "price": d.get("price", ""), "category": d.get("category", ""),
            "status": d["status"], "photo": f"/img/l/{d['_id']}/0" if d.get("photos") else None, "likes": d.get("likes", 0),
            "comments": d.get("comments", 0), "views": d.get("views", 0), "business": d.get("business"), "modes": d.get("modes", [])}


@router.get("/listings/mine")
async def my_listings(user=Depends(M.current_user)):
    return [_row(d) async for d in M.db.listings.find({"owner": user["_id"]}).sort("_id", -1).limit(MAX_LISTINGS)]


@router.get("/listings/{lid}/mine")
async def my_listing_full(lid: str, user=Depends(M.current_user)):
    d = await _my_listing(lid, user)
    out = {k: v for k, v in d.items() if k not in ("_id", "owner", "location", "created")}
    out["id"] = lid
    if d.get("location"):
        out["lng"], out["lat"] = d["location"]["coordinates"]
    return out


@router.get("/img/l/{lid}/{n}")
async def listing_photo(lid: str, n: int):
    try:
        d = await M.db.listings.find_one({"_id": M.oid(lid)}, {"photos": 1})
    except HTTPException:
        raise HTTPException(404, "No image")
    photos = (d or {}).get("photos") or []
    return M.image_response(photos[n] if 0 <= n < len(photos) else None)


async def _seller(d):
    """Who is selling, with the links a buyer wants: phone, WhatsApp, social pages."""
    if d.get("business"):
        b = await M.db.businesses.find_one({"slug": d["business"]})
        if b:
            return {"kind": "business", "slug": b["slug"], "name": b["name"], "verified": bool(b.get("verified")), "photo": M.feed_image(b.get("logo"), f"/img/b/{b['slug']}"),
                    "rating": b.get("rating_avg"), "rating_count": b.get("rating_count", 0), "city": b.get("city", ""), "state": b.get("state", ""),
                    "phone": b.get("phone", ""), "whatsapp": b.get("whatsapp", ""), "website": b.get("website"), "instagram": b.get("instagram", ""),
                    "facebook": b.get("facebook", ""), "tiktok": b.get("tiktok", ""), "x": b.get("x", ""), "page": f"/b/{b['slug']}"}
    u = await M.db.users.find_one({"_id": d["owner"]})
    p = (u or {}).get("profile", {})
    return {"kind": "person", "username": (u or {}).get("username"), "name": p.get("full_name") or (u or {}).get("username", "Deleted user"),
            "verified": bool((u or {}).get("verified")), "photo": M.feed_image((u or {}).get("photo"), f"/img/u/{(u or {}).get('username')}"),
            "city": (u or {}).get("base", {}).get("city", ""), "phone": p.get("phone") if p.get("show_phone") else "",
            "website": p.get("website"), "page": f"/u/{(u or {}).get('username')}",
            "whatsapp": (p.get("whatsapp") or "").replace("+", "").replace(" ", "") if p.get("show_phone") else "",
            "instagram": p.get("instagram", ""), "facebook": p.get("facebook", ""), "tiktok": p.get("tiktok", ""), "x": p.get("x", ""),
            "linkedin": p.get("linkedin", "")}


@router.get("/listings/{lid}")
async def listing_detail(lid: str, user=Depends(M.optional_user)):
    d = await M.db.listings.find_one_and_update({"_id": M.oid(lid), "status": "active", "hidden": {"$ne": True}}, {"$inc": {"views": 1}})
    if not d:
        raise HTTPException(404, "This listing is not available")
    liked = saved = False
    if user:
        liked = bool(await M.db.likes.find_one({"user": user["_id"], "kind": "listing", "ref": lid}, {"_id": 1}))
        saved = bool(await M.db.saves.find_one({"user": user["_id"], "kind": "listing", "ref": lid}, {"_id": 1}))
    return {"id": lid, "type": d["type"], "title": d["title"], "price": d.get("price", ""), "description": d.get("description", ""), "category": d.get("category", ""),
            "photos": [f"/img/l/{lid}/{i}" for i in range(len(d.get("photos") or []))], "modes": d.get("modes", []), "city": d.get("city", ""), "state": d.get("state", ""),
            "likes": d.get("likes", 0), "views": d.get("views", 0) + 1, "comments": d.get("comments", 0), "posted": M.aware(d["created"]).isoformat(),
            "liked": liked, "saved": saved, "mine": bool(user and user["_id"] == d["owner"]), "seller": await _seller(d)}


@router.get("/u/{username}/listings")
async def person_listings(username: str):
    u = await M.db.users.find_one({"username": username, "hidden": {"$ne": True}}, {"_id": 1})
    if not u:
        raise HTTPException(404, "No such page")
    return [_row(d) async for d in M.db.listings.find({"owner": u["_id"], "business": None, "status": "active", "hidden": {"$ne": True}}).sort("_id", -1).limit(MAX_LISTINGS)]


@router.get("/b/{slug}/listings")
async def business_listings(slug: str):
    return [_row(d) async for d in M.db.listings.find({"business": slug, "status": "active", "hidden": {"$ne": True}}).sort("_id", -1).limit(MAX_LISTINGS)]


# ---------- comments ----------
class CommentIn(BaseModel):
    text: str = Field(min_length=1, max_length=500)


@router.get("/listings/{lid}/comments")
async def comments(lid: str, user=Depends(M.optional_user)):
    rows = [c async for c in M.db.listing_comments.find({"listing": M.oid(lid)}).sort("_id", -1).limit(60)]
    return [{"id": str(c["_id"]), "name": c["name"], "username": c["username"], "text": c["text"], "at": M.aware(c["created"]).isoformat(),
             "mine": bool(user and user["_id"] == c["user"])} for c in rows]


@router.post("/listings/{lid}/comments", dependencies=[M.limit("lcomment", 60, 3600)])
async def add_comment(lid: str, data: CommentIn, user=Depends(M.current_user)):
    M.require_verified(user)
    d = await M.db.listings.find_one({"_id": M.oid(lid), "status": "active", "hidden": {"$ne": True}}, {"owner": 1, "title": 1})
    if not d:
        raise HTTPException(404, "This listing is not available")
    if await M.db.listing_comments.count_documents({"listing": d["_id"], "user": user["_id"], "created": {"$gt": now() - timedelta(hours=1)}}) >= 5:
        raise HTTPException(429, "You are commenting very fast. Please wait a little")
    await M.db.listing_comments.insert_one({"listing": d["_id"], "user": user["_id"], "username": user["username"], "name": M.display_name(user),
                                            "text": data.text.strip(), "created": now()})
    await M.db.listings.update_one({"_id": d["_id"]}, {"$inc": {"comments": 1}})
    if d["owner"] != user["_id"]:
        await M.notify(d["owner"], f"{M.display_name(user)} commented on {d['title'][:40]}", f"/listing/{lid}")
    return {"ok": True}


@router.delete("/listings/{lid}/comments/{cid}")
async def delete_comment(lid: str, cid: str, user=Depends(M.current_user)):
    c = await M.db.listing_comments.find_one({"_id": M.oid(cid), "listing": M.oid(lid)})
    if not c:
        raise HTTPException(404, "Comment not found")
    d = await M.db.listings.find_one({"_id": c["listing"]}, {"owner": 1})
    if user["_id"] not in (c["user"], (d or {}).get("owner")):
        raise HTTPException(403, "You cannot remove this comment")
    await M.db.listing_comments.delete_one({"_id": c["_id"]})
    await M.db.listings.update_one({"_id": c["listing"], "comments": {"$gt": 0}}, {"$inc": {"comments": -1}})
    return {"ok": True}


# ---------- the feed ----------
def _words(q):
    return [w for w in re.split(r"\s+", q.strip().lower()) if w][:6]


def _any(words, fields):
    return {"$or": [{f: {"$regex": re.escape(w), "$options": "i"}} for w in words for f in fields]}


def _dist(lat, lng, loc):
    if lat is None or lng is None or not loc:
        return None
    dlng, dlat = loc["coordinates"] if isinstance(loc, dict) else (loc[1], loc[0])
    return round(M.km_between(lat, lng, dlat, dlng), 1)


@router.get("/discover")
async def discover(mode: str = Query("cv", pattern="^(cv|business|service|company)$"), q: str = Query("", max_length=60),
                   category: str = Query("", max_length=40), city: str = Query("", max_length=60), skill: str = Query("", max_length=40),
                   service_mode: str = Query("", pattern="^(|walk_in|comes_to_you|online)$"), verified: bool = False,
                   sort: str = Query("smart", pattern="^(smart|near|new|top)$"), seed: str = Query("", max_length=40),
                   lat: float | None = Query(None, ge=-90, le=90), lng: float | None = Query(None, ge=-180, le=180),
                   radius_km: float | None = Query(None, gt=0, le=1000), skip: int = Query(0, ge=0, le=600), limit: int = Query(12, ge=1, le=30),
                   user=Depends(M.optional_user)):
    words = _words(q)
    radius = radius_km or 50
    items, cats = [], {}

    def add(kind, ref, owner, title, sub, text, place, image, created, views, likes, dist, hay, **extra):
        sc = M.feed_score(created, views, likes, seed, f"{kind}{ref}", M.words_in(hay, words), dist, radius)
        it = M.feed_item(kind, ref, owner, title, sub, text, place, image, created, views, likes, sc, dist)
        it.update(extra)
        items.append(it)

    if mode == "cv":
        flt = {"cv_public": True, "hidden": {"$ne": True}}
        if M.mail_enabled():
            flt["email_verified"] = True
        ands = [flt]
        if words:
            ands.append(_any(words, ["profile.full_name", "profile.headline", "profile.bio", "profile.skills", "username"]))
        if skill.strip():
            ands.append({"profile.skills": {"$regex": re.escape(skill.strip()), "$options": "i"}})
        if city.strip():
            ands.append(_any([city.strip().lower()], ["base.city", "base.state", "profile.location"]))
        if verified:
            ands.append({"verified": True})
        people = [u async for u in M.db.users.find({"$and": ands}).sort("_id", -1).limit(300)]
        from docs import cover_path, docs_for
        mine = await docs_for([u["_id"] for u in people])
        for u in people:
            p, base = u.get("profile", {}), u.get("base")
            dist = _dist(lat, lng, [base["lat"], base["lng"]] if base else None)
            skills = [s.strip() for s in p.get("skills", "").split(",") if s.strip()][:5]
            hay = " ".join([p.get("full_name", ""), p.get("headline", ""), p.get("bio", ""), p.get("skills", ""), u["username"]])
            add("cv", u["username"], f"u:{u['_id']}", p.get("full_name") or u["username"], p.get("headline", ""), p.get("bio", ""),
                ", ".join(x for x in ((base or {}).get("city"), (base or {}).get("state")) if x),
                cover_path(u, mine.get(u["_id"])) or M.feed_image(u.get("photo"), f"/img/u/{u['username']}", 480), u["_id"].generation_time, u.get("views"), u.get("likes"), dist, hay,
                skills=skills, verified=bool(u.get("verified")), has_pdf=bool(u.get("cv_has_pdf")), has_jpg=bool(u.get("cv_has_jpg")),
                avatar=M.feed_image(u.get("photo"), f"/img/u/{u['username']}", 160), has_cover=bool(cover_path(u, mine.get(u["_id"]))),
                docs_n=len(mine.get(u["_id"]) or []) or (1 if u.get("cv_has_jpg") else 0),
                jobs=len((u.get("cv") or {}).get("experience", [])), like_kind="person")
    elif mode == "company":
        cands = [{"profile.public": True}]
        if words:
            cands.append(_any(words, ["name", "profile.industry", "profile.tagline", "profile.city", "profile.state", "profile.about"]))
        if city.strip():
            cands.append(_any([city.strip().lower()], ["profile.city", "profile.state"]))
        if category.strip():
            cands.append({"profile.industry": {"$regex": re.escape(category.strip()), "$options": "i"}})
        if verified:
            cands.append({"verified": True})
        async for c in M.db.companies.find({"$and": cands}).sort("_id", -1).limit(200):
            p = c.get("profile") or {}
            if not p.get("slug"):
                continue
            cats[p.get("industry", "")] = cats.get(p.get("industry", ""), 0) + 1
            place = ", ".join(x for x in (p.get("city"), p.get("state")) if x)
            cover, logo = company_images(c)
            add("company", p["slug"], f"c:{c['_id']}", c["name"], p.get("industry", ""), p.get("tagline") or p.get("about", ""), place,
                cover, c["_id"].generation_time, c.get("views"), c.get("likes"), None, " ".join([c["name"], p.get("industry", ""), p.get("tagline", ""), place]),
                verified=bool(c.get("verified")), like_kind="company", avatar=logo, has_cover=bool(cover),
                docs_n=(1 if p.get("cover") else 0) + (1 if p.get("logo") else 0) + sum(1 for pr in (p.get("projects") or []) if pr.get("photo")), size=p.get("size", ""), founded=p.get("founded", ""))
    else:
        want_service = mode == "service"
        # business pages
        bflt = {"hidden": {"$ne": True}, "offer": "services"} if want_service else {"hidden": {"$ne": True}, "offer": {"$ne": "services"}}
        ands = [bflt]
        if words:
            ands.append(_any(words, ["name", "category", "description", "city", "state", "items.title"]))
        if category.strip():
            ands.append({"category": {"$regex": re.escape(category.strip()), "$options": "i"}})
        if city.strip():
            ands.append(_any([city.strip().lower()], ["city", "state"]))
        if verified:
            ands.append({"verified": True})
        if service_mode and want_service:
            ands.append({"service_modes": service_mode})
        async for d in M.db.businesses.find({"$and": ands}).sort("_id", -1).limit(200):
            cats[d.get("category", "")] = cats.get(d.get("category", ""), 0) + 1
            place = ", ".join(x for x in (d.get("city"), d.get("state")) if x)
            hay = " ".join([d.get("name", ""), d.get("category", ""), d.get("description", ""), place, " ".join(i.get("title", "") for i in d.get("items", []))])
            cover, has_cover = biz_cover(d)
            add("business", d["slug"], f"b:{d['owner']}", d["name"], d.get("category", ""), d.get("description", ""), place,
                cover, d["_id"].generation_time, d.get("views"), d.get("likes"),
                _dist(lat, lng, d.get("location")), hay, rating=d.get("rating_avg"), rating_count=d.get("rating_count", 0),
                verified=bool(d.get("verified")), modes=d.get("service_modes", []), like_kind="business",
                avatar=M.feed_image(d.get("logo"), f"/img/b/{d['slug']}", 160) if d.get("logo") else None, has_cover=has_cover,
                docs_n=sum(1 for i in d.get("items", []) if i.get("photo")) + (1 if d.get("logo") else 0))
        # listings
        lands = [{"status": "active", "hidden": {"$ne": True}, "type": "service" if want_service else "product"}]
        if words:
            lands.append(_any(words, ["title", "description", "category", "city", "state"]))
        if category.strip():
            lands.append({"category": {"$regex": re.escape(category.strip()), "$options": "i"}})
        if city.strip():
            lands.append(_any([city.strip().lower()], ["city", "state"]))
        if service_mode and want_service:
            lands.append({"modes": service_mode})
        found = [d async for d in M.db.listings.find({"$and": lands}).sort("_id", -1).limit(300)]
        fallback = await seller_pictures(found)
        for d in found:
            cats[d.get("category", "")] = cats.get(d.get("category", ""), 0) + 1
            loc = d.get("location")
            place = ", ".join(x for x in (d.get("city"), d.get("state")) if x)
            hay = " ".join([d["title"], d.get("description", ""), d.get("category", ""), place])
            add("listing", str(d["_id"]), f"{'b:' + d['business'] if d.get('business') else 'u:' + str(d['owner'])}", d["title"], d.get("category", ""),
                d.get("description", ""), place, (f"/img/l/{d['_id']}/0" if d.get("photos") else fallback.get(str(d["_id"]))), d["created"], d.get("views"), d.get("likes"),
                _dist(lat, lng, loc), hay, price=d.get("price", ""), type=d["type"], modes=d.get("modes", []), comments=d.get("comments", 0),
                by=d.get("by"), business=d.get("business"), like_kind="listing", _owner_id=d["owner"], docs_n=len(d.get("photos") or []) or (1 if fallback.get(str(d["_id"])) else 0))
        # listings with no location of their own use the seller's: business coordinates, else the person's base
        need = [it for it in items if it["kind"] == "listing" and it["distance_km"] is None and lat is not None]
        if need:
            slugs = {it["business"] for it in need if it.get("business")}
            bl = {b["slug"]: b.get("location") async for b in M.db.businesses.find({"slug": {"$in": list(slugs)}}, {"slug": 1, "location": 1})}
            uids = {it["_owner_id"] for it in need if not it.get("business")}
            ul = {u["_id"]: u.get("base") async for u in M.db.users.find({"_id": {"$in": list(uids)}}, {"base": 1})}
            for it in need:
                loc = bl.get(it["business"]) if it.get("business") else None
                if loc is None and not it.get("business"):
                    b = ul.get(it["_owner_id"])
                    loc = [b["lat"], b["lng"]] if b else None
                it["distance_km"] = _dist(lat, lng, loc)
        for it in items:
            it.pop("_owner_id", None)

    if radius_km is not None and lat is not None:
        items = [i for i in items if i["distance_km"] is not None and i["distance_km"] <= radius_km]
    if sort == "near":
        items.sort(key=lambda i: (i["distance_km"] is None, i["distance_km"] or 0))
    elif sort == "new":
        items.sort(key=lambda i: i["posted"], reverse=True)
    elif sort == "top":
        items.sort(key=lambda i: ((i.get("rating") or 0), i["likes"], i["views"]), reverse=True)
    else:
        items.sort(key=lambda i: i["_score"], reverse=True)
        by_owner, order = {}, []
        for it in items:
            if it["_owner"] not in by_owner:
                by_owner[it["_owner"]] = []
                order.append(it["_owner"])
            by_owner[it["_owner"]].append(it)
        items = []
        while any(by_owner[o] for o in order):
            for o in order:
                if by_owner[o]:
                    items.append(by_owner[o].pop(0))
    page = items[skip:skip + limit]
    if user and page:
        for coll, key in (("likes", "liked"), ("saves", "saved")):
            got = {(r["kind"], r["ref"]) async for r in M.db[coll].find({"user": user["_id"], "$or": [{"kind": i["like_kind"], "ref": i["id"]} for i in page]})}
            for it in page:
                it[key] = (it["like_kind"], it["id"]) in got
    for it in page:
        it.pop("_owner", None), it.pop("_score", None)
    top = sorted(((c, n) for c, n in cats.items() if c), key=lambda x: -x[1])[:12]
    return {"items": page, "total": len(items), "next": skip + limit if skip + limit < len(items) else None, "categories": [c for c, _ in top]}
