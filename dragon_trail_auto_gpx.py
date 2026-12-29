import os
import re
import ssl
import csv
import json
import time
import urllib.request
import urllib.parse
import subprocess
from datetime import datetime

# 解決 macOS Python SSL 憑證驗證失敗問題
SSL_CTX = ssl._create_unverified_context()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CSV_FILE = os.path.join(BASE_DIR, "hiking_trails.csv")
GPX_DIR = os.path.join(BASE_DIR, "gpx")

YT_HOST = "https://" + "www.youtube.com"
CHANNEL_HANDLE = urllib.parse.quote("@龍在山飛龍")
CHANNEL_URL = f"{YT_HOST}/{CHANNEL_HANDLE}/videos"
NOMINATIM_API = "https://" + "nominatim.openstreetmap.org/search"
GITHUB_RAW_GPX = "https://" + "https://githubusercontent.com"
MAX_FETCH = 15

os.makedirs(GPX_DIR, exist_ok=True)


def clean_failed_dragon_rows():
    """清除先前未成功產生 GPX 的【飛龍】紀錄，以便重抓"""
    if not os.path.exists(CSV_FILE):
        return set()
    kept_rows = []
    valid_links = set()
    with open(CSV_FILE, "r", encoding="utf-8-sig") as f:
        reader = list(csv.reader(f))
        if not reader:
            return set()
        header = reader[0]
        for row in reader[1:]:
            if len(row) >= 9 and row[1].startswith("【飛龍】") and not row[8].strip():
                continue
            kept_rows.append(row)
            if len(row) >= 8 and row[7].strip():
                valid_links.add(row[7].strip())

    with open(CSV_FILE, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        writer.writerows(kept_rows)
    return valid_links


def fetch_channel_videos():
    cmd = [
        "yt-dlp",
        "--flat-playlist",
        "--dump-single-json",
        "--playlist-end", str(MAX_FETCH),
        CHANNEL_URL
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    data = json.loads(res.stdout)
    return data.get("entries", [])


def get_video_detail(video_url):
    cmd = ["yt-dlp", "--dump-single-json", "--skip-download", video_url]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        return None
    return json.loads(res.stdout)


def extract_waypoints_from_title(title):
    clean = re.sub(
        r"\d{4}[\.年]\d{1,2}[\.月]\d{1,2}日?|\d{1,2}月\d{1,2}日|（.*?）|\(.*?\)",
        " ",
        title
    )
    parts = [p.strip() for p in re.split(r"[\s/／→➔\-、,，]+", clean) if len(p.strip()) >= 2]
    if len(parts) >= 2:
        return parts
    tokens = re.findall(
        r"[\u4e00-\u9fff]{2,6}?(?:山莊|巴士站|地鐵站|港鐵站|水塘|家樂徑|郊遊徑|自然教育徑|馳馬徑|古道|山頂|山|坳|嶺|灣|角|咀|涌|潭|坑|村|道|亭|石|洞|公園)",
        clean
    )
    return tokens if len(tokens) >= 2 else [clean.strip()]


def geocode_place(place_name, is_shenzhen=False):
    region_hint = "深圳" if is_shenzhen else "香港"
    raw_query = f"{place_name} {region_hint}"
    encoded_q = urllib.parse.quote(raw_query, safe="")
    url = (
        f"{NOMINATIM_API}?q={encoded_q}&format=json&limit=1"
        f"&viewbox=113.75,22.75,114.50,22.15&bounded=1"
    )
    req = urllib.request.Request(url, headers={"User-Agent": "ChangHikingGPXBot/1.3"})
    try:
        with urllib.request.urlopen(req, timeout=12, context=SSL_CTX) as resp:
            items = json.loads(resp.read().decode("utf-8"))
            if items:
                return float(items[0]["lat"]), float(items[0]["lon"])
    except Exception as e:
        print(f"  ⚠️ 座標查詢失敗 ({place_name}): {e}")
    return None


def create_gpx_from_waypoints(route_name, waypoints, is_shenzhen=False):
    coords = []
    for wp in waypoints:
        pt = geocode_place(wp, is_shenzhen=is_shenzhen)
        time.sleep(1.1)
        if pt:
            coords.append((wp, pt[0], pt[1]))
            print(f"    📍 找到節點：{wp} -> ({pt[0]:.5f}, {pt[1]:.5f})")
        else:
            print(f"    ❌ 找不到地標：{wp}")

    if len(coords) < 2:
        return None

    safe_filename = re.sub(r'[\\/*?:"<>|]', "_", route_name) + ".gpx"
    gpx_path = os.path.join(GPX_DIR, safe_filename)

    gpx_ns = "http://" + "https://topografix.com"
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<gpx version="1.1" creator="ChangHiking AutoGPX" xmlns="{gpx_ns}">',
        f'  <trk><name>{route_name}</name><trkseg>'
    ]
    for name, lat, lon in coords:
        lines.append(f'    <trkpt lat="{lat}" lon="{lon}"><name>{name}</name></trkpt>')
    lines.append('  </trkseg></trk>\n</gpx>')

    with open(gpx_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return safe_filename


def main():
    existing_links = clean_failed_dragon_rows()
    entries = fetch_channel_videos()
    new_rows = []

    for entry in entries:
        vid_id = entry.get("id")
        if not vid_id:
            continue
        vid_url = f"{YT_HOST}/watch?v={vid_id}"
        if vid_url in existing_links:
            continue

        detail = get_video_detail(vid_url)
        if not detail:
            continue

        title = detail.get("title", "").strip()
        upload_date = detail.get("upload_date", "")
        pub_date = (
            f"{upload_date[:4]}-{upload_date[4:6]}-{upload_date[6:8]}"
            if len(upload_date) == 8
            else datetime.now().strftime("%Y-%m-%d")
        )

        is_sz = any(k in title for k in ["深圳", "南头", "香密湖", "大南山", "南灣"])
        print(f"🆕 發現龍在山飛龍新影片：{title} ({pub_date})")
        waypoints = extract_waypoints_from_title(title)
        gpx_filename = create_gpx_from_waypoints(title, waypoints, is_shenzhen=is_sz)

        gpx_link = (
            f"{GITHUB_RAW_GPX}/{urllib.parse.quote(gpx_filename)}"
            if gpx_filename
            else ""
        )

        new_rows.append([
            pub_date,
            f"【飛龍】{title}",
            "深圳地區" if is_sz else "香港地區",
            "⭐⭐⭐",
            "約3至4小時",
            f"起點：{waypoints[0]}",
            f"途經：{' ➔ '.join(waypoints)}（無原版QR，系統依影片地名自動生成參考軌跡）",
            vid_url,
            gpx_link
        ])

    if new_rows:
        old_rows = []
        if os.path.exists(CSV_FILE):
            with open(CSV_FILE, "r", encoding="utf-8-sig") as f:
                reader = list(csv.reader(f))
                header = reader[0]
                old_rows = reader[1:]
        else:
            header = [
                "發布日期", "路線名稱", "地區關鍵字", "難度", "預計時間",
                "起步交通", "路線亮點與長輩貼士", "YouTuber介紹連結", "GPX下載連結"
            ]

        with open(CSV_FILE, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(header)
            writer.writerows(new_rows + old_rows)
        print(f"✅ 成功新增 {len(new_rows)} 條「龍在山飛龍」路線！")
    else:
        print("👌 沒有發現新的「龍在山飛龍」路線。")


if __name__ == "__main__":
    main()
