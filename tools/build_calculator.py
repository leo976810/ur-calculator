"""產生／更新「室內分回速算.html」。

用法（在 都更計算機 資料夾執行）：
    python -I tools/build_calculator.py            # 用 資料來源/zoning.csv 產生
    python -I tools/build_calculator.py --download # 先下載最新分區資料再產生
    python tools/build_calculator.py --download --out index.html  # GitHub 自動更新用（在網站儲存庫執行）

資料：臺北市政府都市發展局「臺北市土地使用分區」開放資料（政府資料開放授權第1版）
"""
import csv
import datetime
import json
import os
import re
import sys
import urllib.request
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "資料來源", "zoning.csv")
TEMPLATE = os.path.join(ROOT, "tools", "template.html")
OUT = os.path.join(ROOT, "室內分回速算.html")
if "--out" in sys.argv:
    OUT = os.path.abspath(sys.argv[sys.argv.index("--out") + 1])
MIN_ROWS = 300000   # 下載的資料筆數低於這個數字，視為下載失敗，不產生網頁
REPORT = os.path.join(ROOT, "tools", "分區對照結果.csv")
SITE = os.path.join(os.path.dirname(ROOT), "都更計算機-網站")
URL = ("https://data.taipei/api/dataset/a132a433-db7c-4387-8085-83e6a093b17f/"
       "resource/bed9a0d3-cb43-438e-825b-93810f8f2b9d/download")

NUM = str.maketrans({"壹": "一", "貳": "二", "參": "三", "肆": "四"})
KIND = {"住宅": "R", "商業": "C"}
DIGIT = {"一": "1", "二": "2", "三": "3", "四": "4"}
VALID = {"R1", "R2", "R2-1", "R2-2", "R3", "R3-1", "R3-2", "R4", "R4-1",
         "C1", "C2", "C3", "C4"}
ZONE_RE = r"第([一二三四])(?:之([一二]))?種(住宅|商業)區"

# 旗標（位元）
F_COND = 1    # 有附帶條件：(特)(遷)、依都市計畫說明書規定…
F_MAYBE = 2   # 但是否在…：可能部分屬於其他分區
F_NONRC = 4   # 不是一般住宅／商業區
F_ORIG = 8    # 原屬某分區（變更需依都市計畫規定）


def zone_code(m):
    if not m:
        return ""
    n, sub, kind = m.group(1), m.group(2), m.group(3)
    code = KIND[kind] + DIGIT[n] + (("-" + DIGIT[sub]) if sub else "")
    return code if code in VALID else ""


def classify(desc):
    """回傳 (主要分區代碼, 原屬分區代碼, 旗標)。"""
    t = desc.translate(NUM)
    primary = zone_code(re.match(ZONE_RE, t))
    orig = zone_code(re.search(r"原屬" + ZONE_RE, t))
    flag = 0
    if not primary:
        flag |= F_NONRC
    if "但是否在" in t:
        flag |= F_MAYBE
    if orig and primary:
        flag |= F_ORIG
    # 扣掉「原屬」與「但是否在」本身的文字，剩下還有括號說明的，就算附帶條件
    rest = re.sub(r"\(原屬[^)]*\)", "", t)
    rest = re.sub(r"\(依都市計畫說明書圖規定辦理，始得作[^)]*使用\)", "", rest)
    rest = re.sub(r"，\s*但是否在.*$", "", rest)
    head = re.match(ZONE_RE, rest)
    tail = rest[head.end():].strip("。 ") if head else ""
    if primary and tail:
        flag |= F_COND
    return primary, orig, flag


def to36(n):
    s = "0123456789abcdefghijklmnopqrstuvwxyz"
    if n == 0:
        return "0"
    out = ""
    while n:
        n, r = divmod(n, 36)
        out = s[r] + out
    return out


SUB_CN = {"1": "一", "2": "二", "3": "三", "4": "四", "5": "五",
          "6": "六", "7": "七", "8": "八", "9": "九"}
DIST_ORDER = ["中正區", "大同區", "中山區", "松山區", "大安區", "萬華區",
              "信義區", "士林區", "北投區", "內湖區", "南港區", "文山區"]


def sec_label(big, sub):
    if sub in ("", "0"):
        return big + "段"
    if sub in SUB_CN:
        return big + "段" + SUB_CN[sub] + "小段"
    return big + "段" + sub


