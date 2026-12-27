# <App name> (<package / App Store id>) ad experience teardown, <YYYY-MM-DD>

Source: <archive path>, version <x.y.z> (<APK sha256 first 12>), decompiled <UTC time> (all three from out/meta.json in the archive). Static read<, plus dynamic check on <date> (UTC window)>.

## In one paragraph
<Who runs the auction and through which wrapper; how ads are drawn and what a tap / close does; when a user first sees each format and how often; who gets a different experience and why. Lead with the one thing that matters for the question asked.>

## 1. Ad stack
- Mediator(s): <MAX 13.2.0 with 22 adapters; AdMob present as demand only; bidding vs waterfall> (scan: Mediation adapters)
- Publisher wrapper: <package, version, what it controls: pre-bids, retries, show selection, refresh>
- Pre-bids / who is asked first: <e.g. Amazon APS before every MAX load, video-only on full-screen>

| Partner | SDK version | Adapter version | Formats | Notes |
|---|---|---|---|---|

## 2. Rendering (per format)
| Format | Renderer (SDK, class) | WebView + MRAID / VAST player / native / playable | End card | Page origin (base URL) | OMID |
|---|---|---|---|---|---|

## 3. Click, close and skip
| Format / SDK | What a tap does (pixel first? opens?) | Click-out route | Close (size, delay) | Skip | Back button | Notes |
|---|---|---|---|---|---|---|

## 4. Experience control (when ads show)
| Control | Format | Key / field (where) | Code default | Who can change it |
|---|---|---|---|---|
| Trigger / placement | | | | |
| Cap / cooldown | | | | |
| Gate (level / wins / session / first-session grace) | | | | |
| Ad-free for payers | | | | |
| Rewarded offers | | | | |

## 5. User steering (who gets which experience)
- Remote config / A/B: <tool, fetch timing, bundled fallback, ad keys per arm, how a user is assigned>
- Segments sent to the ad stack: <MaxSegment / IronSourceSegment / custom targeting: which fields>
- Value-based rules in the app: <stored eCPM / LTV / payer / country -> which unit, floor tier or frequency>
- Ad revenue feedback: <onAdRevenuePaid -> AppsFlyer / Adjust / Firebase, which fields>
- Consent and age: <CMP, flags set, effect on personalised ads and partners>
- Experience red flags (possible cases unless observed): <long no-close, close-styled click-out, back disabled, ad on game-button tap, ...>

## Ad quality, verification, analytics
<Scanners (which ones open ad URLs themselves), OMID, attribution SDKs.>

## SDK read: <question>   (repeat per read)
- Answer: <two lines>
- Mechanism, step by step, with class references (`path/Class.java` or obfuscated `impl/t5` = waterfall runner)
- Defaults and who can change them (app code / bundled config / remote config / mediator server)
- Obfuscated class map: <impl/j5 = request to server, impl/t5 = waterfall runner, ...>

## What the code cannot tell us
- <server-side ranking and floors, remote config values, A/B arm sizes, which branch runs, per-ad server settings, other platform's build>

## Files
- Archive, scan xlsx, page link; extracted read folder (scratch: delete after the read unless asked to keep it)
