"""Company communication: announcements and memos with read receipts, channels, and meetings with minutes.

Posts     = announcements and memos from admin or HR, to everyone or one department. Staff can confirm they read a post;
            managers see who has and who has not.
Channels  = simple team chat rooms inside a company (messages are fetched, not pushed; there is no live socket yet).
Meetings  = a title, time, place or link, agenda and invitees. People answer yes, no or maybe. After the meeting the organiser
            (or HR) records minutes and action items, and invitees are told.
Imported by main.py at the very end.
"""
import re
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator

import main as M

router = APIRouter()
NOTIFY_CAP = 500


def now():
    return datetime.now(timezone.utc)


def _manager(c, user):
    return M.role_of(c, user) in ("admin", "hr")


def _need_manager(c, user):
    if not _manager(c, user):
        raise HTTPException(403, "Only the company admin or HR can do this")


async def _names(ids):
    return {u["_id"]: (u.get("profile", {}).get("full_name") or u["username"]) async for u in M.db.users.find({"_id": {"$in": list(ids)}}, {"username": 1, "profile.full_name": 1})}


async def _my_department(c, user):
    r = await M.db.company_staff.find_one({"company": c["_id"], "user": user["_id"]}, {"department": 1})
    return (r or {}).get("department", "")


def _active_users(c):
    return [m["user"] for m in c["members"] if m["status"] == "active"]


async def _audience(c, department):
    ids = _active_users(c)
    if department:
        in_dept = {r["user"] async for r in M.db.company_staff.find({"company": c["_id"], "department": department}, {"user": 1})}
        ids = [i for i in ids if i in in_dept]
    return ids


# ---------- posts ----------
class PostIn(BaseModel):
    kind: str = Field(pattern="^(announcement|memo)$")
    title: str = Field(min_length=3, max_length=120)
    body: str = Field(min_length=1, max_length=5000)
    department: str | None = Field(None, max_length=80)
    requires_ack: bool = False
    to_members: bool = False
    to_partners: bool = False


async def _post_row(p, c, user, manager, total=None, names=None):
    read = await M.db.post_reads.find_one({"post": p["_id"], "user": user["_id"]}, {"_id": 1})
    row = {"id": str(p["_id"]), "kind": p["kind"], "title": p["title"], "body": p["body"], "department": p.get("department"), "requires_ack": p["requires_ack"],
           "by": p["by_name"], "created": p["created"].isoformat(), "read": bool(read), "to_members": bool(p.get("to_members")), "to_partners": bool(p.get("to_partners"))}
    if manager:
        reads = [r async for r in M.db.post_reads.find({"post": p["_id"]})]
        row["read_count"] = len(reads)
        row["audience"] = p.get("audience_size", total)
        row["unread_names"] = []
        if p.get("audience_ids") is not None:
            seen = {r["user"] for r in reads}
            nm = await _names([i for i in p["audience_ids"] if i not in seen])
            row["unread_names"] = sorted(nm.values())
    return row


@router.post("/companies/{cid}/posts", dependencies=[M.limit("posts", 30, 3600)])
async def create_post(cid: str, data: PostIn, user=Depends(M.current_user)):
    c = await M.member_company(cid, user)
    _need_manager(c, user)
    dept = (data.department or "").strip() or None
    ids = await _audience(c, dept)
    if dept and not ids:
        raise HTTPException(422, "No one is in that department yet")
    ids = [i for i in ids if i != user["_id"]]
    doc = {"company": c["_id"], "kind": data.kind, "title": data.title.strip(), "body": data.body.strip(), "department": dept, "requires_ack": data.requires_ack, "to_members": data.to_members, "to_partners": data.to_partners,
           "by": user["_id"], "by_name": (user.get("profile") or {}).get("full_name") or user["username"], "created": now(), "audience_ids": ids, "audience_size": len(ids)}
    res = await M.db.company_posts.insert_one(doc)
    label = "Memo" if data.kind == "memo" else "Announcement"
    for uid in ids[:NOTIFY_CAP]:
        await M.notify(uid, f"{label} from {c['name']}: {doc['title']}", f"/company/{cid}/hub")
    wanted = [t for t, on in (("member", data.to_members), ("partner", data.to_partners)) if on]
    if wanted:
        async for l in M.db.company_links.find({"company": c["_id"], "status": "active", "type": {"$in": wanted}}).limit(NOTIFY_CAP):
            await M.notify(l["user"], f"{label} from {c['name']}: {doc['title']}", f"/link/{l['_id']}")
    return {"id": str(res.inserted_id), "told": min(len(ids), NOTIFY_CAP)}


