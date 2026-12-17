"""Business upgrades: followers and announcements, quotes and invoices.

Followers      = people who follow a business page. They are told when the business posts an announcement.
Announcements  = short news from a business (offers, opening hours, new items), shown on its page.
Quotes/invoices = made by the business owner, numbered per business (QUO-0001, INV-0001), optionally linked to a customer's
                  work request. The customer sees them once sent; a quote can be accepted or declined; the owner marks an
                  invoice paid (Officials does not take payments).
Imported by main.py at the very end.
"""
from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator

import main as M

router = APIRouter()
MAX_ANN = 600
MAX_NOTIFY = 500


def now():
    return datetime.now(timezone.utc)


async def _own(slug: str, user):
    from spaces import business_gate
    business_gate(user, slug)
    biz = await M.db.businesses.find_one({"slug": slug, "owner": user["_id"]})
    if not biz:
        raise HTTPException(404, "Page not found")
    return biz


# ---------- followers ----------
@router.get("/b/{slug}/follow")
async def follow_state(slug: str, user=Depends(M.optional_user)):
    n = await M.db.follows.count_documents({"slug": slug})
    me = bool(user and await M.db.follows.find_one({"slug": slug, "user": user["_id"]}, {"_id": 1}))
    return {"following": me, "count": n}


@router.post("/b/{slug}/follow", dependencies=[M.limit("follow", 60, 3600)])
async def follow(slug: str, user=Depends(M.current_user)):
    biz = await M.db.businesses.find_one({"slug": slug, "hidden": {"$ne": True}}, {"owner": 1})
    if not biz:
        raise HTTPException(404, "No such page")
    if biz["owner"] == user["_id"]:
        raise HTTPException(422, "You cannot follow your own page")
    if not await M.db.follows.find_one({"slug": slug, "user": user["_id"]}, {"_id": 1}):
        await M.db.follows.insert_one({"slug": slug, "user": user["_id"], "at": now()})
    return {"ok": True}


@router.delete("/b/{slug}/follow")
async def unfollow(slug: str, user=Depends(M.current_user)):
    await M.db.follows.delete_one({"slug": slug, "user": user["_id"]})
    return {"ok": True}


# ---------- announcements ----------
class AnnIn(BaseModel):
    text: str = Field(min_length=3, max_length=MAX_ANN)


@router.get("/b/{slug}/announcements")
async def announcements(slug: str):
    rows = [{"id": str(a["_id"]), "text": a["text"], "at": a["at"].isoformat()} async for a in M.db.announcements.find({"slug": slug}).sort("at", -1).limit(10)]
    return rows


@router.post("/businesses/{slug}/announcements", dependencies=[M.limit("announce", 10, 86400)])
async def post_announcement(slug: str, data: AnnIn, user=Depends(M.current_user)):
    biz = await _own(slug, user)
    res = await M.db.announcements.insert_one({"slug": slug, "text": data.text.strip(), "at": now()})
    sent = 0
    async for f in M.db.follows.find({"slug": slug}).limit(MAX_NOTIFY):
        await M.notify(f["user"], f"{biz['name']}: {data.text.strip()}"[:200], f"/b/{slug}")
        sent += 1
    return {"id": str(res.inserted_id), "told": sent}


@router.delete("/businesses/{slug}/announcements/{aid}")
async def delete_announcement(slug: str, aid: str, user=Depends(M.current_user)):
    await _own(slug, user)
    res = await M.db.announcements.delete_one({"_id": M.oid(aid), "slug": slug})
    if not res.deleted_count:
        raise HTTPException(404, "Announcement not found")
    return {"ok": True}


# ---------- quotes and invoices ----------
class Line(BaseModel):
    desc: str = Field(min_length=1, max_length=200)
    qty: float = Field(gt=0, le=100000)
    price: float = Field(ge=0, le=1_000_000_000)


class DocIn(BaseModel):
    kind: str = Field(pattern="^(quote|invoice)$")
    customer_name: str = Field(min_length=1, max_length=100)
    customer_contact: str = Field("", max_length=120)
    request: str | None = None
    items: list[Line] = Field(min_length=1, max_length=30)
    vat: float = Field(0, ge=0, le=20)
    notes: str = Field("", max_length=600)
    due: str | None = None

    @field_validator("due")
    @classmethod
    def _due(cls, v):
        if v in (None, ""):
            return None
        try:
            date.fromisoformat(v)
        except ValueError:
            raise ValueError("Use a date like 2026-12-31")
        return v


