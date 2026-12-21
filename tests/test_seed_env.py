import os, sys
os.environ.update(SECRET_KEY="t"*32, MONGODB_URL="mongodb://x", FRONTEND_URL="https://s.example.com", SEED_USE_MOCK="1")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import mongomock
import seed_test_data as S
bad = 0
def ck(n, c):
    global bad
    print(("PASS " if c else "FAIL ") + n); bad += (not c)
db = mongomock.MongoClient()["officials"]
S.connect = lambda: db
os.environ["SEED_TEST_DATA"] = ""
ck("off when variable empty", S.run_from_env() == "off" and db.users.count_documents({}) == 0)
os.environ["SEED_TEST_DATA"] = "1"
r = S.run_from_env(); ck("adds once", r.startswith("test data added") and db.users.count_documents({"seed": S.TAG}) == 20)
ck("second start does not duplicate or fail", S.run_from_env().startswith("test data already present") and db.users.count_documents({}) == 20)
ph = db.users.find_one({"username": "chefnaomi"})["photo"]
ck("people have real photo links, not generated pictures", ph.startswith("https://randomuser.me/") and all(str(x["photo"]).startswith("https://") for x in db.users.find({"seed": S.TAG}))
   and all(p.startswith("https://") for l in db.listings.find({"seed": S.TAG}) for p in l["photos"]))
ck("CV users have a CV picture, some a certificate", db.user_docs.count_documents({"kind": "cv"}) >= 5 and db.user_docs.count_documents({"kind": "certificate"}) >= 2)
db.user_docs.delete_many({}); db.companies.delete_many({"name": "Greenfield Agro Ltd"}); S.run_from_env(); ck("public test companies with logo and cover are there, owners are real users", db.companies.count_documents({"profile.public": True}) == 3 and all(db.users.count_documents({"_id": c["owner"]}) == 1 for c in db.companies.find({})) and all(c["profile"]["logo"] and c["profile"]["cover"] for c in db.companies.find({}))); ck("shops have item pictures", db.businesses.find_one({"slug": "techhub-abuja"})["items"][0]["photo"] is not None); ck("restart brings missing pictures back without duplicates", db.user_docs.count_documents({"kind": "cv"}) >= 5)
db.users.update_one({"username": "chefnaomi"}, {"$set": {"photo": "old", "likes": 9}}); S.run_from_env()
ck("restart refreshes pictures but keeps likes", db.users.find_one({"username": "chefnaomi"})["photo"] == ph and db.users.find_one({"username": "chefnaomi"})["likes"] == 9)
db.users.insert_one({"_id": "real", "email": "real@x.co", "username": "real"})
os.environ["SEED_TEST_DATA"] = "remove"
r = S.run_from_env(); ck("remove deletes only test data", r.startswith("test data removed") and db.users.count_documents({}) == 1 and db.user_docs.count_documents({}) == 0 and db.users.find_one({"_id": "real"}))
def boom(): raise RuntimeError("db down")
S.connect = boom; os.environ["SEED_TEST_DATA"] = "1"
ck("a failure is reported, never raised", S.run_from_env().startswith("test data step skipped"))
sys.exit(1 if bad else 0)
