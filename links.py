"""Member and Partner spaces.

A company can invite people from outside its staff:
  member   belongs to the organisation (club, association, cooperative, church, union...). Has a member number, a tier and a dues status.
  partner  a supplier, contractor or client who works with the company. Has a partner number and their firm's name.
The invited person accepts or declines. Once active they get their own space (member:{cid} or partner:{cid}) in the switcher.
They see only what the company shares with them: posts marked for members or partners, and vault documents marked "members" or
"partners". They never get staff access. They can leave at any time. Imported by main.py at the very end.
"""
from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator

import main as M
from staff import _prefix

router = APIRouter()
TYPES = ("member", "partner")
MAX_LINKS = 500


def now():
    return datetime.now(timezone.utc)


def _manager(c, user):
    return M.role_of(c, user) in ("admin", "hr")


class Invite(BaseModel):
    username: str = Field(min_length=3, max_length=30)
    type: str
    label: str = Field("", max_length=40)       # membership tier or partner kind, like "Gold" or "Supplier"
    org: str = Field("", max_length=100)        # a partner's firm

    @field_validator("type")
    @classmethod
    def _t(cls, v):
        if v not in TYPES:
            raise ValueError("Choose member or partner")
        return v


class Update(BaseModel):
    label: str = Field("", max_length=40)
    org: str = Field("", max_length=100)
    dues: str = Field("none", pattern="^(none|paid|owing)$")
    dues_until: str | None = None

    @field_validator("dues_until")
    @classmethod
    def _d(cls, v):
        if v in (None, ""):
            return None
        try:
            date.fromisoformat(v)
        except ValueError:
            raise ValueError("Use a date like 2026-12-31")
        return v


def _row(l, with_user=True):
    return {"id": str(l["_id"]), "type": l["type"], "status": l["status"], "number": l.get("number"), "label": l.get("label", ""), "org": l.get("org", ""),
            "dues": l.get("dues", "none"), "dues_until": l.get("dues_until"), "username": l["username"], "company_id": str(l["company"]), "company": l.get("company_name", "")}


# ---------- company side ----------
@router.post("/companies/{cid}/links", dependencies=[M.limit("links", 60, 3600)])
async def invite(cid: str, data: Invite, user=Depends(M.current_user)):
    c = await M.member_company(cid, user)
    if not _manager(c, user):
        raise HTTPException(403, "Only the company admin or HR can invite members and partners")
    target = await M.db.users.find_one({"username": data.username.strip().lower()}, {"username": 1})
    if not target:
        raise HTTPException(404, "No one has that username")
    if target["_id"] == user["_id"]:
        raise HTTPException(422, "You cannot invite yourself")
    if await M.db.company_links.count_documents({"company": c["_id"]}) >= MAX_LINKS:
        raise HTTPException(409, "This company has reached the limit of invited members and partners")
    old = await M.db.company_links.find_one({"company": c["_id"], "user": target["_id"], "type": data.type})
    if old and old["status"] in ("invited", "active"):
        raise HTTPException(409, "They are already " + ("invited" if old["status"] == "invited" else f"a {data.type}"))
    fields = {"label": data.label.strip(), "org": data.org.strip() if data.type == "partner" else "", "status": "invited", "invited": now()}
    if old:
        await M.db.company_links.update_one({"_id": old["_id"]}, {"$set": fields})
        lid = old["_id"]
    else:
        seq_field = f"link_seq_{data.type}"
        n = (await M.db.companies.find_one_and_update({"_id": c["_id"]}, {"$inc": {seq_field: 1}}, return_document=True)).get(seq_field, 1)
        number = f"{_prefix(c['name'])}-{'M' if data.type == 'member' else 'P'}{n:04d}"
        res = await M.db.company_links.insert_one({"company": c["_id"], "company_name": c["name"], "user": target["_id"], "username": target["username"], "type": data.type, "number": number,
                                                   "dues": "none", "dues_until": None, "created": now(), **fields})
        lid = res.inserted_id
    word = "a member" if data.type == "member" else "a partner"
    await M.notify(target["_id"], f"{c['name']} invited you to be {word}", "/links")
    return {"id": str(lid)}


@router.get("/companies/{cid}/links")
async def company_links(cid: str, type: str = "", user=Depends(M.current_user)):
    c = await M.member_company(cid, user)
    if not _manager(c, user):
        raise HTTPException(403, "Only the company admin or HR can see this")
    q = {"company": c["_id"], "status": {"$in": ["invited", "active"]}, **({"type": type} if type in TYPES else {})}
    return [_row(l) async for l in M.db.company_links.find(q).sort("created", -1).limit(MAX_LINKS)]


async def _link_of_company(cid, lid, user):
    c = await M.member_company(cid, user)
    if not _manager(c, user):
        raise HTTPException(403, "Only the company admin or HR can do this")
    l = await M.db.company_links.find_one({"_id": M.oid(lid), "company": c["_id"]})
    if not l:
        raise HTTPException(404, "Not found")
    return c, l


