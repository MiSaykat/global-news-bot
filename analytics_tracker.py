"""
Daily Midnight (12:00 AM BST / 18:00 UTC) Dailymotion Channel Analytics & Excel Reporter
Pulls live metrics for channel x30dwty (Boxoffice Movie Scenes), tracks day-over-day growth,
analyzes video performance by playlist, upload hour, keywords, and tags, and writes a
formatted multi-sheet Excel workbook to reports/channel_analytics.xlsx.

IMPORTANT: This script ONLY analyzes and writes recommendations.
It NEVER modifies channel tags or posting schedules automatically without user approval.
"""
import os
import sys
import json
import datetime
import requests
from collections import defaultdict

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

try:
    import pytz
    BST_TZ = pytz.timezone("Asia/Dhaka")
    IST_TZ = pytz.timezone("Asia/Kolkata")
except ImportError:
    BST_TZ = None
    IST_TZ = None

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
REPORTS_DIR = os.path.join(BASE_DIR, "reports")
os.makedirs(DATA_DIR, exist_ok=True)
os.makedirs(REPORTS_DIR, exist_ok=True)

SNAPSHOT_FILE = os.path.join(DATA_DIR, "analytics_snapshots.json")
EXCEL_FILE = os.path.join(REPORTS_DIR, "channel_analytics.xlsx")

DM_CHANNEL_ID = os.getenv("DM_CHANNEL_ID", "x30dwty").strip()
PLAYLIST_MAP = {
    "xeivli": "Comedy Show",
    "xeivq2": "FOI Official",
    "xcbu4a": "WooW",
}


def now_bst() -> datetime.datetime:
    utc_now = datetime.datetime.now(datetime.timezone.utc)
    if BST_TZ:
        return utc_now.astimezone(BST_TZ)
    return utc_now + datetime.timedelta(hours=6)


def ts_to_bst(unix_ts: int | None) -> datetime.datetime | None:
    if not unix_ts:
        return None
    dt_utc = datetime.datetime.fromtimestamp(int(unix_ts), tz=datetime.timezone.utc)
    if BST_TZ:
        return dt_utc.astimezone(BST_TZ)
    return dt_utc + datetime.timedelta(hours=6)


def get_rest_token() -> str | None:
    api_key = os.getenv("DM_API_KEY", "").strip()
    api_secret = os.getenv("DM_API_SECRET", "").strip()
    if not api_key or not api_secret:
        print("[!] DM_API_KEY or DM_API_SECRET missing.")
        return None

    res = requests.post("https://partner.api.dailymotion.com/oauth/v1/token", data={
        "grant_type": "client_credentials",
        "client_id": api_key,
        "client_secret": api_secret,
        "scope": "manage_videos manage_playlists"
    }, timeout=30).json()
    return res.get("access_token")


def fetch_channel_info(headers: dict) -> dict:
    url = (
        f"https://partner.api.dailymotion.com/rest/user/{DM_CHANNEL_ID}"
        "?fields=id,username,screenname,followers_total,views_total,videos_total"
    )
    try:
        return requests.get(url, headers=headers, timeout=30).json()
    except Exception as e:
        print(f"[!] Error fetching channel info: {e}")
        return {}


def fetch_playlist_video_ids(headers: dict, playlist_id: str) -> set:
    vids = set()
    page = 1
    while True:
        url = (
            f"https://partner.api.dailymotion.com/rest/playlist/{playlist_id}/videos"
            f"?fields=id&limit=100&page={page}"
        )
        try:
            res = requests.get(url, headers=headers, timeout=30).json()
            for item in res.get("list", []):
                if item.get("id"):
                    vids.add(item["id"])
            if not res.get("has_more"):
                break
            page += 1
        except Exception:
            break
    return vids


def fetch_all_videos(headers: dict) -> list:
    videos = []
    page = 1
    while True:
        url = (
            f"https://partner.api.dailymotion.com/rest/user/{DM_CHANNEL_ID}/videos"
            f"?fields=id,title,created_time,duration,tags,views_total,views_last_day,channel,private,published"
            f"&limit=100&page={page}&sort=recent"
        )
        res = requests.get(url, headers=headers, timeout=30).json()
        items = res.get("list", [])
        videos.extend(items)
        if not res.get("has_more"):
            break
        page += 1
    return videos


