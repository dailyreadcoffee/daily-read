#!/usr/bin/env python3
"""Publish today's Daily Read videos to Instagram (run by GitHub Actions).

  python3 tools/post_instagram.py reel    # morning: the 15 s Reel with the reading caption
  python3 tools/post_instagram.py story   # evening: the narrated short story
  python3 tools/post_instagram.py auto    # picks by Pacific time (before 2 pm = reel)

Uses the Instagram API with Instagram Login. Token handling:
  - secret IG_TOKEN: the first long-lived token (only read if no saved state yet)
  - secret IG_STATE_KEY: passphrase that encrypts tools/ig_state.enc, which
    holds the current token; it is refreshed every 7 days so it never expires.
Records what was posted in posts/posted.json so nothing is posted twice.
"""
import json, os, subprocess, sys, time, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = "https://dailyreadcoffee.com/"
API = "https://graph.instagram.com"
STATE = os.path.join(ROOT, "tools", "ig_state.enc")
POSTED = os.path.join(ROOT, "posts", "posted.json")

def http(method, url, params=None, tries=3):
    data = None
    if params and method == "GET": url += "?" + urllib.parse.urlencode(params)
    elif params: data = urllib.parse.urlencode(params).encode()
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data=data, method=method), timeout=60) as r:
                return json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            body = e.read().decode(errors="replace")
            if e.code < 500 or i == tries - 1:
                raise SystemExit(f"{method} {url.split('?')[0]} -> {e.code}: {body[:400]}")
        except urllib.error.URLError:
            if i == tries - 1: raise
        time.sleep(5 * (i + 1))

def openssl(args, inp):
    return subprocess.run(["openssl", "enc", "-aes-256-cbc", "-pbkdf2", "-iter", "200000", "-a", "-A", *args,
                           "-pass", "env:IG_STATE_KEY"], input=inp, capture_output=True, check=True).stdout

def load_state():
    if os.path.exists(STATE):
        return json.loads(openssl(["-d"], open(STATE, "rb").read()))
    tok = os.environ.get("IG_TOKEN", "").strip()
    if not tok: raise SystemExit("No IG_TOKEN secret and no saved state.")
    return {"token": tok, "refreshed": "1970-01-01"}

def save_state(st):
    open(STATE, "wb").write(openssl([], json.dumps(st).encode()))

def maybe_refresh(st):
    last = datetime.fromisoformat(st["refreshed"]).replace(tzinfo=timezone.utc)
    if datetime.now(timezone.utc) - last < timedelta(days=7): return False
    r = http("GET", API + "/refresh_access_token", {"grant_type": "ig_refresh_token", "access_token": st["token"]})
    st["token"] = r["access_token"]; st["refreshed"] = datetime.now(timezone.utc).date().isoformat()
    print("Token refreshed; valid for", r.get("expires_in", "?"), "seconds")
    return True

def wait_live(url, minutes=15):
    end = time.time() + minutes * 60
    while time.time() < end:
        try:
            with urllib.request.urlopen(urllib.request.Request(url, method="HEAD"), timeout=30) as r:
                if r.status == 200: return
        except Exception:
            pass
        time.sleep(20)
    raise SystemExit(f"Not live yet: {url}")

def publish_reel(token, uid, video_url, caption):
    c = http("POST", f"{API}/{uid}/media", {"media_type": "REELS", "video_url": video_url, "caption": caption,
                                            "share_to_feed": "true", "access_token": token})
    cid = c["id"]
    for _ in range(60):
        s = http("GET", f"{API}/{cid}", {"fields": "status_code,status", "access_token": token})
        if s.get("status_code") == "FINISHED": break
        if s.get("status_code") in ("ERROR", "EXPIRED"): raise SystemExit(f"Instagram could not process video: {s}")
        time.sleep(10)
    else:
        raise SystemExit("Timed out waiting for Instagram to process the video")
    return http("POST", f"{API}/{uid}/media_publish", {"creation_id": cid, "access_token": token})["id"]

def main():
    kind = sys.argv[1] if len(sys.argv) > 1 else "auto"
    if kind == "auto":
        kind = "reel" if datetime.now(ZoneInfo("America/Los_Angeles")).hour < 14 else "story"
    meta = json.load(open(os.path.join(ROOT, "posts", "latest.json")))
    today = datetime.now(ZoneInfo("America/Los_Angeles")).date().isoformat()
    if meta["date"] != today:
        print(f"Latest content is for {meta['date']}, not today ({today}); nothing to post."); return
    posted = json.load(open(POSTED)) if os.path.exists(POSTED) else {}
    if posted.get(today, {}).get(kind):
        print(f"{kind} for {today} already posted."); return
    if kind == "reel":
        path, caption = meta.get("reel"), meta["caption"]
    else:
        path, caption = meta.get("story"), meta.get("story_caption")
    if not path or not caption:
        print(f"No {kind} in latest.json; nothing to post."); return
    st = load_state()
    changed = maybe_refresh(st)
    uid = http("GET", API + "/me", {"fields": "user_id,username", "access_token": st["token"]})["user_id"]
    url = SITE + path
    wait_live(url)
    media_id = publish_reel(st["token"], uid, url, caption)
    print(f"Posted {kind} for {today}: media {media_id}")
    posted.setdefault(today, {})[kind] = media_id
    json.dump(posted, open(POSTED, "w"), indent=1)
    if changed or not os.path.exists(STATE): save_state(st)

if __name__ == "__main__":
    main()
