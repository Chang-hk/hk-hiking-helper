import streamlit as st
import pandas as pd
import requests
import re

# ==========================================
# 👇 請將下方網址換成你「私人閱讀重點庫」的 Apps Script 部署網址
# ==========================================
API_URL = "https://script.google.com/macros/s/AKfycbyvyopdF_rvmbMX2fV4dGRhBiTrEfLrSGGnUZivh_zkLoUTYq_f3t6ojyLWOMj68IAj/exec"
API_KEY = "My@Reading@2026"
# ==========================================

st.set_page_config(page_title="📚 私人閱讀知識庫", page_icon="📚", layout="wide")

st.markdown("""
<style>
.quote-card {
    background-color: #f8f9fa;
    border-left: 5px solid #4F8BF9;
    padding: 16px 20px;
    border-radius: 10px;
    margin-bottom: 14px;
    box-shadow: 0 2px 5px rgba(0,0,0,0.04);
}
.quote-text { font-size: 1.08rem; line-height: 1.65; color: #1f2937; margin-bottom: 8px; }
.book-meta { font-size: 0.88rem; color: #6b7280; font-weight: 600; }
.note-box { background-color: #fffbeb; border-left: 4px solid #f59e0b; padding: 8px 12px; margin-top: 8px; border-radius: 6px; font-size: 0.92rem; color: #92400e; }
</style>
""", unsafe_allow_html=True)

@st.cache_data(ttl=3600)
def fetch_highlights():
    try:
        res = requests.post(API_URL, json={"action": "get_all_highlights", "key": API_KEY}, timeout=20).json()
        if res.get("status") == "ok":
            return pd.DataFrame(res.get("items", []))
    except Exception as e:
        st.error(f"連線讀取失敗：{e}")
    return pd.DataFrame()

def save_note_to_cloud(row_num, note_text):
    try:
        res = requests.post(API_URL, json={
            "action": "add_note",
            "key": API_KEY,
            "row_num": int(row_num),
            "note": note_text
        }, timeout=15).json()
        return res.get("status") == "ok"
    except Exception:
        return False

def render_card(row, key_prefix):
    star_badge = "⭐ " if str(row.get("star", "")).strip() else ""
    note_html = f'<div class="note-box">💡 <b>個人心得：</b>{row["note"]}</div>' if str(row.get("note", "")).strip() else ""
    st.markdown(f"""
    <div class="quote-card">
        <div class="quote-text">{star_badge}{row['quote']}</div>
        <div class="book-meta">📖 {row['book']} ｜ 來源：{row['source']} ｜ 重溫 {row['count']} 次</div>
        {note_html}
    </div>
    """, unsafe_allow_html=True)
    with st.expander("✏️ 補充或修改心得（自動加 ⭐ 精選星標）"):
        new_note = st.text_area("寫下你的思考與連結：", value=str(row.get("note", "")), key=f"{key_prefix}_ta_{row['row_num']}")
        if st.button("💾 儲存心得至 Google Sheets", key=f"{key_prefix}_btn_{row['row_num']}"):
            if save_note_to_cloud(row["row_num"], new_note):
                st.success("✅ 已成功寫入 Google 閱讀庫！")
                st.cache_data.clear()
                st.rerun()
            else:
                st.error("❌ 儲存失敗，請檢查網路或 API_URL 設定")

st.title("📚 閱讀知識庫")
col_top1, col_top2 = st.columns([4, 1])
with col_top2:
    if st.button("🔄 重新整理資料"):
        st.cache_data.clear()
        st.rerun()

df = fetch_highlights()
if df.empty:
    st.warning("⚠️ 尚未讀取到資料，請確認 `API_URL` 已填入正確的閱讀庫網址，且 Apps Script 已部署 `get_all_highlights`。")
    st.stop()

m1, m2, m3, m4 = st.columns(4)
m1.metric("總收藏劃線", f"{len(df):,} 則")
m2.metric("涵蓋書籍數", f"{df['book'].nunique()} 本")
m3.metric("⭐ 精選筆記", f"{(df['star'].astype(str).str.strip() != '').sum()} 則")
m4.metric("已寫心得數", f"{(df['note'].astype(str).str.strip() != '').sum()} 則")

