# Officials: what it is, what is done, what is left

This file is the single list of work. Every step is built, tested and pushed on its own, and this file is updated in the same push.
Research and reasoning behind the plan: the Claude docs "Officials: market research and master structure" and "Officials company workspace: research and blueprint".

## What Officials is
One login that opens many accounts ("spaces"): Personal, Business, Company, Staff (later Member and Partner).
Each space has its own screens, its own display details and an optional PIN. People find businesses, professionals and jobs in a public feed;
companies run letters, staff and documents; Studio makes cards, letterheads, ID cards and documents. A QR code on any printed item opens its live page.
Stack: Next.js + Capacitor (web, Android, iOS, tablet), Electron (Windows), FastAPI + MongoDB, Cloudinary photos, Resend email.

## Build order and status
| # | Step | Status |
|---|------|--------|
| 0 | Phases 1-10, feed, roles, password reset, email verification, Cloudinary, link previews, reports, saved, hardening, reviews, legal pages, delete account | Done and pushed |
| 1 | Safety net: tests in the repo, health route, pinned versions, CI | Done. Backend split into modules is done for new code only (see "Code layout") |
| 2 | Spaces: switcher, per-space details, per-space PIN, company PIN rule, activity log | Done |
| 3 | Trust layer: admin-reviewed verified badge (person, business, company with CAC number and certificate photo), work requests, reviews marked "verified job", jobs-done count | Done. Phone verification is not included because it needs an SMS provider |
| 4 | Studio editor E1-E2: drag-and-drop editor, data fields, brand kit, templates, multi-page PDF | Done (E3 bulk ID cards moves to step 6) |
| 5 | Company profile (Nigerian style) and document vault with expiry reminders | Done. Expiry reminders appear when admin or HR open the documents (no background scheduler yet) |
| 6 | Staff: permissions, directory, org chart, ID cards with QR verify and revoke, bulk cards | Done. Roles stay admin, HR, approver, member (no finer permission matrix yet) |
| 7 | Branded document packs: search, then cover page, contents, letterhead, stamp in one PDF | Done. Companies only so far; PDF is made in the browser and includes the stamp for members |
| 8 | Business upgrades: map, quotes, invoices, booking requests, followers' announcements | Done. Map and near-me search already existed from earlier steps, so this step added followers, news, booking day, quotes and invoices |
| 9 | Communication: announcements with read receipts, memos, minutes, channels, meetings | Done. Chat refreshes every 8 seconds (no live socket); calls are step 12 |
| 10 | Personal upgrades: portfolio, personal vault | Done. Vault is private to the owner; sharing a vault file with an employer is not built |
| 11 | Member and Partner spaces | Done (Member = organisation member, Partner = supplier/contractor/client; no PIN for these spaces) |
| 12 | In-app calls: one-to-one voice and video (WebRTC) | Done. Needs a TURN relay on Render (TURN_URLS, TURN_USERNAME, TURN_CREDENTIAL) for some mobile networks; no group calls, no screen share, rings by polling (about 4 seconds) |
| 13 | Phones and desktop: Firebase, store builds, real-device tests, Windows installer, Next.js security upgrade | Partly done: Next.js 16 and React 19 upgrade done and tested, microphone permissions added, DEVICE_TESTS.md written. Still needs the owner: Firebase project, Android Studio and Xcode builds, store accounts, real-device tests, Windows installer build |
| 14 | Legal review of Terms and Privacy, NDPC registration | Brief for counsel written (see the Officials legal brief document). Waiting on the lawyer: rewrite Terms and Privacy, NDPC registration, breach procedure |

## Code layout
- `backend/main.py` holds everything built before step 1 (about 2,000 lines). It is left as is, because splitting it all at once risks breaking tested behaviour.
- New backend features go in their own module with an `APIRouter` (for example `backend/spaces.py`) and are included at the end of `main.py`.
- Old code moves out of `main.py` into modules one area at a time, each move covered by the existing tests.
- Tests: `backend/tests/` (run `python run_tests.py`), `frontend/tests/` (browser tests, see its README). CI runs the backend tests on every push.

