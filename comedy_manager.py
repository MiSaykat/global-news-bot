"""
Comedy Show Video Automation for Indian Prime Time & Peak Hours
Fetches unposted videos in chronological order (from the very beginning/oldest to newest)
from @RDCComedyShow and publishes 5 times daily at peak traffic hours to Dailymotion & YouTube.

Custom Rule:
- ONLY Title is generated and sent by the bot.
- Description and Tags are OMITTED entirely so that the user's saved Dailymotion account defaults apply automatically.
"""
import os
import sys
import json
import subprocess
import datetime
import re
import base64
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


def load_history() -> set:
    if os.path.exists(HISTORY_FILE):
        try:
            with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                return set(data.get("posted_ids", []))
        except Exception:
            return set()
    return set()


def save_history(posted_ids: set):
    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump({
            "posted_ids": list(posted_ids),
            "last_updated": str(datetime.datetime.now()),
            "total_posted": len(posted_ids)
        }, f, indent=2)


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
    """Formats clean, attractive title."""
    clean = re.sub(r'[\uFEFF\u200B-\u200D]', '', title)
    clean = re.sub(r'\s+', ' ', clean).strip()

    if "kapil sharma" not in clean.lower():
        formatted = f"{clean} _ The Kapil Sharma Show 2026 _ New Hindi Comedy Episode"
    else:
        formatted = clean

    return formatted[:255]


def get_dailymotion_access_token() -> tuple[str | None, str]:
    """
    Authenticates with Dailymotion API and returns (access_token, api_base).
    Tries Partner Private API Key client_credentials first (requires only DM_API_KEY & DM_API_SECRET),
    then falls back to password grant if DM_USERNAME & DM_PASSWORD are also configured.
    """
    api_key = os.getenv("DM_API_KEY", "").strip()
    api_secret = os.getenv("DM_API_SECRET", "").strip()
    username = os.getenv("DM_USERNAME", "").strip()
    password = os.getenv("DM_PASSWORD", "").strip()

    if not api_key or not api_secret:
        print("[!] DM_API_KEY or DM_API_SECRET missing.")
        return None, ""

    # 1. Try Partner Private API Key client_credentials (no user password needed)
    cc_endpoints = [
        ("https://partner.api.dailymotion.com/oauth/v1/token", "https://partner.api.dailymotion.com/rest", "manage_videos"),
        ("https://api.dailymotion.com/oauth/token", "https://api.dailymotion.com", "manage_videos"),
    ]
    for token_url, api_base, scope in cc_endpoints:
        try:
            res = requests.post(token_url, data={
                "grant_type": "client_credentials",
                "client_id": api_key,
                "client_secret": api_secret,
                "scope": scope
            }, timeout=30)
            data = res.json()
            if data.get("access_token"):
                print(f"[*] Authenticated via Private API Key (client_credentials) at {token_url}")
                return data["access_token"], api_base
            else:
                print(f"    [-] client_credentials at {token_url} returned: {data}")
        except Exception as e:
            print(f"    [-] client_credentials error at {token_url}: {e}")

    # 2. Fallback to password grant if DM_USERNAME and DM_PASSWORD are provided
    if username and password:
        try:
            token_res = requests.post("https://api.dailymotion.com/oauth/token", data={
                "grant_type": "password",
                "client_id": api_key,
                "client_secret": api_secret,
                "username": username,
                "password": password,
                "scope": "manage_videos"
            }, timeout=30).json()
            if token_res.get("access_token"):
                print("[*] Authenticated via password grant.")
                return token_res["access_token"], "https://api.dailymotion.com"
            print(f"[!] Dailymotion Password Grant Failed: {token_res}")
        except Exception as e:
            print(f"[!] Dailymotion Password Grant Exception: {e}")

    return None, ""


