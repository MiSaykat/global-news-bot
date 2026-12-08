"""
Comedy Show Video Automation for Indian Prime Time & Peak Hours
Fetches unposted videos in chronological order (from the very beginning/oldest to newest)
from @RDCComedyShow and publishes 5 times daily at peak traffic hours to Dailymotion.

Channel & Playlist Configuration:
- Target Channel: Boxoffice Movie Scenes (ID: x30dwty)
- Separate Playlist / Folder: Comedy Show (ID: xeivli)
- Metadata: Uses the exact saved Description, Tags, and Category from x30dwty Upload Defaults,
  paired with clean high-CTR titles per episode.
"""
import os
import sys
import json
import subprocess
import datetime
import re
import base64
import time
import requests

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
TEMP_DIR = os.path.join(BASE_DIR, "temp_comedy")
os.makedirs(DATA_DIR, exist_ok=True)
os.makedirs(TEMP_DIR, exist_ok=True)

HISTORY_FILE = os.path.join(DATA_DIR, "comedy_history.json")
COOKIES_FILE = os.path.join(TEMP_DIR, "yt_cookies.txt")
CHANNEL_URL = "https://www.youtube.com/@RDCComedyShow/videos"

# Target Dailymotion Channel & Separate Playlist ("Comedy Show" folder)
DM_CHANNEL_ID = os.getenv("DM_CHANNEL_ID", "x30dwty").strip()
DM_PLAYLIST_ID = os.getenv("DM_PLAYLIST_ID", "xeivli").strip()

# Exact saved Upload Defaults copied from Boxoffice Movie Scenes (x30dwty)
CHANNEL_DEFAULT_DESCRIPTION = (
    "#trending #viral #instagram #explorepage #explore #love #instagood #fashion #reels #follow "
    "#trend #photography #like #india #instadaily #tiktok #followforfollowback #likeforlikes #fyp "
    "#foryou #trendingnow #memes #style #music #photooftheday #trendingreels #viralpost "
    "#reelsinstagram #model #likes #beautiful #insta #viralvideos #bollywood #picoftheday #art "
    "#instalike #foryoupage #beauty #onlineshopping #likesforlike #newpost #bhfyp #photoshoot "
    "#kerala #cute #post #comment #nature #instafashion #mumbai #fashionblogger #lifestyle "
    "#travel #funny #exploremore #ootd #fashionstyle #motivation #new"
)

CHANNEL_DEFAULT_TAGS = [
    "boxoffice", "movieclips", "movie", "clips", "box office", "movie clips", "movie scenes",
    "boxoffice movie scenes", "animation", "movies", "boxoffice animation", "new movies",
    "best animated films", "best animation movies", "fresh movie trailers", "best movies", "scene",
    "the super mario bros. movie", "4k scenes", "sonic 2 best scenes", "best scenes",
    "sonic 2 final scene", "action scenes", "rango best scenes", "rango best action scene",
    "animated movie", "movie trailers", "paw patrol: the movie", "escena", "courteney cox",
    "hayden panettiere", "john cena", "jamie foxx", "best moment", "golden sonic",
    "despicable me 3", "despicable me 4", "andrew garfield", "we were soldiers", "full movie",
    "full movies", "free movie", "action movie", "movies 2024 full movie",
    "action movies 2024 full movie english", "action movies", "new movie", "english movie",
    "hollywood english movie", "movies 2023 full movie", "2024 movie", "game movie",
    "pinoy movie", "movies 2024 full movies", "new action movie 2024", "abscbn movie",
    "tagalog movie", "survival movie", "full movie 2024", "movie marathon", "hollywood movie",
    "chinese action movies", "abscbn movies", "Heroes", "Villains", "Superheroes", "dc", "dceu",
    "batman", "superman", "flash", "aquaman", "joker", "action", "justice league", "wonder woman"
]


