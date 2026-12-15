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
TITLE_NEW = "<title>全球贸易风险监控看板</title>"

BRAND_OLD = ('<div class="font-bold text-lg tracking-tight glow-text">载堉视界 '
             "<span style=\"color:var(--c-cyan)\">Zaiyu's</span> Horizon</div>\n"
             '      <div class="text-xs hero-sub" style="letter-spacing:.14em">'
             '全球跨境情报平台 · 实时驱动</div>')
BRAND_NEW = ('<div class="font-bold text-lg tracking-tight glow-text">全球贸易'
             '<span style="color:var(--c-cyan)">风险监控</span>看板</div>\n'
             '      <div class="text-xs hero-sub" style="letter-spacing:.14em">'
             '航线风险 · 宏观读数 · 运价监测 · 规则化评分</div>')

H2_OLD = '<h2 class="text-2xl font-bold mb-2">&#127758; 贸易风险与预警中心</h2>'
H2_NEW = '<h2 class="text-2xl font-bold mb-2">&#127758; 全球贸易风险监控看板</h2>'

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

NAV_NEW = ('  <div id="main-nav-pills" class="flex gap-3 flex-wrap items-center mb-6">\n'
           '    <span class="nav-pill active text-sm py-2 px-4" style="cursor:default">'
           '&#127758; 风险监控看板</span>\n'
           '    <a href="index.html" class="nav-pill text-sm py-2 px-4" '
           'style="text-decoration:none">&#8592; 返回载堉视界完整平台</a>\n'
           '  </div>\n')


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
