"""oka_shell.py — /atlas/ 下所有页面共用的外壳：顶栏、页脚、oka 设计系统的引用。

顶栏和页脚从 web/design/index.html（线上 /design/）原样复制，只改当前位置（aria-current）。
oka.css / oka.js 部署在 /assets/oka/（deploy/chaoneng/deploy-home.sh），版本号与那边一致：
两个文件内容拼起来的 SHA-1 前 8 位。只用标准库，兼容 Python 3.9。
"""
import hashlib
import html
import os

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
_D = os.path.join(ROOT, 'web', 'design')
with open(os.path.join(_D, 'oka.css'), 'rb') as _a, open(os.path.join(_D, 'oka.js'), 'rb') as _b:
    OKA_V = hashlib.sha1(_a.read() + _b.read()).hexdigest()[:8]

e = html.escape

ICON = ("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Crect width='32' height='32' "
        "rx='8' fill='%23234d8f'/%3E%3Cg stroke='%23fff' stroke-width='2' stroke-linecap='round'%3E%3Cpath d='M16 17L9 9.5M16 "
        "17l7-7.5M16 17v7'/%3E%3C/g%3E%3Cg fill='%23fff'%3E%3Ccircle cx='9' cy='9.5' r='2.6'/%3E%3Ccircle cx='23' cy='9.5' "
        "r='2.6'/%3E%3Ccircle cx='16' cy='24' r='2.6'/%3E%3Ccircle cx='16' cy='17' r='3.4'/%3E%3C/g%3E%3C/svg%3E")

NAV = (('/', '首页'), ('/atlas/', '浏览图谱'), ('/apps/', '应用'), ('/api/', '开放接口'), ('/atlas/status/', '2.0 进度'))

HEADER = '''<a class="oka-skip" href="#main">跳到正文</a>
<header class="oka-header">
  <div class="oka-container oka-header__inner">
    <a class="oka-brand" href="/" aria-label="中国 K12 素养图谱 首页">
      <svg class="oka-brand__mark" viewBox="0 0 32 32" aria-hidden="true"><rect width="32" height="32" rx="8" fill="currentColor"/><g stroke="#fff" stroke-width="2" stroke-linecap="round"><path d="M16 17L9 9.5M16 17l7-7.5M16 17v7"/></g><g fill="#fff"><circle cx="9" cy="9.5" r="2.6"/><circle cx="23" cy="9.5" r="2.6"/><circle cx="16" cy="24" r="2.6"/><circle cx="16" cy="17" r="3.4"/></g></svg>
      <span class="oka-brand__name">中国 K12 素养图谱<small>OpenK12 Atlas</small></span>
    </a>
@@SEARCH@@    <button class="oka-menu-btn" type="button" data-oka-menu aria-expanded="false" aria-controls="oka-nav" aria-label="打开菜单">
      <svg class="oka-i-open" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M4 7h16M4 12h16M4 17h16"/></svg>
      <svg class="oka-i-close" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg>
    </button>
    <nav class="oka-nav" id="oka-nav" aria-label="主导航">
@@NAV@@
      <a class="oka-nav__ext" href="https://github.com/qiuyiwu1989-star/openk12-atlas" target="_blank" rel="noopener">GitHub</a>
    </nav>
  </div>
</header>'''

HEADER_SEARCH = '''    <div class="oka-header__search oka-search oka-search--sm" data-oka-search>
      <div class="oka-search__field">
        <svg class="oka-search__icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/></svg>
        <input class="oka-search__input" type="search" placeholder="搜能力点" aria-label="搜索能力点">
        <kbd class="oka-search__kbd">/</kbd>
      </div>
    </div>
'''

FOOTER = '''<footer class="oka-footer">
  <div class="oka-container">
    <div class="oka-footer__grid">
      <div class="oka-footer__about">
        <h4>中国 K12 素养图谱 · OpenK12 Atlas</h4>
        <p>把国家课程标准拆成能力点的开放公共图谱。</p>
        <p>由浙江大学人工智能学院团队与超能教育发起，杭州春芽实验学校共创试点。</p>
      </div>
      <div><h4>浏览</h4><ul><li><a href="/atlas/">浏览图谱</a></li><li><a href="/atlas/status/">2.0 进度</a></li><li><a href="/3d/">3D 图谱</a></li><li><a href="/2d/">2D 图谱</a></li></ul></div>
      <div><h4>应用</h4><ul><li><a href="/apps/teacher/">教师工作台</a></li><li><a href="/apps/monitoring/">监测结果翻译器</a></li><li><a href="/apps/portfolio/">成长档案示例</a></li><li><a href="/apps/companion/">学伴接入</a></li></ul></div>
      <div><h4>开放</h4><ul><li><a href="/api/">开放接口</a></li><li><a href="/api/#mcp">AI 工具接口</a></li><li><a href="https://github.com/qiuyiwu1989-star/openk12-atlas" target="_blank" rel="noopener">GitHub</a></li><li><a href="/design/">设计规范</a></li></ul></div>
    </div>
    <div class="oka-footer__base">
      <span>AI 共创版：由团队与 AI 共同起草和复核，尚未经过教研审定，请勿作为唯一依据。</span>
      <span>数据 ODbL 1.0 · 文本 CC BY-SA 4.0（2.0 正式发布时拟改为 CC BY 4.0）· 代码 MIT · 课标原文版权归教育部</span>
    </div>
  </div>
</footer>'''


def shell(title, body, desc='', canonical='', current='/atlas/', search=True, css='', js='', head=''):
    """完整页面。css / js 是本页额外的样式表、脚本地址（站内）。"""
    nav = '\n'.join('      <a href="%s"%s>%s</a>' % (h, ' aria-current="page"' if h == current else '', t) for h, t in NAV)
    header = HEADER.replace('@@SEARCH@@', HEADER_SEARCH if search else '').replace('@@NAV@@', nav)
    return ''.join([
        '<!doctype html>\n<html lang="zh-CN" class="oka">\n<head>\n<meta charset="utf-8">\n',
        '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">\n',
        '<meta name="color-scheme" content="light">\n',
        '<title>%s</title>\n' % e(title),
        ('<meta name="description" content="%s">\n' % e(desc)) if desc else '',
        ('<link rel="canonical" href="https://k12.chaoneng.net%s">\n' % canonical) if canonical else '',
        '<link rel="icon" href="%s">\n' % ICON,
        '<link rel="stylesheet" href="/assets/oka/oka.css?v=%s">\n' % OKA_V,
        ('<link rel="stylesheet" href="%s">\n' % css) if css else '',
        head,
        '</head>\n<body>\n', header, '\n<main id="main" class="oka-main">\n', body, '\n</main>\n', FOOTER, '\n',
        '<script src="/assets/oka/oka.js?v=%s" defer></script>\n' % OKA_V,
        ('<script src="%s" defer></script>\n' % js) if js else '',
        '</body>\n</html>\n'])
