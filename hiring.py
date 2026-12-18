"""Hiring for people and businesses that are not a company: post a job, see who applied, choose someone.
Companies keep their own flow (/companies/{id}/jobs); both end in the same job list and the same applicant tools."""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field

import main as M

router = APIRouter()
MAX_OPEN = 10


class PersonJobIn(M.JobIn):
    business: str | None = Field(None, max_length=40)


@router.post("/me/jobs", dependencies=[M.limit("postjob", 20, 3600)])
async def post_my_job(data: PersonJobIn, user=Depends(M.current_user)):
    M.require_verified(user)
    if await M.db.jobs.count_documents({"owner": user["_id"], "status": "open"}) >= MAX_OPEN:
        raise HTTPException(409, f"You can have up to {MAX_OPEN} open jobs. Close one first.")
    name, verified, page = M.display_name(user), bool(user.get("verified")), f"/u/{user['username']}"
    if data.business:
        b = await M.db.businesses.find_one({"slug": data.business, "owner": user["_id"]})
        if not b:
            raise HTTPException(404, "That business page is not yours")
        name, verified, page = b["name"], bool(b.get("verified")), f"/b/{b['slug']}"
    doc = data.model_dump(exclude={"business"})
    r = await M.db.jobs.insert_one({**doc, "company": None, "owner": user["_id"], "company_name": name, "company_verified": verified,
                                    "page": page, "status": "open", "created": datetime.now(timezone.utc)})
    return {"id": str(r.inserted_id)}


@router.get("/me/jobs")
async def my_jobs(user=Depends(M.current_user)):
    out = []
    async for j in M.db.jobs.find({"owner": user["_id"]}).sort("_id", -1).limit(50):
        out.append({**M.job_out(j), "applicants": await M.db.applications.count_documents({"job": j["_id"]}),
                    "new": await M.db.applications.count_documents({"job": j["_id"], "status": "new"})})
    return out
