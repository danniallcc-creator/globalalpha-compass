#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
从 index.html 生成独立页 risk-dashboard.html（「全球贸易风险监控看板」）。

存在原因：index.html 承载 6 个业务模块，而风险看板需要一份可单独分享、
不含其他模块导航的页面。为避免两份 HTML 各自手工维护导致漂移，
这里用「派生 + 断言」的方式：index.html 是唯一事实来源，改动后重跑本脚本即可。

用法: python3 scripts/build_risk_dashboard.py
任一锚点未命中都会直接报错退出（而不是静默产出半改状态的页面）。
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, 'index.html')
DST = os.path.join(ROOT, 'risk-dashboard.html')

TITLE_OLD = "<title>载堉视界 Zaiyu's Horizon · 全球跨境情报平台</title>"
# 用户 2026-12-15 手动把独立页标题改成下面这个，派生时必须沿用，不能再被脚本盖回旧值
TITLE_NEW = "<title>载堉视界-全球贸易风险看板</title>"

BRAND_OLD = ('<div class="font-bold text-lg tracking-tight glow-text">载堉视界 '
             "<span style=\"color:var(--c-cyan)\">Zaiyu's</span> Horizon</div>\n"
             '      <div class="text-xs hero-sub" style="letter-spacing:.14em">'
             '全球跨境情报平台 · 实时驱动</div>')
BRAND_NEW = ('<div class="font-bold text-lg tracking-tight glow-text">载堉视界-全球贸易'
             '<span style="color:var(--c-cyan)">风险</span>看板</div>\n'
             '      <div class="text-xs hero-sub" style="letter-spacing:.14em">'
             '航线风险 · 宏观读数 · 运价监测 · 规则化评分</div>')

H2_OLD = '<h2 class="text-2xl font-bold mb-2">&#127758; 贸易风险与预警中心</h2>'
H2_NEW = '<h2 class="text-2xl font-bold mb-2">&#127758; 载堉视界-全球贸易风险看板</h2>'

# 独立看板入口（在主站里指向 risk-dashboard.html，在派生页里指向自身，需移除）
ENTRY_RE = re.compile(
    r'\n\s*<div class="mt-3">\s*<a href="risk-dashboard\.html".*?</a>\s*</div>', re.S)

INIT_NEW = """document.addEventListener('DOMContentLoaded', function() {
  initStarfield();
  updateClock();
  setInterval(updateClock, 1000);
  initMap();
  window._mapInited = true;
  setTimeout(syncMapSize, 120);
  // 看板只加载风险中心所需数据（trending.json + macro_history.json）
  _getTrendingPromise().then(function(d) {
    if (d) {
      if (d.freight_pricing) {
        window._freightRates = d.freight_pricing.rates || {};
        window._freightRatesMeta = d.freight_pricing.rates_meta || {};
      }
      if (d.risk_hotspots) updateRiskHotspots(d.risk_hotspots);
      renderRiskCenter(d);
    } else {
      renderRiskCenter(null);
    }
    setTimeout(syncMapSize, 80);
  }).catch(function(e){ console.error && console.error('[dashboard] load failed:', e); renderRiskCenter(null); });
  var _rsz = null;
  window.addEventListener('resize', function(){ clearTimeout(_rsz); _rsz = setTimeout(syncMapSize, 220); });
});"""

# 独立页与主站完全切割：只有一枚不可点击的标识，没有任何回主站的链接
NAV_NEW = ('  <div id="main-nav-pills" class="flex gap-3 flex-wrap items-center mb-6">\n'
           '    <span class="nav-pill active text-sm py-2 px-4" style="cursor:default">'
           '&#127758; 载堉视界-全球贸易风险看板</span>\n'
           '    <span class="text-xs" style="color:#5f7188">独立页面 &#183; '
           '与主站不互通 &#183; 数据每日自动更新</span>\n'
           '  </div>\n')

# 需要从独立页剥离的主站模块（DOM 与预取数据都不保留）
OTHER_TABS = ('compass', 'news', 'think', 'tools', 'categories')
TAB_HEAD_RE = re.compile(
    r'<div id="tab-(?:%s)" class="tab-content[^"]*">' % '|'.join(OTHER_TABS))
OTHER_PRELOAD_RE = re.compile(
    r'<link rel="preload" href="data/(?:demand_matrix_v2|category_index)\.json"[^\n]*\n')
# 主站里指向独立页的入口在独立页自身里没有意义；独立页内也不允许出现回主站的链接
BACK_LINK_RES = (re.compile(r'\n?\s*<a[^>]*href="index\.html"[^>]*>.*?</a>\s*'),
                 re.compile(r'<a[^>]*href="\.\./index\.html"[^>]*>.*?</a>'))


HERO_IIFE_MARKER = '// ====== Update hero text with V2 data counts ======'


def die(msg):
    sys.stderr.write('[build_risk_dashboard] FAIL: %s\n' % msg)
    raise SystemExit(2)


def replace_once(s, old, new, what):
    if s.count(old) != 1:
        die('%s 锚点命中 %d 次（应为 1）' % (what, s.count(old)))
    return s.replace(old, new, 1)