def prepare_yt_cookies() -> str | None:
    """Writes YT_COOKIES secret (raw Netscape format or base64) to a temporary file for yt-dlp."""
    raw = os.getenv("YT_COOKIES", "").strip()
    if not raw:
        return None
    content = raw
    if "youtube.com" not in raw and not raw.startswith("# Netscape"):
        try:
            decoded = base64.b64decode(raw).decode("utf-8", errors="ignore")
            if "youtube.com" in decoded or "Netscape" in decoded:
                content = decoded
        except Exception:
            pass
    with open(COOKIES_FILE, "w", encoding="utf-8") as f:
        f.write(content)
    return COOKIES_FILE


def cleanup_yt_cookies():
    try:
        if os.path.exists(COOKIES_FILE):
            os.remove(COOKIES_FILE)
    except Exception:
        pass


def load_history_data() -> dict:
    if os.path.exists(HISTORY_FILE):
        try:
            with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {"posted_ids": []}


def load_history() -> set:
    return set(load_history_data().get("posted_ids", []))


def save_history(posted_ids: set, extra: dict | None = None):
    payload = {
        "posted_ids": list(posted_ids),
        "last_updated": str(datetime.datetime.now()),
        "total_posted": len(posted_ids)
    }
    if extra:
        payload.update(extra)
    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)


def fetch_channel_videos_oldest_first(cookies_path: str | None = None) -> list:
    """Uses yt-dlp to extract full video list and reverses it to get oldest-to-newest order."""
    python_exe = sys.executable
    cmd = [
        python_exe, "-m", "yt_dlp",
        "--flat-playlist",
        "--dump-single-json",
    ]
    if cookies_path:
        cmd.extend(["--cookies", cookies_path])
    proxy = os.getenv("YT_PROXY", "").strip()
    if proxy:
        cmd.extend(["--proxy", proxy])
    cmd.append(CHANNEL_URL)

    try:
        res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", timeout=120)
        data = json.loads(res.stdout)
        entries = data.get("entries", [])
        print(f"[*] Total videos found on channel: {len(entries)}")

        # YouTube returns newest first, so reverse to process from the very beginning
        entries.reverse()

        videos = []
        for v in entries:
            vid = v.get("id")
            title = v.get("title", "")
            duration = v.get("duration") or 0
            if vid:
                videos.append({
                    "id": vid,
                    "title": title,
                    "duration": duration,
                    "url": f"https://www.youtube.com/watch?v={vid}"
                })
        return videos
    except Exception as e:
        print(f"[!] Error querying channel videos: {e}")
        return []


def download_video(video_info: dict, cookies_path: str | None = None) -> str | None:
    """Downloads video in optimized 720p MP4 using cookies, EJS JS runtime, and fallback clients."""
    vid = video_info["id"]
    output_template = os.path.join(TEMP_DIR, f"{vid}.mp4")

    if os.path.exists(output_template) and os.path.getsize(output_template) > 1024:
        return output_template

    python_exe = sys.executable
    proxy = os.getenv("YT_PROXY", "").strip()

    strategies = []
    if cookies_path:
        strategies.extend([
            ("cookies+default", ["--cookies", cookies_path]),
            ("cookies+web_safari", ["--cookies", cookies_path, "--extractor-args", "youtube:player_client=web_safari"]),
            ("cookies+web", ["--cookies", cookies_path, "--extractor-args", "youtube:player_client=web"]),
            ("cookies+tv_embedded", ["--cookies", cookies_path, "--extractor-args", "youtube:player_client=tv,web_embedded"]),
        ])
    strategies.extend([
        ("visionos", ["--extractor-args", "youtube:player_client=visionos"]),
        ("default+pot", []),
    ])

    for label, extra_args in strategies:
        cmd = [
            python_exe, "-m", "yt_dlp",
            "--js-runtimes", "node",
            "--remote-components", "ejs:github",
            "--concurrent-fragments", "8",
            "--newline",
            "--progress-delta", "15",
            "-f", "bestvideo[height<=720][ext=mp4]+bestaudio[ext=m4a]/bestvideo[height<=720]+bestaudio/best[height<=720]/best[ext=mp4]/best",
            "--merge-output-format", "mp4",
        ]
        cmd.extend(extra_args)
        if proxy:
            cmd.extend(["--proxy", proxy])
        cmd.extend(["-o", output_template, video_info["url"]])

        print(f"[*] Downloading with strategy '{label}': {video_info['title']}...", flush=True)
        try:
            res = subprocess.run(cmd, timeout=1200)
            if res.returncode == 0 and os.path.exists(output_template) and os.path.getsize(output_template) > 1024:
                size_mb = os.path.getsize(output_template) / (1024 * 1024)
                print(f"    [OK] Downloaded successfully via '{label}': {size_mb:.1f} MB", flush=True)
                return output_template
            else:
                print(f"    [-] Strategy '{label}' exited with code {res.returncode}", flush=True)
        except subprocess.TimeoutExpired:
            print(f"    [-] Strategy '{label}' timed out after 1200s", flush=True)
        except Exception as e:
            print(f"    [-] Strategy '{label}' error: {e}", flush=True)

    return None


