# Real-device test checklist (do this before any store submission)

Tick each line on a real phone. Write down anything odd with a screenshot. Test on at least: one cheap Android phone, one recent Android, one iPhone (or iPad), Windows desktop, and a tablet.

## Everyone
- [ ] Register, verify email, log in, log out, forgot password email arrives.
- [ ] Switch account: Personal, Business, Company, Staff, Member, Partner. Set a PIN on a business, lock and unlock it.
- [ ] Upload a profile photo from the camera and from the gallery. Photo appears after reload.
- [ ] Feed loads, Find with "Near me" asks for location and works.

## Studio (the editor)
- [ ] Open a template, add text, move and resize with fingers, undo, export PNG and PDF. Is it smooth on the cheap Android?
- [ ] Bulk ID cards: 10 people, PDF opens, QR code on a card scans with a normal phone camera and shows "Valid".
- [ ] Print one ID card on paper. Colours and text readable? Size right?

## Company
- [ ] Create a company, invite a staff by username, staff accepts and sees the staff space.
- [ ] Company profile PDF pack opens and prints. Upload a real CAC certificate (PDF and photo).
- [ ] Hub: post a memo, staff reads it, read count goes up. Channel chat between two phones.
- [ ] Invite a member and a partner; each accepts and sees only what was shared.

## Calls (two devices on DIFFERENT networks, for example one on Wi-Fi and one on mobile data)
- [ ] Voice call connects and both hear each other. Repeat for video.
- [ ] Mute, camera off, hang up from each side.
- [ ] Call a phone with the app closed: does a push alert arrive (needs Firebase and the server key)?
- [ ] If a call stays on "Connecting" on mobile data, you need the TURN relay (see ROADMAP).

## Native extras
- [ ] Fingerprint/Face unlock on launch, wrong finger stays locked.
- [ ] Push alert arrives for a new message and a job application, tapping it opens the right page.
- [ ] Rotate the phone, open on a tablet, install on the desktop from Chrome or Edge.
- [ ] Windows installer (`desktop/`): installs, opens, shows offline page when internet is off.
