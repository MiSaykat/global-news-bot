"""
Dailymotion Multi-Channel Automation (Comedy Show & FOI Official)
Fetches unposted videos in chronological order (from the very beginning/oldest to newest)
and publishes to Dailymotion channel x30dwty (Boxoffice Movie Scenes) into separate playlists:
- Profile 'comedy': @RDCComedyShow -> Playlist 'Comedy Show' (xeivli) [1x daily, 7-8 PM]
- Profile 'foi':    @FOIOFFICIAL2015 -> Playlist 'FOI Official' (xeivq2) [4x daily, afternoon-night]

Both profiles apply the exact saved Description, Tags, and Category from x30dwty Upload Defaults.
"""
import argparse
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

COOKIES_FILE = os.path.join(TEMP_DIR, "yt_cookies.txt")
DM_CHANNEL_ID = os.getenv("DM_CHANNEL_ID", "x30dwty").strip()

# Exact saved Upload Defaults copied from Boxoffice Movie Scenes (x30dwty) — used for FOI Official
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

# Trending Hindi / Indian Comedy Tags & Description — specifically optimized for Comedy Show (@RDCComedyShow)
COMEDY_TRENDING_DESCRIPTION = (
    "Watch The Kapil Sharma Show Comedy Episodes, Funny Moments, Celebrity Interviews & Hilarious Skits!\n"
    "Featuring Kapil Sharma, Krushna Abhishek, Kiku Sharda, Bharti Singh & Bollywood Superstars.\n\n"
    "#KapilSharmaShow #TheKapilSharmaShow #KrushnaAbhishek #HindiComedy #ComedyShow "
    "#FunnyDeol #GaramJi #KikuSharda #BollywoodComedy #ComedyTadka #LaughterChallenge "
    "#trending #viral #explore #explorepage #india #bollywood #funny #trendingnow #new"
)

COMEDY_TRENDING_TAGS = [
    "kapil sharma show", "the kapil sharma show", "kapil sharma show 2026",
    "kapil sharma comedy", "kapil sharma show new episode", "kapil sharma show full episode",
    "kapil sharma show latest episode", "the kapil sharma show season 2",
    "krushna abhishek comedy", "krushna abhishek", "kiku sharda comedy",
    "kiku sharda", "bharti singh comedy", "chandu chaiwala", "sapna comedy",
    "garam ji funny deol", "funny deol comedy", "sunil grover comedy",
    "hindi comedy", "hindi comedy show", "hindi comedy video",
    "indian comedy show", "bollywood comedy", "best comedy scenes",
    "comedy video 2026", "funny video 2026", "laughter challenge",
    "stand up comedy hindi", "family comedy show", "comedy tadka",
    "rdc comedy show", "kapil comedy clips", "trending comedy", "viral comedy"
]

PROFILES = {
    "comedy": {
        "label": "COMEDY SHOW",
        "channel_url": "https://www.youtube.com/@RDCComedyShow/videos",
        "playlist_id": os.getenv("DM_PLAYLIST_ID", "xeivli").strip(),
        "playlist_name": "Comedy Show",
        "history_file": os.path.join(DATA_DIR, "comedy_history.json"),
        "title_suffix": "_ The Kapil Sharma Show 2026 _ New Hindi Comedy Episode",
        "title_skip_if_contains": "kapil sharma",
        "description": COMEDY_TRENDING_DESCRIPTION,
        "tags": COMEDY_TRENDING_TAGS,
    },
    "foi": {
        "label": "FOI OFFICIAL",
        "channel_url": "https://www.youtube.com/@FOIOFFICIAL2015/videos",
        "playlist_id": "xeivq2",
        "playlist_name": "FOI Official",
        "history_file": os.path.join(DATA_DIR, "foi_history.json"),
        "title_suffix": None,
        "title_skip_if_contains": None,
        "description": CHANNEL_DEFAULT_DESCRIPTION,
        "tags": CHANNEL_DEFAULT_TAGS,
    },
}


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


