# Dynamic checks: running the app and watching its traffic

Static reads say what code exists. A dynamic check shows what actually fires: which SDK served, which URLs a tap opens,
whether a click link is fetched without a tap. **Only with the requester's explicit OK for this run**: the app is installed
and run, and it talks to real ad servers.

## Contents
1. Before you start
2. iOS app on an Apple-silicon Mac + mitmproxy (easiest, used in practice)
3. Android emulator + mitmproxy
4. Own host app (reproducing a mechanism)
5. Reading the capture

## 1. Before you start
- **Real ads, real money.** Every impression and click is billed to a real advertiser and counted by real exchanges. Keep
  sessions short, tap an ad only when the question needs a tap, and log every deliberate tap with its UTC time so it can be
  told apart from automatic requests.
- Capture files hold device IDs, IPs and ad IDs: write them under a gitignored `data/proxy/` and share only aggregates.
- Undo the setup afterwards (CA trust, network extension, proxy settings). Write the cleanup state into the note.

## 2. iOS app on an Apple-silicon Mac + mitmproxy
iPhone/iPad apps that allow it install from the Mac App Store and run natively; the bundle lands in
`/Applications/<X>.app/Wrapper/<X>.app` (also the input for `ios_app_frameworks.sh`).
1. `brew install mitmproxy`; run `mitmdump` once to create `~/.mitmproxy/mitmproxy-ca-cert.pem`.
2. Trust the CA for this session: `sudo security add-trusted-cert -d -p ssl -r trustRoot -k /Library/Keychains/System.keychain ~/.mitmproxy/mitmproxy-ca-cert.pem`.
3. Capture only the app's process (local capture mode; macOS asks to enable the Mitmproxy Redirector network extension):
   `CAPTURE_OUT=data/proxy/<app>_<date>/capture.jsonl mitmdump --mode 'local:<process name>' -s <skill>/scripts/proxy_capture_addon.py -w data/proxy/<app>_<date>/raw.flows`
   The process name is the executable inside the wrapper bundle (`CFBundleExecutable`).
4. Play normally; note the UTC time of every deliberate tap and every ad close.
5. Stop with Ctrl-C. Cleanup: `sudo security remove-trusted-cert -d ~/.mitmproxy/mitmproxy-ca-cert.pem`, switch the
   Redirector extension off in System Settings > General > Login Items & Extensions > Network Extensions.
Limits seen in practice: SDKs that pin certificates refuse the proxy (Facebook, `sts.applovin.com`, Moloco metrics; logged as
`tls_fail`); anything opened outside the app process (App Store sheet, Safari) is not captured.

## 3. Android emulator + mitmproxy
1. Install Android Studio's command-line tools; create an AVD on a **Google APIs** arm64 image (not "Google Play": Play images
   cannot be rooted). API 33 (Android 13) is the simplest: from API 34 the system CA store lives in an APEX module and needs a
   tmpfs bind-mount trick to change.
2. Start it writable and route it through the proxy: `emulator -avd <name> -writable-system -http-proxy 127.0.0.1:8080`.
3. Install the mitmproxy CA as a system CA (apps targeting API 24+ ignore user CAs):
   `hash=$(openssl x509 -subject_hash_old -in ~/.mitmproxy/mitmproxy-ca-cert.pem -noout)`;
   `cp ~/.mitmproxy/mitmproxy-ca-cert.pem $hash.0`; `adb root && adb remount && adb push $hash.0 /system/etc/security/cacerts/ && adb reboot`.
4. Install the app from the downloaded bundle: unzip the XAPK and `adb install-multiple *.apk` (or `adb install app.apk`).
   `android_decompile.sh` deletes the APK after decompiling; re-download it with `apkeep -a <pkg> -d apk-pure <dir>`.
5. `mitmdump --listen-port 8080 -s <skill>/scripts/proxy_capture_addon.py -w data/proxy/<app>_<date>/raw.flows`; play; tap with
   `adb shell input tap <x> <y>` when the tap time must be exact.
Limits: the same pinning failures; Play-services-dependent ad SDKs (AdMob) need the Google APIs image at minimum.
**An emulator never gets real DSP demand**: MAX marks the auction `is_testing: true` (AppLovin test creative), Meta serves
"Test Ad", Unity uses its /test/ auction, Amazon APS returns `{"ads":{}}`. Use it for app flow, ad gating, layout and SDK
traffic shape only; for real creatives use a real phone (scrcpy to record) or the iOS build on an Apple-silicon Mac. Never
spoof device identity to get paid ads (that is invalid-traffic evasion). Taps on test ads are unbilled. Also: `adb root`
restarts adbd and kills running `screenrecord`/`logcat`; do it before recording. Studio wrappers often gate ads behind
progress (e.g. N wins): check the wrapper for a debug "force ads" pref before grinding the game.

## 4. Own host app (reproducing a mechanism)
To show that a mechanism *can* happen (e.g. "a landing page opened over the ad leaves the ad's page visible"), build a
minimal Android host app with a WebView set up the way the decompiled SDK sets it up (same `loadDataWithBaseURL` base,
focusability, teardown order), load the real creative markup, and drive it with real `adb input tap`. This proves a
mechanism, not which SDK uses it in the wild; say so in the write-up. A no-Gradle build needs only `aapt2`, `javac`, `d8`
and `apksigner` from the Android SDK build-tools; keep one debug keystore so `adb install -r` keeps working.

## 5. Reading the capture
`capture.jsonl` has one JSON line per request (`t` UTC epoch, method, url, status, redirect `location`, content type, bytes,
user agent, referer, `sec_fetch`, `x_requested_with`). Useful cuts:
- requests per host around each logged tap (+-5 s) vs with no tap nearby (automatic "clicks", pre-loads);
- user agent split: WebView UA vs the app's own HTTP client (CFNetwork / okhttp) tells you whether the creative or the SDK fired a pixel;
- Referer: the page origin the creative ran under (`http://localhost/`, the SDK's base URL);
- `tls_fail` hosts: what you could not see.
- the ad experience as a user lives it: time from first launch to first ad per format, gaps between ads (compare with the cooldowns
  read in code), what triggered each ad, how long until a close control appeared, and what each control actually did;
- remote-config and A/B responses (the live values behind the keys found in the Experience signals sheet), when not encrypted.
State the session window in UTC, the number of ads seen, and that one session shows direction, not rates.
