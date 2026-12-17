"""Trust layer: verified badges (reviewed by an admin) and work requests that tie reviews to real jobs.

Verification
  A person, business or company can ask for a verified badge. A business or company gives its CAC registration number
  (and may attach a photo of the certificate); a person explains who they are and links to proof. An admin approves or
  rejects. Verified companies pass the mark on to the jobs they post. We never collect government ID numbers or ID photos.

Work requests
  A customer asks a business for work, the owner accepts and later marks it done. A review written by someone with a done
  request is marked "verified job", and the business shows how many jobs were done through Officials.
Imported by main.py at the very end.
"""
import re
from datetime import datetime, timezone

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator

import main as M

router = APIRouter()
PNG = "data:image/png;base64,"
RC = re.compile(r"^(RC|BN|IT)?[\s-]?\d{4,9}$", re.I)


def now():
    return datetime.now(timezone.utc)


def _doc_image(v):
    if not v:
        return v
    if v.startswith(M.JPEG):
        return M.real_image(v, M.JPEG, b"\xff\xd8\xff", "JPEG")
    return M.real_image(v, PNG, b"\x89PNG\r\n\x1a\n", "PNG")


# ---------- verification requests ----------
class TrustIn(BaseModel):
    kind: str = Field(pattern="^(b|c|u)$")           # business, company, person
    ref: str = Field("", max_length=60)              # business slug or company id; empty for a person
    rc_number: str = Field("", max_length=20)
    note: str = Field("", max_length=500)
    document: str | None = Field(None, max_length=600_000)

    @field_validator("document")
    @classmethod
    def _img(cls, v):
        return _doc_image(v)

    @field_validator("rc_number")
    @classmethod
    def _rc(cls, v):
        v = v.strip()
        if v and not RC.match(v):
            raise ValueError("Enter the CAC number like RC 1234567")
        return re.sub(r"[\s-]+", " ", v.upper()) if v else v


async def _target(data: TrustIn, user):
    """The thing being verified, checked to belong to this person."""
    if data.kind == "u":
        return M.db.users, {"_id": user["_id"]}, user.get("verified")
    if data.kind == "b":
        doc = await M.db.businesses.find_one({"slug": data.ref, "owner": user["_id"]}, {"verified": 1})
        if not doc:
            raise HTTPException(404, "Business page not found")
        return M.db.businesses, {"slug": data.ref}, doc.get("verified")
    doc = await M.db.companies.find_one({"_id": M.oid(data.ref), "owner": user["_id"]}, {"verified": 1})
    if not doc:
        raise HTTPException(404, "Company not found")
    return M.db.companies, {"_id": doc["_id"]}, doc.get("verified")


@router.post("/trust/requests", dependencies=[M.limit("trust-request", 10, 3600)])
async def ask(data: TrustIn, user=Depends(M.current_user)):
    M.require_verified(user)
    _, _, already = await _target(data, user)
    if already:
        raise HTTPException(409, "Already verified")
    if data.kind in ("b", "c") and data.kind == "c" and not data.rc_number:
        raise HTTPException(422, "A company needs its CAC number")
    if data.kind == "u" and len(data.note.strip()) < 10:
        raise HTTPException(422, "Tell us who you are and where we can check it")
    ref = str(user["_id"]) if data.kind == "u" else data.ref
    if await M.db.trust_requests.find_one({"kind": data.kind, "ref": ref, "status": "pending"}):
        raise HTTPException(409, "A request is already waiting for review")
    doc = None
    if data.document and data.kind in ("b", "c"):
        doc = await M.store_image(data.document, f"officials/t/{data.kind}-{ref}")
    res = await M.db.trust_requests.insert_one({
        "kind": data.kind, "ref": ref, "user": user["_id"], "username": user["username"],
        "rc_number": data.rc_number, "note": data.note.strip(), "document": doc,
        "status": "pending", "at": now()})
    return {"id": str(res.inserted_id)}


@router.get("/trust/mine")
async def mine(user=Depends(M.current_user)):
    rows = M.db.trust_requests.find({"user": user["_id"]}).sort("at", -1).limit(20)
    return [{"id": str(r["_id"]), "kind": r["kind"], "ref": r["ref"], "status": r["status"],
             "note": r.get("decision_note", ""), "at": r["at"].isoformat()} async for r in rows]


