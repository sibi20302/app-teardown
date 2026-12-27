"""Ad-stack scan of decompiled Android apps (archives made by android_decompile.sh). Static: reads the archived Java sources only.

Sheets written to the xlsx:
  Summary           one row per app: version, engine, mediation adapters per mediator, wrapper candidates, ad networks, scanners
  SDK inventory     app x known SDK (category, matched package prefix, class count)
  Mediation adapters  MAX / AdMob / LevelPlay adapter folders (version when found) + custom adapters found by base class
  Wrapper candidates  app-side packages (outside vendor SDKs) whose classes call mediator / Amazon pre-bid APIs: read these first
  SDK versions      every VERSION / VERSION_NAME / SDK_VERSION* constant; 'kind' flags bundled libraries whose constant is NOT an SDK version
  Ad UX controls    app x ad SDK: VAST player, end card, close/skip config, click-area setting, back button, programmatic touches, playables,
                    rewarded verification, OM SDK (cell = classes: first class to read)
  Experience signals  app-side names / bundled config keys that control the ad experience: pacing (caps, cooldowns), gating (levels, wins,
                    sessions), ad-free / payer, segmentation, experiment, trigger
  Steering calls    app-side calls that target users (MAX / LevelPlay segments, custom targeting, privacy flags), read remote config, or feed
                    ad revenue back into analytics / attribution (user value)
  Ad renderers      app x SDK package that configures an ad WebView (JS on + MRAID / base URL / request interception)
  All WebView packages, Classes   the same WebView flags per package and per class
  Unknown packages  top-level packages with >= 30 classes that match no signature (candidate in-house wrappers / missing SDKs)

Usage: python3 -I android_scan.py <folder holding <pkg>.tar.zst files> [pkg ...] --out scan.xlsx   (no pkgs = every archive there)
Env:   SCAN_TMP=<dir>  where each archive is fully unpacked while scanned (~1 GB for a big game; default: the system temp dir)
       python3 -I android_scan.py --selftest
"""
import json, os, re, subprocess, sys, tarfile, tempfile
from collections import Counter