def _totals(items, vat):
    sub = round(sum(round(i["qty"] * i["price"], 2) for i in items), 2)
    tax = round(sub * vat / 100, 2)
    return {"subtotal": sub, "vat_amount": tax, "total": round(sub + tax, 2)}


async def _seller(biz):
    b = await M.db.brands.find_one({"space": f"business:{biz['slug']}"}) or {}
    return {"name": biz["name"], "logo": biz.get("logo"), "address": ", ".join(x for x in (biz.get("address"), biz.get("city")) if x), "phone": biz.get("phone", ""),
            "email": biz.get("email") or "", "primary": b.get("primary") or "#0f6b56", "secondary": b.get("secondary") or "#c99a2e", "font": b.get("font") or "DM Sans"}


def _doc_out(d, seller=None):
    out = {"id": str(d["_id"]), "slug": d["slug"], "kind": d["kind"], "number": d["number"], "status": d["status"], "customer_name": d["customer_name"],
           "customer_contact": d.get("customer_contact", ""), "request": str(d["request"]) if d.get("request") else None, "items": d["items"], "vat": d["vat"],
           "notes": d.get("notes", ""), "due": d.get("due"), "created": d["created"].isoformat(), "from_quote": d.get("from_quote"), **_totals(d["items"], d["vat"])}
    if seller:
        out["seller"] = seller
    return out


async def _next_number(slug: str, kind: str):
    field = f"seq_{kind}"
    biz = await M.db.businesses.find_one_and_update({"slug": slug}, {"$inc": {field: 1}}, return_document=True)
    return f"{'QUO' if kind == 'quote' else 'INV'}-{biz.get(field, 1):04d}"


async def _link(slug: str, rid):
    """The request a document is for must belong to this business. Gives the customer's user id."""
    if not rid:
        return None, None
    r = await M.db.requests.find_one({"_id": M.oid(rid), "slug": slug})
    if not r:
        raise HTTPException(404, "That request is not on this page")
    return r["_id"], r["customer"]


@router.post("/businesses/{slug}/docs", dependencies=[M.limit("bizdocs", 100, 3600)])
async def create_doc(slug: str, data: DocIn, user=Depends(M.current_user)):
    await _own(slug, user)
    if await M.db.biz_docs.count_documents({"slug": slug}) >= 500:
        raise HTTPException(409, "This page has reached the limit of 500 quotes and invoices")
    rid, cust = await _link(slug, data.request)
    doc = {"slug": slug, "kind": data.kind, "number": await _next_number(slug, data.kind), "status": "draft", "customer_name": data.customer_name.strip(),
           "customer_contact": data.customer_contact.strip(), "request": rid, "customer": cust, "items": [i.model_dump() for i in data.items], "vat": data.vat,
           "notes": data.notes.strip(), "due": data.due, "created": now()}
    res = await M.db.biz_docs.insert_one(doc)
    return {"id": str(res.inserted_id), "number": doc["number"]}


@router.get("/businesses/{slug}/docs")
async def list_docs(slug: str, kind: str = "", user=Depends(M.current_user)):
    await _own(slug, user)
    q = {"slug": slug, **({"kind": kind} if kind in ("quote", "invoice") else {})}
    return [_doc_out(d) async for d in M.db.biz_docs.find(q).sort("created", -1).limit(100)]


async def _mine(slug: str, did: str, user):
    biz = await _own(slug, user)
    d = await M.db.biz_docs.find_one({"_id": M.oid(did), "slug": slug})
    if not d:
        raise HTTPException(404, "Document not found")
    return biz, d


@router.get("/businesses/{slug}/docs/{did}")
async def get_doc(slug: str, did: str, user=Depends(M.current_user)):
    biz, d = await _mine(slug, did, user)
    return _doc_out(d, await _seller(biz))