@router.get("/companies/{cid}/posts")
async def list_posts(cid: str, user=Depends(M.current_user)):
    c = await M.member_company(cid, user)
    manager = _manager(c, user)
    dept = await _my_department(c, user)
    q = {"company": c["_id"]} if manager else {"company": c["_id"], "$or": [{"department": None}, {"department": dept or "\u0000"}]}
    return [await _post_row(p, c, user, manager) async for p in M.db.company_posts.find(q).sort("created", -1).limit(50)]


@router.post("/companies/{cid}/posts/{pid}/read")
async def mark_read(cid: str, pid: str, user=Depends(M.current_user)):
    c = await M.member_company(cid, user)
    p = await M.db.company_posts.find_one({"_id": M.oid(pid), "company": c["_id"]})
    if not p:
        raise HTTPException(404, "Post not found")
    if p.get("department") and not _manager(c, user) and (await _my_department(c, user)) != p["department"]:
        raise HTTPException(404, "Post not found")
    if not await M.db.post_reads.find_one({"post": p["_id"], "user": user["_id"]}, {"_id": 1}):
        await M.db.post_reads.insert_one({"post": p["_id"], "user": user["_id"], "at": now()})
    return {"ok": True}


@router.delete("/companies/{cid}/posts/{pid}")
async def delete_post(cid: str, pid: str, user=Depends(M.current_user)):
    c = await M.member_company(cid, user)
    _need_manager(c, user)
    p = await M.db.company_posts.find_one_and_delete({"_id": M.oid(pid), "company": c["_id"]})
    if not p:
        raise HTTPException(404, "Post not found")
    await M.db.post_reads.delete_many({"post": p["_id"]})
    return {"ok": True}


# ---------- channels ----------
class ChannelIn(BaseModel):
    name: str = Field(min_length=2, max_length=40)
    topic: str = Field("", max_length=120)

    @field_validator("name")
    @classmethod
    def _n(cls, v):
        v = re.sub(r"[^a-z0-9]+", "-", v.strip().lower()).strip("-")
        if len(v) < 2:
            raise ValueError("Use letters or numbers in the channel name")
        return v


