"""Staff: directory, work details, org chart and ID cards that anyone can check by scanning the QR code.

Staff record = what the company says about a person (position, department, manager, start date, staff number).
               It is separate from how the person chooses to appear in their own staff space.
ID card      = a random token printed as a QR code. Scanning opens /v/{token}, which says whether the card is valid.
               A card is valid only while it is active, not expired and the person is still an active member.
Access       = every active member sees the directory; admin and HR edit records and issue or revoke cards.
Imported by main.py at the very end.
"""
import re
import secrets
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator

import main as M

router = APIRouter()
CARD_DAYS = 365


def _manager(c, user):
    return M.role_of(c, user) in ("admin", "hr")


def _need_manager(c, user):
    if not _manager(c, user):
        raise HTTPException(403, "Only the company admin or HR can do this")


def _day(v):
    if v in (None, ""):
        return None
    try:
        date.fromisoformat(v)
    except ValueError:
        raise ValueError("Use a date like 2026-12-31")
    return v


class StaffIn(BaseModel):
    position: str = Field("", max_length=80)
    department: str = Field("", max_length=80)
    manager: str | None = Field(None, max_length=30)
    joined: str | None = None

    @field_validator("joined")
    @classmethod
    def _j(cls, v):
        return _day(v)


class CardIn(BaseModel):
    expires: str | None = None

    @field_validator("expires")
    @classmethod
    def _e(cls, v):
        return _day(v)


def _prefix(name: str) -> str:
    words = re.findall(r"[A-Za-z0-9]+", name)
    p = "".join(w[0] for w in words)[:4].upper()
    return p if len(p) >= 2 else (re.sub(r"[^A-Za-z0-9]", "", name)[:3].upper() or "STF")


async def _record(c, member):
    """The staff record of an active member; created with the next staff number the first time it is needed."""
    r = await M.db.company_staff.find_one({"company": c["_id"], "user": member["user"]})
    if r:
        return r
    seq = (await M.db.companies.find_one_and_update({"_id": c["_id"]}, {"$inc": {"staff_seq": 1}}, return_document=True)).get("staff_seq", 1)
    r = {"company": c["_id"], "user": member["user"], "username": member["username"], "position": "", "department": "", "manager": None,
         "joined": datetime.now(timezone.utc).date().isoformat(), "staff_no": f"{_prefix(c['name'])}-{seq:04d}"}
    await M.db.company_staff.insert_one(r)
    return r


def _active(c, username):
    m = next((m for m in c["members"] if m["username"] == username and m["status"] == "active"), None)
    if not m:
        raise HTTPException(404, "That person is not staff here")
    return m


def _card_state(card):
    if not card:
        return None
    if card["status"] == "revoked":
        return "revoked"
    return "expired" if card["expires"] < datetime.now(timezone.utc).date().isoformat() else "active"


@router.get("/companies/{cid}/staff")
async def directory(cid: str, user=Depends(M.current_user)):
    c = await M.member_company(cid, user)
    manager = _manager(c, user)
    active = [m for m in c["members"] if m["status"] == "active"]
    users = {u["_id"]: u async for u in M.db.users.find({"_id": {"$in": [m["user"] for m in active]}}, {"profile.full_name": 1, "photo": 1, "space_details": 1})}
    cards = {}
    if manager:
        async for k in M.db.id_cards.find({"company": c["_id"]}).sort("issued", 1):
            cards[k["user"]] = k             # newest wins
    rows = []
    for m in active:
        r = await _record(c, m)
        u = users.get(m["user"], {})
        shown = (u.get("space_details") or {}).get(f"company:{cid}") or {}
        row = {"username": m["username"], "name": shown.get("display_name") or u.get("profile", {}).get("full_name") or m["username"],
               "photo": u.get("photo"), "position": r["position"] or shown.get("title", ""), "department": r["department"], "manager": r["manager"],
               "joined": r["joined"], "staff_no": r["staff_no"], "role": "admin" if m["user"] == c["owner"] else m.get("role", "member")}
        if manager:
            row["card"] = _card_state(cards.get(m["user"]))
            row["card_expires"] = cards[m["user"]]["expires"] if m["user"] in cards else None
        rows.append(row)
    return {"items": rows, "can_edit": manager, "company": c["name"]}


@router.put("/companies/{cid}/staff/{username}")
async def edit_staff(cid: str, username: str, data: StaffIn, user=Depends(M.current_user)):
    c = await M.member_company(cid, user)
    _need_manager(c, user)
    m = _active(c, username)
    mgr = data.manager or None
    if mgr:
        _active(c, mgr)
        if mgr == username:
            raise HTTPException(422, "Someone cannot report to themselves")
        # no loops: walk up from the chosen manager
        seen, cur = {username}, mgr
        while cur:
            if cur in seen:
                raise HTTPException(422, "That would make a reporting loop")
            seen.add(cur)
            cur = (await M.db.company_staff.find_one({"company": c["_id"], "username": cur}) or {}).get("manager")
    await _record(c, m)
    fields = {"position": data.position.strip(), "department": data.department.strip(), "manager": mgr}
    if data.joined:
        fields["joined"] = data.joined
    await M.db.company_staff.update_one({"company": c["_id"], "user": m["user"]}, {"$set": fields})
    return {"ok": True}


