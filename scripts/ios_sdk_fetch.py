"""Fetch a vendor iOS SDK build from its CocoaPods spec (public CDN, no CocoaPods install needed), for SDKs that sit inside an
encrypted app binary. Only http zip/tar sources are downloaded; git sources are printed for a manual `git clone --depth 1 -b <tag>`.

Usage: python3 -I ios_sdk_fetch.py <PodName> --list                 versions on the CDN
       python3 -I ios_sdk_fetch.py <PodName> [version] [dest=./data/apps/ios_sdks]   download + unpack, print Mach-O binaries found
       python3 -I ios_sdk_fetch.py --selftest
Common pods: AppLovinSDK, AmazonPublisherServicesSDK (DTBiOSSDK), BidMachine, FBAudienceNetwork, Google-Mobile-Ads-SDK, InMobiSDK,
             IronSourceSDK, VungleAds, UnityAds, MolocoSDKiOS, HyBid, Fyber_Marketplace_SDK, ChartboostSDK, PrebidMobile, AppsFlyerFramework.
"""
import hashlib, json, os, subprocess, sys

CDN = "https://cdn.cocoapods.org"


def shard(pod):
    h = hashlib.md5(pod.encode()).hexdigest()  # CocoaPods trunk shards specs by the first 3 hex chars of md5(name)
    return h[0], h[1], h[2]


def get(url):
    # curl, not urllib: it follows redirects (specs live on GitHub) and trusts the system keychain, which corporate TLS inspection needs
    return subprocess.run(["curl", "-fsSL", "--max-time", "600", "-A", "app-decompile-skill", url], capture_output=True, check=True).stdout


def vkey(v):
    """Numeric version order (the CDN list is not sorted: 6.9.5 would come after 13.x)."""
    import re
    return [(0, int(x), "") if x.isdigit() else (1, 0, x) for x in re.split(r"[.\-+]", v)]


def versions(pod):
    a, b, c = shard(pod)
    for line in get(f"{CDN}/all_pods_versions_{a}_{b}_{c}.txt").decode().splitlines():
        name, *vs = line.split("/")
        if name == pod:
            return sorted(vs, key=vkey)
    return []


def spec(pod, ver):
    a, b, c = shard(pod)
    return json.loads(get(f"{CDN}/Specs/{a}/{b}/{c}/{pod}/{ver}/{pod}.podspec.json"))


def machos(root):
    out = []
    for d, _, fs in os.walk(root):
        for f in fs:
            p = os.path.join(d, f)
            if os.path.islink(p) or os.path.getsize(p) < 4096: continue
            with open(p, "rb") as h: head = h.read(8)
            if head[:4] in (b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe") or head == b"!<arch>\n":
                out.append(p)
    return sorted(out)


def fetch(pod, ver=None, dest="data/apps/ios_sdks"):
    vs = versions(pod)
    if not vs: sys.exit(f"{pod}: not on the CocoaPods CDN (check the exact pod name, case matters)")
    ver = ver or vs[-1]
    if ver not in vs: sys.exit(f"{pod} {ver} not found; latest: {', '.join(vs[-8:])}")
    src = spec(pod, ver).get("source", {})
    if "http" not in src:
        print(f"{pod} {ver}: source is {src} -> clone it manually (git clone --depth 1 -b <tag> <url>)"); return []
    url = src["http"]; out = os.path.join(dest, f"{pod}-{ver}"); os.makedirs(out, exist_ok=True)
    arc = os.path.join(dest, f"{pod}-{ver}" + (".zip" if ".zip" in url else ".tar.gz"))
    if not os.path.exists(arc):
        print("downloading", url); open(arc, "wb").write(get(url))
    # vendor archives are untrusted data: unpack into their own folder, never run anything from inside them
    subprocess.run(["unzip", "-q", "-o", arc, "-d", out] if arc.endswith(".zip") else ["tar", "-xzf", arc, "-C", out], check=True)
    bins = machos(out)
    print(f"{pod} {ver}: {len(bins)} Mach-O binaries (pick the ios-arm64 slice for Ghidra):")
    for b in bins: print("  ", b)
    return bins


if __name__ == "__main__":
    a = sys.argv[1:]
    if a == ["--selftest"]:
        assert shard("AppLovinSDK") == tuple(hashlib.md5(b"AppLovinSDK").hexdigest()[:3])
        assert sorted(["6.9.5", "13.6.0", "13.10.1", "13.6.0-beta"], key=vkey)[-1] == "13.10.1"
        vs = versions("AppLovinSDK"); assert vs and vs[-1].split(".")[0].isdigit() and int(vs[-1].split(".")[0]) >= 13, vs[-5:]
        s = spec("AppLovinSDK", vs[-1]); assert "http" in s["source"], s["source"]
        print("selftest ok: AppLovinSDK latest", vs[-1], "->", s["source"]["http"]); sys.exit()
    if not a: sys.exit(__doc__)
    if a[1:2] == ["--list"]:
        print(" ".join(versions(a[0]))); sys.exit()
    fetch(a[0], a[1] if len(a) > 1 else None, a[2] if len(a) > 2 else "data/apps/ios_sdks")
