import httpx
from bs4 import BeautifulSoup
import json
import re
import asyncio
from datetime import datetime, timezone, timedelta
from pathlib import Path

COMPANIES_FILE = "companies.txt"
STATE_FILE = "state.json"
README_FILE = "README.md"
NAMES_FILE = "names.json"
TIERS_FILE = "tiers.json"


def load_companies() -> list[str]:
    """讀取 companies.txt，回傳 [代號, ...]"""
    companies = []
    for line in Path(COMPANIES_FILE).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            companies.append(line)
    return companies


def load_names() -> dict:
    """讀取本地 names.json（上市＋上櫃公司名稱）"""
    if Path(NAMES_FILE).exists():
        return json.loads(Path(NAMES_FILE).read_text(encoding="utf-8"))
    return {}


def load_tiers() -> dict:
    """讀取 tiers.json（{代號: 1|2|3}，由潛在買家開發技能同步；沒有則不顯示 Tier）"""
    if Path(TIERS_FILE).exists():
        return json.loads(Path(TIERS_FILE).read_text(encoding="utf-8"))
    return {}


def tier_label(tiers: dict, co_id: str) -> str:
    t = tiers.get(co_id)
    return f"T{t}" if t else "-"


ONLINE_KW = ("線上", "視訊", "網路", "直播", "電話會議", "webcast", "online", "virtual",
             "teams", "zoom", "webex", "google meet", "conference call", "http")
# 實體場地的字樣：門牌（12號、11樓、3F）或場地名稱。主辦單位名稱（某某證券、證交所）不算場地。
VENUE_RE = re.compile(r"[0-9０-９一二三四五六七八九十百]+\s*(號|樓|f\b)|飯店|酒店|會議室|會議中心|會館|大樓|廳|教室|多功能|會議廳|總部|廠區")
# 海外場次（券商海外論壇、海外路演）。台灣場地名稱裡不會出現這些字。
OVERSEAS_KW = ("新加坡", "香港", "澳門", "倫敦", "歐洲", "美國", "紐約", "波士頓", "舊金山", "洛杉磯", "芝加哥",
               "日本", "東京", "大阪", "韓國", "首爾", "上海", "北京", "深圳", "廣州", "泰國", "曼谷",
               "馬來西亞", "吉隆坡", "越南", "胡志明", "河內", "印尼", "雅加達", "菲律賓", "馬尼拉", "印度", "孟買",
               "澳洲", "雪梨", "墨爾本", "杜拜", "巴黎", "法蘭克福", "蘇黎世", "日內瓦", "愛丁堡", "阿姆斯特丹",
               "米蘭", "馬德里", "斯德哥爾摩", "哥本哈根", "多倫多", "溫哥華", "海外",
               "singapore", "hong kong", "london", "new york", "boston", "san francisco", "tokyo",
               "seoul", "shanghai", "europe", "bangkok", "kuala lumpur", "sydney", "dubai")
HIDDEN_MODES = ("線上", "海外")
NO_VENUE_KW = ("不設實體", "不另設實體", "無實體", "未設實體", "不舉辦實體", "無現場")


def classify_place(place: str) -> str:
    """依「召開法人說明會地點」判斷：線上／海外／實體／實體＋線上；沒有地點回傳空字串"""
    p = (place or "").strip()
    if not p:
        return ""
    low = p.lower()
    if any(k in low for k in OVERSEAS_KW):
        return "海外"
    online = any(k in low for k in ONLINE_KW)
    if not online:
        return "實體"
    if any(k in low for k in NO_VENUE_KW):
        return "線上"
    return "實體＋線上" if VENUE_RE.search(low) else "線上"


def is_online_only(data) -> bool:
    return isinstance(data, dict) and data.get("mode") in HIDDEN_MODES


def load_state() -> dict:
    """讀取上次的日期記錄"""
    if Path(STATE_FILE).exists():
        return json.loads(Path(STATE_FILE).read_text(encoding="utf-8"))
    return {}