@router.get("/admin/trust")
async def pending(admin=Depends(M.admin_user)):
    out = []
    async for r in M.db.trust_requests.find({"status": "pending"}).sort("at", 1).limit(50):
        name = r["ref"]
        if r["kind"] == "b":
            b = await M.db.businesses.find_one({"slug": r["ref"]}, {"name": 1})
            name = b["name"] if b else r["ref"]
        elif r["kind"] == "c":
            c = await M.db.companies.find_one({"_id": M.oid(r["ref"])}, {"name": 1})
            name = c["name"] if c else r["ref"]
        else:
            name = r["username"]
        out.append({"id": str(r["_id"]), "kind": r["kind"], "name": name, "by": r["username"], "rc_number": r["rc_number"],
                    "note": r["note"], "document": r.get("document"), "at": r["at"].isoformat()})
    return out


class Decide(BaseModel):
    id: str = Field(max_length=40)
    approve: bool
    note: str = Field("", max_length=300)


async def _set_verified(kind: str, ref: str, on: bool, level: str = "admin"):
    fields = {"verified": True, "verified_level": level, "verified_at": now()} if on else None
    ops = {"$set": fields} if on else {"$unset": {"verified": "", "verified_level": "", "verified_at": ""}}
    if kind == "b":
        await M.db.businesses.update_one({"slug": ref}, ops)
    elif kind == "c":
        await M.db.companies.update_one({"_id": ObjectId(ref)}, ops)
        await M.db.jobs.update_many({"company": ObjectId(ref)}, {"$set": {"company_verified": on}})
    else:
        await M.db.users.update_one({"_id": ObjectId(ref)}, ops)


@router.post("/admin/trust/decide")
async def decide(data: Decide, admin=Depends(M.admin_user)):
    r = await M.db.trust_requests.find_one({"_id": M.oid(data.id), "status": "pending"})
    if not r:
        raise HTTPException(404, "Request not found or already decided")
    await M.db.trust_requests.update_one({"_id": r["_id"]}, {"$set": {
        "status": "approved" if data.approve else "rejected", "decision_note": data.note.strip(),
        "decided_by": admin["username"], "decided_at": now()}})
    if data.approve:
        await _set_verified(r["kind"], r["ref"], True, "cac" if r.get("rc_number") else "admin")
        await M.notify(r["user"], "You are now verified", "/spaces")
    else:
        await M.notify(r["user"], "Your verification request needs changes" + (f": {data.note.strip()}" if data.note.strip() else ""), "/spaces")
    return {"ok": True}


class Revoke(BaseModel):
    kind: str = Field(pattern="^(b|c|u)$")
    ref: str = Field(max_length=60)


@router.post("/admin/trust/revoke")
async def revoke(data: Revoke, admin=Depends(M.admin_user)):
    ref = data.ref
    if data.kind == "u":
        u = await M.db.users.find_one({"username": data.ref}, {"_id": 1})
        if not u:
            raise HTTPException(404, "No such person")
        ref = str(u["_id"])
    elif data.kind == "c":
        M.oid(data.ref)
    await _set_verified(data.kind, ref, False)
    return {"ok": True}


# ---------- work requests ----------
class RequestIn(BaseModel):
    text: str = Field(min_length=5, max_length=500)
    when: str | None = None            # day the customer would like the work or visit, like 2026-12-31

    @field_validator("when")
    @classmethod
    def _when(cls, v):
        if v in (None, ""):
            return None
        try:
            d = datetime.fromisoformat(v).date()
        except ValueError:
            raise ValueError("Use a date like 2026-12-31")
        if d < now().date():
            raise ValueError("Pick a day that is not in the past")
        return d.isoformat()


def _row(r, viewer_is_owner: bool, names=None):
    return {"id": str(r["_id"]), "slug": r["slug"], "business": r.get("business", ""), "text": r["text"], "when": r.get("when"), "status": r["status"],
            "at": r["at"].isoformat(), "done_at": r["done_at"].isoformat() if r.get("done_at") else None,
            "customer": (names or {}).get(r["customer"], "") if viewer_is_owner else None}