@router.put("/companies/{cid}/links/{lid}")
async def update_link(cid: str, lid: str, data: Update, user=Depends(M.current_user)):
    c, l = await _link_of_company(cid, lid, user)
    sets = {"label": data.label.strip(), "org": data.org.strip() if l["type"] == "partner" else ""}
    if l["type"] == "member":
        sets.update({"dues": data.dues, "dues_until": data.dues_until})
    await M.db.company_links.update_one({"_id": l["_id"]}, {"$set": sets})
    if l["type"] == "member" and data.dues != l.get("dues", "none") and l["status"] == "active":
        await M.notify(l["user"], f"{c['name']}: your dues are now marked {data.dues}", f"/link/{lid}")
    return {"ok": True}


@router.delete("/companies/{cid}/links/{lid}")
async def remove_link(cid: str, lid: str, user=Depends(M.current_user)):
    c, l = await _link_of_company(cid, lid, user)
    await M.db.company_links.delete_one({"_id": l["_id"]})
    await M.notify(l["user"], f"{c['name']} ended your {l['type']} access", "/links")
    return {"ok": True}


# ---------- the invited person ----------
@router.get("/links/mine")
async def mine(user=Depends(M.current_user)):
    return [_row(l) async for l in M.db.company_links.find({"user": user["_id"], "status": {"$in": ["invited", "active"]}}).sort("created", -1).limit(50)]


class Respond(BaseModel):
    accept: bool


async def _own(lid, user):
    l = await M.db.company_links.find_one({"_id": M.oid(lid), "user": user["_id"]})
    if not l:
        raise HTTPException(404, "Not found")
    return l


@router.post("/links/{lid}/respond")
async def respond(lid: str, data: Respond, user=Depends(M.current_user)):
    l = await _own(lid, user)
    if l["status"] != "invited":
        raise HTTPException(409, "This invitation was already answered")
    await M.db.company_links.update_one({"_id": l["_id"]}, {"$set": {"status": "active" if data.accept else "declined", "joined": now()}})
    c = await M.db.companies.find_one({"_id": l["company"]}, {"owner": 1})
    if c and data.accept:
        await M.notify(c["owner"], f"{user['username']} accepted as {l['type']}", f"/company/{l['company']}/links")
    return {"ok": True}


@router.delete("/links/{lid}")
async def leave(lid: str, user=Depends(M.current_user)):
    l = await _own(lid, user)
    await M.db.company_links.update_one({"_id": l["_id"]}, {"$set": {"status": "left"}})
    return {"ok": True}


async def _active(lid, user):
    l = await _own(lid, user)
    if l["status"] != "active":
        raise HTTPException(403, "This account is not active")
    return l


@router.get("/links/{lid}/home")
async def home(lid: str, user=Depends(M.current_user)):
    l = await _active(lid, user)
    c = await M.db.companies.find_one({"_id": l["company"]})
    if not c:
        raise HTTPException(404, "Company not found")
    flag = "to_members" if l["type"] == "member" else "to_partners"
    vis = "members" if l["type"] == "member" else "partners"
    p = c.get("profile") or {}
    posts = []
    async for x in M.db.company_posts.find({"company": c["_id"], flag: True}).sort("created", -1).limit(30):
        seen = await M.db.post_reads.find_one({"post": x["_id"], "user": user["_id"]}, {"_id": 1})
        posts.append({"id": str(x["_id"]), "kind": x["kind"], "title": x["title"], "body": x["body"], "by": x["by_name"], "created": x["created"].isoformat(), "read": bool(seen)})
    from company import _doc_row
    docs = [_doc_row(d) async for d in M.db.company_docs.find({"company": c["_id"], "visibility": vis}, {"file": 1, "title": 1, "kind": 1, "visibility": 1, "number": 1, "issued": 1, "expires": 1})]
    return {**_row(l), "company_name": c["name"], "company_slug": p.get("slug") if p.get("public") else None, "tagline": p.get("tagline", ""), "logo": p.get("logo"),
            "phone": p.get("phone", ""), "email": p.get("email", ""), "address": p.get("address", ""), "posts": posts, "docs": docs}


@router.post("/links/{lid}/posts/{pid}/read")
async def read_post(lid: str, pid: str, user=Depends(M.current_user)):
    l = await _active(lid, user)
    flag = "to_members" if l["type"] == "member" else "to_partners"
    p = await M.db.company_posts.find_one({"_id": M.oid(pid), "company": l["company"], flag: True}, {"_id": 1})
    if not p:
        raise HTTPException(404, "Post not found")
    if not await M.db.post_reads.find_one({"post": p["_id"], "user": user["_id"]}, {"_id": 1}):
        await M.db.post_reads.insert_one({"post": p["_id"], "user": user["_id"], "at": now()})
    return {"ok": True}


@router.get("/links/{lid}/docs/{did}")
async def open_doc(lid: str, did: str, user=Depends(M.current_user)):
    l = await _active(lid, user)
    vis = "members" if l["type"] == "member" else "partners"
    d = await M.db.company_docs.find_one({"_id": M.oid(did), "company": l["company"], "visibility": vis})
    if not d:
        raise HTTPException(404, "Document not found")
    from company import _doc_row
    return {**_doc_row(d), "file": d.get("file")}
