"""Scan workbook (from android_scan.py) -> one self-contained HTML teardown page per app: the five ad-experience areas (stack,
rendering, click/close/skip, experience control, user steering) filled from the scan, plus optional analyst notes on top.
No AI and no network needed; open the page in any browser. An agent (or a person) adds findings with --notes.

Usage: python3 -I report.py <scan.xlsx> [--app <package>] [--notes notes.md] [--out-dir <dir>]   (default: every app, next to the xlsx)
       python3 -I report.py --selftest
Notes markdown: '# ' / '## ' headings, '- ' bullets, **bold**, `code`, blank line = new paragraph. Put the answer first."""
import html, os, re, sys

AREAS = ["pacing", "gating", "trigger", "ad-free / payer"], ["segmentation", "experiment"]
CSS = """:root{color-scheme:light dark;--bg:light-dark(#fff,#111418);--ink:light-dark(#111,#e8eaed);--mut:light-dark(#555,#9aa0a6);--line:light-dark(#d9dce1,#2c3138);--soft:light-dark(#f4f6f8,#1a1e24);--acc:#0b7a53}
*{box-sizing:border-box;min-width:0}body{margin:0;background:var(--bg);color:var(--ink);font:15.5px/1.55 system-ui,-apple-system,Segoe UI,sans-serif}
main{max-width:1180px;margin:0 auto;padding:28px max(4vw,16px) 64px}h1{font-size:30px;line-height:1.1;margin:0 0 6px}h2{font-size:21px;margin:34px 0 8px;padding-top:12px;border-top:2px solid var(--ink)}
h3{font-size:16px;margin:18px 0 6px}p,li{max-width:80ch}.mut{color:var(--mut);font-size:13.5px}code{font:13px ui-monospace,Menlo,monospace;background:var(--soft);padding:1px 4px;border-radius:3px;overflow-wrap:anywhere}
.box{background:var(--soft);border-left:4px solid var(--acc);padding:12px 16px;margin:12px 0}.scroll{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:13.5px;margin:6px 0}
th,td{text-align:left;vertical-align:top;padding:6px 8px;border-bottom:1px solid var(--line)}th{border-bottom:2px solid var(--line)}td.c{color:var(--acc);font-weight:700}
.kv{display:grid;grid-template-columns:minmax(0,220px) minmax(0,1fr);gap:4px 14px}.kv b{font-weight:600}nav a{margin-right:12px}"""


def esc(v):
    return "" if v is None or (isinstance(v, float) and v != v) else html.escape(str(v))


