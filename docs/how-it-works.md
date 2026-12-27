# How app-decompile works

We download an app, turn its compiled code back into something readable, and read the ad SDKs inside it to see how ads
load, render and get clicked. Android gives near-original Java. iOS gives harder pseudo-C, and only for the parts Apple
doesn't encrypt. A scan turns each app into an ad-stack workbook. Then a targeted read answers one question about one SDK,
and a dynamic run (opt-in) checks what actually fires. The code shows what *can* happen. Server settings decide what
*does* happen, and those can't be seen.

```
ANDROID          package id (from the Play link)
                 -> apkeep: arm64 XAPK from APKPure
                 -> jadx --no-res: Java + text assets
                 -> <pkg>.tar.zst (20-60 MB, APK deleted)
                 -> android_scan.py: ad-stack xlsx

iOS              .app bundle (Mac install or .ipa)
                 -> framework list: version + cryptid
                 -> cryptid 0: readable as is  |  cryptid 1: vendor build of the same version, from CocoaPods
                 -> Ghidra headless: pseudo-C, one SDK

READ AND CHECK   targeted read (one SDK, one question)
                 -> [dynamic check: opt-in, real ads]
                 -> note + page, finding first
```

The Android and iOS rows never install or run the app. The bracketed step is the only one that talks to real ad servers.

