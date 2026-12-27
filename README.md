# app-decompile: ad-tech teardown of mobile apps

Point it at a Play Store or App Store app (or a bundle id) and find out what the app does with ads. It downloads and decompiles
the app, reads its ad SDKs and the app developer's own ad code, and answers five questions:

| Area | What you learn |
|---|---|
| 1. Ad stack | Who runs the auction (AppLovin MAX, AdMob, LevelPlay, ...), bidding vs waterfall, the developer's wrapper, demand partners and versions, who is asked first (Amazon APS pre-bids) |
| 2. Rendering | How each format is drawn: WebView + MRAID, VAST video player, end cards, playables, native; page origin; OM SDK measurement |
| 3. Click, close, skip | What a tap does (click pixel first? what opens?), click-out route, close-button size and delay, skip, back button, programmatic touches |
| 4. Experience control | When ads show: placements and triggers, frequency caps and cooldowns, gates (level, wins, sessions, first-session grace), ad-free for payers, rewarded offers |
| 5. User steering | Who gets which experience: remote config and A/B arms, segments by eCPM / LTV / payer / country, MAX and LevelPlay segment APIs, ad revenue fed back to analytics and attribution, consent |

The result is an HTML teardown page per app (opens in any browser), backed by a scan workbook (xlsx) with the evidence.

## How it works (overview)

- **Android comes back almost whole.** The arm64 build is downloaded (apkeep, APKPure) and jadx turns its bytecode back into
  near-original Java. Small text assets (bundled `mraid.js`, remote-config defaults, ad-unit maps) are kept, everything is packed
  into one `.tar.zst` per app, and the APK is deleted.
- **Obfuscation renames code but leaves strings.** Class names become meaningless, but log messages, server JSON keys, system
  calls, the SDK's public API and adapters loaded by name all survive, so every read starts from those.
- **iOS is machine code, and partly encrypted.** The App Store encrypts the main binary but usually not the bundled frameworks.
  Readable frameworks go through Ghidra to pseudo-C; for an SDK compiled into the encrypted binary, the vendor's own build of the
  same version is fetched from CocoaPods and read in its place.
- **The scan** turns each archive into a workbook from file paths and text patterns: which SDKs are bundled, which mediator runs
  the auction, which developer wrapper sits on top, versions, and how ads are rendered.
- **A targeted read** answers one question about one SDK in three layers: the developer's wrapper first, the mediation adapters
  second, the obfuscated mediator core last.
- **A dynamic check** (opt-in) runs the app through a proxy to see which branch actually fires. It uses real, billed ads, so it
  needs an OK every session.
- **The limit:** code shows what *can* happen. Server-side settings, remote config and A/B buckets decide what *does* happen.

**New to decompiling?** Read [docs/how-it-works.md](docs/how-it-works.md) first: a round trip on a small example (source, bytecode,
decompiled, obfuscated, iPhone machine code), each pipeline step by step, how obfuscated SDK code is read, dynamic checks,
guardrails and their reasons, and what the code can never tell you.

## Install the tools (once)

```
git clone git@github.com:sibi20302/app-teardown.git
brew install apkeep jadx zstd ghidra openjdk@21 mitmproxy
python3 -m pip install pandas openpyxl
python3 -I app-teardown/scripts/android_scan.py --selftest
python3 -I app-teardown/scripts/report.py --selftest
```
The repository is private, so cloning needs access to it. Update later with `git -C app-teardown pull`.

## Use it: pick one of four ways

**1. No AI at all.** One command decompiles, scans and writes the page:
```
app-teardown/scripts/teardown.sh com.example.game
```
Output in `./app-teardown/outputs/`: `com.example.game_adstack_scan.xlsx` and `com.example.game_teardown.html`. It also takes a
text file with one package per line, and resumes where it stopped. Add your own findings to the page with
`python3 -I app-teardown/scripts/report.py <scan.xlsx> --app <package> --notes my_findings.md`.

**2. OpenAI Codex CLI.** Codex reads the same `SKILL.md` format. Install it as a Codex skill:
```
git clone git@github.com:sibi20302/app-teardown.git ~/.codex/skills/app-decompile
```
Or open Codex inside the cloned folder: `AGENTS.md` points it to `SKILL.md`. Then ask, for example: "what's the ad stack in
com.example.game, and when does a new user first see an interstitial?"