def format_clean_title(title: str) -> str:
    """Formats clean, high-CTR title matching the channel style."""
    clean = re.sub(r'[\uFEFF\u200B-\u200D]', '', title)
    clean = re.sub(r'\s+', ' ', clean).strip()

    if "kapil sharma" not in clean.lower():
        formatted = f"{clean} _ The Kapil Sharma Show 2026 _ New Hindi Comedy Episode"
    else:
        formatted = clean

    return formatted[:255]


def get_dailymotion_tokens() -> dict:
    """
    Authenticates with Dailymotion Partner API (v1 REST) and/or API v2 using DM_API_KEY & DM_API_SECRET.
    Requests both video and playlist management scopes.
    """
    api_key = os.getenv("DM_API_KEY", "").strip()
    api_secret = os.getenv("DM_API_SECRET", "").strip()

    if not api_key or not api_secret:
        print("[!] DM_API_KEY or DM_API_SECRET missing.")
        return {}

    tokens = {}

    # 1. Partner REST API token (v1)
    try:
        res = requests.post("https://partner.api.dailymotion.com/oauth/v1/token", data={
            "grant_type": "client_credentials",
            "client_id": api_key,
            "client_secret": api_secret,
            "scope": "manage_videos manage_playlists"
        }, timeout=30).json()
        if res.get("access_token"):
            tokens["rest_token"] = res["access_token"]
            print("[*] Authenticated Partner REST API (manage_videos, manage_playlists)")
        else:
            print(f"    [-] Partner REST auth returned: {res}")
    except Exception as e:
        print(f"    [-] Partner REST auth error: {e}")

    # 2. API v2 token (for /v2/profiles/{id}/videos and /v2/playlists/{id}/videos)
    try:
        res_v2 = requests.post("https://oauth2.dailymotion.com/v2/token", data={
            "grant_type": "client_credentials",
            "client_id": api_key,
            "client_secret": api_secret,
            "scope": "video.manage playlist.manage"
        }, timeout=30).json()
        if res_v2.get("access_token"):
            tokens["v2_token"] = res_v2["access_token"]
            print("[*] Authenticated API v2 (video.manage, playlist.manage)")
    except Exception as e:
        print(f"    [-] API v2 auth error: {e}")

    return tokens


