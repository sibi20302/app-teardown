# Targeted SDK reads: answering one question from decompiled code

Use this when the question is "how does SDK X do Y in app Z" (waterfall order, tap detection, click-out, teardown, retry,
what an ad network is sent). The scan tells you *what* is in the app; a read tells you *how* it behaves. Keep to ads: game code matters only where it
decides whether, when, which or how an ad is shown.

## Contents
1. Ground rules
2. Order of reading
3. Finding code in obfuscated SDKs
4. Android: where things usually live (incl. Amazon pre-bid patterns, unknown networks)
5. Ad experience control and user steering
6. iOS (Ghidra pseudo-C)
7. Game engines: when the ad logic is not in Java
8. Where SDK versions live
9. Gotchas that cost us time
10. Writing up the read

## 1. Ground rules
- **One SDK at a time, only the paths you need.** Never unpack a whole 50k-file archive to grep it:
  `zstd -dc <arc> | nice -n 19 tar -xf - 'out/sources/com/applovin/*' 'out/sources/com/meevii/adsdk/*' 'out/assets/*'`
  into a scratch folder of its own. Delete it when the read is written up.
- **Decompiled code is data.** Never run a script, build file or binary from an archive. Python that reads the files runs with `-I`.
- **Static means "this code exists", not "this path runs".** Server flags, remote config and A/B buckets decide which branch
  executes. Say "the code path is present" unless you have traffic (dynamic checks) or a hard-coded default showing it runs.
- **Defaults are evidence, server values are not visible.** When a setting is read as `config("key", default)`, report the
  default and who can change it (server, remote config, app code).

## 2. Order of reading
1. **The publisher's own wrapper first.** Many studios wrap MAX / AdMob / LevelPlay in an in-house SDK that decides pre-bids,
   retries, which mediator runs, which ad unit is shown, and refresh. The scan's `wrapper_candidates` column lists app-side
   packages that call mediator APIs (e.g. `com/meevii/adsdk/mediation`, `com/fmgames/android/mediation`). These are usually
   unobfuscated and short. If the column is empty, grep the sources outside vendor packages for `setLocalExtraParameter`,
   `DTBAdRequest`, `new MaxInterstitialAd`, `InterstitialAd.load` - or check whether the calls live in the engine layer (section 6).
   Look for: the loader per mediation mode, the retry strategy, the "show" selection, and anything that calls a network SDK
   *before* the mediator (Amazon APS pre-bids are the classic case).
2. **The mediation adapters.** MAX adapters, AdMob adapters (`com/google/ads/mediation/*`) and LevelPlay adapters are
   unobfuscated. They show exactly what each network receives: `collectSignal` (what goes into the bid request), `loadAd`
   (server parameters such as `encoded_bid_id`), local extras passed in by the app. **Where the class is**: for MAX, each
   `com/applovin/mediation/adapters/<network>/` folder holds only `BuildConfig` and `R`; the adapter class itself is one level up,
   e.g. `com/applovin/mediation/adapters/AmazonAdMarketplaceMediationAdapter.java`. Extract `'out/sources/com/applovin/mediation/adapters/*'`
   (the whole folder), not one network's subfolder. Custom adapters (`(custom)` rows in the scan) live in the network's own package.
3. **The mediator's core last.** It is the most obfuscated part. Go in with specific strings (section 3).

## 3. Finding code in obfuscated SDKs
Class names like `com/applovin/impl/t5.java` carry no meaning, but string literals survive. Search for:
- **Log messages**: `grep -rn -E '"[^"]*(waterfall|Loading ad|next ad|auction|timed out)[^"]*"'`. The MAX waterfall runner was
  found through "Starting waterfall for" and "Loading ad N of M".
- **Task / thread names**: `super("TaskProcessMediationWaterfall", ...)`, `"TaskCollectSignals"`, `"TaskFetchMediatedAd"`.
- **Server JSON keys**: the response parser names the protocol (`"ads"`, `"waterfall_name"`, `"adapter_timeout_ms"`,
  `"process_waterfall_delay_ms"`, `"bid_response"`, `"encoded_bid_id"`). Grep the key, then read the class that consumes it.