**3. Claude Code.** Clone into `~/.claude/skills/app-decompile` (or a project's `.claude/skills/`). The skill loads by itself
when you ask about an app's ads.

**4. Any other agent or chat model.** Give it `SKILL.md` and `references/sdk_read_playbook.md` as instructions, and let it run the
scripts (or run them yourself and paste the output back). Nothing in the kit needs a particular AI model or API.

Example asks: "what's the ad stack in <link>?", "when does a new user first see an interstitial in this app, and how often
after?", "how does MAX pick the winner here?", "does this app treat payers or high-eCPM users differently?", "what happens when a
user taps the video?".

## Run the steps by hand

```
S=app-teardown/scripts
$S/android_decompile.sh com.example.game data/apps/decomp
SCAN_TMP=/tmp/scan python3 -I $S/android_scan.py data/apps/decomp com.example.game --out outputs/example_adstack_scan.xlsx
python3 -I $S/report.py outputs/example_adstack_scan.xlsx --out-dir outputs
$S/ios_app_frameworks.sh "/Applications/Example.app"
python3 -I $S/ios_sdk_fetch.py AppLovinSDK --list
```

Notes:
- On macOS `/usr/bin/java` is a placeholder. The scripts point Ghidra at Homebrew's JDK 21; if you run `jadx` or other Java
  tools by hand and see "Unable to locate a Java Runtime", first run
  `export JAVA_HOME=$(brew --prefix openjdk@21)/libexec/openjdk.jdk/Contents/Home`.
- Linux works for the Android steps; change `df -g` to `df -BG` in `scripts/android_decompile.sh`.
- iOS needs an Apple-silicon Mac (iPhone apps install from the App Store) or an unzipped `.ipa`.
- `python3 -I scripts/ios_sdk_fetch.py --selftest` checks the iOS vendor-SDK download (needs internet).

## The scan workbook

One row per app in Summary, then:

| Sheet | Shows |
|---|---|
| Summary | engine, mediator (adapter counts), wrapper, ad networks, scanners, remote config / A/B tools, consent, experience-signal and steering-call counts |
| Ad UX controls | per ad SDK: VAST player, end card, close / skip config, click-area setting, back button, programmatic touches, playables, rewarded verification, OMID (class count + first class to read) |
| Experience signals | app-side names and bundled config keys that control ads, by category: pacing, gating, trigger, ad-free / payer, segmentation, experiment |
| Steering calls | app-side calls to segment / targeting APIs, privacy flags, remote-config reads, ad revenue sent to analytics / attribution |
| Mediation adapters, Wrapper candidates, SDK versions, SDK inventory | the ad stack |
| Ad renderers, All WebView packages, Classes | how HTML ads are rendered and where clicks go |
| Unknown packages | big packages that match no known SDK (in-house wrappers, missing networks) |

Experience signals are a name match on code that developers rarely obfuscate: they are leads to read, with some noise, and the
live values usually come from remote config.

## What's inside

| Path | What it is |
|---|---|
| `SKILL.md` | The method, for any agent or person: the five areas, four stages, guardrails, what to hand back |
| `AGENTS.md` | Pointer for coding agents (Codex, Cursor, ...) to `SKILL.md` |
| `scripts/teardown.sh` | One command: decompile -> scan -> HTML page |
| `scripts/android_decompile.sh` | APKPure download (apkeep) -> jadx -> text assets + meta.json -> one `.tar.zst` per app |
| `scripts/android_assets.py` | Helper: copies config / JS / HTML assets out of the APK bundle and writes meta.json |
| `scripts/android_scan.py` | Archive(s) -> ad-stack and ad-experience xlsx (`--selftest`) |
| `scripts/report.py` | Scan xlsx (+ optional findings markdown) -> HTML teardown page per app (`--selftest`) |
| `scripts/ios_app_frameworks.sh` | Lists an iOS app's frameworks, versions and whether each is encrypted |
| `scripts/ios_sdk_fetch.py` | Downloads a vendor's iOS SDK build of a given version from the CocoaPods CDN |
| `scripts/ios_decompile.sh` + `scripts/ghidra/DecompileAll.java` | Ghidra headless -> pseudo-C of one SDK binary |
| `scripts/proxy_capture_addon.py` | mitmproxy add-on: one JSON line per request, for dynamic checks |
| `docs/how-it-works.md` | The explainer: how decompiling works, each pipeline, reading obfuscated code, dynamic checks, guardrails, limits |
| `references/sdk_read_playbook.md` | How to read obfuscated SDK code; section 5 = experience control and user steering |
| `references/dynamic_checks.md` | Running the app through a proxy (iOS on Mac, Android emulator), and the limits |
| `assets/adstack_note_template.md` | Outline for the findings that go on top of the teardown page |
| `assets/example_page_meowdoku_waterfall.html` | Worked example of an in-depth mechanism page (AppLovin MAX waterfall in a public game) |

## Ground rules (built into SKILL.md)

- Static by default: decompiling never installs or runs the app. Running an app (dynamic checks) talks to real ad servers and
  bills real advertisers, so it needs the requester's OK every time, and every deliberate tap is logged.
- Downloaded apps and SDKs are untrusted data: nothing from inside them is ever executed.
- Keep archives, decompiled source and captures out of git and out of anything you share; share findings, not vendor code.
  Captures contain device ids and IP addresses.
- Static code shows what *can* happen; server-side settings decide what *does* happen. Findings say which one they are.
- Respect app and SDK licence terms and the law where you are; this is for interoperability and ad-quality research.

## Contributing

Make the change on a branch, run both `--selftest` commands, and open a pull request into `main`.