def add_video_to_playlist(video_id: str, tokens: dict) -> bool:
    """Adds published video into the separate Comedy Show playlist (xeivli)."""
    if not DM_PLAYLIST_ID:
        return False

    # Try Partner REST playlist endpoint first
    if tokens.get("rest_token"):
        try:
            url = f"https://partner.api.dailymotion.com/rest/playlist/{DM_PLAYLIST_ID}/videos/{video_id}"
            res = requests.post(url, headers={"Authorization": f"Bearer {tokens['rest_token']}"}, timeout=30)
            if res.status_code in (200, 201, 204):
                print(f"[OK] Added video '{video_id}' to playlist 'Comedy Show' ({DM_PLAYLIST_ID}) via REST!")
                return True
            else:
                print(f"    [-] REST playlist add returned {res.status_code}: {res.text[:200]}")
        except Exception as e:
            print(f"    [-] REST playlist add error: {e}")

    # Try API v2 playlist endpoint fallback
    if tokens.get("v2_token"):
        try:
            url = f"https://api.dailymotion.com/v2/playlists/{DM_PLAYLIST_ID}/videos"
            res = requests.post(
                url,
                headers={
                    "Authorization": f"Bearer {tokens['v2_token']}",
                    "Content-Type": "application/json"
                },
                json={"video_id": video_id},
                timeout=30
            )
            if res.status_code in (200, 201, 204):
                print(f"[OK] Added video '{video_id}' to playlist 'Comedy Show' ({DM_PLAYLIST_ID}) via v2!")
                return True
            else:
                print(f"    [-] v2 playlist add returned {res.status_code}: {res.text[:200]}")
        except Exception as e:
            print(f"    [-] v2 playlist add error: {e}")

    return False


def upload_to_dailymotion_channel(file_path: str, title: str, tokens: dict) -> str | None:
    """
    Uploads video directly to target channel x30dwty (Boxoffice Movie Scenes)
    with the channel's copied Description, Tags, and Category.
    Never falls back to /me/videos so it never uploads to the wrong root account.
    """
    file_size_mb = os.path.getsize(file_path) / (1024 * 1024)

    # Path A: Partner REST API targeting user/x30dwty
    if tokens.get("rest_token"):
        headers = {"Authorization": f"Bearer {tokens['rest_token']}"}
        try:
            upload_init = requests.get("https://partner.api.dailymotion.com/rest/file/upload", headers=headers, timeout=30).json()
            upload_url = upload_init.get("upload_url")
            if upload_url:
                print(f"[*] Uploading video binary ({file_size_mb:.1f} MB) via Partner REST...")
                with open(file_path, "rb") as f:
                    file_res = requests.post(upload_url, files={"file": f}, timeout=900).json()
                hosted_url = file_res.get("url")
                if hosted_url:
                    create_url = f"https://partner.api.dailymotion.com/rest/user/{DM_CHANNEL_ID}/videos"
                    for tag_limit in (len(CHANNEL_DEFAULT_TAGS), 30, 15):
                        tags_str = ",".join(CHANNEL_DEFAULT_TAGS[:tag_limit])
                        payload = {
                            "url": hosted_url,
                            "title": title,
                            "description": CHANNEL_DEFAULT_DESCRIPTION,
                            "tags": tags_str,
                            "channel": "fun",
                            "published": "true",
                            "is_created_for_kids": "false"
                        }
                        pub = requests.post(create_url, headers=headers, data=payload, timeout=30).json()
                        if "id" in pub:
                            dm_id = pub["id"]
                            print(f"[SUCCESS] Video Published to channel '{DM_CHANNEL_ID}': https://www.dailymotion.com/video/{dm_id}")
                            return dm_id
                        err_msg = str(pub)
                        print(f"    [-] REST create (tags={tag_limit}) returned: {err_msg[:250]}")
                        if "tag" not in err_msg.lower():
                            break
        except Exception as e:
            print(f"    [-] Partner REST upload error: {e}")

    # Path B: API v2 targeting /v2/profiles/{DM_CHANNEL_ID}/videos
    if tokens.get("v2_token"):
        headers = {"Authorization": f"Bearer {tokens['v2_token']}"}
        try:
            sess = requests.post("https://api.dailymotion.com/v2/files/upload_sessions", headers=headers, timeout=30).json()
            upload_url = sess.get("upload_url")
            if upload_url:
                print(f"[*] Uploading video binary ({file_size_mb:.1f} MB) via API v2...")
                with open(file_path, "rb") as f:
                    file_res = requests.post(upload_url, files={"file": f}, timeout=900).json()
                hosted_url = file_res.get("url")
                if hosted_url:
                    create_url = f"https://api.dailymotion.com/v2/profiles/{DM_CHANNEL_ID}/videos"
                    for tag_limit in (len(CHANNEL_DEFAULT_TAGS), 30, 15):
                        v2_payload = {
                            "title": title,
                            "description": CHANNEL_DEFAULT_DESCRIPTION,
                            "tags": CHANNEL_DEFAULT_TAGS[:tag_limit],
                            "channel": "fun",
                            "visibility": "public",
                            "is_for_kids": False,
                            "source": {"file_url": hosted_url}
                        }
                        pub_res = requests.post(
                            create_url,
                            headers={**headers, "Content-Type": "application/json"},
                            json=v2_payload,
                            timeout=30
                        )
                        pub = pub_res.json()
                        if pub.get("id"):
                            dm_id = pub["id"]
                            print(f"[SUCCESS] Video Published to profile '{DM_CHANNEL_ID}' (v2): https://www.dailymotion.com/video/{dm_id}")
                            return dm_id
                        err_msg = str(pub)
                        print(f"    [-] v2 create (tags={tag_limit}) returned: {err_msg[:250]}")
                        if "tag" not in err_msg.lower():
                            break
        except Exception as e:
            print(f"    [-] API v2 upload error: {e}")

    return None