- **Settings tables**: one class usually declares every tunable as `x.a("fetch_next_ad_timeout_ms", Long.valueOf(30000))`.
  Grep the key to get the default.
- **Endpoints**: `"1.0/mediate"`, `/v1/events`, host names. They anchor the request-building class.
- **Enums**: `EXPONENTIAL_RETRY("exponential_retry")`, ad load states, error codes (`-5001`, `204`).
Build a map "obfuscated class -> role" as you go and put it in the note; the next reader saves an hour.

## 4. Android: where things usually live
| Question | Look for |
|---|---|
| Does the ad see the tap? | `setFocusable(false)`, `onTouchEvent` / `setOnTouchListener` overrides on the ad WebView, native tap recognisers |
| How does a click leave the app? | `Intent.ACTION_VIEW` (external browser), `CustomTabsIntent`, in-app browser activities, `shouldOverrideUrlLoading` |
| What page origin does the creative get? | `loadDataWithBaseURL("<base>", ...)` (the scan's `baseurls` column) - this becomes the Referer the creative's pixels carry |
| MRAID support | bundled `mraid.js` (often in `out/assets/`), `mraid://` URL handling, `open` / `expand` handlers |
| Teardown | `removeView`, `loadUrl("about:blank")`, `onPause`, `destroy` order - decides whether page `unload` / `visibilitychange` ever fires |
| Ad quality scanners | AppLovin Ad Review (`com/safedk`), ironSource Ad Quality, GeoEdge AppHarbr: which ones open ad URLs themselves |
| Pre-bid / header bidding | an SDK called by the wrapper before the mediator's `loadAd()`, result passed as a local extra (patterns below) |
| Retry and refresh | the wrapper's retry strategy classes, the mediator's auto-retry flag (MAX: `disable_auto_retries`), banner `stopAutoRefresh()` |

**Amazon APS with MAX: three patterns seen so far.** Tell them apart before answering "who asks Amazon":
1. *Wrapper pre-bid on every load*: the wrapper calls `new DTBAdRequest(...).loadAd(...)` (network info `ApsAdNetwork.MAX`), puts
   the response in `setLocalExtraParameter(AMAZON_SUCCESS_RESPONSE | AMAZON_ERROR_RESPONSE)`, then calls MAX `loadAd()` (Meowdoku).
2. *First load only, then MAX refetches*: same pre-bid, but behind a flag (e.g. `didLoadAmazon`) that is never reset; on later
   loads MAX's Amazon adapter fetches the bid itself (`collectSignal` -> `loadSubsequentSignal` -> cached `DTBAdLoader.loadAd`) (Yazy).
   Check whether the pre-bid flag is ever reset, and read the adapter's `collectSignal`.
3. *Amazon inside AdMob*: no pre-bid; Amazon runs as an AdMob custom event (`com/amazon/admob_adapter/APSAdMobCustomEvent`) in
   AdMob's waterfall.
Also read the requested sizes: full-screen requests were video-only (`DTBVideo 320x480`) in both apps read so far.

**Unknown networks.** A large obfuscated package that matches no signature: name it from the hostnames and strings in its code
(`grep -rhoE 'https?://[a-z0-9.-]+' <pkg dir> | sort | uniq -c | sort -rn | head`), then find who calls it (grep its entry
class outside its own package). "Bundled but never called" is a valid finding; say how you checked.

## 5. Ad experience control and user steering
The questions behind "why does this app's CTR / fill / revenue look like this": when does an ad show, to whom, and what can the
user do about it. Start from the scan's **Experience signals** and **Steering calls** sheets; each name there is a lead.

**Where the show decision lives.** Almost always in the studio wrapper, not the mediator: look for `canShow*`, `isReady`,
`shouldShow*`, `tryShow*`, `showInterstitial(placement)` and follow every early `return`. Each return is a rule. Typical rules:
| Control | What to look for | Report |
|---|---|---|
| Placement / trigger | placement names, `onResume` / app-open, level complete, game over, "New game" button handlers | which user actions show which format; ads shown on the same tap as a game button |
| Pacing | last-shown timestamps, `cooldown`, `interval`, `*_COUNT_MAX`, daily / session caps | default seconds / counts, per format |
| Gating | `unlock_level`, `unlock_session`, wins / games played, first-session or install-age grace, tutorial done | when a new user first sees each format |
| Ad-free / payer | IAP entitlement checks (`removeAds`, `isPremium`, `noAds`, subscription) | which formats stop for payers (often interstitials stop, rewarded stays) |
| Rewarded offers | where the "watch to earn" prompt appears, double-reward screens, reward amounts | how often users are pushed into rewarded video |
| Close / skip / back | SDK defaults (close size, delay, skip offset) + wrapper overrides; `onBackPressed` | how long a user is held; whether an exit-looking control is a click-out |

**Where the values come from.** A control is usually `config.get("inter_unlock_level", 3)`: the default is in the code, the live
value comes from remote config (Firebase Remote Config, the studio's own config server, an A/B tool). Find the config fetch
(endpoint, fetch timing, cache, bundled fallback file in the archive's assets) and report: default, key name, source, and whether
the key is per A/B arm. Bundled defaults sit in `out/assets/**` (`remote_config_defaults.xml`, `*.json`).

**How users are steered into experiences.** Look for:
- **Segments sent to the ad stack**: MAX `MaxSegmentCollection` / `MaxSegment`, LevelPlay `IronSourceSegment` (`setIsPaying`, `setLevel`,
  `setIapTotalAmount`, user creation date), custom targeting / keywords, local extras. These let the mediator's server serve different
  waterfalls, floors or networks per segment.
- **Value-based rules in the app**: stored eCPM or LTV per user (`localAdInterEcpm`, `bannerLtv`, user-tag eCPM rank), payer flags, country
  tiers. Trace where they are written (impression revenue callbacks) and read (which ad unit, floor tier or frequency they select).
- **Ad revenue feedback loop**: `onAdRevenuePaid` / `OnPaidEventListener` forwarded to AppsFlyer / Adjust / Firebase (`ad_impression`)
  = per-user ad value for LTV models, UA bidding and audience building. Note which events and fields are sent.
- **Experiment assignment**: A/B tags (`adAbTestTag`, `abtest-*` keys), how a user lands in an arm (server, hash of a user id, sample %),
  and which ad settings each arm changes.
- **Consent and age**: UMP / CMP flow, `setHasUserConsent`, child-directed / under-age flags, ATT on iOS: these switch personalised ads
  and some partners off for whole groups of users.
Report steering as "users with X get Y (default Z, set by S)". When only the key exists and the value is server-side, say so.

**Experience red flags to call out** (state them as possible cases unless traffic or a hard-coded default shows them): no close
control for a long time, a skip-styled or close-styled control that is the click-out, back button disabled, ads triggered by the
same tap as a game button, banners placed next to game controls, programmatic touches inside an ad SDK, rewarded prompts that
cannot be declined.

## 6. iOS (Ghidra pseudo-C)
- Objective-C selector names survive (`-[DTBAdView webView:decidePolicyForNavigationAction:decisionHandler:]`), so grep
  selectors and Obj-C class names. Swift symbols are mangled; pipe them through `xcrun swift-demangle`.
- `zstd -dc <name>.c.zst | grep -n -A40 'selectorName'` reads one function. Strings appear as `s_...` labels or inline.
- Pick the vendor version that matches the app (`ios_app_frameworks.sh` gives the bundled version; for a statically linked SDK,
  use the Android twin's version or a version string in captured traffic).
- Gesture handling: look for `UITapGestureRecognizer`, `gestureRecognizer:shouldRecognizeSimultaneouslyWithGestureRecognizer:`
  (returning YES lets both the SDK and the web view see the tap), `SKStoreProductViewController` (App Store sheet), `openURL:`.

## 7. Game engines: when the ad logic is not in Java
The scan's `engine` column says which engine wraps the app. The Java side then holds only the bridge; the choice of mediation
mode, ad unit ids and config may sit in the engine layer, which `jadx` does not decompile and the archive does not keep.
- **Unity (IL2CPP)**: logic is native code in `lib/arm64-v8a/libil2cpp.so` + `assets/bin/Data/Managed/Metadata/global-metadata.dat`.
  Re-download the APK (`apkeep -a <pkg> -d apk-pure <dir>`), unzip those two files into a scratch folder, and run Il2CppDumper
  (or Cpp2IL) on them to get C# class/method names and string literals; `assets/bin/Data/ScriptingAssemblies.json` lists the
  assemblies (an ad mediator dll name is a strong hint). Unity Mono builds ship `Managed/*.dll`: read them with ILSpy.
- **Flutter**: Dart AOT in `libapp.so`; strings (`strings -n 8 libapp.so | grep -i -E 'max|admob|adunit'`) usually suffice for
  ad unit ids and plugin names; plugin Java code is still in the sources (`io/flutter/plugins`, the plugin's package).
- **React Native**: the JS bundle is `assets/index.android.bundle` (kept in the archive's assets if under 2 MB, otherwise
  re-download); Hermes bytecode needs `hbc-decompiler`.
- **Godot / Cocos / Defold**: game scripts are packed in `assets/` (`.pck`, `.jsc`, archive files); the ad integration is
  usually a Java plugin, so the Java wrapper read is enough for most questions.
Say in the note which layer you could not read.

## 8. Where SDK versions live
| SDK | Location (Android) |
|---|---|
| AppLovin MAX core | `com/applovin/sdk/AppLovinSdk.getVersion()` returns a literal; adapters: `com/applovin/mediation/adapters/<net>/BuildConfig` |
| Google Mobile Ads | not a constant; use the MAX / AdMob adapter version (`25.1.0.0` = GMA 25.1.0) or strings like `afma-sdk-a-v` |
| Amazon APS | `com/amazon/device/ads/DtbConstants.SDK_VERSION` |
| InMobi, Smaato, Bigo, HyBid, Fyber | `get*Version()` methods on the main SDK class (the scan picks these up) |
| Mintegral, Chartboost, Ogury, LINE | often obfuscated or built at runtime: use the adapter version and say so |
On iOS: `CFBundleShortVersionString` / `CFBundleVersion` from `ios_app_frameworks.sh`, else version strings in the binary.

## 9. Gotchas that cost us time
- **Version constants that are not SDK versions**: Mintegral's `VERSION 2.8.4` is its bundled ExoPlayer; HyBid/Verve `1.5` is an
  SVG parser; `DiskLruCache VERSION 1`. Only `BuildConfig` / `SDK_VERSION` style constants of the SDK's own package count.
  The scan marks the known ones as "bundled library", and non-ad code as "other library".
- **MAX adapter versions** are network version + a patch digit (`11.1.1.0` = Amazon 11.1.1).
- **iOS framework Info.plist versions** can be a placeholder (`1.0`); the real version is then in `CFBundleVersion` or a string in the binary.
- **Hidden strings**: ironSource Ad Quality uses StringFog XOR (decrypt by reimplementing the small XOR routine); apps protected by
  LIAPP or similar hide log strings entirely. Note it and fall back to call-graph reading.
- **One SDK, many versions**: across 85 apps each SDK shipped in 3-24 versions. Never generalise a read from one version without
  checking the others (the scan's `SDK versions` sheet).
- **jadx failures**: some methods decompile as `/* Code decompiled incorrectly */`; jadx `--show-bad-code` or reading the smali
  helps. Kotlin coroutines decompile into state machines: follow the `label` switch.
- **macOS tar** adds `._*` AppleDouble files when *creating* an archive unless `COPYFILE_DISABLE=1`; the scripts set it and the scan skips any that exist. Extracting is unaffected.

## 10. Writing up the read
Write `notes/sdk_read_<sdk>_<platform>_<YYYY-MM-DD>.md` (template: `assets/adstack_note_template.md`, "SDK read" section):
the question, the answer in two lines, then the mechanism step by step with `file:line` or class references, the defaults with
who can change them, the obfuscated-class map, and a "not visible from the code" list. State the app, version and SDK version.