def load_history_data(history_file: str) -> dict:
    if os.path.exists(history_file):
        try:
            with open(history_file, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {"posted_ids": []}


def save_history(history_file: str, posted_ids: set, extra: dict | None = None):
    payload = {
        "posted_ids": list(posted_ids),
        "last_updated": str(datetime.datetime.now()),
        "total_posted": len(posted_ids)
    }
    if extra:
        payload.update(extra)
    with open(history_file, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)


def fetch_channel_videos_oldest_first(channel_url: str, cookies_path: str | None = None) -> list:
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
    cmd.append(channel_url)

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


def fetch_youtube_thumbnail(video_id: str) -> tuple[str | None, str | None]:
    """
    Downloads the highest-resolution YouTube thumbnail locally and returns (local_path, public_url).
    Tries maxresdefault -> sddefault -> hqdefault.
    """
    thumb_path = os.path.join(TEMP_DIR, f"{video_id}_thumb.jpg")
    candidates = [
        f"https://i.ytimg.com/vi/{video_id}/maxresdefault.jpg",
        f"https://i.ytimg.com/vi/{video_id}/sddefault.jpg",
        f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg",
    ]
    for url in candidates:
        try:
            r = requests.get(url, timeout=15)
            if r.status_code == 200 and len(r.content) > 5000:
                with open(thumb_path, "wb") as f:
                    f.write(r.content)
                print(f"    [OK] Downloaded YouTube thumbnail ({len(r.content) // 1024} KB): {url}")
                return thumb_path, url
        except Exception:
            continue
    return None, None


def prepend_thumbnail_intro(video_path: str, thumb_path: str, duration_sec: float = 0.5) -> str:
    """
    Prepends a brief (0.5s) still-frame clip of the YouTube thumbnail at 00:00 of the video
    so the 00:00 frame in Dailymotion is always the exact YouTube thumbnail.
    Returns path to the new MP4 (or original video_path if anything fails).
    """
    if not thumb_path or not os.path.exists(thumb_path):
        return video_path

    # Probe main video dimensions, fps, and audio presence
    try:
        probe_cmd = [
            "ffprobe", "-v", "error",
            "-show_entries", "stream=codec_type,width,height,r_frame_rate,sample_rate,channels",
            "-of", "json", video_path
        ]
        probe_res = subprocess.run(probe_cmd, capture_output=True, text=True, timeout=30)
        info = json.loads(probe_res.stdout)
        streams = info.get("streams", [])
        v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
        a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
        if not v_stream:
            return video_path

        width = int(v_stream.get("width") or 1280)
        height = int(v_stream.get("height") or 720)
        fps_str = v_stream.get("r_frame_rate") or "25/1"
        sample_rate = int(a_stream.get("sample_rate") or 44100) if a_stream else 44100
        has_audio = a_stream is not None
    except Exception as e:
        print(f"    [!] ffprobe failed ({e}), uploading original video without intro frame.")
        return video_path

    out_path = video_path.replace(".mp4", "_with_thumb.mp4")
    intro_path = video_path.replace(".mp4", "_intro.mp4")
    concat_list = video_path.replace(".mp4", "_concat.txt")

    try:
        # 1. Build matching 0.5s intro MP4 from thumbnail
        vf = (
            f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p"
        )
        intro_cmd = [
            "ffmpeg", "-y",
            "-loop", "1", "-t", str(duration_sec), "-i", thumb_path,
        ]
        if has_audio:
            intro_cmd.extend([
                "-f", "lavfi", "-t", str(duration_sec),
                "-i", f"anullsrc=channel_layout=stereo:sample_rate={sample_rate}",
            ])
        intro_cmd.extend([
            "-vf", vf,
            "-r", fps_str,
            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "18",
            "-pix_fmt", "yuv420p",
        ])
        if has_audio:
            intro_cmd.extend(["-c:a", "aac", "-ar", str(sample_rate), "-ac", "2", "-shortest"])
        intro_cmd.append(intro_path)

        r1 = subprocess.run(intro_cmd, capture_output=True, text=True, timeout=120)
        if r1.returncode != 0 or not os.path.exists(intro_path):
            print(f"    [!] Thumbnail intro build failed: {r1.stderr[-250:]}")
            return video_path

        # 2. Concatenate intro + main video cleanly using filter_complex (avoids codec/timebase mismatch)
        if has_audio:
            fc = "[0:v:0][0:a:0][1:v:0][1:a:0]concat=n=2:v=1:a=1[v][a]"
            map_args = ["-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-c:a", "aac"]
        else:
            fc = "[0:v:0][1:v:0]concat=n=2:v=1:a=0[v]"
            map_args = ["-map", "[v]", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20"]

        concat_cmd = [
            "ffmpeg", "-y",
            "-i", intro_path,
            "-i", video_path,
            "-filter_complex", fc,
            *map_args,
            "-movflags", "+faststart",
            out_path
        ]
        r2 = subprocess.run(concat_cmd, capture_output=True, text=True, timeout=900)
        if r2.returncode == 0 and os.path.exists(out_path) and os.path.getsize(out_path) > 1024:
            print(f"    [OK] Prepended {duration_sec}s YouTube thumbnail at 00:00 -> {os.path.getsize(out_path) / (1024*1024):.1f} MB")
            return out_path
        else:
            print(f"    [!] Concat failed ({r2.stderr[-250:]}), using original video.")
            return video_path
    except Exception as e:
        print(f"    [!] Thumbnail prepend exception ({e}), using original video.")
        return video_path
    finally:
        for tmp in (intro_path, concat_list):
            try:
                if os.path.exists(tmp):
                    os.remove(tmp)
            except Exception:
                pass


def format_clean_title(title: str, profile_cfg: dict) -> str:
    """Formats clean, high-CTR title matching the profile configuration."""
    clean = re.sub(r'[\uFEFF\u200B-\u200D]', '', title)
    clean = re.sub(r'\s+', ' ', clean).strip()

    suffix = profile_cfg.get("title_suffix")
    skip_kw = profile_cfg.get("title_skip_if_contains")
    if suffix and (not skip_kw or skip_kw not in clean.lower()):
        formatted = f"{clean} {suffix}"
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


def add_video_to_playlist(video_id: str, playlist_id: str, playlist_name: str, tokens: dict) -> bool:
    """Adds published video into its dedicated Dailymotion playlist."""
    if not playlist_id:
        return False

    if tokens.get("rest_token"):
        try:
            url = f"https://partner.api.dailymotion.com/rest/playlist/{playlist_id}/videos/{video_id}"
            res = requests.post(url, headers={"Authorization": f"Bearer {tokens['rest_token']}"}, timeout=30)
            if res.status_code in (200, 201, 204):
                print(f"[OK] Added video '{video_id}' to playlist '{playlist_name}' ({playlist_id}) via REST!")
                return True
            else:
                print(f"    [-] REST playlist add returned {res.status_code}: {res.text[:200]}")
        except Exception as e:
            print(f"    [-] REST playlist add error: {e}")

    if tokens.get("v2_token"):
        try:
            url = f"https://api.dailymotion.com/v2/playlists/{playlist_id}/videos"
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
                print(f"[OK] Added video '{video_id}' to playlist '{playlist_name}' ({playlist_id}) via v2!")
                return True
            else:
                print(f"    [-] v2 playlist add returned {res.status_code}: {res.text[:200]}")
        except Exception as e:
            print(f"    [-] v2 playlist add error: {e}")

    return False


def upload_to_dailymotion_channel(
    file_path: str, title: str, description: str, tags: list, tokens: dict, thumbnail_url: str | None = None
) -> str | None:
    """
    Uploads video directly to target channel x30dwty (Boxoffice Movie Scenes)
    with the profile-specific Description, Tags, Category, and optional thumbnail_url.
    """
    file_size_mb = os.path.getsize(file_path) / (1024 * 1024)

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
                    for tag_limit in (len(tags), 30, 15):
                        tags_str = ",".join(tags[:tag_limit])
                        payload = {
                            "url": hosted_url,
                            "title": title,
                            "description": description,
                            "tags": tags_str,
                            "channel": "fun",
                            "published": "true",
                            "is_created_for_kids": "false"
                        }
                        if thumbnail_url:
                            payload["thumbnail_url"] = thumbnail_url
                        pub = requests.post(create_url, headers=headers, data=payload, timeout=30).json()
                        if "id" not in pub and thumbnail_url and "thumbnail" in str(pub).lower():
                            # Retry cleanly without thumbnail_url if account restricts custom thumbnail URL
                            payload.pop("thumbnail_url", None)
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
                    for tag_limit in (len(tags), 30, 15):
                        v2_payload = {
                            "title": title,
                            "description": description,
                            "tags": tags[:tag_limit],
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


def process_next_video(profile_name: str = "comedy") -> bool:
    """Finds next unposted video in chronological order for the given profile and publishes to Dailymotion."""
    if profile_name not in PROFILES:
        print(f"[!] Unknown profile '{profile_name}'. Available: {list(PROFILES.keys())}")
        return False

    cfg = PROFILES[profile_name]
    playlist_id = cfg["playlist_id"]
    playlist_name = cfg["playlist_name"]
    history_file = cfg["history_file"]

    print("=" * 60)
    print(f"🎬 {cfg['label']} AUTOMATION -> Channel: {DM_CHANNEL_ID} | Playlist: {playlist_name} ({playlist_id})")
    print(f"[*] Source: {cfg['channel_url']}")
    print(f"[*] Time (UTC): {datetime.datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 60)

    print("[*] Verifying Dailymotion API credentials...")
    tokens = get_dailymotion_tokens()
    if not tokens:
        print("[!] Dailymotion API authentication failed!")
        return False

    history_data = load_history_data(history_file)
    cookies_path = prepare_yt_cookies()
    if cookies_path:
        print("[*] YT_COOKIES detected and loaded for yt-dlp authentication.")
    else:
        print("[!] YT_COOKIES not set.")

    try:
        history = set(history_data.get("posted_ids", []))
        print(f"[*] Total previously posted videos ({profile_name}): {len(history)}")

        videos = fetch_channel_videos_oldest_first(cfg["channel_url"], cookies_path)
        if not videos:
            print("[!] No videos fetched from channel.")
            return False

        unposted = [v for v in videos if v["id"] not in history]
        if not unposted:
            print(f"[!] All videos from {cfg['channel_url']} have been posted!")
            return True

        target = unposted[0]
        print(f"[*] Next Chronological Video: [{target['id']}] {target['title']}")

        video_path = download_video(target, cookies_path)
        if not video_path:
            print("[!] Could not download video.")
            return False

        # Fetch YouTube thumbnail and prepend 0.5s frame at 00:00
        thumb_path, thumb_url = fetch_youtube_thumbnail(target["id"])
        final_video_path = prepend_thumbnail_intro(video_path, thumb_path, duration_sec=0.5)

        title = format_clean_title(target["title"], cfg)
        description = cfg["description"]
        tags = cfg["tags"]
        print(f"[*] Title: {title}")
        print(f"[*] Applying {len(tags)} tags & description configured for profile '{profile_name}'")

        print(f"\n[*] Publishing to Dailymotion channel {DM_CHANNEL_ID}...")
        dm_id = upload_to_dailymotion_channel(final_video_path, title, description, tags, tokens, thumbnail_url=thumb_url)

        if dm_id:
            add_video_to_playlist(dm_id, playlist_id, playlist_name, tokens)
            history.add(target["id"])
            save_history(history_file, history)
            print(f"[OK] History updated in {os.path.basename(history_file)}. Video '{target['id']}' -> DM '{dm_id}'.")
            success = True
        else:
            print(f"[!] Dailymotion upload did NOT succeed; NOT marking '{target['id']}' as posted.")
            success = False

        for tmp_file in {video_path, final_video_path, thumb_path}:
            try:
                if tmp_file and os.path.exists(tmp_file):
                    os.remove(tmp_file)
            except Exception:
                pass
        print("[*] Cleaned up temporary files.")

        return success
    finally:
        cleanup_yt_cookies()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Automated YouTube-to-Dailymotion Channel Sync")
    parser.add_argument("--profile", default=os.getenv("SYNC_PROFILE", "comedy"), choices=list(PROFILES.keys()))
    args = parser.parse_args()

    ok = process_next_video(args.profile)
    if not ok:
        sys.exit(1)