def run_maintenance_cleanup_and_backfill(tokens: dict) -> bool:
    """
    One-time maintenance:
    1. Deletes accidental test video 'xc3pa1a' from dm_6b187a19cbd92.
    2. Backfills saved channel tags & hashtags description onto all untagged videos in x30dwty.
    """
    rest_token = tokens.get("rest_token")
    if not rest_token:
        print("[!] Partner REST token missing for maintenance.")
        return False

    headers = {"Authorization": f"Bearer {rest_token}"}

    # 1. Delete xc3pa1a from dm_6b187a19cbd92
    print("[*] Maintenance Step 1: Deleting test video 'xc3pa1a' from dm_6b187a19cbd92...")
    try:
        del_res = requests.delete("https://partner.api.dailymotion.com/rest/video/xc3pa1a", headers=headers, timeout=30)
        print(f"    DELETE /rest/video/xc3pa1a -> HTTP {del_res.status_code}: {del_res.text[:200]}")
        me_check = requests.get("https://partner.api.dailymotion.com/rest/me/videos?fields=id,title", headers=headers, timeout=30).json()
        print(f"    Remaining videos on API root profile (/me): {len(me_check.get('list', []))}")
    except Exception as e:
        print(f"    [!] Error deleting xc3pa1a: {e}")

    # 2. Fetch all videos from channel x30dwty
    print(f"[*] Maintenance Step 2: Fetching videos from channel '{DM_CHANNEL_ID}' to backfill missing tags/descriptions...")
    all_channel_videos = []
    page = 1
    while True:
        url = (
            f"https://partner.api.dailymotion.com/rest/user/{DM_CHANNEL_ID}/videos"
            f"?fields=id,title,tags,description&limit=100&page={page}&sort=recent"
        )
        res = requests.get(url, headers=headers, timeout=30).json()
        items = res.get("list", [])
        all_channel_videos.extend(items)
        if not res.get("has_more"):
            break
        page += 1

    print(f"[*] Found {len(all_channel_videos)} videos on channel '{DM_CHANNEL_ID}'.")

    updated_count = 0
    skipped_count = 0
    failed_count = 0

    for v in all_channel_videos:
        vid = v.get("id")
        existing_tags = v.get("tags") or []
        existing_desc = (v.get("description") or "").strip()

        needs_tags = len(existing_tags) == 0
        needs_hashtags = "#trending" not in existing_desc.lower()

        if not needs_tags and not needs_hashtags:
            skipped_count += 1
            continue

        update_payload = {}
        if needs_tags:
            update_payload["tags"] = ",".join(CHANNEL_DEFAULT_TAGS)

        if needs_hashtags:
            if not existing_desc or existing_desc.startswith("Enjoy this thrilling movie moment!"):
                update_payload["description"] = CHANNEL_DEFAULT_DESCRIPTION
            elif len(existing_desc) + 2 + len(CHANNEL_DEFAULT_DESCRIPTION) <= 3000:
                update_payload["description"] = f"{existing_desc}\n\n{CHANNEL_DEFAULT_DESCRIPTION}"
            else:
                update_payload["description"] = CHANNEL_DEFAULT_DESCRIPTION

        try:
            edit_res = requests.post(
                f"https://partner.api.dailymotion.com/rest/video/{vid}",
                headers=headers,
                data=update_payload,
                timeout=30
            ).json()
            if edit_res.get("id") == vid:
                updated_count += 1
                print(f"    [OK] Updated {vid} (tags={needs_tags}, desc={needs_hashtags}): {v.get('title', '')[:60]}")
            else:
                failed_count += 1
                print(f"    [!] Failed updating {vid}: {str(edit_res)[:200]}")
        except Exception as e:
            failed_count += 1
            print(f"    [!] Exception updating {vid}: {e}")

        time.sleep(0.15)

    print(f"[OK] Maintenance Summary: updated={updated_count}, skipped_already_ok={skipped_count}, failed={failed_count}")
    return failed_count == 0