def main():
    if "--download" in sys.argv:
        print("下載最新分區資料…")
        os.makedirs(os.path.dirname(SRC), exist_ok=True)
        urllib.request.urlretrieve(URL, SRC)
    rows = list(csv.DictReader(open(SRC, encoding="utf-8-sig")))
    print("讀入", len(rows), "筆")
    need = {"區段代碼", "行政區", "大段", "小段", "母號", "子號", "分區說明"}
    if len(rows) < MIN_ROWS or not need <= set(rows[0].keys() if rows else []):
        sys.exit(f"資料異常（筆數 {len(rows)}，或欄位不符），停止產生，網頁維持原狀。")

    zones, zidx = [], {}
    secs = {}
    for r in rows:
        d = r["分區說明"].strip()
        if d not in zidx:
            zidx[d] = len(zones)
            zones.append(d)
        code = r["區段代碼"].strip()
        s = secs.setdefault(code, {"dist": r["行政區"].strip(),
                                   "label": sec_label(r["大段"].strip(), r["小段"].strip()),
                                   "p": {}})
        try:
            key = (int(r["母號"]), int(r["子號"]))
        except ValueError:
            continue
        s["p"][key] = zidx[d]

    ztab, cnt = [], Counter()
    for d in zones:
        p, o, f = classify(d)
        ztab.append([d.rstrip("。"), p, o, f])
    with open(REPORT, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["分區說明", "主要分區", "原屬分區", "附帶條件", "可能跨分區", "非住商", "原屬"])
        for d, p, o, f in ztab:
            w.writerow([d, p, o, int(bool(f & F_COND)), int(bool(f & F_MAYBE)),
                        int(bool(f & F_NONRC)), int(bool(f & F_ORIG))])

    out_secs = []
    for code, s in secs.items():
        toks, pm, pz = [], 0, -1
        for (m, c) in sorted(s["p"]):
            z = s["p"][(m, c)]
            t = to36(m - pm) + (("-" + to36(c)) if c else "")
            if z != pz:
                t += ":" + to36(z)
                pz = z
            toks.append(t)
            pm = m
        out_secs.append([code, s["dist"], s["label"], ",".join(toks)])
    out_secs.sort(key=lambda x: (DIST_ORDER.index(x[1]) if x[1] in DIST_ORDER else 99, x[2]))

    for r in rows:
        p, o, f = ztab[zidx[r["分區說明"].strip()]][1:]
        cnt["clean" if p and not f else ("nonrc" if f & F_NONRC else "flag")] += 1

    version = datetime.date.fromtimestamp(os.path.getmtime(SRC)).isoformat()
    data = json.dumps({"zones": ztab, "secs": out_secs, "version": version},
                      ensure_ascii=False, separators=(",", ":"))
    data = data.replace("</", "<\\/")
    html = open(TEMPLATE, encoding="utf-8").read()
    html = html.replace("/*__ZONE_DATA__*/", data).replace("__DATA_VERSION__", version)
    with open(OUT, "w", encoding="utf-8") as fh:
        fh.write(html)
    print(f"分區說明 {len(zones)} 種、地段 {len(out_secs)} 個")
    print(f"地號：一般住商 {cnt['clean']}、住商但需核對 {cnt['flag']}、非住商 {cnt['nonrc']}")
    print(f"已產生 {OUT}（{os.path.getsize(OUT)/1024/1024:.2f} MB）")
    # 同步到網站資料夾（GitHub Pages 用）：網頁、範本、本工具。不放投報、回測或任何個資
    if "--out" not in sys.argv and os.path.isdir(SITE):
        with open(os.path.join(SITE, "index.html"), "w", encoding="utf-8") as fh:
            fh.write(html)
        os.makedirs(os.path.join(SITE, "tools"), exist_ok=True)
        for name in ("template.html", "build_calculator.py"):
            with open(os.path.join(ROOT, "tools", name), encoding="utf-8") as src, \
                 open(os.path.join(SITE, "tools", name), "w", encoding="utf-8", newline="\n") as dst:
                dst.write(src.read())
        print(f"已同步到 {SITE}（要更新網站，再到該資料夾 commit 並 push）")
    print(f"分區對照結果：{REPORT}")


if __name__ == "__main__":
    main()