SDKS = [  # (category, name, class-path prefixes under out/sources/)
    ("Ad quality / scanner", "AppLovin MAX Ad Review (SafeDK)", ["com/applovin/quality", "com/safedk"]),
    ("Ad quality / scanner", "ironSource / Unity Ad Quality", ["com/ironsource/adqualitysdk", "com/json/adqualitysdk"]),
    ("Ad quality / scanner", "GeoEdge AppHarbr", ["com/appharbr", "com/geoedge"]),
    ("Ad quality / scanner", "Confiant", ["com/confiant"]), ("Ad quality / scanner", "The Media Trust", ["com/themediatrust", "com/mediatrust"]),
    ("Ad quality / scanner", "Pixalate", ["com/pixalate"]), ("Ad quality / scanner", "HUMAN / White Ops", ["com/humansecurity", "com/whiteops", "com/perimeterx"]),
    ("Ad quality / scanner", "Ad Lightning", ["com/adlightning"]),
    ("Verification", "Open Measurement SDK", ["com/iab/omid/library"]), ("Verification", "Integral Ad Science", ["com/integralads"]),
    ("Verification", "DoubleVerify", ["com/doubleverify"]), ("Verification", "MOAT", ["com/moat/analytics"]),
    ("Mediation", "AppLovin MAX", ["com/applovin/mediation", "com/applovin/impl/mediation", "com/applovin/sdk"]),
    ("Mediation", "Google AdMob / GAM", ["com/google/android/gms/ads"]),
    ("Mediation", "ironSource LevelPlay", ["com/ironsource/mediationsdk", "com/unity3d/mediation"]),
    ("Mediation", "TopOn", ["com/anythink"]), ("Mediation", "TradPlus", ["com/tradplus"]), ("Mediation", "Appodeal", ["com/appodeal"]),
    ("Mediation", "Yandex Mobile Ads", ["com/yandex/mobile/ads"]), ("Mediation", "Prebid Mobile", ["org/prebid/mobile"]),
    ("Mediation", "PubMatic OpenWrap", ["com/pubmatic/sdk/openwrap"]),
    ("Ad network", "Amazon APS / TAM", ["com/amazon/device/ads", "com/amazon/aps"]), ("Ad network", "Unity Ads", ["com/unity3d/ads", "com/unity3d/services"]),
    ("Ad network", "Liftoff / Vungle", ["com/vungle"]), ("Ad network", "Mintegral", ["com/mbridge/msdk"]),
    ("Ad network", "Pangle (ByteDance)", ["com/bytedance/sdk/openadsdk"]), ("Ad network", "Meta Audience Network", ["com/facebook/ads"]),
    ("Ad network", "InMobi", ["com/inmobi"]), ("Ad network", "Chartboost", ["com/chartboost"]), ("Ad network", "DT Exchange (Fyber)", ["com/fyber", "com/inneractive"]),
    ("Ad network", "BidMachine", ["io/bidmachine"]), ("Ad network", "Moloco", ["com/moloco"]), ("Ad network", "Smaato", ["com/smaato"]),
    ("Ad network", "Verve / HyBid (PubNative)", ["net/pubnative", "com/verve"]), ("Ad network", "Ogury", ["com/ogury", "io/presage"]),
    ("Ad network", "Bigo Ads", ["sg/bigo/ads"]), ("Ad network", "myTarget", ["com/my/target"]), ("Ad network", "PubMatic", ["com/pubmatic/sdk"]),
    ("Ad network", "Criteo", ["com/criteo"]), ("Ad network", "HyprMX", ["com/hyprmx"]), ("Ad network", "AdColony", ["com/adcolony"]),
    ("Ad network", "Tapjoy", ["com/tapjoy"]), ("Ad network", "StartApp", ["com/startapp"]), ("Ad network", "zMaticoo", ["com/zmaticoo", "com/maticoo"]),
    ("Ad network", "Kidoz", ["com/kidoz"]), ("Ad network", "Five (LINE)", ["com/five_corp"]), ("Ad network", "maio", ["jp/maio"]),
    ("Ad network", "nend", ["net/nend"]), ("Ad network", "MobileFuse", ["com/mobilefuse"]), ("Ad network", "Yandex Ads (network)", ["com/yandex/mobile/ads/banner"]),
    ("Ad network", "Google IMA", ["com/google/ads/interactivemedia"]),
    ("Analytics / attribution", "AppsFlyer", ["com/appsflyer"]), ("Analytics / attribution", "Adjust", ["com/adjust/sdk"]),
    ("Analytics / attribution", "Firebase", ["com/google/firebase"]), ("Analytics / attribution", "AppMetrica", ["io/appmetrica"]),
    ("Analytics / attribution", "TikTok Business SDK", ["com/tiktok"]), ("Analytics / attribution", "myTracker", ["com/my/tracker"]),
    ("Analytics / attribution", "Singular", ["com/singular/sdk"]), ("Analytics / attribution", "Branch", ["io/branch"]),
    # remote config / experiments: where per-user ad settings (caps, gates, segments, A/B arms) usually come from
    ("Remote config / experiments", "Firebase Remote Config", ["com/google/firebase/remoteconfig"]), ("Remote config / experiments", "Firebase A/B Testing", ["com/google/firebase/abt"]),
    ("Remote config / experiments", "Optimizely", ["com/optimizely"]), ("Remote config / experiments", "LaunchDarkly", ["com/launchdarkly"]),
    ("Remote config / experiments", "Statsig", ["com/statsig"]), ("Remote config / experiments", "Split", ["io/split"]),
    ("Remote config / experiments", "Amplitude Experiment", ["com/amplitude/experiment"]), ("Remote config / experiments", "Leanplum", ["com/leanplum"]),
    ("Remote config / experiments", "Braze", ["com/braze", "com/appboy"]), ("Remote config / experiments", "GameAnalytics", ["com/gameanalytics"]),
    # consent: decides personalised vs non-personalised ads, and which partners may bid
    ("Consent / CMP", "Google UMP", ["com/google/android/ump"]), ("Consent / CMP", "OneTrust", ["com/onetrust"]), ("Consent / CMP", "Didomi", ["io/didomi"]),
    ("Consent / CMP", "Usercentrics", ["com/usercentrics"]), ("Consent / CMP", "Sourcepoint", ["com/sourcepoint"]), ("Consent / CMP", "Quantcast Choice", ["com/quantcast"]),
]
ADAPTER_ROOTS = {"MAX": "com/applovin/mediation/adapters/", "AdMob": "com/google/ads/mediation/", "LevelPlay": "com/ironsource/adapters/"}
SELF_ADAPTERS = {("LevelPlay", "ironsource")}  # ships inside the ironSource SDK itself (MAX's ironSource adapter needs it): not a mediator
# adapters a network ships for a mediator outside the folders above (zMaticoo, APS's AdMob adapter, ...), found by the base class
CUSTOM_ADAPTER_RE = {"MAX (custom)": r"extends\s+MediationAdapterBase\b|implements\s+MaxAdapter\b",
                     "AdMob (custom)": r"implements\s+(com\.google\.android\.gms\.ads\.mediation\.)?(MediationAdapter|CustomEvent\w*)\b|extends\s+(com\.google\.android\.gms\.ads\.mediation\.)?Adapter\b"}