def upload_to_dailymotion_title_only(file_path: str, title: str) -> bool:
    """
    Uploads video to Dailymotion specifying ONLY the Title.
    Description and Tags are omitted completely so channel account defaults apply.
    """
    print(f"[*] Authenticating with Dailymotion API for: {title}...")
    access_token, api_base = get_dailymotion_access_token()
    if not access_token:
        return False

    try:
        headers = {"Authorization": f"Bearer {access_token}"}

        # Step 2: Get Upload URL
        upload_init = requests.get(f"{api_base}/file/upload", headers=headers, timeout=30).json()
        upload_url = upload_init.get("upload_url")
        if not upload_url:
            print(f"[!] Failed to get upload URL from {api_base}/file/upload: {upload_init}")
            return False

        # Step 3: Stream Video File
        file_size_mb = os.path.getsize(file_path) / (1024 * 1024)
        print(f"[*] Uploading video binary to Dailymotion ({file_size_mb:.1f} MB)...")
        with open(file_path, "rb") as f:
            file_res = requests.post(upload_url, files={"file": f}, timeout=900).json()
            hosted_url = file_res.get("url")

        if not hosted_url:
            print(f"[!] Dailymotion File Upload Failed: {file_res}")
            return False

        # Step 4: Publish with ONLY Title (Account defaults will supply Description & Tags)
        payload = {
            "url": hosted_url,
            "title": title,
            "channel": "fun",
            "published": "true"
        }

        channel_id = os.getenv("DM_CHANNEL_ID", "x690tm").strip()
        create_endpoints = [
            f"{api_base}/me/videos",
            f"{api_base}/user/{channel_id}/videos",
        ]
        for create_url in create_endpoints:
            publish_res = requests.post(create_url, headers=headers, data=payload, timeout=30).json()
            if "id" in publish_res:
                dm_id = publish_res["id"]
                print(f"[SUCCESS] Dailymotion Video Published: https://www.dailymotion.com/video/{dm_id}")
                return True
            else:
                print(f"    [-] Create at {create_url} returned: {publish_res}")

        return False

    except Exception as e:
        print(f"[!] Dailymotion Exception: {e}")
        return False


def process_next_comedy_video():
    """Main runner: finds next unposted video in chronological order and publishes Title Only."""
    print("=" * 60)
    print("😂 COMEDY SHOW (KAPIL SHARMA) AUTOMATION - TITLE ONLY MODE")
    print(f"[*] Time (UTC): {datetime.datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 60)

    # Pre-flight check: verify Dailymotion authentication works before downloading
    print("[*] Verifying Dailymotion API credentials...")
    dm_token_check, dm_api_base = get_dailymotion_access_token()
    if dm_token_check:
        print(f"[OK] Dailymotion API authentication verified! (Base: {dm_api_base})")
    else:
        print("[!] Dailymotion API authentication failed! Check DM_API_KEY / DM_API_SECRET.")

    cookies_path = prepare_yt_cookies()
    if cookies_path:
        print("[*] YT_COOKIES detected and loaded for yt-dlp authentication.")
    else:
        print("[!] YT_COOKIES not set. Using POT provider / fallback clients.")

    try:
        history = load_history()
        print(f"[*] Total previously posted comedy videos: {len(history)}")

        videos = fetch_channel_videos_oldest_first(cookies_path)
        if not videos:
            print("[!] No videos fetched from channel.")
            return False

        # Find next unposted video from the start (chronological order)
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
        print(f"[*] Title Generated: {title}")
        print("[*] (Description & Tags omitted so your account defaults remain untouched)")

        print("\n[*] Publishing to Dailymotion...")
        dm_ok = upload_to_dailymotion_title_only(video_path, title)

        # Optional YouTube
        yt_client_id = os.getenv("YOUTUBE_CLIENT_ID")
        if yt_client_id:
            try:
                from auto_publisher import upload_to_youtube
                upload_to_youtube(video_path, title, description="", tags=[], is_short=False)
            except Exception as e:
                print(f"[*] YouTube optional upload skipped or failed: {e}")

        if dm_ok:
            history.add(target["id"])
            save_history(history)
            print(f"[OK] History updated. Video ID '{target['id']}' marked as posted.")
        else:
            print(f"[!] Dailymotion upload did NOT succeed; NOT marking '{target['id']}' as posted so it will retry next run.")

        # Cleanup temp file
        try:
            if os.path.exists(video_path):
                os.remove(video_path)
                print("[*] Cleaned up temporary video file.")
        except Exception:
            pass

        return dm_ok
    finally:
        cleanup_yt_cookies()


if __name__ == "__main__":
    success = process_next_comedy_video()
    if not success:
        sys.exit(1)