@router.post("/b/{slug}/requests", dependencies=[M.limit("work-request", 10, 3600)])
async def request_work(slug: str, data: RequestIn, user=Depends(M.current_user)):
    M.require_verified(user)
    biz = await M.db.businesses.find_one({"slug": slug, "hidden": {"$ne": True}}, {"owner": 1, "name": 1})
    if not biz:
        raise HTTPException(404, "No such page")
    if biz["owner"] == user["_id"]:
        raise HTTPException(422, "You cannot send a request to your own page")
    if await M.db.requests.count_documents({"slug": slug, "customer": user["_id"], "status": {"$in": ["pending", "accepted"]}}) >= 3:
        raise HTTPException(409, "You already have open requests with this business")
    res = await M.db.requests.insert_one({"slug": slug, "business": biz["name"], "owner": biz["owner"], "customer": user["_id"],
                                          "text": data.text.strip(), "when": data.when, "status": "pending", "at": now()})
    await M.notify(biz["owner"], f"New request on {biz['name']}", f"/business/{slug}")
    return {"id": str(res.inserted_id)}


@router.get("/requests/mine")
async def my_requests(user=Depends(M.current_user)):
    rows = [r async for r in M.db.requests.find({"customer": user["_id"]}).sort("at", -1).limit(50)]
    return [_row(r, False) for r in rows]


@router.get("/businesses/{slug}/requests")
async def business_requests(slug: str, user=Depends(M.current_user)):
    from spaces import business_gate
    business_gate(user, slug)
    if not await M.db.businesses.find_one({"slug": slug, "owner": user["_id"]}, {"_id": 1}):
        raise HTTPException(404, "Page not found")
    rows = [r async for r in M.db.requests.find({"slug": slug}).sort("at", -1).limit(100)]
    names = {u["_id"]: M.display_name(u) async for u in M.db.users.find({"_id": {"$in": [r["customer"] for r in rows]}}, {"username": 1, "profile.full_name": 1})}
    return [_row(r, True, names) for r in rows]


class StatusIn(BaseModel):
    status: str = Field(pattern="^(accepted|declined|done|cancelled)$")


@router.put("/requests/{rid}/status")
async def set_status(rid: str, data: StatusIn, user=Depends(M.current_user)):
    r = await M.db.requests.find_one({"_id": M.oid(rid)})
    if not r or user["_id"] not in (r["owner"], r["customer"]):
        raise HTTPException(404, "Request not found")
    owner = user["_id"] == r["owner"]
    allowed = {"accepted": ("pending",), "declined": ("pending",), "done": ("accepted",)} if owner else {"cancelled": ("pending", "accepted")}
    if data.status not in allowed:
        raise HTTPException(403, "You cannot do that with this request")
    if r["status"] not in allowed[data.status]:
        raise HTTPException(409, f"This request is already {r['status']}")
    if owner:
        from spaces import business_gate
        business_gate(user, r["slug"])
    sets = {"status": data.status}
    if data.status == "done":
        sets["done_at"] = now()
    await M.db.requests.update_one({"_id": r["_id"]}, {"$set": sets})
    if data.status == "done":
        done = await M.db.requests.count_documents({"slug": r["slug"], "status": "done"})
        await M.db.businesses.update_one({"slug": r["slug"]}, {"$set": {"jobs_done": done}})
        await M.db.reviews.update_many({"slug": r["slug"], "user": r["customer"]}, {"$set": {"verified_job": True}})
        await M.notify(r["customer"], f"{r['business']} marked your job as done. You can now leave a review.", f"/b/{r['slug']}")
    else:
        other = r["customer"] if owner else r["owner"]
        verb = {"accepted": "accepted", "declined": "declined", "cancelled": "cancelled"}[data.status]
        await M.notify(other, f"Your request with {r['business']} was {verb}" if owner else f"A request on {r['business']} was cancelled",
                       f"/b/{r['slug']}" if owner else f"/business/{r['slug']}")
    return {"ok": True}