Contents: [round trip on a toy](#decompiling-done-backwards-on-a-toy) · [five ideas](#why-this-works-at-all-five-ideas) ·
[Android pipeline](#android-one-script-per-app-one-archive-out) · [the scan](#the-scan-from-20000-files-to-who-runs-the-auction) ·
[iOS pipeline](#ios-read-the-parts-apple-leaves-open) · [targeted reads](#targeted-reads-one-question-one-sdk-three-layers) ·
[worked examples](#worked-examples-what-reads-have-explained) · [dynamic checks](#dynamic-checks-running-the-app-to-see-what-fires) ·
[guardrails](#guardrails-and-the-reason-for-each) · [limits](#what-the-code-can-never-tell-us) · [commands](#commands)

## Decompiling, done backwards on a toy

To see what a decompiler does, start from code we wrote ourselves: a 15-line tap handler with the same shape as a real
ad SDK's. It was compiled the way a developer ships it, then run back through the tools. Everything below is real tool
output on that toy, not vendor code.

**What the developer writes (Java)**

```java
public void onTap() {
    fireTrackers("VIDEO_CLICK");
    if (videoClickable) {
        log("Clicking through video");
        openUrl("https://example.com/landing");
    }
}
```

**What ships inside the APK (`classes.dex`, read with dexdump)**

```
const-string v0, "VIDEO_CLICK"
invoke-direct {v1, v0}, TapHandler.fireTrackers
iget-boolean v0, v1, TapHandler.videoClickable
if-eqz v0, -> return
const-string v0, "Clicking through video"
invoke-direct {v1, v0}, TapHandler.log
const-string v0, "https://example.com/landing"
invoke-direct {v1, v0}, TapHandler.openUrl
return-void
```

**What jadx gives back**

```java
public void onTap() {
    fireTrackers("VIDEO_CLICK");
    if (this.videoClickable) {
        log("Clicking through video");
        openUrl("https://example.com/landing");
    }
}
```

Identical logic. Only comments and local variable names are lost.

**The same file after R8 renaming (release build), back through jadx**

```java
public class a {
    private final boolean a;
    public void c() {
        a("VIDEO_CLICK");
        if (this.a) {
            b("Clicking through video");
            d("https://example.com/landing");
        }
    }
}
```

Names are gone. The structure, the order of calls and the strings survive. R8's rename map (`TapHandler -> a`,
`onTap -> c`) stays with the developer.

**The same logic compiled for iPhone (ARM64, read with otool)**

```
bl   printf        ; fire trackers, helper inlined away
ldr  w8, [x19]     ; read 4 bytes at offset 0 of the ad object
cbz  w8, done      ; if zero, skip
bl   puts          ; "Clicking through video"
b    puts          ; "https://example.com/landing"
done: ret
```

No field names, no helper function: the compiler merged it. Only the strings and outside calls (`printf`, `puts`) keep
names. Ghidra turns this back into C-like code: `if (*param_1 != 0) { puts(...) }`.

Why the two platforms differ: DEX is a set of instructions for Android's virtual machine, and that machine needs class,
method and field names to run the code. So they have to ship, even if renamed, and decompiling becomes *translation*.
iPhone code is instructions for the chip itself, which only needs memory addresses. Names are thrown away at compile
time, so decompiling becomes *reconstruction*.

## Why this works at all: five ideas

Every later step follows from these.

1. **Android code comes back almost whole.** An APK ships DEX bytecode, an in-between format that still holds every
   class, method, field and string. jadx turns it back into Java you can read like normal code. A casual game is
   typically 20,000 to 70,000 Java files.
2. **Obfuscation renames code but leaves strings.** Build tools (R8/ProGuard) rename classes to names like
   `com/applovin/impl/u1`. They can't rename text strings, Android system calls (`loadDataWithBaseURL`,
   `Intent.ACTION_VIEW`), the public API that apps call (`MaxInterstitialAd`), or adapter classes that a mediator loads
   by name. Every read starts from those.
3. **iOS is machine code, and partly encrypted.** iOS apps ship as native ARM code. The App Store encrypts the main
   binary (FairPlay, `cryptid 1`), but bundled frameworks are usually left readable (`cryptid 0`). Ghidra rebuilds
   pseudo-C from machine code. Objective-C method names survive; Swift names come out scrambled but can be decoded.
4. **Static means "this code exists".** Code shows every path that is possible. Which path actually runs depends on
   server values: the ad network's settings for each ad, the studio's remote config, A/B buckets. Report the code
   default and who can change it, never just "it does X".
5. **Some apps keep their logic outside Java.** Unity (IL2CPP), Flutter, React Native and Godot run game logic in their
   own layer, which jadx can't see. The Java side then holds only the bridge to the ad SDKs. The scan's engine column
   warns you before you conclude something is missing.

### What obfuscated code looks like, and how it is still read

The tap handler of a full-screen video player in one mediation SDK build, paraphrased (vendor source stays out of
anything shared):

```
// class com/applovin/impl/u1   (meaningless name)
onTap(event):
    fireTrackers(VIDEO_CLICK)        // every ClickTracking pixel in the VAST
    super.onTap(event)               // -> parent class v1

// class com/applovin/impl/v1
onTap(event):
    if ad.P0():                      // P0 = "video_clickable", set by the network per ad
        log("Clicking through video")    // <- this string survives
        open(ad.clickThroughUrl)
```

How the read got there:

1. Search the decompiled code for the log text "Clicking through video". Text strings can't be renamed, so the search
   lands in the right class.
2. Find the class that inherits from it and handles the tap. It fires `VIDEO_CLICK` trackers before it calls the parent.
3. Follow `P0()` back to where it is set: `getBooleanFromAdObject("video_clickable", false)`, which reads the ad object
   from the network's server. Default off.
4. So every tap fires the click pixel, even when nothing opens. Who decides whether the tap opens anything: the ad
   network, per ad. That can't be seen in the code.

## Android: one script per app, one archive out

`scripts/android_decompile.sh <package | list.txt> [out_dir] [parallel]` handles one package start to finish and stores
nothing except the archive. A large app (about 70,000 Java files) takes around 8 minutes and leaves a 55 MB archive.

1. **Skip or stop early.** If `<pkg>.tar.zst` already exists, the package is skipped, so a killed batch picks up where
   it stopped. If the disk has less than 30 GB free (`DISK_FLOOR_GB`), the package is skipped.
2. **Download.** apkeep fetches the arm64 build from APKPure. That is usually an XAPK: a zip holding the base APK plus
   split APKs for each device type. Not on APKPure: logged as FAIL. The script doesn't go looking on mirror sites.
3. **Decompile.** `jadx --no-res -j 2` under `nice -n 19` turns the DEX code into `out/sources/**.java`. `--no-res`
   skips decoding the layout files, which saves time and disk. Zero Java files: FAIL.
4. **Keep the useful text files.** `android_assets.py` opens the bundle as plain data (it runs nothing inside it). It
   goes into each split APK and copies the small text assets that `--no-res` leaves out: `.json/.xml/.js/.html/.txt`
   under 2 MB from `assets/` and `res/raw/`. That is where bundled `mraid.js`, remote-config defaults and ad-unit maps
   live.
5. **Stamp it.** It also writes `meta.json`: package, store version (from the XAPK manifest), the APK's sha256
   fingerprint, the UTC decompile time and file counts.
6. **Pack and clean up.** The roughly 1 GB working folder becomes one zstd archive (`COPYFILE_DISABLE=1` keeps macOS
   `._` junk out). The APK and the working folder are deleted, and one line goes into `decompile.log`.

Why archive instead of keeping folders? A decompiled game is 20,000 to 70,000 small files. Twenty of them would fill the
disk and slow every search and backup. The archive is 20-60 MB, and a read unpacks only the folders it needs:
`zstd -dc arc | tar -xf - 'out/sources/com/applovin/*'`.

## The scan: from 20,000 files to "who runs the auction"

`scripts/android_scan.py` unpacks one archive at a time into `SCAN_TMP`, scans it, and deletes it. It looks only at file
paths and patterns in the text; it doesn't follow how the code calls itself. Each sheet answers one question:

| Sheet | Question it answers | How it detects it |
|---|---|---|
| Summary | One row per app: engine, mediator, wrapper, networks, scanners | Rolls up the sheets below |
| SDK inventory | Which of about 60 known SDKs are bundled | Folder-name match: `com/amazon/device/ads` = Amazon APS, `com/safedk` = AppLovin Ad Review, ... |
| Mediation adapters | Which mediator runs the auction, with which partners | Subfolders of `com/applovin/mediation/adapters/` (MAX), `com/google/ads/mediation/` (AdMob), `com/ironsource/adapters/` (LevelPlay); custom adapters found by their parent class (`extends MediationAdapterBase`) |
| Wrapper candidates | Which studio code sits on top of the mediator | App-side packages (outside the vendor list) that call `new MaxInterstitialAd(`, `new DTBAdRequest(`, `setLocalExtraParameter(`, `InterstitialAd.load(`, ... |
| SDK versions | Version of each SDK and adapter | `VERSION` / `SDK_VERSION = "..."` constants and `getVersion()` returns; known look-alikes flagged as "bundled library" |
| Ad renderers, All WebView packages, Classes | How each SDK renders HTML ads and where clicks go | WebView set-up per class: JS on, `setFocusable(false)`, touch overrides, `loadDataWithBaseURL` base URL, `mraid.js`, `ACTION_VIEW` / Custom Tab / in-app browser, teardown |
| Unknown packages | What the scan failed to recognise | Top-level packages with 30+ classes that match no known SDK |

### Reading the Summary: rules of thumb

- **Most adapters = the mediator.** MAX 22, AdMob 1: MAX runs the auction and AdMob is just one of its demand sources.
  If two mediators both have many adapters (MAX 19, AdMob 14), the studio's wrapper picks one at runtime, so read the
  wrapper.
- **Read the wrapper first.** The top wrapper candidate is usually the studio's own SDK. It decides who is asked first,
  retries, refresh and which loaded ad is shown.
- **Zero adapters on a game with ads.** The integration usually lives in the engine layer or uses an unusual mediator.
  Check engine and Unknown packages. An unknown package can often be named from the hostnames in its code.
- **Version traps.** One network's "2.8.4" is its bundled ExoPlayer and another's "1.5" is an SVG parser. A MAX adapter
  version is the network's version plus one digit: 11.1.1.0 = network version 11.1.1.

The scan's self-test builds a fake two-SDK archive and checks every one of these rules (custom adapters, the ExoPlayer
trap, wrapper detection, base URL). Run it with `python3 -I scripts/android_scan.py --selftest`.

## iOS: read the parts Apple leaves open

1. **Get the bundle without running it.** On an Apple-silicon Mac, iPhone apps install from the App Store and sit at
   `/Applications/<X>.app/Wrapper/<X>.app`. An unzipped `.ipa` works the same way.
2. **List the frameworks.** `ios_app_frameworks.sh` reads each framework's `Info.plist` (version, build) and asks otool
   for its cryptid. A 1.0 version is often a placeholder; the build number or a string in the binary has the real one.
3. **cryptid 0: decompile it directly.** `ios_decompile.sh <Name-version> <binary>` runs Ghidra without its window
   (`analyzeHeadless`) plus the `DecompileAll.java` script, which writes every function as pseudo-C with its address and
   recovered name into one `.c.zst`. Static libraries (`.a`) are split into their `.o` files first. One SDK per run,
   20-90 minutes. The script refuses encrypted binaries.
4. **cryptid 1: use the vendor's copy.** When an SDK is built into the encrypted main binary, `ios_sdk_fetch.py` finds
   the vendor's build of the same version on the public CocoaPods CDN (specs are filed under the md5 of the pod name),
   downloads it and lists the Mach-O files. Use the `ios-arm64` slice. Open-source SDKs (Prebid) are read from their git
   tag instead.
5. **No iOS bundle at all?** Use the same studio's Android build as the stand-in and say so.

Reading pseudo-C: grep for Objective-C selectors, which survive whole
(`-[DTBAdView webView:decidePolicyForNavigationAction:...]`). Run Swift names through `xcrun swift-demangle`. For taps,
look for `UITapGestureRecognizer` and `shouldRecognizeSimultaneouslyWithGestureRecognizer` (YES means the SDK and the web
view both see the tap). For click-outs, look for `openURL:` and `SKStoreProductViewController`.

## Targeted reads: one question, one SDK, three layers

The scan tells you what is in the app. A read tells you how it behaves. Each read unpacks only the folders it needs into
a scratch folder and deletes them once the note is written.

1. **Studio wrapper first.** Short, usually readable, and it makes the decisions: who is asked before the mediator
   (Amazon APS pre-bids), retry backoff, which loaded ad is shown, banner refresh, gates such as "no ads until 5 wins".
2. **Mediation adapters second.** Always readable, because the mediator loads them by name. They show exactly what each
   network gets: `collectSignal` (what goes into the bid request), `loadAd` (server parameters), local extras from the
   app. MAX tip: the adapter class sits one level above its network folder.
3. **Mediator core last.** The most obfuscated part. Go in with specific strings (table below), not by browsing. Map
   each obfuscated class to its role as you go (`t5` = waterfall runner). The next reader saves an hour.

### Starting points that survive obfuscation

| Anchor | Example | What it found |
|---|---|---|
| Log messages | "Starting waterfall for", "Clicking through video" | MAX waterfall runner; MAX click-through check |
| Task / thread names | "TaskProcessMediationWaterfall", "TaskCollectSignals" | The steps of one MAX ad load |
| Server JSON keys | "adapter_timeout_ms", "encoded_bid_id", "video_clickable" | Which class reads each server value |
| Settings tables | `x.a("fetch_next_ad_timeout_ms", 30000L)` | Every tunable and its default in one place |
| Endpoints | "1.0/mediate", host names | The class that builds each request |
| Enums and error codes | `EXPONENTIAL_RETRY`, -5001, 204 | Retry modes, "all networks failed", "no fill" |

### Amazon APS with MAX: three patterns

Check which one applies before answering "who asks Amazon".

| Pattern | What the code does |
|---|---|
| Wrapper pre-bid on every load | The wrapper calls `DTBAdRequest.loadAd`, passes Amazon's answer to MAX as a local extra, then calls MAX `loadAd()` |
| First load only | The same pre-bid behind a flag that is never reset; later loads go through MAX's Amazon adapter `collectSignal` |
| Amazon inside AdMob | No pre-bid; Amazon runs as an AdMob custom event in AdMob's waterfall |

Every read is written up as a note: the question, a two-line answer, the mechanism step by step with `file:line`, each
default with who can change it, the map of obfuscated classes to roles, and a list of what the code can't show. The
outline is in `assets/adstack_note_template.md`.

## Worked examples: what reads have explained

- **How one MAX ad load runs** (a public puzzle game; full page in `assets/example_page_meowdoku_waterfall.html`).
  Anchors: `TaskCollectSignals`, `1.0/mediate`, `TaskProcessMediationWaterfall`. The studio's wrapper asks Amazon first
  and calls MAX only after Amazon answers. MAX collects bid tokens and sends one request to the mediator's server, which
  runs the auction and returns an ordered list. The phone works down that list one network at a time; the first network
  to fill wins, and the phone compares no prices. 10 s timeout per network by default.
- **A tap fires the click pixel first.** The handler shown above. The same logic appears across several MAX versions,
  under different obfuscated names in each build. That is why a class map only holds for one version.
- **One click tracker per ad.** One SDK's VAST parser keeps only one `ClickTracking` URL per ad, the last one it reads.
  When a wrapper chain carries several buyers' `ClickTracking` URLs, they compete for that one slot and only the last one
  read ever fires.

The same method has been used for mediation SDKs on Android and iOS, in-house RTB renderers, close-button size
comparisons across SDKs, and WebView rendering scans across many apps.

## Dynamic checks: running the app to see what fires

Static reading can't tell you which branch runs. A dynamic run can, but only for one session, and it uses real ads:
impressions and clicks are billed to real advertisers. So it runs only with the requester's OK each time, sessions are
kept short, and every deliberate tap is logged with its UTC time.

| Set-up | Real ads? | Traffic visible? | Good for |
|---|---|---|---|
| iPhone app on the Mac + mitmproxy capture of that one process | Yes | Yes, except SDKs that pin their certificates (logged as `tls_fail`) | Fastest way to see real auctions |
| Android emulator (Google APIs image, API 33, rooted, mitmproxy CA as a system CA) | No. Test ads only | Yes | App flow, ad gates, layout, tap areas, the shape of SDK traffic |
| Real phone (not rooted) | Yes | No, only screen recording, logcat and the app's dev overlay | What a user actually sees |
| Emulator + replay of saved creatives (a hosts entry points the app at a local stand-in that serves saved VASTs into the app's own player) | Real creatives, unbilled | Yes | Tap-by-tap mechanics |

**What the capture records.** `proxy_capture_addon.py` writes one JSON line per request: UTC time, method, URL, status,
redirect target, content type, size, user agent, referer, sec-fetch, x-requested-with. Typical cuts: requests within
5 s of each logged tap versus with no tap nearby; WebView user agent (the creative fired it) versus okhttp/CFNetwork
(the SDK fired it); the referer, which shows the page origin the creative ran under.

**Why the emulator gets no real ads.** Ad networks spot emulators as invalid traffic and serve test ads. Faking device
identity to get paid ads would be evading invalid-traffic detection, so it is never done. Real creatives come from a
real phone, the iPhone build on the Mac, or replaying saved creatives into the app's own player.

More in `references/dynamic_checks.md`.

## Guardrails, and the reason for each

| Rule | Why |
|---|---|
| Static by default; dynamic runs need an OK each session | Running an app bills real advertisers and gets counted by real exchanges |
| `nice -n 19`, one app at a time, at most 3 parallel downloads and only on request, one SDK per Ghidra run | jadx and Ghidra can take over the laptop; Ghidra needs several GB of RAM for a big SDK |
| 30 GB free-disk floor; archive then delete | About 1 GB of working files per app while jadx runs |
| Archives, decompiled source, Ghidra output and captures stay in gitignored `data/`; share findings, never vendor code | Vendor source isn't yours to share; captures hold device ids and IPs |
| Downloaded apps are untrusted data: nothing from them is ever run, and Python reads them with `-I` | A planted file in a download could otherwise run as code |
| Say "the code path is present", not "it does X", unless traffic or a hard-coded default shows it runs | Server flags and A/B settings pick the branch |
| Check every version before generalising | The same SDK ships in many versions across apps, and behaviour changes between them |
| Undo proxy CA trust and phone settings afterwards; note the cleanup | A trusted interception certificate left on a machine is a standing security hole |

## What the code can never tell us

- **Server values.** The ad network's settings for each ad (`video_clickable`, close-button size), the studio's remote
  config, which A/B bucket a user falls in, floors and bidders per ad unit in the publisher's dashboard.
- **Which branch runs.** Code shows what is possible. Only traffic or a hard-coded default shows what actually runs, and
  one session shows direction, not rates.
- **Hidden layers.** Encrypted iOS main binaries (use the vendor's build instead), engine-layer logic (IL2CPP, Dart,
  Hermes), strings hidden by tools like StringFog or LIAPP, and certificate-pinned traffic.

## Commands

Scripts live in `scripts/`. Run from a project folder; outputs go to `data/` (raw) and `outputs/` (shareable).

```
S=app-teardown/scripts
$S/teardown.sh com.example.game
$S/android_decompile.sh com.example.game data/apps/decomp
SCAN_TMP=/private/tmp/scan python3 -I $S/android_scan.py data/apps/decomp com.example.game --out outputs/example_adstack_scan.xlsx
$S/ios_app_frameworks.sh "/Applications/Example.app" data/apps/ios_sdks/example_frameworks.tsv
python3 -I $S/ios_sdk_fetch.py AppLovinSDK --list
python3 -I $S/ios_sdk_fetch.py AppLovinSDK 13.6.0 data/apps/ios_sdks
$S/ios_decompile.sh AppLovinSDK-13.6.0 data/apps/ios_sdks/AppLovinSDK-13.6.0/path/to/ios-arm64/AppLovinSDK
python3 -I $S/android_scan.py --selftest
```

The `.app` name and the vendor binary path are examples: use the real names from the framework list and from
`ios_sdk_fetch.py`'s output. Set-up: `brew install apkeep jadx zstd ghidra openjdk@21 mitmproxy`.
