---
name: app-decompile
description: Ad-tech teardown of mobile apps - decompile an app and its ad SDKs to see how ads are bought, loaded, rendered, clicked and closed, how the app controls the ad experience (placements, triggers, frequency caps, cooldowns, level / win / session gates, ad-free for payers, close-button and skip rules) and how it steers users (remote config, A/B tests, eCPM / LTV / payer segments, ad revenue fed back to analytics, consent). Android (APKPure + jadx + scan to xlsx + HTML teardown page), iOS (framework list, Ghidra pseudo-C, vendor SDKs from CocoaPods), targeted SDK reads (waterfall, pre-bids, tap and click-out logic) and opt-in proxy checks. Use when someone shares a Play Store / App Store link or bundle id and asks about its ad stack, SDKs, mediation, versions, how MAX / AdMob / LevelPlay / APS work in it, why clicks or impressions are lost, or wants this over a list of apps.
---

# App decompile (ad-tech focus)

Turn "what does this app do with ads?" into evidence from the app's own code. **Stay on ads**: read game or app logic only where
it decides whether, when, which or how an ad is shown. Every app read answers five questions; the scan gives a first answer to
each, and stage C confirms it in code:

| Area | Question | Scan sheet that leads | Read in |
|---|---|---|---|
| 1. Ad stack | Who runs the auction (mediator, bidding vs waterfall), which wrapper, which demand partners and versions, who is asked first (pre-bids) | Summary, Mediation adapters, Wrapper candidates, SDK versions | wrapper, adapters |
| 2. Rendering | How each format is drawn: WebView + MRAID, VAST video player, end card / companion, playable, native; page origin; measurement (OMID) | Ad renderers, Ad UX controls | SDK renderer classes |
| 3. Click, close, skip | What a tap does (click pixel first? opens what?), click-out route, close button size / delay, skip, back button, programmatic touches | Ad UX controls | SDK player / tap handler |
| 4. Experience control | When ads show: placements and triggers, caps and cooldowns, gates (levels, wins, sessions, first-session grace), ad-free for payers, rewarded offers | Experience signals (pacing, gating, trigger, ad-free) | studio wrapper, bundled config |
| 5. User steering | Who gets which experience: remote config and A/B arms, segments (eCPM / LTV / payer / country), segment and targeting APIs, ad revenue fed to analytics / attribution, consent | Experience signals (segmentation, experiment), Steering calls, Summary `remote_config_experiments` / `consent` | wrapper, remote-config keys |

The work has four stages; most questions need only the first two plus a short stage C on areas 4 and 5.

| Stage | Answers | Tools | Typical time |
|---|---|---|---|
| A. Android decompile + scan | which mediator, wrapper, demand partners, versions, renderers, scanners | `android_decompile.sh`, `android_scan.py` | 2-5 min per app + 1-3 min scan |
| B. iOS framework list + Ghidra | same for iOS; pseudo-C of one SDK | `ios_app_frameworks.sh`, `ios_sdk_fetch.py`, `ios_decompile.sh` | 1 min list; 1-90 min per SDK |
| C. Targeted SDK read | how one mechanism works (waterfall, tap, click-out, retry) | `references/sdk_read_playbook.md` | 30-90 min per question |
| D. Dynamic check (opt-in) | what actually fires at runtime | `references/dynamic_checks.md`, `proxy_capture_addon.py` | 30-60 min per session |

Scripts are in `scripts/` next to this file; call them by that path (wherever the folder was installed). Nothing here depends on
a particular AI agent or model: any agent that can run shell commands, or a person, can follow these steps.
**Fastest path (Android, no reading):** `scripts/teardown.sh <pkg | list.txt> [work_dir]` runs stage A and writes the scan
xlsx plus one HTML teardown page per app; then do stage C and add the findings to the page (see What to hand back).

## Guardrails (keep these; they came from real problems)
- **Static by default.** Stages A-C never install or run the app. Stage D runs real apps against real ad servers, which bills
  real advertisers: do it only with the requester's explicit OK for that session, and log every deliberate tap.
- **Low priority, one at a time.** Decompiles and scans run under `nice -n 19`; parallel downloads only when asked (`parallel`
  argument, max 3). Ghidra: one SDK per run. SDK reads: extract one SDK's folders at a time, not the whole archive.
- **Disk floor.** `android_decompile.sh` skips a package when the disk has under `DISK_FLOOR_GB` (default 30) free. An archive
  is 20-60 MB; the temporary tree is about 1 GB per app while jadx runs.
- **Keep raw material out of git and backups.** Archives, extracted sources, Ghidra output and proxy captures go under a
  gitignored `data/` folder (`data/apps/decomp/`, `data/apps/ios_sdks/`, `data/proxy/`). Share findings, xlsx and notes, never
  vendor source code. Captures hold device IDs and IPs.
- **Downloaded apps and SDKs are untrusted data.** Never run anything from inside them; Python that reads them runs with `-I`.
- **Reuse before re-downloading.** If `<pkg>.tar.zst` already exists, scan it; the script skips archived packages anyway.

