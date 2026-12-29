import os
import re
import cv2
import pandas as pd
import requests
import yt_dlp

CSV_FILE = "hiking_trails.csv"
GPX_DIR = "gpx"
TEMP_VIDEO = "temp_qr_scan.mp4"
SCANNED_LOG = ".qr_scanned_ids"

os.makedirs(GPX_DIR, exist_ok=True)

def load_scanned_ids():
    if os.path.exists(SCANNED_LOG):
        with open(SCANNED_LOG, "r", encoding="utf-8") as f:
            return set(line.strip() for line in f if line.strip())
    return set()

def save_scanned_id(vid_id):
    if vid_id:
        with open(SCANNED_LOG, "a", encoding="utf-8") as f:
            f.write(vid_id + "\n")

def extract_video_id(url):
    m = re.search(r'(?:v=|youtu\.be/)([a-zA-Z0-9_-]{11})', str(url))
    return m.group(1) if m else ""

def download_gdrive_gpx(url, save_path):
    m = re.search(r'(?:file/d/|open\?id=|id=)([a-zA-Z0-9_-]{20,})', url)
    if not m:
        return False
    file_id = m.group(1)
    dl_url = "".join(["https://", "drive.google.com", "/uc?export=download&id=", file_id])

    try:
        session = requests.Session()
        r = session.get(dl_url, timeout=25)
        for k, v in r.cookies.items():
            if k.startswith("download_warning"):
                r = session.get(dl_url + "&confirm=" + v, timeout=25)
                break
        if r.status_code == 200 and (b"<gpx" in r.content or b"<?xml" in r.content or b"<trk" in r.content):
            with open(save_path, "wb") as f:
                f.write(r.content)
            size_kb = len(r.content) / 1024
            print(f"  🎉 成功掃碼並下載隊長原版 GPX：{save_path}（{size_kb:.1f} KB）")
            return True
    except Exception as e:
        print(f"  ⚠️ Google Drive 下載失敗：{e}")
    return False

def scan_video_for_qr(video_url):
    if os.path.exists(TEMP_VIDEO):
        os.remove(TEMP_VIDEO)

    ydl_opts = {
        "format": "bestvideo[height<=480][ext=mp4]/bestvideo[height<=480]/worstvideo*/worst",
        "outtmpl": TEMP_VIDEO,
        "quiet": True,
        "no_warnings": True
    }


    try:
        print("  📥 正在以免登入訪客模式下載低畫質畫面掃描 QR Code...")
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.download([video_url])
    except Exception as e:
        print(f"  ⚠️ 無法下載影片串流：{e}")
        return None

    if not os.path.exists(TEMP_VIDEO):
        return None

    cap = cv2.VideoCapture(TEMP_VIDEO)
    detector = cv2.QRCodeDetector()
    fps = cap.get(cv2.CAP_PROP_FPS) or 25
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    duration_sec = total_frames / fps

    scan_seconds = list(range(0, int(duration_sec), 1))

    found_url = None
    for sec in scan_seconds:
        cap.set(cv2.CAP_PROP_POS_MSEC, sec * 1000)
        ret, frame = cap.read()
        if not ret:
            continue
        data, _, _ = detector.detectAndDecode(frame)
        if data and ("drive.google" in data.lower() or ".gpx" in data.lower()):
            print(f"  🔍 在影片第 {sec} 秒掃描到路線 GPX QR Code：{data}")
            found_url = data
            break


    cap.release()
    if os.path.exists(TEMP_VIDEO):
        os.remove(TEMP_VIDEO)
    return found_url

def upgrade_missing_or_small_gpx():
    if not os.path.exists(CSV_FILE):
        print("找不到 hiking_trails.csv")
        return

    scanned_ids = load_scanned_ids()
    df = pd.read_csv(CSV_FILE)
    updated_count = 0

    for idx, row in df.iterrows():
        pub_date = str(row.get("發布日期", "")).strip()
        if pub_date < "2026-12-01":
            continue

        route_name = str(row.get("路線名稱", "")).strip()
        vid_url = str(row.get("YouTuber介紹連結", "")).strip()
        gpx_path = str(row.get("GPX下載連結", "")).strip()
        vid_id = extract_video_id(vid_url)

        if not vid_url.startswith("http") or vid_id in scanned_ids:
            continue

        need_scan = False
        if not gpx_path.startswith("gpx/") or not os.path.exists(gpx_path):
            safe_name = re.sub(r'[\\/*?:"<>|]', "", route_name).strip()
            gpx_path = os.path.join(GPX_DIR, f"{safe_name}.gpx")
            need_scan = True
        elif os.path.getsize(gpx_path) < 2048:
            need_scan = True

        if not need_scan:
            continue

        print(f"\n🔎 準備為「{route_name}」（{pub_date}）全片掃描 QR Code...")
        qr_url = scan_video_for_qr(vid_url)
        if qr_url and download_gdrive_gpx(qr_url, gpx_path):
            df.at[idx, "GPX下載連結"] = gpx_path
            updated_count += 1
        else:
            print(f"  ℹ️ 此影片未掃描到有效 Google Drive GPX QR Code，保留現有參考檔。")
        save_scanned_id(vid_id)

    if updated_count > 0:
        df.to_csv(CSV_FILE, index=False, encoding="utf-8-sig")
        print(f"\n✅ 共成功替換/下載 {updated_count} 個隊長 100% 實走原版 GPX 檔案！")
    else:
        print("\n✅ 2026-12-01 後的新路線皆已掃描完畢，無需重複處理。")

if __name__ == "__main__":
    upgrade_missing_or_small_gpx()
