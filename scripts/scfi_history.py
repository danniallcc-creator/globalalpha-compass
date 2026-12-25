#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""SCFI 综合指数 1年内周度读数 + 近12个月月均（data/scfi_history.json）

数据来源铁律：只收录真实公布值，任何缺失月份留空，绝不估算。
  1) 增量：fetch_trending.py 每日抓到官方「本期/上期」读数后调 ensure() 合并；
  2) 回溯：缺月时从 Internet Archive Wayback 拉 SSE 官方页原始快照
     （zh: www.sse.net.cn/index/singleIndex?indexType=scfi；
       en: en.sse.net.cn/indices/scfinew.jsp），同一张表结构解析 (公布日期 -> 指数值)；
  3) 种子：个别周官方页未被存档、但权威媒体全文引用了交易所当日公布值的，
     以「带出处 URL 的种子读数」入库（SEED_WEEKLY，来源注明媒体与原文标题）。

月均口径：某月月均 = 该月内全部真实周度读数的算术平均（n 记录条数）。
"""

import json
import os
import re
import sys
import time
from datetime import datetime, timedelta

import requests

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__)) if False else os.path.dirname(os.path.abspath(__file__))
DATA_PATH = os.path.join(SCRIPT_DIR, '..', 'data', 'scfi_history.json')
DATA_PATH = os.path.normpath(DATA_PATH)

UA = {'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/125 Safari/537.36',
      'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/125 Safari/537.36'}

ARCHIVE_SOURCES = [
    'https://www.sse.net.cn/index/singleIndex?indexType=scfi',
    'https://en.sse.net.cn/indices/scfinew.jsp',
]

# 回溯请求节流与上限：整轮 backfill 最多抓这么多个快照
MAX_SNAPSHOTS = 55
SNAP_SLEEP = 1.2
BACKFILL_COOLDOWN_DAYS = 14

# 带出处的周度种子读数（本轮公开报道原文核对到的官方公布值；媒体均转引上海航运交易所）
SEED_WEEKLY = [
    ('2026-03-20', 1706.95, '中泰证券交运周报转引：截至3月20日 SCFI报收1706.95点，周环比-0.20% (systest.fygsoft.com 转载报告)'),
    ('2026-03-27', 1827.00, '华源证券晨会精粹260330：SCFI综合运价指数环比+7.0%至1827点（原文取整，wt.microbell.com）'),
    ('2026-04-30', 1911.40, '国际海事信息网《2026年1-4月中国集装箱运价指数回顾》：4月30日 SCFI收于1911.40点 (simic.net.cn news id=275695)'),
    ('2026-05-15', 2140.66, '国金证券交运行业周报2026-05-17：本周SCFI为2140.66点，环比+9.5% (pdf.dfcfw.com H3_AP202605171822383818)'),
    ('2026-06-18', 3121.69, '微运网 2026-06-22 引 SSE 6/18 发布：SCFI综合指数报收3121.69点 (weiyun001.com/newsIframe/25559)'),
    ('2026-08-28', 3509.54, '《财经》客户端 2026-08-28 快讯：截至8月28日 SCFI报3509.54点 (news.caijingmobile.com/flash/detail/845611)'),
    ('2026-09-04', 3590.05, '财联社 9月4日电：截至9月4日 SCFI报3590.05点，与上期相比上涨80.52点 (m.cls.cn/detail/2474228)'),
    ('2026-10-09', 3664.11, '财联社 10月9日电：截至10月9日 SCFI报3664.11点，与上期相比上涨1.81点 (www.cls.cn/detail/2500419)'),
    ('2026-10-23', 3681.34, '东方财富夜盘盘前要闻10月23日：截至10月23日 SCFI报3681.34点，与上期相比上涨1.76点 (wap.eastmoney.com/a/202610233906504824.html)'),
    ('2026-11-06', 3633.45, '东方财富快讯：截至11月6日 SCFI报3633.45点，与上期相比下跌53.9点 (so.eastmoney.com/news/s?keyword=SCFI 检索快照)'),
    ('2026-11-27', 3569.54, '国际海事信息网《2026年1-11月中国集装箱运价指数回顾》：11月27日 SCFI收于3569.54点 (simic.net.cn news id=277592)'),
    ('2026-12-04', 3606.44, '财联社 12月4日电：截至12月4日 SCFI报3606.44点，与上期相比上涨36.9点 (www.cls.cn/detail/2553055)'),
]


def _load(path):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return {}


def _months_back(n, today):
    """最近 n 个自然月标签 ['YYYY-MM', ...]，含当月，从旧到新。"""
    out = []
    y, m = today.year, today.month
    for _ in range(n):
        out.append('%04d-%02d' % (y, m))
        if m == 1:
            y, m = y - 1, 12
        else:
            m -= 1
    return sorted(out)


def parse_pairs(html):
    """SSE 运价指数页（zh/en 两种版式）→ {公布日期: 综合指数值, 上期日期: 上期值}。

    zh: 「上期<br>2026-08-21 本期<br>2026-08-28」表头 + 综合指数行两列数值；
    en: Previous Index / Current Index + Comprehensive Index 行。
    解析不到返回 {}，绝不猜。
    """
    prev_d = re.search(r'上期[^0-9]{0,10}(20\d\d-\d\d-\d\d)', html)
    cur_d = re.search(r'本期[^0-9]{0,10}(20\d\d-\d\d-\d\d)', html)
    if not prev_d:
        prev_d = re.search(r'Previous Index[^0-9]{0,60}(20\d\d-\d\d-\d\d)', html)
    if not cur_d:
        cur_d = re.search(r'Current Index[^0-9]{0,60}(20\d\d-\d\d-\d\d)', html)
    if not (prev_d and cur_d):
        return {}
    for tr in re.findall(r'<tr[^>]*>.*?</tr>', html, re.S):
        if ('综合指数' not in tr) and ('Comprehensive' not in tr):
            continue
        nums = re.findall(r'[0-9][0-9,]{2,7}(?:\.[0-9]{1,2})?', tr)
        vals = []
        for x in nums:
            try:
                v = float(x.replace(',', ''))
            except ValueError:
                continue
            if 300.0 <= v <= 8000.0:
                vals.append(v)
        if len(vals) >= 2:
            return {cur_d.group(1): vals[1], prev_d.group(1): vals[0]}
        return {}
    return {}


def _cdx_snapshots(url, from_dt, to_dt, prefix=False):
    q = ('&matchType=prefix' if prefix else '')
    api = ('https://web.archive.org/cdx/search/cdx?url=' + requests.utils.quote(url, safe='') + q +
           '&output=json&filter=statuscode:200&collapse=digest&from=' + from_dt + '&to=' + to_dt +
           '&limit=400')
    r = requests.get(api, headers=UA, timeout=60)
    if r.status_code != 200:
        return []
    try:
        rows = json.loads(r.text)
    except ValueError:
        return []
    if not isinstance(rows, list) or len(rows) < 2:
        return []
    return [(row[1], row[2]) for row in rows[1:] if len(row) > 3]

# 前缀扫描能捞到带不同 query 变体的快照；只保留严格命中 SCFI 综合指数页的
_PREFIX_SCANS = [
    ('sse.net.cn/index/singleIndex', ('indextype=scfi',)),   # 排除 scfis(结算指数)等其它 query
]

def _cdx_prefix(url_base, from_dt, to_dt):
    try:
        rows = _cdx_snapshots(url_base, from_dt, to_dt, prefix=True)
    except Exception:
        return []
    keep = [r for r in rows if r[1].split('?')[-1].lower() == 'indextype=scfi']
    return keep



def _fetch_snapshot(ts, original):
    u = 'https://web.archive.org/web/' + ts + 'id_/' + original
    r = requests.get(u, headers=UA, timeout=90, allow_redirects=True)
    if r.status_code == 200 and len(r.text) > 3000:
        return r.text
    return None


def backfill_from_archive(weekly, want_months):
    """把缺月周读数从 Wayback 快照补进 weekly。返回 (新增条数, 抓取快照数)。"""
    want = set(want_months)
    today = datetime.utcnow()
    from_dt = (today - timedelta(days=400)).strftime('%Y%m%d')
    to_dt = today.strftime('%Y%m%d')
    added = 0
    fetched = 0
    for src in ARCHIVE_SOURCES:
        try:
            snaps = _cdx_snapshots(src, from_dt, to_dt)
        except Exception as e:
            print('  [WARN] scfi_history cdx %s: %s' % (src[:50], e))
            continue
        if 'singleIndex' in src:
            seen = set(snaps)
            for base, _sfx in _PREFIX_SCANS:
                for row in _cdx_prefix(base, from_dt, to_dt):
                    if row not in seen:
                        seen.add(row)
                        snaps.append(row)
        snaps = [s for s in snaps if s[0] >= from_dt]
        snaps.sort(key=lambda s: s[0], reverse=True)
        for ts, original in snaps:
            if fetched >= MAX_SNAPSHOTS:
                break
            got = want - {d[:7] for d in weekly}
            if not got and fetched >= 8:
                break  # 月份已齐，多抓几个兜底后停
            try:
                html = _fetch_snapshot(ts, original)
            except Exception as e:
                html = None
            fetched += 1
            time.sleep(SNAP_SLEEP)
            if not html:
                continue
            pairs = parse_pairs(html)
            for d, v in pairs.items():
                if d not in weekly:
                    weekly[d] = v
                    added += 1
        if fetched >= MAX_SNAPSHOTS:
            break
    return added, fetched


def compute_monthly(weekly, months):
    out = []
    for m in months:
        vals = [v for d, v in weekly.items() if d.startswith(m)]
        avg = round(sum(vals) / len(vals), 2) if vals else None
        out.append({'month': m, 'avg': avg, 'n': len(vals),
                    'dates': sorted([d for d in weekly if d.startswith(m)])})
    return out


def ensure(live_updates=None, data_path=None, force_backfill=False):
    """合并增量读数 + （按需）回溯缺月 + 重算月均 + 落盘。返回摘要 dict（打日志用）。"""
    path = data_path or DATA_PATH
    hist = _load(path)
    weekly = {}
    for k, v in (hist.get('weekly') or {}).items():
        if isinstance(v, (int, float)) and re.match(r'^20\d\d-\d\d-\d\d$', k):
            weekly[k] = float(v)

    for d, v, _src in SEED_WEEKLY:
        if d not in weekly:
            weekly[d] = float(v)

    merged = 0
    for d, v in (live_updates or {}).items():
        if v is None:
            continue
        try:
            v = float(v)
        except (TypeError, ValueError):
            continue
        if re.match(r'^20\d\d-\d\d-\d\d$', d) and 300.0 <= v <= 8000.0:
            if weekly.get(d) != v:
                merged += 1
            weekly[d] = v

    today = datetime.utcnow()
    months = _months_back(12, today)
    have = {d[:7] for d in weekly}
    missing = [m for m in months if m not in have]

    last_try = hist.get('last_backfill_attempt')
    cooldown_ok = True
    if last_try:
        try:
            age = (today - datetime.strptime(last_try, '%Y-%m-%dT%H:%M:%SZ')).days
            cooldown_ok = age >= BACKFILL_COOLDOWN_DAYS
        except ValueError:
            cooldown_ok = True

    added = 0
    fetched = 0
    if missing and (force_backfill or cooldown_ok):
        added, fetched = backfill_from_archive(weekly, missing)

    monthly = compute_monthly(weekly, months)
    out = {
        'updated_at': today.strftime('%Y-%m-%dT%H:%M:%SZ'),
        'unit': '点',
        'indicator': 'SCFI 上海出口集装箱运价指数（综合指数）',
        'cadence': 'SSE 每周五发布一期；缺月自 Internet Archive Wayback 官方页快照回溯',
        'weekly': dict(sorted(weekly.items())),
        'monthly': monthly,
        'missing_months': [m for m in months if m not in {x[:7] for x in weekly}],
        'seeded': [d for d, _v, _s in SEED_WEEKLY],
        'backfilled_at': hist.get('backfilled_at') if not added else today.strftime('%Y-%m-%dT%H:%M:%SZ'),
        'last_backfill_attempt': today.strftime('%Y-%m-%dT%H:%M:%SZ'),
    }
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    cov = sum(1 for m in monthly if m['avg'] is not None)
    return {'weekly_points': len(weekly), 'months_covered': '%d/12' % cov,
            'merged_live': merged, 'archive_added': added, 'archive_fetched': fetched}


if __name__ == '__main__':
    force = '--force-backfill' in sys.argv
    summary = ensure(force_backfill=force)
    print('scfi_history:', summary)
