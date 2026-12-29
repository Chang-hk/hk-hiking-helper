import os
import re
import json
import pandas as pd
import requests
import yt_dlp

CSV_FILE = "hiking_trails.csv"
GPX_DIR = "gpx"

YT_BASE = "https://www." + "youtube.com"
CHANNEL_URL = YT_BASE + "/@captainvlchannel/videos"

# 👇 請填入你第一個 Cloudflare 帳號的 API Token（用於自動整理路線資訊與座標）
CF_ACCOUNT_ID = "8965387c36327fa007527b0a6227a83b"
TOKEN_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".cf_token")
CF_API_TOKEN = open(TOKEN_FILE, "r", encoding="utf-8").read().strip() if os.path.exists(TOKEN_FILE) else os.environ.get("CF_API_TOKEN", "").strip()

os.makedirs(GPX_DIR, exist_ok=True)

def extract_video_id(url):
    m = re.search(r'(?:v=|youtu\.be/)([a-zA-Z0-9_-]{11})', str(url))
    return m.group(1) if m else ""

def load_existing():
    if os.path.exists(CSV_FILE):
        df = pd.read_csv(CSV_FILE)
        ids = set(df["YouTuber介紹連結"].dropna().apply(extract_video_id)) if "YouTuber介紹連結" in df.columns else set()
        ids.discard("")
        return df, ids
    return pd.DataFrame(), set()

def is_hong_kong_hike(title, desc):
    hk_title_kw = ["香港", "大嶼山", "大東山", "二東山", "爛頭營", "西貢", "大埔", "沙田", "屯門", "元朗", "港島", "新界", "郊遊", "行山", "山徑", "HK Hiking", "Hong Kong Hiking"]
    if any(kw.lower() in title.lower() for kw in hk_title_kw):
        return True
    return False


def analyze_route_with_ai(raw_title, desc):
    clean_name = re.split(r'[\[［｜|]', raw_title)[0].strip()
    clean_name = re.sub(r'[⛰️🌲🏃‍♂️🎬]', '', clean_name).strip()
    fallback = {
        "路線名稱": clean_name or raw_title[:20],
        "難度": "⭐⭐",
        "預計時間": "約3-4小時",
        "起步交通": "請參考影片說明欄起點交通",
        "路線亮點與長輩貼士": "跟隨 Captain VL 實地路線，注意防曬與補充水分。",
        "waypoints": [
            {"name": "起點", "lat": 22.2750, "lon": 113.9450},
            {"name": "中途景觀點", "lat": 22.2650, "lon": 113.9550},
            {"name": "終點", "lat": 22.2550, "lon": 113.9650}
        ]
    }

    if "請貼上" in CF_API_TOKEN or not CF_API_TOKEN.strip():
        return fallback

    host = "https://api." + "cloudflare.com"
    url = f"{host}/client/v4/accounts/{CF_ACCOUNT_ID}/ai/v1/chat/completions"
    prompt = f"""
請根據以下香港行山影片標題與說明欄，提取並整理成嚴格的 JSON 格式（只輸出純 JSON，不要加任何說明文字或 Markdown）：
標題：{raw_title}
說明欄：{desc[:1200]}

請輸出以下鍵值（waypoints 請根據香港真實地理座標推算起點、主要山峰/途經點、終點的經緯度，供自製 GPX 軌跡使用）：
{{
  "路線名稱": "精簡純山名或路線名（例如：爛頭營二東山 或 鐵坑山蛇嶺馬草壟，10字以內）",
  "難度": "依距離與爬升給 1 到 4 顆星（例如：⭐ 或 ⭐⭐ 或 ⭐⭐⭐）",
  "預計時間": "例如：約4至5小時",
  "起步交通": "從說明欄提取起點位置與建議前往交通（15字以內）",
  "路線亮點與長輩貼士": "一句話總結風景亮點與安全/長輩注意事項（35字以內）",
  "waypoints": [
    {{"name": "起點名稱", "lat": 22.2500, "lon": 113.9400}},
    {{"name": "途經山峰或景點", "lat": 22.2550, "lon": 113.9480}},
    {{"name": "終點名稱", "lat": 22.2600, "lon": 113.9550}}
  ]
}}
"""
    headers = {"Authorization": f"Bearer {CF_API_TOKEN}", "Content-Type": "application/json"}
    body = {
        "model": "@cf/meta/llama-3.3-70b-instruct-fp8-fast",
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.2,
        "max_tokens": 550
    }
    try:
        r = requests.post(url, headers=headers, json=body, timeout=25)
        if r.status_code == 200:
            content = r.json()["choices"][0]["message"]["content"].strip()
            json_match = re.search(r'\{.*\}', content, re.DOTALL)
            if json_match:
                parsed = json.loads(json_match.group(0))
                for k in fallback:
                    if parsed.get(k):
                        fallback[k] = parsed[k]
    except Exception as e:
        print(f"  ⚠️ AI 解析使用預設值：{e}")
    return fallback