def process_next_comedy_video():
    """Main runner: finds next unposted video in chronological order and publishes to target channel & playlist."""
    print("=" * 60)
    print(f"😂 COMEDY SHOW AUTOMATION -> Channel: {DM_CHANNEL_ID} | Playlist: {DM_PLAYLIST_ID}")
    print(f"[*] Time (UTC): {datetime.datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 60)

    print("[*] Verifying Dailymotion API credentials...")
    tokens = get_dailymotion_tokens()
    if not tokens:
        print("[!] Dailymotion API authentication failed!")
        return False

    history_data = load_history_data()
    if history_data.get("run_maintenance_only"):
        print("[*] Running one-time cleanup & backfill maintenance (skipping scheduled upload this run)...")
        maint_ok = run_maintenance_cleanup_and_backfill(tokens)
        history = set(history_data.get("posted_ids", []))
        save_history(history, extra={"run_maintenance_only": False, "backfill_v1_done": maint_ok})
        return True

    cookies_path = prepare_yt_cookies()
    if cookies_path:
        print("[*] YT_COOKIES detected and loaded for yt-dlp authentication.")
    else:
        print("[!] YT_COOKIES not set.")

    try:
        history = load_history()
        print(f"[*] Total previously posted comedy videos: {len(history)}")

        videos = fetch_channel_videos_oldest_first(cookies_path)
        if not videos:
            print("[!] No videos fetched from channel.")
            return False

        unposted = [v for v in videos if v["id"] not in history]
        if not unposted:
            print("[!] All videos from this channel have been posted!")
            return False

        target = unposted[0]
        print(f"[*] Next Chronological Video: [{target['id']}] {target['title']}")

        video_path = download_video(target, cookies_path)
        if not video_path:
            print("[!] Could not download video.")
            return False

        title = format_clean_title(target["title"])
        print(f"[*] Title: {title}")
        print(f"[*] Applying copied Description & {len(CHANNEL_DEFAULT_TAGS)} Tags from channel {DM_CHANNEL_ID}")

        print(f"\n[*] Publishing to Dailymotion channel {DM_CHANNEL_ID}...")
        dm_id = upload_to_dailymotion_channel(video_path, title, tokens)

        if dm_id:
            add_video_to_playlist(dm_id, tokens)
            history.add(target["id"])
            save_history(history)
            print(f"[OK] History updated. Video ID '{target['id']}' marked as posted (DM: {dm_id}).")
            success = True
        else:
            print(f"[!] Dailymotion upload did NOT succeed; NOT marking '{target['id']}' as posted.")
            success = False

        try:
            if os.path.exists(video_path):
                os.remove(video_path)
                print("[*] Cleaned up temporary video file.")
        except Exception:
            pass

        return success
    finally:
        cleanup_yt_cookies()


if __name__ == "__main__":
    ok = process_next_comedy_video()
    if not ok:
        sys.exit(1)