@router.put("/businesses/{slug}/docs/{did}")
async def edit_doc(slug: str, did: str, data: DocIn, user=Depends(M.current_user)):
    _, d = await _mine(slug, did, user)
    if d["status"] != "draft":
        raise HTTPException(409, "Only a draft can be changed. Cancel it and make a new one")
    if data.kind != d["kind"]:
        raise HTTPException(422, "A quote cannot become an invoice this way. Use Make invoice")
    rid, cust = await _link(slug, data.request)
    await M.db.biz_docs.update_one({"_id": d["_id"]}, {"$set": {"customer_name": data.customer_name.strip(), "customer_contact": data.customer_contact.strip(), "request": rid, "customer": cust,
                                                                "items": [i.model_dump() for i in data.items], "vat": data.vat, "notes": data.notes.strip(), "due": data.due}})
    return {"ok": True}


@router.delete("/businesses/{slug}/docs/{did}")
async def delete_doc(slug: str, did: str, user=Depends(M.current_user)):
    _, d = await _mine(slug, did, user)
    if d["status"] != "draft":
        raise HTTPException(409, "Only a draft can be deleted. Cancel it instead")
    await M.db.biz_docs.delete_one({"_id": d["_id"]})
    return {"ok": True}


class StatusIn(BaseModel):
    status: str = Field(pattern="^(sent|paid|cancelled)$")


@router.put("/businesses/{slug}/docs/{did}/status")
async def set_doc_status(slug: str, did: str, data: StatusIn, user=Depends(M.current_user)):
    biz, d = await _mine(slug, did, user)
    ok = {"sent": ("draft",), "paid": ("sent",) if d["kind"] == "invoice" else (), "cancelled": ("draft", "sent")}[data.status]
    if d["status"] not in ok:
        raise HTTPException(409, f"This {d['kind']} is {d['status']}, so it cannot be set to {data.status}")
    await M.db.biz_docs.update_one({"_id": d["_id"]}, {"$set": {"status": data.status, "status_at": now()}})
    if d.get("customer") and data.status in ("sent", "paid", "cancelled"):
        text = {"sent": f"{biz['name']} sent you {'a quote' if d['kind'] == 'quote' else 'an invoice'} ({d['number']})",
                "paid": f"{biz['name']} marked invoice {d['number']} as paid", "cancelled": f"{biz['name']} cancelled {d['number']}"}[data.status]
        if data.status != "cancelled" or d["status"] == "sent":
            await M.notify(d["customer"], text, "/requests")
    return {"ok": True}


@router.post("/businesses/{slug}/docs/{did}/invoice")
async def quote_to_invoice(slug: str, did: str, user=Depends(M.current_user)):
    _, d = await _mine(slug, did, user)
    if d["kind"] != "quote" or d["status"] != "accepted":
        raise HTTPException(409, "Only an accepted quote can be turned into an invoice")
    doc = {k: d[k] for k in ("slug", "customer_name", "customer_contact", "request", "customer", "items", "vat", "notes")}
    doc.update({"kind": "invoice", "number": await _next_number(slug, "invoice"), "status": "draft", "due": None, "created": now(), "from_quote": d["number"]})
    res = await M.db.biz_docs.insert_one(doc)
    return {"id": str(res.inserted_id), "number": doc["number"]}


# customer side
@router.get("/requests/{rid}/docs")
async def request_docs(rid: str, user=Depends(M.current_user)):
    r = await M.db.requests.find_one({"_id": M.oid(rid)})
    if not r or r["customer"] != user["_id"]:
        raise HTTPException(404, "Request not found")
    biz = await M.db.businesses.find_one({"slug": r["slug"]})
    seller = await _seller(biz) if biz else None
    return [_doc_out(d, seller) async for d in M.db.biz_docs.find({"request": r["_id"], "status": {"$ne": "draft"}}).sort("created", -1)]


class Respond(BaseModel):
    accept: bool


@router.post("/docs/{did}/respond")
async def respond(did: str, data: Respond, user=Depends(M.current_user)):
    d = await M.db.biz_docs.find_one({"_id": M.oid(did)})
    if not d or d.get("customer") != user["_id"] or d["kind"] != "quote":
        raise HTTPException(404, "Quote not found")
    if d["status"] != "sent":
        raise HTTPException(409, f"This quote is already {d['status']}")
    new = "accepted" if data.accept else "declined"
    await M.db.biz_docs.update_one({"_id": d["_id"]}, {"$set": {"status": new, "status_at": now()}})
    biz = await M.db.businesses.find_one({"slug": d["slug"]}, {"owner": 1, "name": 1})
    if biz:
        await M.notify(biz["owner"], f"Quote {d['number']} was {new}", f"/business/{d['slug']}/docs")
    return {"ok": True, "status": new}