def md(text):
    """Tiny markdown -> HTML (headings, bullets, bold, code, paragraphs); input is escaped first."""
    out, para, items = [], [], []
    inline = lambda s: re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", re.sub(r"`([^`]+)`", r"<code>\1</code>", esc(s)))
    def flush():
        if para: out.append("<p>" + inline(" ".join(para)) + "</p>"); para.clear()
        if items: out.append("<ul>" + "".join(f"<li>{inline(i)}</li>" for i in items) + "</ul>"); items.clear()
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("#"):
            flush(); out.append(f"<h3>{inline(s.lstrip('#').strip())}</h3>")
        elif s.startswith(("- ", "* ")):
            if para: flush()
            items.append(s[2:])
        elif not s:
            flush()
        else:
            if items: flush()
            para.append(s)
    flush()
    return "\n".join(out)


def table(rows, cols, labels=None):
    if not rows:
        return '<p class="mut">None found by the scan.</p>'
    head = "".join(f"<th>{esc(l)}</th>" for l in (labels or cols))
    body = "".join("<tr>" + "".join(f"<td>{esc(r.get(c))}</td>" for c in cols) + "</tr>" for r in rows)
    return f'<div class="scroll"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def page(app, sh, notes=""):
    rows = lambda name: [r for r in sh.get(name, []) if r.get("app") == app]
    s = rows("Summary")[0]
    first = lambda v: (str(v).split(",")[0].strip() if v and str(v) == str(v) else "")
    mediator = first(s.get("mediation_adapters")) or "no mediation adapters found"
    wrapper = first(s.get("wrapper_candidates"))
    exp = rows("Experience signals")
    count = lambda cats: sum(1 for r in exp if r["category"] in cats)
    ux = rows("Ad UX controls"); ux_cols = [c for c in (sh.get("Ad UX controls") or [{}])[0] if c not in ("app", "sdk")]
    ux_tab = table([{**r, **{c: ("yes · " + str(r[c]).split(": ", 1)[-1]) if r.get(c) and str(r[c]) != "nan" else "" for c in ux_cols}} for r in ux],
                   ["sdk"] + ux_cols, ["Ad SDK"] + ux_cols) if ux else table([], [])
    rend = [r for r in rows("Ad renderers")]
    by_cat = lambda cats: "".join(f"<h3>{esc(c)} ({sum(1 for r in exp if r['category'] == c)})</h3>" + table([r for r in exp if r["category"] == c], ["name", "source", "where", "hits"], ["Name", "Found in", "Where", "Hits"]) for c in cats)
    kv = lambda pairs: '<div class="kv">' + "".join(f"<b>{esc(k)}</b><span>{esc(v) or '<span class=mut>none found</span>'}</span>" for k, v in pairs) + "</div>"
    read_next = [f"The wrapper <code>{esc(wrapper.split(' (')[0])}</code>: show decisions, pre-bids, retries." if wrapper and not wrapper.startswith("none") else "No app-side wrapper found: check the engine layer (Unity / Flutter / React Native) before concluding."]
    names = lambda c: [esc(r["name"]) for r in exp if r["category"] == c][:5]
    read_next += [f"{esc(c)}: <code>{'</code>, <code>'.join(names(c))}</code>" for c in AREAS[0] + AREAS[1] if names(c)]
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(app)} ad teardown</title><style>{CSS}</style></head><body><main>
<h1>{esc(app)}: ad experience teardown</h1>
<p class="mut">Version {esc(s.get('version')) or '?'} · engine {esc(s.get('engine'))} · {esc(s.get('java_files'))} Java files · static scan of decompiled code (what the code can do; live values come from servers and remote config)</p>
<nav class="mut"><a href="#stack">1 Stack</a><a href="#render">2 Rendering</a><a href="#click">3 Click/close/skip</a><a href="#control">4 Experience control</a><a href="#steer">5 User steering</a><a href="#limits">Limits</a></nav>
{('<h2>Findings</h2>' + md(notes)) if notes.strip() else ''}
<div class="box"><b>Scan in one line:</b> mediator {esc(mediator)}{', wrapper ' + esc(wrapper) if wrapper and not wrapper.startswith('none') else ''};
experience controls found: {count(AREAS[0])} (pacing, gating, triggers, ad-free); user-steering signals: {count(AREAS[1])} names + {len(rows('Steering calls'))} kinds of steering call.</div>
<h3>Read next</h3><ul>{''.join(f'<li>{x}</li>' for x in read_next)}</ul>
<h2 id="stack">1. Ad stack</h2>{kv([('Mediation adapters', s.get('mediation_adapters')), ('Wrapper candidates', s.get('wrapper_candidates')), ('Mediation-capable SDKs', s.get('mediation_capable_sdks')), ('Ad networks', s.get('ad_networks')), ('Ad-quality scanners', s.get('scanners')), ('Verification', s.get('verification')), ('Unknown big packages', s.get('unknown_big_packages'))])}
<h3>Mediation adapters</h3>{table(rows('Mediation adapters'), ['mediation', 'adapter', 'version'], ['Mediator', 'Adapter', 'Version'])}
<h3>Ad SDK versions</h3>{table([r for r in rows('SDK versions') if r.get('kind') == 'ad SDK / adapter'], ['file', 'constant', 'version'], ['Where', 'Constant', 'Version'])}
<h2 id="render">2. Rendering</h2><p>HTML ads: SDK packages that set up an ad WebView (MRAID, base URL = page origin the creative sees, click-out route).</p>
{table(rend, ['sdk_package', 'classes', 'mraid.js', 'loadDataWithBaseURL', 'baseurls', 'external browser', 'custom tab', 'in-app browser'], ['SDK package', 'Classes', 'mraid.js', 'Base URL set', 'Base URLs', 'External browser', 'Custom tab', 'In-app browser'])}
<h2 id="click">3. Click, close and skip (ad UX controls per SDK)</h2><p>Each cell: present, with the class count and the first class to read. Leads, not verdicts: read the class to see what a tap actually does.</p>{ux_tab}
<h2 id="control">4. Experience control: when ads show</h2><p>App-side names and bundled config keys that pace, gate, trigger or switch off ads. Values in code are defaults; remote config usually overrides them.</p>{by_cat(AREAS[0])}
<h2 id="steer">5. User steering: who gets which experience</h2>{kv([('Remote config / A/B tools', s.get('remote_config_experiments')), ('Consent / CMP', s.get('consent'))])}
<h3>Steering calls</h3>{table(rows('Steering calls'), ['kind', 'classes', 'packages'], ['Kind', 'Classes', 'Where (top packages)'])}{by_cat(AREAS[1])}
<h2 id="limits">Limits</h2><ul><li>Static scan: shows code that exists, not which branch runs for which user.</li><li>Server-side values are not in the app: auction ranking and floors, remote-config values, A/B arm sizes, per-ad settings.</li>
<li>Names are matched by pattern, so expect some noise; engine-layer code (Unity IL2CPP, Flutter, React Native) is not scanned.</li></ul>
<p class="mut">Generated by app-decompile report.py from the scan workbook.</p></main></body></html>"""


def load(xlsx):
    import pandas as pd
    return {k: v.where(v.notna(), None).to_dict("records") for k, v in pd.read_excel(xlsx, sheet_name=None).items()}


def main(a):
    opt = lambda k, d=None: a[a.index(k) + 1] if k in a else d
    xlsx = a[0]; sh = load(xlsx); notes = open(opt("--notes")).read() if opt("--notes") else ""
    apps = [opt("--app")] if opt("--app") else [r["app"] for r in sh["Summary"]]
    out = opt("--out-dir", os.path.dirname(os.path.abspath(xlsx)))
    paths = []
    for app in apps:
        p = os.path.join(out, f"{app}_teardown.html"); open(p, "w").write(page(app, sh, notes)); paths.append(p); print("wrote", p)
    return paths


def selftest():
    import pandas as pd, tempfile
    with tempfile.TemporaryDirectory() as t:
        x = os.path.join(t, "scan.xlsx")
        with pd.ExcelWriter(x) as w:
            pd.DataFrame([{"app": "com.test.app", "version": "1.2.3", "engine": "Unity", "java_files": 42, "mediation_adapters": "MAX 22, AdMob 1",
                           "wrapper_candidates": "com/studio/game/ads (3)", "remote_config_experiments": "Firebase Remote Config", "consent": "Google UMP"}]).to_excel(w, sheet_name="Summary", index=False)
            pd.DataFrame([{"app": "com.test.app", "mediation": "MAX", "adapter": "amazonadmarketplace", "version": "11.1.1.0"}]).to_excel(w, sheet_name="Mediation adapters", index=False)
            pd.DataFrame([{"app": "com.test.app", "category": "gating", "name": "adGateMinWins", "source": "code", "where": "com/studio/game/ads", "hits": 2},
                          {"app": "com.test.app", "category": "segmentation", "name": "ad_<script>tier", "source": "bundled config", "where": "x.json", "hits": 1}]).to_excel(w, sheet_name="Experience signals", index=False)
            pd.DataFrame([{"app": "com.test.app", "sdk": "AppLovin MAX", "click area setting": "1: com/applovin/impl/v1.java", "VAST player": None}]).to_excel(w, sheet_name="Ad UX controls", index=False)
            pd.DataFrame([{"app": "com.test.app", "kind": "segment API (MAX)", "classes": 1, "packages": "com/studio/game/ads (1)"}]).to_excel(w, sheet_name="Steering calls", index=False)
        n = os.path.join(t, "n.md"); open(n, "w").write("# Answer\nMAX runs the auction.\n\n- gate: **5 wins**, key `adGateMinWins`\n")
        h = open(main([x, "--notes", n, "--out-dir", t])[0]).read()
        for want in ("1. Ad stack", "5. User steering", "mediator MAX 22", "adGateMinWins", "yes · com/applovin/impl/v1.java", "Firebase Remote Config",
                     "<h3>Answer</h3>", "<b>5 wins</b>", "<code>adGateMinWins</code>", "segment API (MAX)", "The wrapper <code>com/studio/game/ads</code>"):
            assert want in h, want
        assert "<script>" not in h and "ad_&lt;script&gt;tier" in h, "names must be escaped"
    print("selftest ok")


if __name__ == "__main__":
    a = sys.argv[1:]
    if a == ["--selftest"]: selftest(); sys.exit()
    if not a or a[0] in ("-h", "--help"): sys.exit(__doc__)
    main(a)
