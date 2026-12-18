# Officials: phone, tablet and desktop apps

The Android and iOS apps are shells that open your live Officials website, the same way CARSTRIMS does. When you update the website, every app updates with it. The shells add fingerprint/face unlock, push alerts and the camera.

## What was and was not tested
Tested here (on a computer, with a simulated phone bridge): the unlock screen (turn on, locked on launch, wrong fingerprint stays locked, unlock, "Log out instead"), push registration sending the token to the server, the server sending to Firebase (with a fake Firebase), the website build, Capacitor sync, and the install files for tablets and desktops.

**Not tested** (needs real devices and your accounts): building in Android Studio or Xcode, a real fingerprint or Face ID prompt, real push alerts arriving, the Windows installer, and App Store / Play Store review.

## 1. Your website address
Build and deploy the frontend and backend first. Then, in PowerShell inside `frontend`. Capacitor 9 needs Node 24 or newer:

```
$env:OFFICIALS_URL="https://your-real-site.com"
npm install
npx cap sync
```

## 2. Android
1. Create a NEW Firebase project for Officials (do not use CARSTRIMS').
2. Add an Android app with id `com.uasetechstudio.officials`, download `google-services.json`, put it in `frontend/android/app/`.
3. `npx cap open android`, build and run in Android Studio.

## 3. iOS (needs a Mac and Xcode)
1. `npx cap open ios`. Set your team under Signing.
2. Add the capabilities **Push Notifications** and **Background Modes > Remote notifications**.
3. Upload an APNs key to the same Firebase project. Push on iPhone additionally needs the Firebase iOS SDK added to the app and the APNs token passed to it (`Messaging.messaging().apnsToken = deviceToken` in `AppDelegate.swift`). Until that is done, iPhones simply get no push alerts; everything else works, and the server skips raw APNs tokens on purpose.
4. The camera, microphone (for calls), photo, location and Face ID reasons are already written in `Info.plist`. Apple rejected CARSTRIMS over missing location text, so keep them.

The Android app already asks for the microphone and camera for calls (`RECORD_AUDIO` is in the manifest).

## 4. Push alerts on the server
In Firebase: Project settings > Service accounts > generate a key. Paste the whole JSON on one line into `FIREBASE_SERVICE_ACCOUNT_JSON` in the backend environment (see `backend/.env.example`). Leave it empty and push stays off, nothing breaks.

## 5. Tablets, iPads, desktop browsers
Officials is installable: Chrome/Edge show an install button, and on iPad use Share > Add to Home Screen. It only needs the live site; offline shows a "you are offline" page.

## 6. Windows desktop app
See `desktop/README.md`.

## Known gaps
- Voice search uses the browser's speech feature, which works in Chrome and Android Chrome but not inside the phone shells. A native speech plugin is the fix.
- Unlock protects opening the app on the phone. It is not a separate login: the sign-in still uses email and password.
- Fingerprint or face sign-in on the website itself (passkeys) is not built.
- Add rate limiting on login before launch.