# calls into mediator / pre-bid APIs: the app-side code that makes them (outside vendor packages) is the ad wrapper
WRAPPER_CALLS = r"new Max(Interstitial|Rewarded|AppOpen)Ad\(|new MaxAdView\(|MaxRewardedAd\.getInstance\(|new DTBAdRequest\(|setLocalExtraParameter\(|(Interstitial|Rewarded|AppOpen)Ad\.load\(|new AdView\(|IronSource\.(init|load)|LevelPlay\w*\.(init|load)"
VENDOR = ("com/applovin/", "com/google/", "com/amazon/", "com/ironsource/", "com/unity3d/", "com/facebook/", "com/vungle/", "com/mbridge/",
          "com/bytedance/", "com/inmobi/", "com/chartboost/", "com/fyber/", "com/inneractive/", "io/bidmachine/", "com/moloco/", "com/smaato/",
          "net/pubnative/", "com/verve/", "sg/bigo/", "com/my/", "com/pubmatic/", "com/zmaticoo/", "com/maticoo/", "com/yandex/", "com/mobilefuse/",
          "com/ogury/", "com/five_corp/", "com/safedk/", "com/json/", "org/prebid/", "com/criteo/", "com/anythink/", "com/tradplus/")
# where the engine keeps game logic outside the Java sources (ad config, mode choice, ad unit ids can live there)
ENGINES = {"Unity": "com/unity3d/player/", "Flutter": "io/flutter/", "React Native": "com/facebook/react/", "Cocos": "org/cocos2dx/",
           "Godot": "org/godotengine/", "Unreal": "com/epicgames/", "Xamarin/MAUI": "mono/android/", "Defold": "com/defold/"}
# constants that look like SDK versions but belong to bundled libraries (each was mistaken for an SDK version once)
NOT_SDK = re.compile(r"exoplayer|media3|svgparser|androidsvg|DiskLruCache|gson|okhttp|coil/|glide|protobuf|kotlinx|bolts/|zendesk|APSAnalytics|DeepLink", re.I)
VER_RE = re.compile(r'\b(VERSION|VERSION_NAME|SDK_VERSION[A-Z_]*)\s*=\s*"([0-9][0-9A-Za-z.\-_]{0,24})"')
VER_METHOD_RE = re.compile(r'\b(get\w*Version\w*)\(\)\s*\{\s*return\s+"([0-9][0-9A-Za-z.\-_]{0,24})"')  # e.g. AppLovinSdk.getVersion()
WV = {  # label: regex on a class's source
    "extends WebView": r"extends\s+(android\.webkit\.)?WebView\b", "new WebView": r"new\s+(android\.webkit\.)?WebView\(",
    "js enabled": r"setJavaScriptEnabled\(true\)", "focusable false": r"setFocusable\(false\)|setFocusableInTouchMode\(false\)",
    "onTouchEvent override": r"boolean onTouchEvent\(", "setOnTouchListener": r"setOnTouchListener\(",
    "multiple windows": r"setSupportMultipleWindows\(true\)", "onCreateWindow": r"onCreateWindow\(",
    "shouldOverrideUrlLoading": r"shouldOverrideUrlLoading\(", "shouldInterceptRequest": r"shouldInterceptRequest\(",
    "mraid.js": r"mraid\.js", "mraid open handling": r"\"open\"|mraid://open|MraidOpen|handleOpen|onMraidOpen",
    "external browser": r"Intent\.ACTION_VIEW|\"android\.intent\.action\.VIEW\"", "custom tab": r"CustomTabsIntent|customtabs",
    "in-app browser": r"BrowserActivity|InAppBrowser|InternalBrowser|WebViewActivity|AdWebViewActivity|BrowserView",
    "webview onPause": r"\.onPause\(\)", "destroy": r"\.destroy\(\)", "loadDataWithBaseURL": r"(?i)loaddatawithbaseurl\(",
    "about:blank": r"about:blank", "addJavascriptInterface": r"addJavascriptInterface\(",
}
BASEURL_RE = re.compile(r'(?i)loaddatawithbaseurl\([^;]{0,80}?"(https?://[^"]{3,80})"')
# Ad experience signals: a name (identifier in app-side code, or quoted key in bundled config) that has an AD word and a CONTROL word,
# e.g. adGateMinWins, interstitial_cooldown_sec, removeAdsPurchased, rv_ab_variant. Studio code is rarely obfuscated, so names survive.
AD_WORDS = {"ad", "ads", "inter", "interstitial", "interstitials", "rewarded", "reward", "rv", "banner", "appopen", "mrec", "fullscreen"}
EXP = [("ad-free / payer", {"noads", "adfree", "premium", "vip", "payer", "paying", "purchase", "purchased", "subscription", "subscribed", "iap"}),
       ("segmentation", {"segment", "segments", "cohort", "group", "bucket", "tier", "ltv", "ecpm", "whale", "country", "geo", "rank"}),
       ("experiment", {"ab", "abtest", "experiment", "variant", "sample"}),
       ("gating", {"gate", "level", "levels", "win", "wins", "games", "session", "sessions", "first", "grace", "install", "days", "tutorial", "unlock"}),
       ("pacing", {"cooldown", "interval", "frequency", "freq", "cap", "capping", "pacing", "delay", "gap", "timer", "daily", "limit", "count"}),
       ("trigger", {"placement", "trigger", "resume", "launch", "gameover", "complete", "pause"})]
