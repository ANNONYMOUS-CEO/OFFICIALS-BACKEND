"""Pictures for the feed cards of shops, services and companies: a cover, a round logo, and slides (gallery) to tap through."""
from fastapi import APIRouter, HTTPException, Query

import main as M
from docs import _serve

router = APIRouter()


def biz_cover(d):
    """(path, True) for the first shop item that has a picture, else the logo."""
    for n, it in enumerate(d.get("items") or []):
        if it.get("photo"):
            return (it["photo"] if str(it["photo"]).startswith("https://") else f"/img/bi/{d['slug']}/{n}?w=900"), True
    return (M.feed_image(d.get("logo"), f"/img/b/{d['slug']}", 900) if d.get("logo") else None), bool(d.get("logo"))


def company_images(c):
    """(cover path, logo path) for a company with a public page: its cover, else a picture of a finished project, else the logo."""
    p = c.get("profile") or {}
    slug = p.get("slug")
    proj = next((n for n, pr in enumerate(p.get("projects") or []) if pr.get("photo")), None)
    cover = (f"/img/c/{slug}/cover?w=900" if p.get("cover") else None) or (f"/img/cp/{slug}/{proj}?w=900" if proj is not None else None) \
        or (f"/img/c/{slug}/logo?w=900" if p.get("logo") else None)
    return cover, (f"/img/c/{slug}/logo?w=160" if p.get("logo") else None)


async def seller_pictures(listings):
    """For listings with no photo of their own: {listing id: path} to the seller's best work picture
    (a piece of their portfolio, or a picture of something their shop sells)."""
    need = [d for d in listings if not d.get("photos")]
    if not need:
        return {}
    owners = {d["owner"] for d in need if not d.get("business")}
    slugs = {d["business"] for d in need if d.get("business")}
    pf = {}
    if owners:
        async for p in M.db.portfolio.find({"user": {"$in": list(owners)}, "public": True}).sort("created", -1):
            if p.get("images") and p["user"] not in pf:
                pf[p["user"]] = f"/img/pf/{p['_id']}/0?w=900"
    shops = {}
    if slugs:
        async for b in M.db.businesses.find({"slug": {"$in": list(slugs)}}, {"slug": 1, "items": 1}):
            for n, it in enumerate(b.get("items") or []):
                if it.get("photo"):
                    shops[b["slug"]] = it["photo"] if str(it["photo"]).startswith("https://") else f"/img/bi/{b['slug']}/{n}?w=900"
                    break
    return {str(d["_id"]): (shops.get(d.get("business")) if d.get("business") else pf.get(d["owner"])) for d in need}


@router.get("/img/bi/{slug}/{n}")
async def shop_item_image(slug: str, n: int, w: int = Query(0, ge=0, le=1600)):
    d = await M.db.businesses.find_one({"slug": slug, "hidden": {"$ne": True}}, {"items": 1})
    items = (d or {}).get("items") or []
    return _serve(items[n].get("photo") if 0 <= n < len(items) else None, w)


@router.get("/img/c/{slug}/{which}")
async def company_image(slug: str, which: str, w: int = Query(0, ge=0, le=1600)):
    if which not in ("logo", "cover"):
        raise HTTPException(404, "No image")
    c = await M.db.companies.find_one({"profile.slug": slug.lower(), "profile.public": True}, {"profile": 1})
    return _serve(((c or {}).get("profile") or {}).get(which), w)


@router.get("/b/{slug}/gallery")
async def shop_gallery(slug: str):
    d = await M.db.businesses.find_one({"slug": slug, "hidden": {"$ne": True}}, {"items": 1, "logo": 1, "name": 1})
    if not d:
        raise HTTPException(404, "No such page")
    out = []
    for n, it in enumerate(d.get("items") or []):
        if it.get("photo"):
            out.append({"url": it["photo"] if str(it["photo"]).startswith("https://") else f"/img/bi/{slug}/{n}", "title": it.get("title", "")})
    if d.get("logo"):
        out.append({"url": f"/img/b/{slug}", "title": f"{d.get('name', '')} logo"})
    return {"items": out[:12]}


@router.get("/c/{slug}/gallery")
async def company_gallery(slug: str):
    c = await M.db.companies.find_one({"profile.slug": slug.lower(), "profile.public": True}, {"profile": 1, "name": 1})
    if not c:
        raise HTTPException(404, "Company page not found")
    p = c.get("profile") or {}
    out = []
    if p.get("cover"):
        out.append({"url": f"/img/c/{slug}/cover", "title": "Cover"})
    for n, pr in enumerate(p.get("projects") or []):
        if pr.get("photo"):
            out.append({"url": pr["photo"] if str(pr["photo"]).startswith("https://") else f"/img/cp/{slug}/{n}", "title": pr.get("title", "")})
    if p.get("logo"):
        out.append({"url": f"/img/c/{slug}/logo", "title": f"{c['name']} logo"})
    return {"items": out[:12]}


@router.get("/img/pf/{pid}/{n}")
async def portfolio_image(pid: str, n: int, w: int = Query(0, ge=0, le=1600)):
    p = await M.db.portfolio.find_one({"_id": M.oid(pid), "public": True}, {"images": 1})
    imgs = (p or {}).get("images") or []
    return _serve(imgs[n] if 0 <= n < len(imgs) else None, w)


@router.get("/img/cp/{slug}/{n}")
async def company_project_image(slug: str, n: int, w: int = Query(0, ge=0, le=1600)):
    c = await M.db.companies.find_one({"profile.slug": slug.lower(), "profile.public": True}, {"profile": 1})
    pr = (((c or {}).get("profile") or {}).get("projects") or [])
    return _serve(pr[n].get("photo") if 0 <= n < len(pr) else None, w)
