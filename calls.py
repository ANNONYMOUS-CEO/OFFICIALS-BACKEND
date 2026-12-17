"""In-app voice and video calls (one to one).

The audio and video travel directly between the two phones or browsers (WebRTC). This server only passes the small
"signalling" notes the two sides need to find each other (offer, answer, network candidates) and keeps a record. Calls are
tied to an existing conversation, so blocking and the conversation rules apply. Polling is used instead of a live socket,
so ringing can lag by a few seconds. Calls need a TURN relay on some mobile networks: set TURN_URLS, TURN_USERNAME and
TURN_CREDENTIAL on the server (see ROADMAP). Imported by main.py at the very end.
"""
import os
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator

import main as M

router = APIRouter()
RING_SECONDS = 45
MAX_CALL_MINUTES = 120
MAX_ICE = 80


def now():
    return datetime.now(timezone.utc)


def _aware(d):
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


class Sdp(BaseModel):
    sdp: str = Field(min_length=10, max_length=30000)


class CallIn(Sdp):
    kind: str

    @field_validator("kind")
    @classmethod
    def _k(cls, v):
        if v not in ("audio", "video"):
            raise ValueError("kind must be audio or video")
        return v


class IceIn(BaseModel):
    candidate: dict

    @field_validator("candidate")
    @classmethod
    def _c(cls, v):
        if len(str(v)) > 2000:
            raise ValueError("candidate too large")
        return v


def _label(kind):
    return "Video call" if kind == "video" else "Voice call"


async def _log(call, text):
    """Leave a line in the conversation, from the caller, so both sides see the history."""
    conv = await M.db.conversations.find_one({"_id": call["conv"]})
    if conv:
        caller = await M.db.users.find_one({"_id": call["caller"]})
        try:
            await M.post_message(conv, caller or {"_id": call["caller"]}, text)
        except Exception:
            pass


async def _settle(call):
    """Lazy housekeeping: ringing too long becomes missed, running too long is ended."""
    t = now()
    if call["status"] == "ringing" and (t - _aware(call["created"])).total_seconds() > RING_SECONDS:
        r = await M.db.calls.update_one({"_id": call["_id"], "status": "ringing"}, {"$set": {"status": "missed", "ended": t}})
        if r.modified_count:
            call["status"] = "missed"
            await _log(call, f"Missed {_label(call['kind']).lower()}")
            await M.notify(call["callee"], f"Missed {_label(call['kind']).lower()} from {call['caller_name']}", f"/messages/{call['conv']}")
    elif call["status"] == "active" and (t - _aware(call["answered"])).total_seconds() > MAX_CALL_MINUTES * 60:
        await _finish(call, "ended")
    return call


async def _finish(call, status):
    t = now()
    r = await M.db.calls.update_one({"_id": call["_id"], "status": {"$in": ["ringing", "active"]}}, {"$set": {"status": status, "ended": t}})
    if not r.modified_count:
        return False
    was_active = call["status"] == "active"
    call["status"] = status
    if status == "ended" and was_active:
        secs = int((t - _aware(call["answered"])).total_seconds())
        await _log(call, f"{_label(call['kind'])} · {secs // 60}:{secs % 60:02d}")
    elif status == "cancelled":
        await _log(call, f"Missed {_label(call['kind']).lower()}")
    elif status == "declined":
        await _log(call, f"{_label(call['kind'])} declined")
    return True


async def _mine(callid, user):
    call = await M.db.calls.find_one({"_id": M.oid(callid), "$or": [{"caller": user["_id"]}, {"callee": user["_id"]}]})
    if not call:
        raise HTTPException(404, "Call not found")
    return await _settle(call)


@router.get("/calls/config")
async def config(user=Depends(M.current_user)):
    servers = [{"urls": ["stun:stun.l.google.com:19302", "stun:stun1.l.google.com:19302"]}]
    urls = [u.strip() for u in os.environ.get("TURN_URLS", "").split(",") if u.strip()]
    if urls and os.environ.get("TURN_USERNAME") and os.environ.get("TURN_CREDENTIAL"):
        servers.append({"urls": urls, "username": os.environ["TURN_USERNAME"], "credential": os.environ["TURN_CREDENTIAL"]})
    return {"ice_servers": servers, "relay": len(servers) > 1}