def main():
    s = open(SRC, encoding='utf-8').read()

    s = replace_once(s, TITLE_OLD, TITLE_NEW, 'title')
    s = replace_once(s, BRAND_OLD, BRAND_NEW, '品牌名')
    s = replace_once(s, H2_OLD, H2_NEW, '板块主标题')

    # 导航：移除 跨境智库/工具箱/市场罗盘/全品类分析 等全部业务模块入口
    m = re.search(r'<div id="main-nav-pills" class="flex gap-3 flex-wrap mb-8">.*?\n  </div>\n', s, re.S)
    if not m:
        die('导航 pills 区块未找到')
    s = s[:m.start()] + NAV_NEW + s[m.end():]

    # 独立看板入口在派生页里没有意义（就是本页），移除
    s2, cnt = ENTRY_RE.subn('', s)
    if cnt != 1:
        die('独立看板入口未命中（%d 次）' % cnt)
    s = s2

    # 剥离主站其他模块的 DOM 与预取，使独立页真正自洽（只留 #tab-risk）
    dropped = 0
    while True:
        m = TAB_HEAD_RE.search(s)
        if not m:
            break
        depth = 0
        end = None
        for tag in re.finditer(r'<div\b|</div>', s[m.start():]):
            depth += 1 if tag.group(0) != '</div>' else -1
            if depth == 0:
                end = m.start() + tag.end()
                break
        if end is None:
            die('%s 模块的 div 未配对，无法安全剥离' % m.group(0)[:40])
        s = s[:m.start()] + s[end:]
        dropped += 1
    if dropped != len(OTHER_TABS):
        die('预期剥离 %d 个主站模块，实际 %d 个' % (len(OTHER_TABS), dropped))
    # 主站已不再预加载这些模块数据；这里保留剥离动作以兼容旧版 index.html
    s, pre_cnt = OTHER_PRELOAD_RE.subn('', s)
    if re.search(r'data/(demand_matrix_v2|category_index)\.json', s.split('</head>')[0]):
        die('独立页 </head> 内仍残留其他模块的 preload')
    if pre_cnt:
        print('  兼容处理：移除主站旧版 preload %d 条' % pre_cnt)
    # 页内任何回主站的锚点都要清掉（导航区已重建，这里兜底其余位置）
    for rx in BACK_LINK_RES:
        s, _ = rx.subn('', s)
    if 'index.html' in s:
        die('独立页中仍残留指向 index.html 的引用')

    # 主站有一处在解析期就拉取海关大表的 IIFE（只为给已剥离的「市场罗盘」标题填文案）。
    # 独立页里它只会白拉 70KB 数据，这里连根拔掉，保证独立页不加载主站模块的数据文件。
    marker = s.find(HERO_IIFE_MARKER)
    if marker < 0:
        die('未找到海关表预取 IIFE 标记，独立页可能仍在加载主站数据')
    tail = s.find('})();', marker)
    if tail < 0:
        die('海关表预取 IIFE 未正常闭合')
    s = s[:marker] + s[tail + len('})();'):]
    if 'loadCustomsExportV2().then' in s:
        die('独立页仍残留海关表预取调用')

    # 只让风险板块处于 active
    def fix_active(mm):
        tag = mm.group(0)
        if 'id="tab-risk"' in tag:
            return tag if 'active' in tag else tag.replace('class="tab-content"', 'class="tab-content active"')
        return tag.replace('class="tab-content active"', 'class="tab-content"')
    s = re.sub(r'<div id="tab-[a-z]+" class="tab-content[^"]*">', fix_active, s)
    if 'id="tab-risk" class="tab-content active"' not in s:
        die('tab-risk 未被置为 active')

    # 替换初始化逻辑：看板不引用搜索框/智库/工具箱 DOM，也不预加载品类大数据
    start = s.index("document.addEventListener('DOMContentLoaded', function() {")
    depth, j = 0, s.index('{', start)
    while True:
        c = s[j]
        if c == '{':
            depth += 1
        elif c == '}':
            depth -= 1
            if depth == 0:
                break
        j += 1
    end = s.index(');', j) + 2
    s = s[:start] + INIT_NEW + s[end:]

    open(DST, 'w', encoding='utf-8').write(s)

    # 产出自检：内联脚本必须全部通过语法解析
    bad = 0
    for i, b in enumerate(re.findall(r'<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>', s, re.S)):
        if not b.strip():
            continue
        p = os.path.join(os.path.dirname(DST), '.dash_check_%d.js' % i)
        open(p, 'w', encoding='utf-8').write(b)
        import subprocess
        if subprocess.call(['node', '--check', p], stdout=subprocess.DEVNULL,
                           stderr=subprocess.STDOUT) != 0:
            bad += 1
            sys.stderr.write('  block %d 语法错误\n' % i)
        os.remove(p)
    if bad:
        die('生成的页面有 %d 个脚本块语法错误' % bad)

    for gone in ('跨境智库', '工具箱', '市场罗盘', '全品类分析'):
        if gone in s.split('id="main-nav-pills"')[1].split('</div>')[0]:
            die('导航中仍残留 %s' % gone)
    print('[build_risk_dashboard] OK -> %s (%.0f KB)' % (os.path.basename(DST), len(s.encode()) / 1024))


if __name__ == '__main__':
    main()