def load_snapshots() -> dict:
    if os.path.exists(SNAPSHOT_FILE):
        try:
            with open(SNAPSHOT_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {"daily_logs": [], "last_video_views": {}}


def save_snapshots(data: dict):
    with open(SNAPSHOT_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def style_header_row(ws, row_idx: int, col_count: int, fill_hex: str = "1F4E78"):
    fill = PatternFill(start_color=fill_hex, end_color=fill_hex, fill_type="solid")
    font = Font(bold=True, color="FFFFFF", size=11)
    align = Alignment(horizontal="center", vertical="center", wrap_text=True)
    thin = Side(style="thin", color="D9D9D9")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    ws.row_dimensions[row_idx].height = 28
    for c in range(1, col_count + 1):
        cell = ws.cell(row=row_idx, column=c)
        cell.fill = fill
        cell.font = font
        cell.alignment = align
        cell.border = border


def auto_fit_columns(ws, max_width: int = 55):
    for col in ws.columns:
        col_letter = get_column_letter(col[0].column)
        max_len = 0
        for cell in col:
            val = str(cell.value or "")
            # Take longest line for wrapped cells
            longest_line = max((len(line) for line in val.split("\n")), default=0)
            if longest_line > max_len:
                max_len = longest_line
        ws.column_dimensions[col_letter].width = min(max(max_len + 4, 12), max_width)


def build_excel_report(
    today_str: str,
    channel_info: dict,
    videos_enriched: list,
    daily_logs: list,
    hourly_stats: list,
    keyword_stats: list,
):
    wb = Workbook()

    # ---------------- SHEET 1: Daily Summary ----------------
    ws1 = wb.active
    ws1.title = "Daily Summary"

    headers1 = [
        "Date (BST)",
        "Total Videos",
        "Uploaded Today (BST)",
        "Comedy Show Today",
        "FOI Official Today",
        "Total Live Video Views",
        "Daily Views Gained (+24h)",
        "Followers",
        "Avg Views / Video",
        "Channel Growth Status",
    ]
    ws1.append(headers1)
    style_header_row(ws1, 1, len(headers1), "1F4E78")

    for log in reversed(daily_logs):
        ws1.append([
            log.get("date_bst"),
            log.get("total_videos"),
            log.get("uploaded_today"),
            log.get("comedy_today"),
            log.get("foi_today"),
            log.get("total_video_views"),
            log.get("daily_views_gained"),
            log.get("followers"),
            log.get("avg_views_per_video"),
            log.get("growth_status"),
        ])

    ws1.freeze_panes = "A2"
    auto_fit_columns(ws1)

    # ---------------- SHEET 2: Today & Recent Uploads ----------------
    ws2 = wb.create_sheet("Recent Uploads (Last 48h)")
    headers2 = [
        "Video ID",
        "Playlist / Series",
        "Title",
        "Upload Date (BST)",
        "Upload Hour (BST)",
        "Duration (s)",
        "Total Views",
        "Views Gained (+24h)",
        "Tag Count",
        "Dailymotion URL",
    ]
    ws2.append(headers2)
    style_header_row(ws2, 1, len(headers2), "2F5597")

    recent_cutoff = now_bst() - datetime.timedelta(hours=48)
    recent_videos = [v for v in videos_enriched if v["created_bst"] and v["created_bst"] >= recent_cutoff]
    if not recent_videos:
        recent_videos = videos_enriched[:15]

    for v in recent_videos:
        ws2.append([
            v["id"],
            v["playlist"],
            v["title"],
            v["created_str"],
            v["hour_str"],
            v["duration"],
            v["views_total"],
            v["views_delta"],
            v["tag_count"],
            f"https://www.dailymotion.com/video/{v['id']}",
        ])

    ws2.freeze_panes = "A2"
    auto_fit_columns(ws2)

    # ---------------- SHEET 3: All Videos Performance ----------------
    ws3 = wb.create_sheet("All Videos Ranked")
    headers3 = [
        "Rank",
        "Video ID",
        "Playlist / Series",
        "Title",
        "Upload Date (BST)",
        "Upload Hour (BST)",
        "Duration (s)",
        "Total Views",
        "Views Gained (+24h)",
        "Tag Count",
        "Dailymotion URL",
    ]
    ws3.append(headers3)
    style_header_row(ws3, 1, len(headers3), "385723")

    sorted_videos = sorted(videos_enriched, key=lambda x: x["views_total"], reverse=True)
    for idx, v in enumerate(sorted_videos, start=1):
        ws3.append([
            idx,
            v["id"],
            v["playlist"],
            v["title"],
            v["created_str"],
            v["hour_str"],
            v["duration"],
            v["views_total"],
            v["views_delta"],
            v["tag_count"],
            f"https://www.dailymotion.com/video/{v['id']}",
        ])

    ws3.freeze_panes = "A2"
    auto_fit_columns(ws3)

    # ---------------- SHEET 4: Tag & Time Recommendations ----------------
    ws4 = wb.create_sheet("Tag & Time Insights")
    ws4.append(["NOTE: Analysis & Recommendations ONLY. Schedule and Tags are NOT modified without your approval."])
    ws4["A1"].font = Font(bold=True, color="9C0006", size=12)
    ws4.append([])

    ws4.append(["--- A. PERFORMANCE BY CONTENT / KEYWORD PATTERN ---", "", "", ""])
    ws4.cell(row=ws4.max_row, column=1).font = Font(bold=True, size=11)
    ws4.append(["Pattern / Category", "Video Count", "Total Views", "Avg Views / Video"])
    style_header_row(ws4, ws4.max_row, 4, "833C0C")
    for row in keyword_stats:
        ws4.append(row)

    ws4.append([])
    ws4.append(["--- B. PERFORMANCE BY UPLOAD HOUR (BST) ---", "", "", ""])
    ws4.cell(row=ws4.max_row, column=1).font = Font(bold=True, size=11)
    ws4.append(["Upload Hour (BST)", "Videos Uploaded", "Total Views", "Avg Views / Video"])
    style_header_row(ws4, ws4.max_row, 4, "833C0C")
    for row in hourly_stats:
        ws4.append(row)

    ws4.append([])
    ws4.append(["--- C. ACTIONABLE RECOMMENDATIONS (FOR YOUR APPROVAL BEFORE CHANGING) ---"])
    ws4.cell(row=ws4.max_row, column=1).font = Font(bold=True, size=11)
    recs = [
        [
            "1. Tag Optimization (High Impact)",
            "Current 76 tags on channel are Hollywood/Animation movie tags (e.g. 'sonic 2', 'batman', 'tagalog movie'). "
            "Top-performing videos on your channel (e.g. 'EK SE BADHKAR DO' = 3,599 views) get ~49% of lifetime traffic from Google Search in India.",
            "Suggested Trending Tags to discuss before applying: 'kapil sharma show, kapil sharma show 2026, krushna abhishek comedy, hindi comedy show, "
            "new hindi web series 2026, latest hindi web series, foi studios, bollywood comedy, trending video 2026, hindi full episode'.",
        ],
        [
            "2. Title SEO Pattern",
            "Videos containing 'New Hindi ... 2026' or 'Latest Hindi ... 2026' + episode/promo number outperform generic English titles by >50x on Google Search.",
            "Keep clean Hindi/Indian search keywords in titles (already applied to Comedy Show; can be reviewed for FOI Official after checking growth).",
        ],
        [
            "3. Posting Time Tracking",
            f"Report generated on {today_str} (BST). After 3-7 days of tracking Comedy Show (7:30 PM BST) & FOI Official (3 PM, 5 PM, 8 PM, 10 PM BST), "
            "compare Sheet 1 ('Daily Views Gained') and Sheet 4 ('Performance by Upload Hour') before adjusting any times.",
            "No schedule changes will be made automatically without your confirmation.",
        ],
    ]
    ws4.append(["Topic", "Observed Pattern from Channel Data", "Suggested Action (Pending Your Approval)"])
    style_header_row(ws4, ws4.max_row, 3, "1F4E78")
    for r in recs:
        ws4.append(r)

    auto_fit_columns(ws4, max_width=70)
    wb.save(EXCEL_FILE)
    print(f"[OK] Saved Excel workbook: {EXCEL_FILE}")


def run_daily_analytics():
    now_local = now_bst()
    today_str = now_local.strftime("%Y-%m-%d")
    print("=" * 60)
    print(f"📊 DAILYMIDNIGHT ANALYTICS REPORT ({today_str} {now_local.strftime('%H:%M')} BST)")
    print("=" * 60)

    token = get_rest_token()
    if not token:
        sys.exit(1)

    headers = {"Authorization": f"Bearer {token}"}

    channel_info = fetch_channel_info(headers)
    followers = channel_info.get("followers_total", 0) or 0
    print(f"[*] Channel: {channel_info.get('screenname')} ({DM_CHANNEL_ID}) | Followers: {followers}")

    # Playlist memberships
    playlist_lookup = {}
    for pid, pname in PLAYLIST_MAP.items():
        vids = fetch_playlist_video_ids(headers, pid)
        for v in vids:
            playlist_lookup[v] = pname
        print(f"    - Playlist '{pname}' ({pid}): {len(vids)} videos")

    raw_videos = fetch_all_videos(headers)
    print(f"[*] Total live videos fetched: {len(raw_videos)}")

    snapshots = load_snapshots()
    prev_views_map = snapshots.get("last_video_views", {})
    prev_logs = snapshots.get("daily_logs", [])
    prev_total_views = prev_logs[-1]["total_video_views"] if prev_logs else None

    videos_enriched = []
    new_views_map = {}
    total_video_views = 0
    uploaded_today = 0
    comedy_today = 0
    foi_today = 0

    hour_buckets = defaultdict(lambda: {"count": 0, "views": 0})
    kw_buckets = {
        "Hindi Web Series / WooW (Jun 2026)": {"count": 0, "views": 0},
        "Comedy Show (Kapil Sharma)": {"count": 0, "views": 0},
        "FOI Official / Boudoir / Magazine": {"count": 0, "views": 0},
        "Other Videos": {"count": 0, "views": 0},
    }

    for v in raw_videos:
        vid = v.get("id")
        title = v.get("title", "")
        views = int(v.get("views_total") or 0)
        prev_v = prev_views_map.get(vid)
        delta = (views - prev_v) if (prev_v is not None) else 0
        total_video_views += views
        new_views_map[vid] = views

        created_bst = ts_to_bst(v.get("created_time"))
        created_date = created_bst.strftime("%Y-%m-%d") if created_bst else "N/A"
        created_str = created_bst.strftime("%Y-%m-%d %H:%M") if created_bst else "N/A"
        hour_str = f"{created_bst.hour:02d}:00" if created_bst else "N/A"

        playlist = playlist_lookup.get(vid, "General / Unassigned")

        # Count today's uploads (also include yesterday-late if run right at 12:00 AM BST)
        if created_date == today_str or (
            created_bst and (now_local - created_bst).total_seconds() <= 86400
        ):
            uploaded_today += 1
            if playlist == "Comedy Show":
                comedy_today += 1
            elif playlist == "FOI Official":
                foi_today += 1

        if created_bst:
            hour_buckets[hour_str]["count"] += 1
            hour_buckets[hour_str]["views"] += views

        tl = title.lower()
        if playlist == "Comedy Show" or "kapil sharma" in tl:
            grp = "Comedy Show (Kapil Sharma)"
        elif playlist == "FOI Official" or "foi" in tl or "boudoir" in tl:
            grp = "FOI Official / Boudoir / Magazine"
        elif "woow" in tl or "web series" in tl or "hindi movie" in tl:
            grp = "Hindi Web Series / WooW (Jun 2026)"
        else:
            grp = "Other Videos"

        kw_buckets[grp]["count"] += 1
        kw_buckets[grp]["views"] += views

        videos_enriched.append({
            "id": vid,
            "playlist": playlist,
            "title": title,
            "created_bst": created_bst,
            "created_str": created_str,
            "hour_str": hour_str,
            "duration": int(v.get("duration") or 0),
            "views_total": views,
            "views_delta": delta,
            "tag_count": len(v.get("tags") or []),
        })

    if prev_total_views is not None:
        daily_views_gained = total_video_views - prev_total_views
    else:
        # First baseline snapshot
        daily_views_gained = 0

    avg_views = round(total_video_views / len(raw_videos), 2) if raw_videos else 0

    if prev_total_views is None:
        growth_status = "Baseline Captured (Day 1)"
    elif daily_views_gained >= 100:
        growth_status = "Strong Growth (+100+ views/day)"
    elif daily_views_gained > 0:
        growth_status = f"Growing (+{daily_views_gained} views today)"
    else:
        growth_status = "Flat / Needs Tag & Title Review"

    daily_entry = {
        "date_bst": today_str,
        "timestamp_bst": now_local.strftime("%Y-%m-%d %H:%M:%S"),
        "total_videos": len(raw_videos),
        "uploaded_today": uploaded_today,
        "comedy_today": comedy_today,
        "foi_today": foi_today,
        "total_video_views": total_video_views,
        "daily_views_gained": daily_views_gained,
        "followers": followers,
        "avg_views_per_video": avg_views,
        "growth_status": growth_status,
    }

    # Replace today's entry if already run today, else append
    if prev_logs and prev_logs[-1].get("date_bst") == today_str:
        prev_logs[-1] = daily_entry
    else:
        prev_logs.append(daily_entry)

    snapshots["daily_logs"] = prev_logs
    snapshots["last_video_views"] = new_views_map
    snapshots["last_updated_bst"] = now_local.strftime("%Y-%m-%d %H:%M:%S")
    save_snapshots(snapshots)

    hourly_stats = []
    for hr in sorted(hour_buckets.keys()):
        cnt = hour_buckets[hr]["count"]
        vw = hour_buckets[hr]["views"]
        hourly_stats.append([hr, cnt, vw, round(vw / cnt, 2) if cnt else 0])

    keyword_stats = []
    for grp, st in kw_buckets.items():
        cnt = st["count"]
        vw = st["views"]
        keyword_stats.append([grp, cnt, vw, round(vw / cnt, 2) if cnt else 0])

    build_excel_report(
        today_str=today_str,
        channel_info=channel_info,
        videos_enriched=videos_enriched,
        daily_logs=prev_logs,
        hourly_stats=hourly_stats,
        keyword_stats=keyword_stats,
    )

    print(f"[SUMMARY] Date: {today_str} | Total Videos: {len(raw_videos)} | Views: {total_video_views} (+{daily_views_gained} today) | Followers: {followers}")
    print(f"[SUMMARY] Status: {growth_status}")


if __name__ == "__main__":
    run_daily_analytics()
