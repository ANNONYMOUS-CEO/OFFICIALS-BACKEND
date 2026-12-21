# Test users

Every user below has the same password: `Test@12345`

You can sign in with the email below, or just with the username (the part before `.test@example.com`).

They exist only after you run `python seed_test_data.py` (see the top of that file). Run `python seed_test_data.py --remove` to delete them and everything testers did to them. Nothing else in the database is touched.

| Name | Sign in with (email) | What to test with it |
| --- | --- | --- |
| Ada Obi | `adaobi.test@example.com` | CV on. Designer, Abuja. Also sells a design service |
| Ibrahim Musa | `ibrahimdev.test@example.com` | CV on. Software developer, Kano |
| Chioma Eze | `chiomaacc.test@example.com` | CV on. Accountant, Lagos |
| Tunde Bakare | `tundefix.test@example.com` | Plumber who comes to you, Abuja (service listing) |
| Musa Danjuma | `musamech.test@example.com` | Mobile mechanic, Kaduna (service listing) |
| Grace Okon | `graceclinic.test@example.com` | CV on. Therapist, Port Harcourt (walk in or online) |
| Bello Hassan | `bellohr.test@example.com` | Employer. Use this one to open and download CVs |
| Funke Adebayo | `mamafoods.test@example.com` | Business account. Mama Funke Foods (shop, verified badge) |
| Emeka Nwosu | `techhubng.test@example.com` | Business account. TechHub Abuja (shop) |
| Halima Yusuf | `cleanpro.test@example.com` | Business account. CleanPro Services (service page) |
| Segun Alabi | `acmeowner.test@example.com` | Company owner. Acme Works Ltd |
| Officials Admin | `officialsadmin.test@example.com` | **Admin.** Sees reports, hides listings and jobs (needs `ADMIN_EMAILS` to include this email) |
| Naomi Gyang | `chefnaomi.test@example.com` | CV on. Caterer and baker, Jos |
| Monday Akwayi | `hrmonday.test@example.com` | CV on. HR officer and lecturer, Abuja |
| Joy Bako | `teachjoy.test@example.com` | CV on. Early-years teacher, Kaduna |
| Lawal Garba | `driverlawal.test@example.com` | CV on. Professional driver, Abuja |
| Bisi Ogunleye | `tailorbisi.test@example.com` | CV on. Fashion designer and tailor, Ibadan |
| Fatima Bello | `salesfatima.test@example.com` | CV on. Sales executive, Kano |
| Amina Sule | `staffamina.test@example.com` | Staff of Acme Works |
| Peter Okoye | `staffpeter.test@example.com` | Staff of Acme Works |

Test data added: 20 users (all fictional), 3 business pages, 10 listings (4 products, 6 services), 3 open jobs posted by Bello Hassan, 1 company with 2 staff. Email addresses use example.com, so no email is ever sent to a real person.