def save_state(state: dict):
    Path(STATE_FILE).write_text(
        json.dumps(state, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )


def generate_readme(companies: list[str], state: dict, updates: list[str], names: dict, tiers: dict):
    """生成易讀的 README.md"""
    taipei_tz = timezone(timedelta(hours=8))
    now = datetime.now(taipei_tz).strftime("%Y/%m/%d %H:%M")

    # 先按更新日期（新到舊），再按法說會日期（舊到新）
    def sort_key(co_id):
        data = state.get(co_id, {})
        if isinstance(data, dict):
            updated = data.get("updated", "")
            content = data.get("content", "")
        else:
            updated = ""
            content = ""
        # 更新時間反轉（新的在前），法說會日期正常（舊的在前）
        # 格式: "YYYY/MM/DD HH:MM" -> 移除符號變數字排序
        sort_val = updated.replace("/", "").replace(" ", "").replace(":", "") if updated else ""
        return (-int(sort_val) if sort_val.isdigit() else 0, content)

    sorted_companies = sorted(companies, key=sort_key)
    hidden = [c for c in sorted_companies if is_online_only(state.get(c))]
    sorted_companies = [c for c in sorted_companies if c not in set(hidden)]

    lines = [
        "# 法說會追蹤",
        "",
        "built by [小嚴](https://linkedin.com/in/syen9904)（fork：加上 Tier 標籤、只列台灣實體法說會）",
        "",
        f"最後執行：{now} (UTC+8)",
        "",
    ]

    if updates:
        lines.append("## 🔔 本次更新")
        lines.append("")
        for u in updates:
            lines.append(f"- {u}")
        lines.append("")

    lines.append("## 追蹤清單")
    lines.append("")
    lines.append("- 每日盤前盤後自動更新（確切時間以伺服器排程為主）")
    lines.append("- 排序：更新時間（新→舊），再依法說會開始日期（舊→新）")
    lines.append(f"- 只列台灣實體場次（含實體＋線上）；純線上與海外場次不列，本次隱藏 {len(hidden)} 家")
    lines.append("")
    lines.append("| Tier | 代號 | 公司 | 法說會日期 | 時間 | 形式 | 地點 | 更新時間 |")
    lines.append("|------|------|------|-----------|------|------|------|---------|")

    for co_id in sorted_companies:
        name = names.get(co_id, co_id)
        data = state.get(co_id, {})
        if isinstance(data, dict):
            content = data.get("content", "-")
            updated = data.get("updated", "-")
            time_ = data.get("time") or "-"
            mode = data.get("mode") or "-"
            place = (data.get("place") or "-").replace("|", "／").replace("\n", " ")
        else:
            content = data if data else "-"
            updated = "-"
            time_ = mode = place = "-"
        lines.append(f"| {tier_label(tiers, co_id)} | {co_id} | {name} | {content} | {time_} | {mode} | {place} | {updated} |")

    lines.append("")
    lines.append("---")
    lines.append("")
    lines.append("`companies.txt` 與 `tiers.json` 由「潛在買家開發」技能自動同步，請勿手動編輯（會被覆寫）")

    Path(README_FILE).write_text("\n".join(lines), encoding="utf-8")


async def fetch_content(client: httpx.AsyncClient, co_id: str) -> tuple[str | None, str | None, str, str]:
    """從 HTML 抓公司名稱、法說會日期、時間、地點，回傳 (name, date, time, place)"""
    try:
        res = await client.post(
            "https://mopsov.twse.com.tw/mops/web/ajax_t100sb07_1",
            data={
                "encodeURIComponent": "1",
                "step": "1",
                "firstin": "true",
                "off": "1",
                "TYPEK": "all",
                "co_id": co_id,
            },
        )
        # 被 rate limit 就等 30 秒再試
        if "Overrun" in res.text:
            print(f"  {co_id}: RATE LIMITED, sleeping 30s...")
            await asyncio.sleep(30)
            return await fetch_content(client, co_id)

        soup = BeautifulSoup(res.text, "html.parser")

        # 抓公司名稱（在 "公司名稱：" 後面）
        name = None
        text = soup.get_text()
        if "公司名稱：" in text:
            name = text.split("公司名稱：")[1].split()[0].strip()

        # 抓法說會日期、時間、地點
        date = None
        time_ = ""
        place = ""
        for tr in soup.select("tr"):
            row_text = tr.get_text()
            if "召開法人說明會地點" in row_text and not place:
                td = tr.select("td")[-1] if tr.select("td") else None
                if td:
                    place = " ".join(td.get_text().split())
                continue
            if "召開法人說明會日期" in row_text and date is None:
                m = re.search(r"時間：\s*(\d{1,2})\s*點\s*(\d{1,2})\s*分", " ".join(row_text.split()))
                if m:
                    time_ = f"{int(m.group(1)):02d}:{int(m.group(2)):02d}"
                td = tr.select("td")[-1] if tr.select("td") else None
                if td:
                    blues = [f.get_text().strip() for f in td.select("font[color=blue]")]
                    dates = [b for b in blues if "/" in b and len(b) >= 8]
                    if len(dates) >= 2:
                        start, end = dates[0], dates[1]
                        date = start if start == end else f"{start} ~ {end[4:]}"
                    elif dates:
                        date = dates[0]

        return name, date, time_, place
    except Exception as e:
        print(f"Error fetching {co_id}: {e}")
        return None, None, "", ""


async def main():
    companies = list(dict.fromkeys(load_companies()))
    state = load_state()
    tiers = load_tiers()
    print(f"追蹤 {len(companies)} 間公司")

    all_names = load_names()
    print(f"載入 {len(all_names)} 間公司名稱")

    updates = []
    names = {}  # co_id -> name (stateless)

    taipei_tz = timezone(timedelta(hours=8))
    now_str = datetime.now(taipei_tz).strftime("%Y/%m/%d %H:%M")

    async with httpx.AsyncClient(timeout=30, verify=False) as client:
        for co_id in companies:
            old = state.get(co_id, {})
            old_content = old.get("content", "") if isinstance(old, dict) else old

            name, new_content, new_time, new_place = await fetch_content(client, co_id)
            names[co_id] = name or co_id
            mode = classify_place(new_place)

            if new_content and new_content != old_content:
                state[co_id] = {"content": new_content, "updated": now_str,
                                "time": new_time, "place": new_place, "mode": mode}
                # 純線上與海外場次不列入「本次更新」
                if mode not in HIDDEN_MODES:
                    updates.append(f"**{co_id} {name or ''}**（{tier_label(tiers, co_id)}｜{mode or '形式未載'}）")
                print(f"  {co_id} {name}: UPDATED ({mode})")
            else:
                # 日期沒變也補上／更新時間、地點、形式（不動「更新時間」）
                if new_content and isinstance(state.get(co_id), dict):
                    state[co_id].update({"time": new_time, "place": new_place, "mode": mode})
                print(f"  {co_id} {name}: no change")

            await asyncio.sleep(0.1)

    # 名單由外部同步，退出名單的公司一併從 state 移除（網頁以 state 為準）
    state = {k: v for k, v in state.items() if k in set(companies)}
    save_state(state)
    generate_readme(companies, state, updates, names, tiers)

    if updates:
        print(f"\n更新 {len(updates)} 筆")
    else:
        print("\n無更新")


if __name__ == "__main__":
    asyncio.run(main())