class MsgIn(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


async def _channels(c):
    if not await M.db.company_channels.count_documents({"company": c["_id"]}):
        await M.db.company_channels.insert_one({"company": c["_id"], "name": "general", "topic": "Everyone in the company", "created": now()})
    return [x async for x in M.db.company_channels.find({"company": c["_id"]}).sort("created", 1)]


@router.get("/companies/{cid}/channels")
async def list_channels(cid: str, user=Depends(M.current_user)):
    c = await M.member_company(cid, user)
    return [{"id": str(x["_id"]), "name": x["name"], "topic": x.get("topic", "")} for x in await _channels(c)]


@router.post("/companies/{cid}/channels")
async def create_channel(cid: str, data: ChannelIn, user=Depends(M.current_user)):
    c = await M.member_company(cid, user)
    _need_manager(c, user)
    if await M.db.company_channels.count_documents({"company": c["_id"]}) >= 20:
        raise HTTPException(409, "A company can have up to 20 channels")
    if await M.db.company_channels.find_one({"company": c["_id"], "name": data.name}):
        raise HTTPException(409, "There is already a channel with that name")
    res = await M.db.company_channels.insert_one({"company": c["_id"], "name": data.name, "topic": data.topic.strip(), "created": now()})
    return {"id": str(res.inserted_id), "name": data.name}


async def _channel(c, chid):
    ch = await M.db.company_channels.find_one({"_id": M.oid(chid), "company": c["_id"]})
    if not ch:
        raise HTTPException(404, "Channel not found")
    return ch


@router.delete("/companies/{cid}/channels/{chid}")
async def delete_channel(cid: str, chid: str, user=Depends(M.current_user)):
    c = await M.member_company(cid, user)
    _need_manager(c, user)
    ch = await _channel(c, chid)
    if ch["name"] == "general":
        raise HTTPException(409, "The general channel cannot be deleted")
    await M.db.company_channels.delete_one({"_id": ch["_id"]})
    await M.db.channel_msgs.delete_many({"channel": ch["_id"]})
    return {"ok": True}


@router.get("/companies/{cid}/channels/{chid}/messages")
async def messages(cid: str, chid: str, user=Depends(M.current_user)):
    c = await M.member_company(cid, user)
    ch = await _channel(c, chid)
    rows = [m async for m in M.db.channel_msgs.find({"channel": ch["_id"]}).sort("at", -1).limit(60)][::-1]
    nm = await _names({r["user"] for r in rows})
    return [{"id": str(r["_id"]), "text": r["text"], "at": r["at"].isoformat(), "username": r["username"], "name": nm.get(r["user"], r["username"]), "mine": r["user"] == user["_id"]} for r in rows]


@router.post("/companies/{cid}/channels/{chid}/messages", dependencies=[M.limit("chanmsg", 60, 60)])
async def post_message(cid: str, chid: str, data: MsgIn, user=Depends(M.current_user)):
    c = await M.member_company(cid, user)
    ch = await _channel(c, chid)
    res = await M.db.channel_msgs.insert_one({"channel": ch["_id"], "company": c["_id"], "user": user["_id"], "username": user["username"], "text": data.text.strip(), "at": now()})
    return {"id": str(res.inserted_id)}


@router.delete("/companies/{cid}/channels/{chid}/messages/{mid}")
async def delete_message(cid: str, chid: str, mid: str, user=Depends(M.current_user)):
    c = await M.member_company(cid, user)
    ch = await _channel(c, chid)
    m = await M.db.channel_msgs.find_one({"_id": M.oid(mid), "channel": ch["_id"]})
    if not m:
        raise HTTPException(404, "Message not found")
    if m["user"] != user["_id"] and not _manager(c, user):
        raise HTTPException(403, "You can only delete your own messages")
    await M.db.channel_msgs.delete_one({"_id": m["_id"]})
    return {"ok": True}


# ---------- meetings ----------
class MeetIn(BaseModel):
    title: str = Field(min_length=3, max_length=120)
    start: str
    minutes_long: int = Field(60, ge=5, le=720)
    place: str = Field("", max_length=200)
    link: str = Field("", max_length=300)
    agenda: str = Field("", max_length=2000)
    invitees: list[str] = Field(default_factory=list, max_length=100)    # usernames; empty means everyone

    @field_validator("start")
    @classmethod
    def _s(cls, v):
        try:
            datetime.fromisoformat(v)
        except ValueError:
            raise ValueError("Use a date and time like 2026-12-31T10:00")
        return v[:16]

    @field_validator("link")
    @classmethod
    def _l(cls, v):
        if v and not re.match(r"^https://[^\s]+$", v):
            raise ValueError("A meeting link must start with https://")
        return v


class Action(BaseModel):
    text: str = Field(min_length=1, max_length=200)
    owner: str = Field("", max_length=60)


class MinutesIn(BaseModel):
    text: str = Field(min_length=3, max_length=8000)
    actions: list[Action] = Field(default_factory=list, max_length=30)


class RsvpIn(BaseModel):
    answer: str = Field(pattern="^(yes|no|maybe)$")


def _invited(m, c, user):
    return not m["invitees"] or user["_id"] in m["invitees"] or m["by"] == user["_id"] or _manager(c, user)


async def _meet_row(m, c, user, names):
    allnames = names
    return {"id": str(m["_id"]), "title": m["title"], "start": m["start"], "minutes_long": m["minutes_long"], "place": m["place"], "link": m["link"], "agenda": m["agenda"],
            "everyone": not m["invitees"], "invitees": [allnames.get(i, "") for i in m["invitees"]], "by": allnames.get(m["by"], ""), "mine": m["by"] == user["_id"],
            "status": m["status"], "rsvp": m.get("rsvp", {}), "my_rsvp": m.get("rsvp", {}).get(user["username"]), "minutes": m.get("minutes"),
            "can_edit": m["by"] == user["_id"] or _manager(c, user)}


async def _meeting(c, mid, user):
    m = await M.db.meetings.find_one({"_id": M.oid(mid), "company": c["_id"]})
    if not m or not _invited(m, c, user):
        raise HTTPException(404, "Meeting not found")
    return m


async def _invitee_ids(c, names_list, organiser):
    active = {m["username"]: m["user"] for m in c["members"] if m["status"] == "active"}
    out = []
    for u in names_list:
        if u not in active:
            raise HTTPException(422, f"{u} is not staff here")
        out.append(active[u])
    return [i for i in dict.fromkeys(out)]


async def _tell(c, m, text, skip=None):
    ids = m["invitees"] or _active_users(c)
    for uid in ids:
        if uid != skip:
            await M.notify(uid, text, f"/company/{c['_id']}/hub")


@router.post("/companies/{cid}/meetings", dependencies=[M.limit("meetings", 30, 3600)])
async def create_meeting(cid: str, data: MeetIn, user=Depends(M.current_user)):
    c = await M.member_company(cid, user)
    ids = await _invitee_ids(c, data.invitees, user)
    m = {"company": c["_id"], "title": data.title.strip(), "start": data.start, "minutes_long": data.minutes_long, "place": data.place.strip(), "link": data.link,
         "agenda": data.agenda.strip(), "invitees": ids, "by": user["_id"], "status": "scheduled", "rsvp": {}, "created": now()}
    res = await M.db.meetings.insert_one(m)
    await _tell(c, m, f"Meeting invite from {c['name']}: {m['title']} on {m['start'].replace('T', ' at ')}", skip=user["_id"])
    return {"id": str(res.inserted_id)}


@router.get("/companies/{cid}/meetings")
async def list_meetings(cid: str, user=Depends(M.current_user)):
    c = await M.member_company(cid, user)
    q = {"company": c["_id"]} if _manager(c, user) else {"company": c["_id"], "$or": [{"invitees": []}, {"invitees": user["_id"]}, {"by": user["_id"]}]}
    rows = [m async for m in M.db.meetings.find(q).sort("start", -1).limit(60)]
    names = await _names({m["by"] for m in rows} | {i for m in rows for i in m["invitees"]})
    return [await _meet_row(m, c, user, names) for m in rows]


@router.put("/companies/{cid}/meetings/{mid}")
async def edit_meeting(cid: str, mid: str, data: MeetIn, user=Depends(M.current_user)):
    c = await M.member_company(cid, user)
    m = await _meeting(c, mid, user)
    if not (m["by"] == user["_id"] or _manager(c, user)):
        raise HTTPException(403, "Only the organiser or HR can change this meeting")
    if m["status"] != "scheduled":
        raise HTTPException(409, "This meeting is already " + m["status"])
    ids = await _invitee_ids(c, data.invitees, user)
    changed = (data.start, data.place, data.link) != (m["start"], m["place"], m["link"])
    new = {"title": data.title.strip(), "start": data.start, "minutes_long": data.minutes_long, "place": data.place.strip(), "link": data.link, "agenda": data.agenda.strip(), "invitees": ids}
    await M.db.meetings.update_one({"_id": m["_id"]}, {"$set": new})
    if changed:
        await _tell(c, {**m, **new}, f"Meeting changed: {new['title']} is now {new['start'].replace('T', ' at ')}", skip=user["_id"])
    return {"ok": True}


@router.post("/companies/{cid}/meetings/{mid}/rsvp")
async def rsvp(cid: str, mid: str, data: RsvpIn, user=Depends(M.current_user)):
    c = await M.member_company(cid, user)
    m = await _meeting(c, mid, user)
    await M.db.meetings.update_one({"_id": m["_id"]}, {"$set": {f"rsvp.{user['username']}": data.answer}})
    return {"ok": True}


@router.put("/companies/{cid}/meetings/{mid}/minutes")
async def minutes(cid: str, mid: str, data: MinutesIn, user=Depends(M.current_user)):
    c = await M.member_company(cid, user)
    m = await _meeting(c, mid, user)
    if not (m["by"] == user["_id"] or _manager(c, user)):
        raise HTTPException(403, "Only the organiser or HR can record minutes")
    if m["status"] == "cancelled":
        raise HTTPException(409, "This meeting was cancelled")
    first = m["status"] != "held"
    await M.db.meetings.update_one({"_id": m["_id"]}, {"$set": {"status": "held", "minutes": {"text": data.text.strip(), "actions": [a.model_dump() for a in data.actions], "at": now().isoformat(), "by": user["username"]}}})
    if first:
        await _tell(c, m, f"Minutes are ready: {m['title']}", skip=user["_id"])
    return {"ok": True}


@router.delete("/companies/{cid}/meetings/{mid}")
async def cancel_or_delete(cid: str, mid: str, user=Depends(M.current_user)):
    """A meeting that has not happened is cancelled (invitees told); one that has happened is deleted along with its minutes."""
    c = await M.member_company(cid, user)
    m = await _meeting(c, mid, user)
    if not (m["by"] == user["_id"] or _manager(c, user)):
        raise HTTPException(403, "Only the organiser or HR can do this")
    if m["status"] == "scheduled":
        await M.db.meetings.update_one({"_id": m["_id"]}, {"$set": {"status": "cancelled"}})
        await _tell(c, m, f"Meeting cancelled: {m['title']}", skip=user["_id"])
    else:
        await M.db.meetings.delete_one({"_id": m["_id"]})
    return {"ok": True}


@router.get("/companies/{cid}/hub/summary")
async def summary(cid: str, user=Depends(M.current_user)):
    c = await M.member_company(cid, user)
    posts = await list_posts(cid, user)
    today = now().strftime("%Y-%m-%dT00:00")
    q = {"company": c["_id"], "status": "scheduled", "start": {"$gte": today}, "$or": [{"invitees": []}, {"invitees": user["_id"]}, {"by": user["_id"]}]}
    return {"unread_posts": sum(1 for p in posts if not p["read"]), "upcoming_meetings": await M.db.meetings.count_documents(q)}
