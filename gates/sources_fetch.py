#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""sources_fetch — سحب واحد لكل رابط، وبصمة ووقت، وكتابة claims_live.json.

المشكلة اللي بيحلها: `check_claims` بيفتح لينك كل كارت وقت الفحص، و`source_gate`
بيسحب تاني لما يتنادى بـ`--check-http`. نفس الصفحة بتتسحب أكتر من مرة، والفحص
بيبقى معتمد على الشبكة في لحظة الفحص.

هنا: كل رابط بيتسحب **مرة واحدة**، والنص بيتحفظ في `claims_live/` مع بصمته ووقت
سحبه، و`claims_live.json` بيتكتب بالشكل اللي `check_claims` بيقراه. الفحص بعد كده
بيقرا من القرص — مفيش شبكة، ومفيش سحب تاني.

    python3 gates/sources_fetch.py <ep> [--max-age-h 48] [--force]

كود الخروج:
    0 — كل الروابط مسحوبة وحديثة
    2 — MISSING_INPUT: فيه رابط مش مسحوب (الشبكة/الرابط) — مش عيب في الفيديو
    3 — ERROR: مدخل الحلقة نفسه ناقص (claims.csv / card_texts.csv)

الثمن: السحب بقى نقطة واحدة، فلو الشبكة وقعت كل الادعاءات بتفشل مع بعض. عشان
كده سبب الفشل بيقول «السحب فشل» مش «الادعاء غلط» — عشان مايتصلحش ادعاء سليم
بسبب عطل شبكة.
"""

import csv
import datetime
import hashlib
import json
import os
import re
import subprocess
import sys
import time

UA = "Mozilla/5.0 (compatible; GCE-source-check/1.0)"
TIMEOUT = 30
LIVE_DIR = "claims_live"
RECORD = "claims_live.json"


def _strip_html(raw):
    raw = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", raw)
    raw = re.sub(r"(?s)<[^>]+>", " ", raw)
    raw = (raw.replace("&nbsp;", " ").replace("&amp;", "&")
              .replace("&quot;", '"').replace("&#39;", "'")
              .replace("&lt;", "<").replace("&gt;", ">"))
    return re.sub(r"[ \t\r\f\v]+", " ", raw).strip()


def _urls(ep):
    urls = []
    seen = set()
    for name in ("claims.csv", "sources.csv"):
        p = os.path.join(ep, name)
        if not os.path.exists(p):
            continue
        for row in csv.DictReader(open(p, encoding="utf-8-sig", errors="replace")):
            u = (row.get("url") or "").strip()
            if u and u not in seen:
                seen.add(u)
                urls.append(u)
    return urls


def _fetch(url, dest):
    try:
        out = subprocess.run(["curl", "-fsSL", "--max-time", str(TIMEOUT), "-A", UA, url],
                             capture_output=True, timeout=TIMEOUT + 5)
    except Exception as e:                       # noqa: BLE001
        return None, "السحب فشل (%s)" % e.__class__.__name__
    if out.returncode != 0:
        return None, "السحب فشل (curl %d — ٤٠٤/٥٠٠ غالبًا)" % out.returncode
    raw = out.stdout.decode("utf-8", "replace")
    if not raw.strip():
        return None, "الصفحة رجعت فاضية"
    text = _strip_html(raw) if "<" in raw[:2000] else raw
    with open(dest, "w", encoding="utf-8") as f:
        f.write(text)
    return text, None


def main(argv):
    args = [a for a in argv[1:] if not a.startswith("--")]
    if not args:
        print("الاستخدام: sources_fetch.py <ep> [--max-age-h 48] [--force]")
        return 3
    ep = args[0].rstrip("/")
    force = "--force" in argv
    max_age_h = 48.0
    if "--max-age-h" in argv:
        try:
            max_age_h = float(argv[argv.index("--max-age-h") + 1])
        except (ValueError, IndexError):
            pass

    # claims.csv نظام اتولد بعد الحلقات القديمة. حلقة عندها sources.csv بس مش ناقصة
    # مدخل — الروابط بتتسحب من sources.csv. الشرط: مفيش ولا واحد فيهم.
    _has_claims = os.path.exists(os.path.join(ep, "claims.csv"))
    _has_sources = os.path.exists(os.path.join(ep, "sources.csv"))
    if not _has_claims and not _has_sources:
        print("ERROR: مفيش claims.csv ولا sources.csv في %s" % ep)
        return 3
    if not _has_claims:
        print("ملاحظة: مفيش claims.csv — السحب من sources.csv بس (حلقة قبل نظام claims)")

    urls = _urls(ep)
    if not urls:
        print("MISSING_INPUT: مفيش ولا رابط في claims.csv ولا sources.csv")
        return 2

    live = os.path.join(ep, LIVE_DIR)
    os.makedirs(live, exist_ok=True)

    old = {}
    rec_path = os.path.join(ep, RECORD)
    if os.path.exists(rec_path):
        try:
            for r in json.load(open(rec_path, encoding="utf-8")):
                old[(r.get("url") or "").strip()] = r
        except Exception:                        # noqa: BLE001
            old = {}

    now = datetime.datetime.now().astimezone()
    records, failed, fetched, reused = [], [], 0, 0

    for u in urls:
        fname = hashlib.sha1(u.encode("utf-8")).hexdigest()[:16] + ".txt"
        dest = os.path.join(live, fname)
        prev = old.get(u)
        fresh = False
        if prev and os.path.exists(dest) and not force:
            try:
                age = (now - datetime.datetime.fromisoformat(prev["fetched_at"])).total_seconds() / 3600.0
                fresh = age <= max_age_h
            except Exception:                    # noqa: BLE001
                fresh = False
        if fresh:
            reused += 1
            records.append(prev)
            continue

        text, err = _fetch(u, dest)
        if err:
            failed.append((u, err))
            continue
        fetched += 1
        records.append({"url": u, "file": fname,
                        "sha256": hashlib.sha256(text.encode()).hexdigest()[:16],
                        "fetched_at": now.isoformat(timespec="seconds")})

    with open(rec_path, "w", encoding="utf-8") as f:
        json.dump(records, f, ensure_ascii=False, indent=1)

    print("== سحب المصادر: %s — %d رابط · %d سحب جديد · %d من الكاش · %d فشل"
          % (ep, len(urls), fetched, reused, len(failed)))
    for u, err in failed:
        print("   ! %s — %s" % (u, err))

    if failed:
        print("MISSING_INPUT: %d رابط مش مسحوب (شبكة/رابط، مش ادعاء): %s"
              % (len(failed), ", ".join(u for u, _ in failed[:4])))
        return 2
    print("PASS: %d رابط مسحوب، %s مكتوب" % (len(records), RECORD))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