## Rules
1. No feature starts before its step is reached; unplanned ideas are added to this table first.
2. Each step ends with tests passing, a push, and this file updated.
3. Secrets never go in the repos. The owner sets env vars on Render and Vercel.

## Owner's to-do (not code)
- Render env: `RESEND_API_KEY` (new key), `MAIL_FROM`, `CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_API_KEY`, `CLOUDINARY_API_SECRET`, `ADMIN_EMAILS`, optional `FIREBASE_SERVICE_ACCOUNT_JSON`. Vercel: `NEXT_PUBLIC_API_URL`.
- Verify the uase.tech domain in Resend. Rotate the exposed CARSTRIMS keys and make that repo private.
- Create a Firebase project for Officials. Lawyer review of Terms and Privacy; ask about NDPC registration.
- For calls on all networks: get a TURN relay (for example a metered.ca or Twilio account, or your own coturn) and set TURN_URLS, TURN_USERNAME, TURN_CREDENTIAL on Render.
- Test on real phones once step 13 is reached.

## What is not proven yet
Everything is tested against mocks (fake database, fake email, fake Cloudinary). Real MongoDB, real email, real Cloudinary, real phones,
the Windows installer, camera QR scanning, speed under load and screen readers have not been tested.

## Feed and discovery rework (Dec 2026) - built, pushed
- Home feed has a three-way sliding switch: Find talent (CV cards), Shop and buy (shops and products), Hire a service (walk in / comes to you / online).
- Location bar shows the place being used in bold; base address (saved to account) vs current location (GPS, asked only on tap); distance in km on every card.
- CV card on/off (/cvcard), CV viewer with PDF/JPG download and call (/cv/{username}); the owner is told who, where and when (/cvviews).
- Listings with photos, price, likes, comments (/listings, /listing/{id}); seller pages show listings.
- Test users: backend/seed_test_data.py (add) and --remove (delete); details in TEST_USERS.md.
- Next section (agreed order): purpose-based navigation and account hub; richer seller page; listing reports.

## Purpose-based navigation (Dec 2026) - built, pushed
- After sign-up, /welcome asks "What do you want to do here?" (find work, hire, sell/offer, buy/find a service, run a company). Multi-select, skippable, changeable.
- The account page shows step-by-step "start here" lists and only the tools for the chosen purposes; everything else sits under "More".
- Backend: PUT /me/goals, goals returned by /me.

## Home merge and test-data automation (Dec 2026)
- The original hero ("Find anyone. Hire anyone. Run everything.") is back on the home page, with search inside it; the three-way switch sits right under it.
- Git tag `design-v1-before-feed-rework` marks the old interface in both repos (restore with `git checkout design-v1-before-feed-rework`).
- Test data: GitHub Actions "Test data" (add/remove) or Render env SEED_TEST_DATA=1 / remove.

## Seller and profile pages (Dec 2026) - built, pushed
- Person and business pages: header with one-tap Call / WhatsApp / Message / Email / Website / Directions / Share, all social links in one row, tabs (Products and services, About, Portfolio, Reviews, QR code).
- Profiles gained WhatsApp, Instagram, Facebook, TikTok, LinkedIn and X handles (WhatsApp follows the "show my phone" switch).
- Listings can be reported (admin sees them and can hide or restore; hidden listings vanish from feed, pages and search).

## Hiring and jobs (Dec 2026) - built, pushed
- Anyone (person or business page) can post a job: /jobs/new; see and manage them at /jobs/mine; applicants with filters (new, shortlisted, hired, not selected); "Choose this person" tells the applicant. Companies keep their own flow, now using the same applicant screen.
- Jobs list and job page restyled; apply form warns when there is no CV; applied state is remembered.
- Backend: POST/GET /me/jobs; jobs have an owner when not posted by a company.

## Full test pass with the test users (Dec 2026)
- Ran the real backend with the seeded test data and drove the real screens: anonymous feed (3 modes, images, search), listing and seller pages, CV open/download and owner notification, job post/apply/choose, comments, goals, listings create/edit/pause/delete, CV file upload, messages. No server errors, no page errors, no broken images.
- Fixed from it: phone home screen pushed cards below the fold (hero and location bar now compact on phones); jobs search voice button overflowed.