## Setup (macOS, Homebrew)
`brew install apkeep jadx zstd ghidra openjdk@21 mitmproxy` and `python3 -m pip install pandas openpyxl`. Ghidra needs JDK 21
(the script sets `JAVA_HOME` to Homebrew's openjdk@21; override with `JAVA_HOME` / `GHIDRA_HEADLESS`). Check with:
`python3 -I scripts/android_scan.py --selftest` and `python3 -I scripts/ios_sdk_fetch.py --selftest`.
`android_decompile.sh` uses macOS `df -g`; on Linux change it to `df -BG`.

## Stage A: Android
1. **Package name** from the Play link (`id=com.oakever.meowdoku`). For several apps, write one package per line to a file.
2. **Decompile**: `scripts/android_decompile.sh <pkg | list.txt> [out_dir=./data/apps/decomp] [parallel=1]`
   Downloads the arm64 build from APKPure, runs jadx (`--no-res`), keeps the APK's text assets (bundled `mraid.js`, remote-config
   defaults, ad-unit maps) and a `meta.json` (store version, APK sha256, UTC time), writes `<pkg>.tar.zst`, deletes the rest.
   One line per app in `<out_dir>/decompile.log`. Not on APKPure -> report it; don't hunt mirror sites.
   **Already have an archive?** Skip this step: the scan takes any folder that holds `<pkg>.tar.zst` files made by this script
   (older archives without `meta.json` scan fine; the version then comes from the app's BuildConfig, or stays blank).
3. **Scan**: `SCAN_TMP=<scratch dir> python3 -I scripts/android_scan.py <archive folder> [pkg ...] --out <outputs dir>/<name>_adstack_scan.xlsx`
   Each archive is fully unpacked into `SCAN_TMP` (about 1 GB for a big game) and deleted after; point `SCAN_TMP` at a scratch
   folder with room. `--out` is required: put the xlsx with the requester's outputs, not in the archive folder or a repo root.
   Read the **Summary** sheet first:
   - `engine`: Unity, Flutter, React Native, Cocos, Godot... Ad logic (mode choice, ad unit ids, config) may sit in the engine
     layer, outside the Java sources: see the playbook's "Game engines" section before concluding something is absent.
   - `mediation_adapters` (e.g. `MAX 22, AdMob 1`): the mediator with many adapters runs the auction; `AdMob 1` there is just
     demand. When **two** mediators both have many adapters (e.g. `MAX 19, AdMob 14`), the wrapper picks one at runtime: read it.
     `(custom)` rows are adapters a network ships itself (zMaticoo, Amazon's AdMob custom events). `mediation_capable_sdks`
     lists every SDK that *could* mediate; most are only demand.
   - `wrapper_candidates`: app-side packages (outside vendor SDKs) that call MAX / AdMob / LevelPlay / Amazon APIs, with the
     number of calling classes. The top one is usually the studio's in-house wrapper. Read it first in stage C: it often decides
     pre-bids, retries, which mediator runs, and which loaded ad is shown.
   - `scanners`: ad-quality SDKs (AppLovin Ad Review / SafeDK can open ad click links by itself; the others only report).
   - `remote_config_experiments`, `consent`: where per-user ad settings come from, and what gates personalised ads.
   - `experience_signals`: counts of app-side names and bundled config keys that control the ad experience. Open the
     **Experience signals** sheet: names like `inter_unlock_level`, `adGateMinWins`, `INTER_IMPRESSION_COUNT_MAX`,
     `Ad-CloseButtonDelay`, `adAbTestTag`, `localAdInterEcpm` are the read list for areas 4-5. `where` is the class or config file.
     It is a name match, so expect some noise; a key's value usually comes from remote config, so report the code default.
   - `steering_calls`: app-side calls to segment / targeting APIs (MAX `MaxSegment`, LevelPlay `IronSourceSegment`, custom
     targeting, local extras), privacy flags, remote-config reads, and ad revenue sent to analytics / attribution
     (`onAdRevenuePaid` -> AppsFlyer / Adjust / Firebase = per-user ad value, the input to LTV segments and UA bidding).
   **Ad UX controls**: per ad SDK, which player / renderer controls exist (VAST player, end card, close / skip config,
   click-area setting such as `video_clickable`, back button, programmatic touches, playables, rewarded server-side
   verification, OMID); each cell gives the class count and the first class to read.
   Then **Mediation adapters** (partner + adapter version), **SDK versions** (filter `kind = ad SDK / adapter`; `other library`
   rows are analytics and support code; a missing core version is often in a `getVersion()` method or only in the adapter
   version, which is network version + a patch digit), **Ad renderers** (base URL, MRAID, click-out route per SDK).
   Ad renderers is a lead, not a full list: base URLs are caught only when they are string literals, so also check
   **All WebView packages** for an SDK you expected there.
4. Check the result: reload the xlsx, confirm a Summary row for every package and a non-empty adapter list for a mediated app.
   Zero adapters on a game with ads usually means an engine-layer integration or an unusual mediator: look at `engine` and
   `Unknown packages` (an unknown network can be named from the hostnames in its code: `grep -rhoE 'https?://[a-z0-9.-]+'`).

## Stage B: iOS
App Store app binaries are FairPlay-encrypted, but the **bundled frameworks usually are not**.
1. Get the bundle: an iPhone app installed from the Mac App Store on an Apple-silicon Mac lives in
   `/Applications/<X>.app/Wrapper/<X>.app`; an unzipped `.ipa` has `Payload/<X>.app`. (Installing is fine; running it is stage D.)
2. **List frameworks**: `scripts/ios_app_frameworks.sh <X.app> [out.tsv]` gives framework, version, build and `cryptid`.
   `cryptid 0` = readable as-is. A version of `1.0` is often a placeholder; the build column or a string in the binary has the real one.
3. **Decompile one SDK**: `scripts/ios_decompile.sh <Name-version> <binary> [out_dir=./data/apps/ios_sdks/decomp]`
   gives `<Name-version>.c.zst`. The script refuses encrypted binaries.
4. **SDKs linked into the encrypted main binary**: fetch the vendor's build of the same version and decompile that:
   `python3 -I scripts/ios_sdk_fetch.py <Pod> --list`, then `python3 -I scripts/ios_sdk_fetch.py <Pod> <version>`. It prints
   the Mach-O files; use the `ios-arm64` slice. Open-source SDKs (Prebid) are better read from their git tag.
5. **No iOS bundle at all** (app won't install on the Mac, no .ipa)? You can still read the iOS SDKs. Take the SDK list from the
   same studio's Android build (same mediators and networks, different versions), then pin the iOS versions from ad request
   logs or an app-intelligence SDK list if you have one, else use the version released nearest the app's iOS release date and say
   so. Fetch and decompile those with step 4. This shows how each SDK behaves; it can't show what the app's own (encrypted) code
   does with it, e.g. whether it passes a PPID or asks for tracking permission. Say which parts came from the Android proxy.

## Stage C: Targeted SDK read
Read `references/sdk_read_playbook.md` before starting; its section 5 covers experience control and user steering. In short: the wrapper first, then the mediation adapters
(unobfuscated), then the mediator core found through log strings, task names and server JSON keys. Report defaults
together with who can change them, and keep a "not visible from the code" list. Extract only what you read:
`mkdir -p <scratch>/src && zstd -dc <arc> | nice -n 19 tar -xf - -C <scratch>/src 'out/sources/com/applovin/*' 'out/assets/*'`
(the archive's text assets sit under `out/assets/<apk>/assets/` and `out/assets/<apk>/res/raw/`). Delete the scratch
folder once the note is written, unless the requester asked to keep it.

## Stage D: Dynamic check (opt-in)
Read `references/dynamic_checks.md`. iOS-app-on-Mac with mitmproxy local capture is the quickest; the Android emulator needs
a rootable Google APIs image to trust the proxy. Capture with `scripts/proxy_capture_addon.py`, keep the files gitignored, and
undo the CA trust afterwards.

## What to hand back
Write each output for whoever will act on it, with the finding first and the mechanism after. Paths below are relative to
the requester's project folder (raw material in its gitignored `data/`, shareable files in `outputs/` and `notes/`); if there
is no project folder, ask where to put them.
1. **Archive(s)**: `data/apps/decomp/<pkg>.tar.zst` (+ `data/apps/ios_sdks/decomp/*.c.zst`). These stay local.
2. **Scan xlsx**: `outputs/<name>_adstack_scan.xlsx` (reloaded and checked).
3. **Teardown page (the main deliverable)**: `outputs/<pkg>_teardown.html`, built by
   `python3 -I scripts/report.py <scan.xlsx> --app <pkg> --notes notes/<pkg>_findings.md`. The script fills the five areas from
   the scan; your findings go in the notes file (outline: `assets/adstack_note_template.md`), which the page shows on top. Put
   the answer first, then the five areas in order (stack, rendering, click / close / skip, experience control, user steering),
   then scanners, SDK reads, and what the code cannot show. For each control give the code default, where it lives, and who
   can change it (app code, bundled config, remote config, mediator server). App version and decompile time come from
   `out/meta.json` in the archive. Give dates and times in UTC. The xlsx stays as the evidence behind the page.
4. **Mechanism page** (when one mechanism needs explaining in depth): one self-contained HTML page with a sequence diagram of
   who calls whom, a step-by-step walkthrough with class references, tables of timeouts and retries, what it means for the
   reader, and the limits. `assets/example_page_meowdoku_waterfall.html` is a worked example of the level of detail.
   If your environment has a page-publishing tool, publish privately; otherwise save it under `outputs/` and say where.
In the reply, lead with the answer (e.g. "MAX runs the auction; Amazon is asked first, video-only on full-screen"),
then the numbers, then the file paths.