def build_custom_gpx(gpx_path, route_name, waypoints):
    # 若隊長沒提供原版 GPX，則依據路線名稱與起終點座標自動生成標準 GPX 軌跡檔
    wpt_xml = ""
    trkpt_xml = ""
    for pt in waypoints:
        name = str(pt.get("name", route_name))
        lat = float(pt.get("lat", 22.2750))
        lon = float(pt.get("lon", 113.9450))
        wpt_xml += f'  <wpt lat="{lat:.6f}" lon="{lon:.6f}"><name>{name}</name></wpt>\n'
        trkpt_xml += f'      <trkpt lat="{lat:.6f}" lon="{lon:.6f}"><ele>200</ele></trkpt>\n'

    gpx_content = f"""<?xml version="1.0" encoding="UTF-8"?>
<gpx version="1.1" creator="HK-Hiking-Helper-AutoGPX" xmlns="http://topografix.com">
  <metadata><name>{route_name}（自製參考路線）</name></metadata>
{wpt_xml}  <trk>
    <name>{route_name}</name>
    <trkseg>
{trkpt_xml}    </trkseg>
  </trk>
</gpx>
"""
    with open(gpx_path, "w", encoding="utf-8") as f:
        f.write(gpx_content)
    print(f"  🧭 隊長未附原檔，已自動參照路線生成自製 GPX：{gpx_path}")

def get_or_create_gpx(desc, ai_info):
    clean_route_name = str(ai_info["路線名稱"]).strip()
    safe_name = re.sub(r'[\\/*?:"<>|]', "", clean_route_name).strip()
    gpx_path = os.path.join(GPX_DIR, f"{safe_name}.gpx")
    if os.path.exists(gpx_path):
        return gpx_path

    # 1. 優先嘗試從說明欄下載隊長原版 Google Drive GPX
    if desc:
        gd_match = re.search(r'https?://drive\.google\.com/(?:file/d/|open\?id=)([a-zA-Z0-9_-]+)', desc)
        if gd_match:
            file_id = gd_match.group(1)
            dl_url = "https://drive." + "https://google.com" + file_id
            try:
                r = requests.get(dl_url, timeout=20)
                if r.status_code == 200 and (b"<gpx" in r.content or b"<?xml" in r.content):
                    with open(gpx_path, "wb") as f:
                        f.write(r.content)
                    print(f"  📥 已下載隊長原版 GPX：{gpx_path}")
                    return gpx_path
            except Exception:
                pass

    # 2. 若隊長沒提供原版 GPX，自動參照路線起終點生成自製 GPX 存入 gpx/
    build_custom_gpx(gpx_path, clean_route_name, ai_info.get("waypoints", []))
    return gpx_path

def fetch_new_videos():
    df_old, existing_ids = load_existing()
    ydl_opts_flat = {
        "extract_flat": "in_playlist",
        "playlistend": 12,
        "quiet": True,
        "extractor_args": {"youtube": {"lang": ["zh-HK", "zh-Hant"]}}
    }

    print("🔍 正在掃描隊長最新 12 支影片...")
    with yt_dlp.YoutubeDL(ydl_opts_flat) as ydl:
        info = ydl.extract_info(CHANNEL_URL, download=False)
        entries = info.get("entries", []) if info else []

    detail_opts = {
        "quiet": True,
        "skip_download": True,
        "ignore_no_formats_error": True,
        "extractor_args": {"youtube": {"player_client": ["tv", "ios", "mweb"], "lang": ["zh-HK", "zh-Hant"]}}
    }

    new_rows = []
    for entry in entries:
        vid_id = str(entry.get("id", "")).strip()
        if not vid_id or vid_id.startswith("UC"):
            continue

        if vid_id in existing_ids:
            print(f"⏹️ 遇到已收錄舊影片（ID: {vid_id}），停止掃描。")
            break

        vid_url = f"{YT_BASE}/watch?v={vid_id}"
        raw_title = str(entry.get("title", "")).strip()

        try:
            with yt_dlp.YoutubeDL(detail_opts) as ydl_detail:
                detail = ydl_detail.extract_info(vid_url, download=False)
                desc = detail.get("description", "") if detail else ""
                upload_date = str(detail.get("upload_date", "")) if detail else ""
        except Exception:
            desc = ""
            upload_date = ""

        if not is_hong_kong_hike(raw_title, desc):
            print(f"⏭️ 略過非香港行山影片：{raw_title[:28]}...")
            continue

        print(f"✨ 發現香港行山新路線：{raw_title[:35]}...")
        if len(upload_date) == 8:
            pub_date = f"{upload_date[:4]}-{upload_date[4:6]}-{upload_date[6:8]}"
        else:
            pub_date = pd.Timestamp.now().strftime("%Y-%m-%d")

        ai_info = analyze_route_with_ai(raw_title, desc)
        gpx_path = get_or_create_gpx(desc, ai_info)

        new_rows.append({
            "發布日期": pub_date,
            "路線名稱": str(ai_info["路線名稱"]).strip(),
            "地區關鍵字": "香港地區",
            "難度": str(ai_info["難度"]).strip(),
            "預計時間": str(ai_info["預計時間"]).strip(),
            "起步交通": str(ai_info["起步交通"]).strip(),
            "路線亮點與長輩貼士": str(ai_info["路線亮點與長輩貼士"]).strip(),
            "YouTuber介紹連結": vid_url,
            "GPX下載連結": gpx_path
        })

    if not new_rows:
        print("✅ 沒有發現新的香港行山路線。")
        return

    df_new = pd.DataFrame(new_rows)
    df_combined = pd.concat([df_new, df_old], ignore_index=True) if not df_old.empty else df_new
    df_combined.to_csv(CSV_FILE, index=False, encoding="utf-8-sig")
    print(f"💾 已成功將 {len(new_rows)} 條香港行山新路線寫入 {CSV_FILE} 最上方！")

if __name__ == "__main__":
    fetch_new_videos()