@router.post("/conversations/{cid}/call", dependencies=[M.limit("call", 60, 3600)])
async def start(cid: str, data: CallIn, user=Depends(M.current_user)):
    conv = await M.my_conversation(cid, user)
    if conv.get("blocked_by"):
        raise HTTPException(403, "You cannot call this person")
    other = next(m for m in conv["members"] if m != user["_id"])
    if not await M.db.users.find_one({"_id": other}, {"_id": 1}):
        raise HTTPException(404, "This person no longer has an account")
    cut = now() - timedelta(seconds=RING_SECONDS)
    busy = {"status": {"$in": ["ringing", "active"]}}
    for old in [c async for c in M.db.calls.find({**busy, "$or": [{"caller": {"$in": [user["_id"], other]}}, {"callee": {"$in": [user["_id"], other]}}]})]:
        await _settle(old)
    if await M.db.calls.find_one({**busy, "$or": [{"caller": user["_id"]}, {"callee": user["_id"]}]}):
        raise HTTPException(409, "You are already in a call")
    if await M.db.calls.find_one({**busy, "$or": [{"caller": other}, {"callee": other}]}):
        raise HTTPException(409, "This person is busy on another call")
    me = M.display_name(user)
    doc = {"conv": conv["_id"], "caller": user["_id"], "callee": other, "caller_name": me, "kind": data.kind, "status": "ringing",
           "created": now(), "offer": data.sdp, "answer": None, "ice_caller": [], "ice_callee": []}
    res = await M.db.calls.insert_one(doc)
    await M.notify(other, f"Incoming {_label(data.kind).lower()} from {me}", f"/messages/{cid}")
    return {"id": str(res.inserted_id)}


@router.get("/calls/incoming")
async def incoming(user=Depends(M.current_user)):
    """The call that is ringing for me right now, if any."""
    cut = now() - timedelta(seconds=RING_SECONDS)
    async for c in M.db.calls.find({"callee": user["_id"], "status": "ringing"}).sort("_id", -1).limit(3):
        c = await _settle(c)
        if c["status"] == "ringing":
            return {"call": {"id": str(c["_id"]), "conv": str(c["conv"]), "kind": c["kind"], "from": c["caller_name"]}}
    return {"call": None}


@router.get("/calls/{callid}")
async def state(callid: str, ice: int = Query(0, ge=0, le=1000), user=Depends(M.current_user)):
    c = await _mine(callid, user)
    caller = c["caller"] == user["_id"]
    theirs = c["ice_callee" if caller else "ice_caller"]
    return {"status": c["status"], "kind": c["kind"], "caller": caller, "conv": str(c["conv"]),
            "offer": None if caller else c["offer"], "answer": c["answer"] if caller else None,
            "ice": theirs[ice:], "ice_next": len(theirs)}


@router.post("/calls/{callid}/answer")
async def answer(callid: str, data: Sdp, user=Depends(M.current_user)):
    c = await _mine(callid, user)
    if c["callee"] != user["_id"]:
        raise HTTPException(403, "Only the person being called can answer")
    r = await M.db.calls.update_one({"_id": c["_id"], "status": "ringing"}, {"$set": {"status": "active", "answer": data.sdp, "answered": now()}})
    if not r.modified_count:
        raise HTTPException(409, "This call is no longer ringing")
    return {"ok": True}


@router.post("/calls/{callid}/ice", dependencies=[M.limit("callice", 600, 3600)])
async def add_ice(callid: str, data: IceIn, user=Depends(M.current_user)):
    c = await _mine(callid, user)
    if c["status"] not in ("ringing", "active"):
        raise HTTPException(409, "This call has ended")
    side = "ice_caller" if c["caller"] == user["_id"] else "ice_callee"
    if len(c[side]) >= MAX_ICE:
        raise HTTPException(429, "Too many network candidates")
    await M.db.calls.update_one({"_id": c["_id"]}, {"$push": {side: data.candidate}})
    return {"ok": True}


@router.post("/calls/{callid}/decline")
async def decline(callid: str, user=Depends(M.current_user)):
    c = await _mine(callid, user)
    if c["callee"] != user["_id"]:
        raise HTTPException(403, "Only the person being called can decline")
    await _finish(c, "declined")
    return {"ok": True}


@router.post("/calls/{callid}/end")
async def end(callid: str, user=Depends(M.current_user)):
    """Either side hangs up. The caller hanging up while it still rings cancels the call."""
    c = await _mine(callid, user)
    if c["status"] == "ringing":
        if c["caller"] != user["_id"]:
            raise HTTPException(409, "Use decline to turn down a call")
        await _finish(c, "cancelled")
    else:
        await _finish(c, "ended")
    return {"ok": True}


@router.get("/conversations/{cid}/calls")
async def history(cid: str, user=Depends(M.current_user)):
    conv = await M.my_conversation(cid, user)
    out = []
    async for c in M.db.calls.find({"conv": conv["_id"]}).sort("_id", -1).limit(20):
        c = await _settle(c)
        out.append({"id": str(c["_id"]), "kind": c["kind"], "status": c["status"], "mine": c["caller"] == user["_id"], "created": c["created"].isoformat()})
    return out