# ---------- ID cards ----------
async def _person(c, username):
    m = _active(c, username)
    r = await _record(c, m)
    u = await M.db.users.find_one({"_id": m["user"]}, {"profile.full_name": 1, "photo": 1, "space_details": 1})
    shown = (u.get("space_details") or {}).get(f"company:{c['_id']}") or {}
    return m, r, u, shown.get("display_name") or u.get("profile", {}).get("full_name") or username


async def _issue(c, user, m, r, days_or_date):
    await M.db.id_cards.update_many({"company": c["_id"], "user": m["user"], "status": "active"}, {"$set": {"status": "revoked", "revoked": datetime.now(timezone.utc), "reason": "replaced"}})
    exp = days_or_date or (datetime.now(timezone.utc).date() + timedelta(days=CARD_DAYS)).isoformat()
    token = secrets.token_urlsafe(12)
    await M.db.id_cards.insert_one({"token": token, "company": c["_id"], "user": m["user"], "username": m["username"], "staff_no": r["staff_no"],
                                    "status": "active", "issued": datetime.now(timezone.utc), "expires": exp, "by": user["username"]})
    await M.db.audit.insert_one({"user": user["_id"], "space": f"company:{c['_id']}", "action": "card_issue", "detail": m["username"], "at": datetime.now(timezone.utc)})
    return token, exp


@router.post("/companies/{cid}/staff/{username}/card")
async def issue_card(cid: str, username: str, data: CardIn, user=Depends(M.current_user)):
    c = await M.member_company(cid, user)
    _need_manager(c, user)
    m, r, u, name = await _person(c, username)
    if data.expires and data.expires < datetime.now(timezone.utc).date().isoformat():
        raise HTTPException(422, "The expiry date is in the past")
    M.limit(f"cards:{user['_id']}", 300, 3600)
    token, exp = await _issue(c, user, m, r, data.expires)
    return {"token": token, "expires": exp, "staff_no": r["staff_no"], "name": name, "position": r["position"], "photo": u.get("photo")}


@router.post("/companies/{cid}/cards/bulk")
async def bulk_cards(cid: str, user=Depends(M.current_user)):
    """New cards for every active member who has no active card. Returns what a card page needs for each."""
    c = await M.member_company(cid, user)
    _need_manager(c, user)
    M.limit(f"cards:{user['_id']}", 300, 3600)
    out = []
    for m in [m for m in c["members"] if m["status"] == "active"]:
        old = await M.db.id_cards.find_one({"company": c["_id"], "user": m["user"], "status": "active", "expires": {"$gte": datetime.now(timezone.utc).date().isoformat()}})
        _, r, u, name = await _person(c, m["username"])
        if old:
            token, exp = old["token"], old["expires"]
        else:
            token, exp = await _issue(c, user, m, r, None)
        out.append({"username": m["username"], "name": name, "position": r["position"], "staff_no": r["staff_no"], "token": token, "expires": exp, "photo": u.get("photo")})
    return {"items": out}


@router.post("/companies/{cid}/staff/{username}/card/revoke")
async def revoke_card(cid: str, username: str, user=Depends(M.current_user)):
    c = await M.member_company(cid, user)
    _need_manager(c, user)
    target = next((m for m in c["members"] if m["username"] == username), None)
    if not target:
        raise HTTPException(404, "Person not found")
    res = await M.db.id_cards.update_many({"company": c["_id"], "user": target["user"], "status": "active"}, {"$set": {"status": "revoked", "revoked": datetime.now(timezone.utc), "reason": "revoked"}})
    if not res.modified_count:
        raise HTTPException(404, "This person has no active card")
    await M.db.audit.insert_one({"user": user["_id"], "space": f"company:{cid}", "action": "card_revoke", "detail": username, "at": datetime.now(timezone.utc)})
    return {"ok": True}


@router.get("/verify/card/{token}")
async def verify_card(token: str):
    """Public. What anyone sees after scanning a card. Only says valid when everything still checks out."""
    M.limit("verifycard", 120, 60)
    k = await M.db.id_cards.find_one({"token": token})
    if not k:
        return {"valid": False, "reason": "not_found"}
    c = await M.db.companies.find_one({"_id": k["company"]})
    u = await M.db.users.find_one({"_id": k["user"]}, {"profile.full_name": 1, "photo": 1, "space_details": 1})
    member = c and any(m["user"] == k["user"] and m["status"] == "active" for m in c["members"])
    state = _card_state(k)
    reason = None if (state == "active" and member) else ("revoked" if state == "revoked" else "expired" if state == "expired" else "left")
    if not c or not u:
        return {"valid": False, "reason": "not_found"}
    r = await M.db.company_staff.find_one({"company": c["_id"], "user": k["user"]}) or {}
    shown = (u.get("space_details") or {}).get(f"company:{c['_id']}") or {}
    out = {"valid": reason is None, "reason": reason, "company": c["name"], "company_verified": bool(c.get("verified")), "staff_no": k["staff_no"], "expires": k["expires"]}
    if reason is None:                      # details only while the card is good
        out.update({"name": shown.get("display_name") or u.get("profile", {}).get("full_name") or k["username"], "position": r.get("position") or shown.get("title", ""),
                    "department": r.get("department", ""), "photo": u.get("photo"), "company_page": (c.get("profile") or {}).get("slug") if (c.get("profile") or {}).get("public") else None})
    return out