NAME_RE = re.compile(r'"([A-Za-z][A-Za-z0-9_.\-]{3,60})"|\b([A-Za-z_][A-Za-z0-9_]{5,60})\b')
CFG_EXT = (".json", ".xml", ".properties", ".txt", ".cfg", ".conf", ".yaml", ".yml")


NOT_EXP = re.compile(r"(?i)adsession|limit_?ad_?tracking|adtrackingenabled|^onunityads|levelplay|impressionlevel|(listener|callback|exception)$")
AD_FREE = re.compile(r"[Rr]emove_?[Aa][Dd][Ss](?![a-z])|[Nn]o_?[Aa][Dd][Ss](?![a-z])|[Aa][Dd][Ss]?_?[Ff]ree")  # removeAds, no_ads, adFree  # SDK API names that only look like controls


def exp_category(name):
    if NOT_EXP.search(name):
        return None
    if AD_FREE.search(name):
        return "ad-free / payer"
    w = {x.lower() for x in re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+", name)}
    if w & AD_WORDS:
        return next((c for c, keys in EXP if w & keys), None)


# App-side calls that steer which user gets which ad, or feed ad revenue back into user value (LTV, UA bidding, segments)
STEER = {"segment API (MAX)": r"\bMaxSegment(Collection)?\b|setSegmentCollection\(",
         "segment API (LevelPlay)": r"\b(IronSourceSegment|LevelPlaySegment)\b",
         "custom targeting / keywords / extras": r"addCustomTargeting\(|setKeywords\(|setLocalExtraParameter\(|setExtraParameter\(",
         "content rating / child / privacy flags": r"setMaxAdContentRating\(|setTagForChildDirectedTreatment\(|setTagForUnderAgeOfConsent\(|setIsAgeRestrictedUser\(|setHasUserConsent\(|setDoNotSell\(",
         "ad revenue -> analytics / attribution": r"onAdRevenuePaid\(|OnPaidEventListener|logAdRevenue\(|trackAdRevenue\(|AdjustAdRevenue|AFAdRevenueData|\"ad_impression\"|onImpressionSuccess\(",
         "remote config read": r"FirebaseRemoteConfig|getRemoteConfig\(|RemoteConfig\w*\.get\w*\(",
         "user id / properties": r"setUserIdentifier\(|setUserId\(|setUserProperty\(|setCustomData\("}
STEER_RE = {k: re.compile(v) for k, v in STEER.items()}
# Ad UX controls inside each ad SDK: what the player / renderer lets the user (or the SDK) do. Leads to read, not verdicts.
UX = {"VAST player": r"VASTAdTagURI|\"MediaFile\"|<MediaFile|\"ClickTracking\"",
      "end card / companion": r"(?i)companion|end_?card",
      "close / skip config": r"(?i)close_?button|skip_?(after|delay|offset|button)|countdown",
      "click area setting": r"(?i)\"[a-z_]*click(able|_area|_through)[a-z_]*\"",
      "back button handled": r"onBackPressed\(|OnBackPressedCallback",
      "programmatic touch (check: auto-click?)": r"MotionEvent\.obtain\(|dispatchTouchEvent\(",
      "playable / HTML ad": r"(?i)playable|mraid\.js",
      "rewarded server-side verification": r"(?i)server_?side_?verification|\bssv\b|verifyReward|reward_?callback",
      "OM SDK measurement": r"com\.iab\.omid\.library"}
UX_RE = {k: re.compile(v) for k, v in UX.items()}
TRIVIAL = ("android/", "androidx/", "kotlin/", "kotlinx/", "java/", "javax/", "okhttp3/", "okio/", "retrofit2/", "dagger/", "org/jetbrains/",
           "org/intellij/", "org/checkerframework/", "com/google/", "io/reactivex/", "io/ktor/", "com/squareup/", "coil/", "io/grpc/", "org/apache/")
AD_PREFIXES = [p for c, _, ps in SDKS if c in ("Mediation", "Ad network", "Ad quality / scanner", "Verification") for p in ps] + list(ADAPTER_ROOTS.values())
# file -> ad SDK name, longest prefix first; vendor roots catch obfuscated core code (MAX's player lives in com/applovin/impl/)
# app-side = outside every known SDK (incl. analytics) and outside vendor / support libraries
NOT_APP = VENDOR + TRIVIAL + tuple(p + "/" for _, _, ps in SDKS for p in ps) + ("gatewayprotocol/", "com/applovin/")
AD_SDK_OF = sorted([(p + "/", n) for c, n, ps in SDKS if c in ("Mediation", "Ad network", "Ad quality / scanner", "Verification") for p in ps]
                   + [("com/applovin/", "AppLovin MAX")], key=lambda x: -len(x[0]))


def grep_files(rx, src):
    return subprocess.run(["grep", "-rlE", rx, src], capture_output=True, text=True).stdout.split()


def extract(arc, dest):
    """Unpack sources + meta into dest (zstd | tar, no shell). Returns the sources root."""
    z = subprocess.Popen(["zstd", "-dc", os.path.realpath(arc)], stdout=subprocess.PIPE)
    with tarfile.open(fileobj=z.stdout, mode="r|") as t:
        t.extractall(dest, filter="data")  # 'data' filter refuses absolute paths / links out of dest
    z.wait()
    return os.path.join(dest, "out", "sources")


def scan_app(pkg, src, meta):
    rel = {}  # relative path -> absolute
    for root, _, files in os.walk(src):
        for f in files:
            if f.endswith(".java") and not f.startswith("._"):  # skip macOS AppleDouble files
                a = os.path.join(root, f); rel[os.path.relpath(a, src)] = a
    paths = sorted(rel)
    inv = []
    for cat, name, prefs in SDKS:
        hit = [p for p in prefs if any(x.startswith(p + "/") for x in paths)]
        if hit:
            inv.append({"app": pkg, "category": cat, "sdk": name, "prefix": ", ".join(hit),
                        "classes": sum(1 for x in paths if any(x.startswith(p + "/") for p in hit))})
    vers = []
    g = subprocess.run(["grep", "-rHE", r"\b(VERSION|VERSION_NAME|SDK_VERSION[A-Z_]*) = \"[0-9]|get[A-Za-z]*Version[A-Za-z]*\(\) \{", src],
                       capture_output=True, text=True).stdout
    for line in g.splitlines():
        f, _, code = line.partition(":"); r = os.path.relpath(f, src)
        m = VER_RE.search(code)
        if not m and "Version" in code and any(r.startswith(p + "/") for p in AD_PREFIXES):  # version getters: ad SDK files only
            m = VER_METHOD_RE.search(open(f, errors="replace").read())
        if m:
            kind = ("bundled library (not an SDK version)" if NOT_SDK.search(r) else
                    "ad SDK / adapter" if any(r.startswith(p + "/") for p in AD_PREFIXES) else "other library")
            row = {"app": pkg, "file": r, "constant": m.group(1), "version": m.group(2), "kind": kind}
            if row not in vers: vers.append(row)
    adapters = []
    for med, root in ADAPTER_ROOTS.items():
        for net in sorted({x[len(root):].split("/")[0] for x in paths if x.startswith(root) and x.count("/") > root.count("/")}):
            if (med, net) in SELF_ADAPTERS: continue
            v = next((x["version"] for x in vers if x["file"].startswith(root + net + "/")), "")
            adapters.append({"app": pkg, "mediation": med, "adapter": net, "version": v})
    for med, rx in CUSTOM_ADAPTER_RE.items():
        api = "com.applovin.mediation.adapter" if med.startswith("MAX") else "com.google.android.gms.ads.mediation"
        for f in grep_files(rx, src):
            r = os.path.relpath(f, src)
            if any(r.startswith(root) for root in ADAPTER_ROOTS.values()) or r.startswith(TRIVIAL + ("com/applovin/impl/",)):
                continue
            if api in open(f, errors="replace").read():  # must import the mediator's adapter API (drops gson's Adapter, wrapper interfaces)
                adapters.append({"app": pkg, "mediation": med, "adapter": r[:-5], "version": ""})
    # wrapper = app-side code (outside vendor SDKs) that calls mediator / pre-bid APIs, grouped by 4-level package
    calls = Counter("/".join(os.path.dirname(os.path.relpath(f, src)).split("/")[:4]) for f in grep_files(WRAPPER_CALLS, src)
                    if not os.path.relpath(f, src).startswith(VENDOR + TRIVIAL))
    wrappers = [{"app": pkg, "package": k, "classes_calling_mediator_apis": n} for k, n in calls.most_common()]
    engine = ", ".join(e for e, p in ENGINES.items() if any(x.startswith(p) for x in paths)) or "native Java/Kotlin"
    wv, ux, exp, steer = [], {}, {}, {}
    for r, a in rel.items():
        s = open(a, errors="replace").read()
        sdk = next((n for p, n in AD_SDK_OF if r.startswith(p)), None)
        if sdk:  # ad SDK code: which UX controls it implements (first class = where to start reading)
            for k, rx in UX_RE.items():
                if rx.search(s):
                    d = ux.setdefault(sdk, {}).setdefault(k, [0, r]); d[0] += 1
        elif not r.startswith(NOT_APP):  # app-side (studio + wrapper) code: experience signals, steering calls
            where = "/".join(r.split("/")[:4])
            for m in NAME_RE.finditer(s):
                n = m.group(1) or m.group(2); c = exp_category(n)
                if c:
                    e = exp.setdefault(n, [c, "code", where, 0]); e[3] += 1
            for k, rx in STEER_RE.items():
                if rx.search(s):
                    steer.setdefault(k, Counter())[where] += 1
        if not re.search(r"setJavaScriptEnabled|extends\s+(android\.webkit\.)?WebView\b|new\s+(android\.webkit\.)?WebView\(|WebViewClient|WebChromeClient", s):
            continue
        row = {"app": pkg, "sdk_package": "/".join(r.split("/")[:3]), "class": r}
        row.update({k: bool(re.search(rx, s)) for k, rx in WV.items()})
        row["baseurls"] = " | ".join(sorted(set(BASEURL_RE.findall(s)))[:4])
        wv.append(row)
    adir = os.path.join(os.path.dirname(src), "assets")
    for root, _, files in os.walk(adir):
        for f in files:
            if f.lower().endswith(CFG_EXT) and not f.startswith("._"):
                for m in NAME_RE.finditer(open(os.path.join(root, f), errors="replace").read()):
                    c = m.group(1) and exp_category(m.group(1))
                    if c:
                        e = exp.setdefault(m.group(1), [c, "bundled config", os.path.relpath(os.path.join(root, f), adir), 0]); e[3] += 1
    order = [c for c, _ in EXP]
    exp_rows = sorted(({"app": pkg, "category": c, "name": n, "source": s_, "where": w, "hits": h} for n, (c, s_, w, h) in exp.items()),
                      key=lambda x: (order.index(x["category"]), -x["hits"], x["name"]))
    steer_rows = [{"app": pkg, "kind": k, "classes": sum(c.values()), "packages": ", ".join(f"{p} ({n})" for p, n in c.most_common(5))} for k, c in steer.items()]
    ux_rows = [dict({"app": pkg, "sdk": sdk}, **{k: (f"{v[k][0]}: {v[k][1]}" if k in v else "") for k in UX}) for sdk, v in sorted(ux.items())]
    known = [p for _, _, prefs in SDKS for p in prefs]
    tops = Counter("/".join(x.split("/")[:3]) for x in paths if not x.startswith(TRIVIAL) and not any(x.startswith(p + "/") for p in known))
    unknown = [{"app": pkg, "package": k, "classes": n} for k, n in tops.most_common() if n >= 30]
    cats = lambda c: ", ".join(i["sdk"] for i in inv if i["category"] == c)
    # mediation SDKs are often present only as demand under another mediator: the adapter count shows which one runs the auction
    adapter_counts = ", ".join(f"{m} {n}" for m, n in Counter(a["mediation"] for a in adapters).most_common())
    own = pkg.replace(".", "/") + "/"
    version = meta.get("version_name") or next((v["version"] for v in vers if v["file"].startswith(own) and v["file"].endswith("BuildConfig.java")), "")
    summary = {"app": pkg, "version": version, "engine": engine, "java_files": len(paths), "mediation_adapters": adapter_counts or "none",
               "mediation_capable_sdks": cats("Mediation"),
               "wrapper_candidates": ", ".join(f"{w['package']} ({w['classes_calling_mediator_apis']})" for w in wrappers[:5]) or "none (app calls the mediator directly, or the calls live in the engine layer)",
               "ad_networks": cats("Ad network"), "scanners": cats("Ad quality / scanner") or "none found",
               "verification": cats("Verification"), "analytics": cats("Analytics / attribution"),
               "remote_config_experiments": cats("Remote config / experiments"), "consent": cats("Consent / CMP"),
               "experience_signals": ", ".join(f"{c} {n}" for c, n in Counter(r["category"] for r in exp_rows).most_common()) or "none found",
               "steering_calls": ", ".join(f"{r['kind']} ({r['classes']})" for r in steer_rows) or "none found",
               "unknown_big_packages": ", ".join(u["package"] for u in unknown[:6]), "assets_kept": meta.get("assets", "")}
    return summary, inv, adapters, vers, wv, unknown, wrappers, {"exp": exp_rows, "steer": steer_rows, "ux": ux_rows}


def run(arc_dir, pkgs, out):
    import pandas as pd
    pkgs = pkgs or sorted(f[:-8] for f in os.listdir(arc_dir) if f.endswith(".tar.zst"))
    S, I, A, V, W, U, WR, X = [], [], [], [], [], [], [], {"exp": [], "steer": [], "ux": []}
    for pkg in pkgs:  # one app at a time: each unpack is a few hundred MB
        arc = os.path.join(arc_dir, pkg + ".tar.zst")
        if not os.path.exists(arc):
            print(pkg, "no archive"); continue
        with tempfile.TemporaryDirectory(dir=os.environ.get("SCAN_TMP")) as t:  # full unpack (~1 GB for a big game), deleted after
            src = extract(arc, t)
            mp = os.path.join(t, "out", "meta.json"); meta = json.load(open(mp)) if os.path.exists(mp) else {}
            s, i, a, v, w, u, wr, x = scan_app(pkg, src, meta)
        S.append(s); I += i; A += a; V += v; W += w; U += u; WR += wr
        for k in X: X[k] += x[k]
        print(f"{pkg}: {s['java_files']} java, engine {s['engine']}, adapters [{s['mediation_adapters']}], wrapper candidates [{s['wrapper_candidates']}], {len(i)} SDKs, {len(a)} adapters, {len(w)} WebView classes", flush=True)
    wv = pd.DataFrame(W)
    with pd.ExcelWriter(out) as x:
        pd.DataFrame(S).to_excel(x, sheet_name="Summary", index=False)
        pd.DataFrame(I).to_excel(x, sheet_name="SDK inventory", index=False)
        pd.DataFrame(A).to_excel(x, sheet_name="Mediation adapters", index=False)
        pd.DataFrame(WR).to_excel(x, sheet_name="Wrapper candidates", index=False)
        pd.DataFrame(V).to_excel(x, sheet_name="SDK versions", index=False)
        pd.DataFrame(X["ux"]).to_excel(x, sheet_name="Ad UX controls", index=False)
        pd.DataFrame(X["exp"]).to_excel(x, sheet_name="Experience signals", index=False)
        pd.DataFrame(X["steer"]).to_excel(x, sheet_name="Steering calls", index=False)
        if len(wv):
            flags = list(WV)
            agg = wv.groupby(["app", "sdk_package"])[flags].any().reset_index()
            agg["classes"] = wv.groupby(["app", "sdk_package"]).size().values
            agg["baseurls"] = wv.groupby(["app", "sdk_package"]).baseurls.apply(lambda s: " | ".join(sorted({y for v in s for y in v.split(" | ") if y}))[:200]).values
            ads = agg[(agg["js enabled"] | agg["extends WebView"]) & (agg["mraid.js"] | agg["mraid open handling"] | agg["loadDataWithBaseURL"] | agg["shouldInterceptRequest"])]
            ads.to_excel(x, sheet_name="Ad renderers", index=False)
            agg.to_excel(x, sheet_name="All WebView packages", index=False)
            wv.to_excel(x, sheet_name="Classes", index=False)
        pd.DataFrame(U).to_excel(x, sheet_name="Unknown packages", index=False)
    print("wrote", out)
    return S, I, A, V, W, U, WR, X


def selftest():
    """Build a fake two-SDK archive, scan it, assert the key cells, and reload the xlsx."""
    import pandas as pd
    with tempfile.TemporaryDirectory() as t:
        files = {
            "com/applovin/mediation/adapters/amazonadmarketplace/BuildConfig.java": 'public final class BuildConfig { public static final String VERSION_NAME = "11.1.1.0"; }',
            "com/applovin/mediation/MaxAd.java": "public interface MaxAd {}",
            "com/amazon/device/ads/DtbConstants.java": 'class DtbConstants { static final String SDK_VERSION = "11.1.1"; }',
            "com/mbridge/msdk/playercommon/exoplayer2/ExoPlayerLibraryInfo.java": 'class X { static final String VERSION = "2.8.4"; }',
            "com/applovin/sdk/AppLovinSdk.java": 'public class AppLovinSdk { public static String getVersion() { return "13.6.3"; } }',
            "com/ironsource/adapters/ironsource/IronSourceAdapter.java": "class IronSourceAdapter {}",
            "com/maticoo/sdk/mediation/max/ZMaticooMaxAdapter.java": "import com.applovin.mediation.adapter.MaxAdapter; public class ZMaticooMaxAdapter extends MediationAdapterBase implements MaxInterstitialAdapter {}",
            "com/google/gson/internal/bind/Reflective.java": "class Reflective { static class B extends Adapter<T> {} }",
            "com/studio/game/ads/AdManager.java": 'class AdManager { int adGateMinWins = 5; long interstitialCooldownSec = 30; boolean removeAdsPurchased; String k = "rv_ab_variant"; void a(){ MaxInterstitialAd i = new MaxInterstitialAd("x"); i.setLocalExtraParameter("k", v); IronSourceSegment g = new IronSourceSegment(); } void onAdRevenuePaid(MaxAd ad){} }',
            "com/applovin/impl/v1.java": 'class v1 { boolean c(){ return b("video_clickable", false); } String e = "close_button_size_video"; void t(){ MotionEvent m = MotionEvent.obtain(0,0,0,0,0,0); } }',
            "com/unity3d/player/UnityPlayer.java": "class UnityPlayer {}",
            "com/vendor/ads/AdWeb.java": 'class AdWeb extends WebView { void a(){ getSettings().setJavaScriptEnabled(true); loadDataWithBaseURL("https://cdn.vendor.test/", h, "text/html", "utf-8", null); } String m="mraid.js"; }',
        }
        for i in range(31):
            files[f"com/studio/adsdk/C{i}.java"] = "class C {}"
        for r, body in files.items():
            p = os.path.join(t, "w", "out", "sources", r); os.makedirs(os.path.dirname(p), exist_ok=True); open(p, "w").write(body)
        cfg = os.path.join(t, "w", "out", "assets", "xapk", "assets", "ads_config.json"); os.makedirs(os.path.dirname(cfg))
        open(cfg, "w").write('{"interstitial_interval_sec": 60, "ads_segment_tier": "high", "loadAdTimeout": 5}')
        json.dump({"version_name": "1.2.3", "assets": 0}, open(os.path.join(t, "w", "out", "meta.json"), "w"))
        os.makedirs(os.path.join(t, "arc"))
        subprocess.run(f"COPYFILE_DISABLE=1 tar -C '{t}/w' -cf - out | zstd -q -o '{t}/arc/com.test.app.tar.zst'", shell=True, check=True)
        out = os.path.join(t, "scan.xlsx")
        S, I, A, V, W, U, WR, X = run(os.path.join(t, "arc"), [], out)
        e = {r["name"]: r["category"] for r in X["exp"]}
        assert e.get("adGateMinWins") == "gating" and e.get("interstitialCooldownSec") == "pacing" and e.get("removeAdsPurchased") == "ad-free / payer", e
        assert e.get("rv_ab_variant") == "experiment" and e.get("interstitial_interval_sec") == "pacing" and e.get("ads_segment_tier") == "segmentation", e
        assert "loadAdTimeout" not in e and "MaxInterstitialAd" not in e, e  # no control word -> not a signal
        k = {r["kind"] for r in X["steer"]}
        assert {"segment API (LevelPlay)", "custom targeting / keywords / extras", "ad revenue -> analytics / attribution"} <= k, k
        u = {r["sdk"]: r for r in X["ux"]}
        assert u["AppLovin MAX"]["click area setting"].startswith("1: com/applovin/impl/v1") and u["AppLovin MAX"]["programmatic touch (check: auto-click?)"], u
        assert "gating 1" in S[0]["experience_signals"] and "segment API (LevelPlay)" in S[0]["steering_calls"], S
        assert S[0]["version"] == "1.2.3" and "AppLovin MAX" in S[0]["mediation_capable_sdks"] and S[0]["mediation_adapters"] == "MAX 1, MAX (custom) 1" and "Amazon APS / TAM" in S[0]["ad_networks"], S
        assert S[0]["scanners"] == "none found" and S[0]["java_files"] == 43, S
        assert {"app": "com.test.app", "mediation": "MAX", "adapter": "amazonadmarketplace", "version": "11.1.1.0"} in A, A
        assert not any(a["adapter"] == "ironsource" for a in A), "LevelPlay self-adapter must not count"
        assert any(a["mediation"] == "MAX (custom)" and a["adapter"].startswith("com/maticoo") for a in A), A
        assert WR and WR[0]["package"] == "com/studio/game/ads", WR
        assert S[0]["engine"] == "Unity", S
        kinds = {v["version"]: v["kind"] for v in V}
        assert kinds["2.8.4"].startswith("bundled library") and kinds["11.1.1"] == "ad SDK / adapter" and kinds["13.6.3"] == "ad SDK / adapter", kinds
        assert W and W[0]["mraid.js"] and W[0]["baseurls"] == "https://cdn.vendor.test/", W
        assert U and U[0]["package"] == "com/studio/adsdk", U
        x = pd.read_excel(out, sheet_name=None)
        assert set(x) >= {"Summary", "SDK inventory", "Mediation adapters", "Wrapper candidates", "SDK versions", "Ad UX controls", "Experience signals", "Steering calls", "Ad renderers", "Unknown packages"}, list(x)
        assert x["Ad renderers"].iloc[0]["sdk_package"] == "com/vendor/ads"
    print("selftest ok")


if __name__ == "__main__":
    a = sys.argv[1:]
    if a == ["--selftest"]:
        selftest(); sys.exit()
    if not a:
        sys.exit(__doc__)
    if "--out" not in a:
        sys.exit("--out <path.xlsx> is required (put it in the requester's outputs folder, not inside the archive folder)")
    k = a.index("--out"); out = a[k + 1]; del a[k:k + 2]
    run(a[0], a[1:], out)