tab1, tab2, tab3, tab4 = st.tabs([
    "🔗 跨書相近觀點串聯",
    "📖 按書籍完整重溫",
    "🏷️ 按主題領域複習",
    "⭐ 精選與心得筆記庫"
])

with tab1:
    st.subheader("跨書主題閱讀（Syntopical Reading）")
    preset_tags = {
        "💰 金錢、複利與財富自由": "金錢|財富|投資|複利|花錢|納瓦爾|資產",
        "🧠 專注力、習慣與時間管理": "習慣|專注|時間|選擇|努力|高效|睡眠|工作",
        "❤️ 情緒平靜、自我覺察與內耗": "情緒|焦慮|平靜|快樂|內在|隨他們去|自我|壓力",
        "👨‍👩‍👧 親子教養與陪伴成長": "孩子|教養|父母|成長|陪伴|教育|學習"
    }
    selected_tag = st.radio("快速選擇核心概念牆：", list(preset_tags.keys()), horizontal=True)
    custom_kw = st.text_input("或輸入自訂關鍵字搜尋跨書觀點（可用 | 分隔多個詞，例如：時間|選擇）：", "")
    pattern = custom_kw.strip() if custom_kw.strip() else preset_tags[selected_tag]

    matched = df[df["quote"].str.contains(pattern, case=False, na=False, regex=True) |
                 df["book"].str.contains(pattern, case=False, na=False, regex=True)]
    st.info(f"共從 **{matched['book'].nunique()} 本不同書籍** 中串聯出 **{len(matched)} 則** 相近觀點：")
    for _, r in matched.head(20).iterrows():
        render_card(r, "t1")

with tab2:
    st.subheader("按特定書籍沉浸式重溫")
    book_counts = df["book"].value_counts()
    book_options = [f"{b}（{c} 則）" for b, c in book_counts.items()]
    chosen_label = st.selectbox("請選擇要重溫的書籍：", book_options)
    chosen_book = chosen_label.rsplit("（", 1)[0]
    book_df = df[df["book"] == chosen_book]
    st.caption(f"📖 **{chosen_book}** 共有 **{len(book_df)} 則** 劃線重點：")
    for _, r in book_df.iterrows():
        render_card(r, "t2")

with tab3:
    st.subheader("四大主題領域系統複習")
    topic_map = {
        "💰 財富與投資": r"金錢|致富|財富|投資|納瓦爾|花錢|複利|階梯|迷思|新富族|刷新",
        "🧠 習慣與專注": r"習慣|專注|時間|15分鐘|選擇|努力|高效|睡眠|原力|超速|用腦|門薩|工作",
        "❤️ 心理與教養": r"心理|情緒|教養|孩子|榮格|正念|內在|人生|快樂|隨他們去|張開的手|我可能錯了|犯錯|治療|抱負|認識",
        "🌟 哲學思辨與其他": None
    }
    chosen_topic = st.selectbox("選擇複習領域：", list(topic_map.keys()))
    if topic_map[chosen_topic]:
        t_df = df[df["book"].str.contains(topic_map[chosen_topic], regex=True, na=False) |
                  df["quote"].str.contains(topic_map[chosen_topic], regex=True, na=False)]
    else:
        all_known = "|".join([v for v in topic_map.values() if v])
        t_df = df[~(df["book"].str.contains(all_known, regex=True, na=False) |
                    df["quote"].str.contains(all_known, regex=True, na=False))]
    st.caption(f"此領域共收錄 **{len(t_df)} 則** 重點（涵蓋 {t_df['book'].nunique()} 本書）：")
    for _, r in t_df.head(20).iterrows():
        render_card(r, "t3")

with tab4:
    st.subheader("⭐ 精選星標與個人心得筆記專區")
    starred_df = df[(df["star"].astype(str).str.strip() != "") | (df["note"].astype(str).str.strip() != "")]
    if starred_df.empty:
        st.info("目前尚未標記精選心得，你可以在上方任一分頁展開卡片寫下心得，它就會自動出現在這裡！")
    else:
        st.success(f"共收錄 **{len(starred_df)} 則** 你的精選金句與心得反思：")
        for _, r in starred_df.iterrows():
            render_card(r, "t4")
