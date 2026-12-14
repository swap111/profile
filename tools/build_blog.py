"""Build the SwapnaLoka blog.

    python tools/build_blog.py [path/to/linkedin_lab]

1. If a linkedin_lab folder is given (or found at the default path), articles #1-#41 of the
   series "Sweat To Register To Reality" are cleaned (internal Source Notes, the LinkedIn caption
   and private cross-links removed) and saved as Markdown in blog_src/.
2. blog_src/*.md -> blog/<nn>-<slug>.html (one page per article, Mermaid diagrams drawn in the browser).
3. blog.html: essays (essays_src/*.md, hosted in full), the series index. 4. feed.xml (RSS), sitemap.xml, robots.txt.

Shared chrome (head assets, menu, footer) is copied from index.html, so menu changes there flow through.
"""
import html
import re
import sys
from pathlib import Path

import markdown

ROOT = Path(__file__).resolve().parent.parent
SRC_DEFAULT = Path('E:/S_Disk/linkedin_posts_innovations/linkedin_lab')
BLOG_SRC = ROOT / 'blog_src'
BLOG_OUT = ROOT / 'blog'
SITE = 'https://swapnaloka.online/'
SERIES = 'Sweat To Register To Reality'
NEWSLETTER_URL = 'https://www.linkedin.com/newsletters/the-swapnaloka-6935642775803547648'
MAX_NO = 41

# ---------------------------------------------------------------- essays (hosted in full; essays_src/*.md)
ESSAY_SRC = ROOT / 'essays_src'
NEW_ESSAY_DATE = '2026-12-11'          # date shown for essays first published on this site
THEMES = [('silicon', 'Silicon & systems'), ('wisdom', 'Wisdom'), ('music', 'Music, arts & sports'), ('mentoring', 'Mentoring & life')]
# card art: (css variant, text)
ESSAY_ART = {
    'safe-ota-rollback': ('ota', '&#x21bb; OTA'),
    'reusable-ip-strategy': ('ip', 'IP'),
    'trinity-of-existence': ('dharma', '&#x0950;'),
    'two-birds-one-tree': ('dharma', '&#x0950;'),
    'mungi-udali-akashi': ('dharma', '&#x0950;'),
    'select-ai-model-edge': ('ai', 'Edge&nbsp;AI'),
    'sdk-first-thinking': ('sdk', '{ SDK }'),
    'presence-becomes-priority': ('music', '&#x266B;'),
    'purpose-of-engineering': ('mentor', '?&nbsp;&#x2192;&nbsp;!'),
    'ppa-tradeoffs-edge-ai': ('ppa', 'P·P·A'),
    'ten-years-of-tabla': ('music', '<span lang="hi">धिं&nbsp;धा</span>'),
    'mridangam-beginners-mind': ('dharma', '<span lang="hi">त&nbsp;कि&nbsp;ट</span>'),
    'laya-and-latency': ('ai', 'Laya&nbsp;·&nbsp;Clock'),
    'two-lines-of-a-ghazal': ('music', '<span lang="hi">नूर</span>'),
    'kho-kho-and-the-team-that-tags-in': ('sport', '<span lang="hi">खो!</span>'),
    'chip-is-half-a-product': ('ip', 'Chip&nbsp;&#x2192;&nbsp;System'),
    'every-microwatt-is-a-decision': ('ota', '&#xB5;W'),
    'bring-up-week': ('sdk', 'boot&gt;_'),
    'tape-out-to-production': ('ppa', 'GDS&nbsp;&#x2192;&nbsp;Fab'),
    'one-team-one-schedule': ('ai', 'HW&nbsp;+&nbsp;FW&nbsp;+&nbsp;SW'),
    'map-drawn-in-railway-tickets': ('mentor', 'JBP&nbsp;&#x2192;&nbsp;BLR'),
    'engineer-meets-balance-sheet': ('ip', '&#x20B9;&nbsp;+&nbsp;&#x3A3;'),
    'idea-to-market-ready': ('mentor', 'Idea&nbsp;&#x2192;&nbsp;Product'),
    'skilling-for-the-real-world': ('ota', 'Lab&nbsp;&#x2192;&nbsp;Floor'),
    'karma-yoga-for-engineers': ('dharma', '<span lang="sa">कर्म</span>'),
    'the-raiders-breath': ('sport', '<span lang="hi">कबड्डी</span>'),
    'mallakhamb-and-the-pole': ('sport', '<span lang="hi">मल्लखंब</span>'),
    'from-village-ground-to-league': ('sport', 'Ground&nbsp;&#x2192;&nbsp;League'),
}


def load_essays():
    """Read essays_src/*.md (front matter + markdown) and order them so the themes interleave."""
    out = []
    for p in sorted(ESSAY_SRC.glob('*.md')):
        t = p.read_text(encoding='utf-8').replace('\r\n', '\n')
        m = re.match(r'---\n(.*?)\n---\n(.*)', t, re.S)
        if not m:
            print(f'skip {p.name}: no front matter')
            continue
        meta = {}
        for line in m.group(1).splitlines():
            if ':' in line:
                k, v = line.split(':', 1)
                meta[k.strip()] = v.strip().strip('"')
        body = re.sub(r'^#\s+.*\n', '', m.group(2).lstrip(), count=1)        # no H1 duplicate of the title
        body = re.sub(r'(\n\s*(#[\w-]+[ \t]*)+)+\s*$', '\n', body.rstrip() + '\n').rstrip() + '\n'   # trailing LinkedIn hashtags
        words = len(re.findall(r'\w+', body))
        out.append({'slug': p.stem, 'title': meta.get('title', p.stem), 'theme': meta.get('theme', 'wisdom'),
                    'tag': meta.get('tag', ''), 'summary': meta.get('summary', ''), 'source': meta.get('source', ''),
                    'date': meta.get('date') or NEW_ESSAY_DATE, 'body': body, 'mins': max(3, round(words / 210))})
    by = {k: sorted([e for e in out if e['theme'] == k], key=lambda e: (e['source'] == '', e['date']), reverse=False)
          for k, _ in THEMES}
    for k in by:   # alternate newsletter essays (newest first) with the site essays
        nl = sorted([e for e in by[k] if e['source']], key=lambda e: e['date'], reverse=True)
        site = [e for e in by[k] if not e['source']]
        mixed = []
        while nl or site:
            for src in (nl, site):
                if src:
                    mixed.append(src.pop(0))
        by[k] = mixed
    order = []
    while any(by.values()):
        for k, _ in THEMES:
            if by[k]:
                order.append(by[k].pop(0))
    return order


def nice_date(iso):
    from datetime import date
    d = date.fromisoformat(iso)
    return f'{d.strftime("%b")} {d.day}, {d.year}'


# ---------------------------------------------------------------- step 1: clean sources
def slug_of(fname):
    return fname[:-3].replace('_', '-')


def clean(text, known):
    """Remove internal material from one lab article."""
    text = text.replace('\r\n', '\n')
    # drop everything from the LinkedIn caption onwards (caption + Source Notes)
    cut = re.search(r'\n## Post Caption', text)
    if cut:
        text = text[:cut.start()]
    text = re.sub(r'\n---\s*$', '\n', text.rstrip()) + '\n'
    # "internal:" cross-links on the Related line
    text = re.sub(r' · internal: .*', '', text)
    text = re.sub(r'\[[^\]]*\]\(\.\./[^)]*\)', '', text)          # any link out of linkedin_lab

    def relink(m):
        label, target = m.group(1), m.group(2)
        name = Path(target).name
        if name in known:
            return f'[{label}]({slug_of(name)}.html)'
        return label                                               # article not on the blog: keep text only
    text = re.sub(r'\[([^\]]+)\]\(([0-9]{2,3}_[^)]+\.md)\)', relink, text)
    text = re.sub(r'(\*\*Related:\*\*)[\s·]*$', '', text, flags=re.M)  # empty Related line
    return text


def sync_sources(src):
    files = sorted(p for p in src.glob('*.md') if re.match(r'^\d{2,3}_', p.name) and int(p.name.split('_')[0]) <= MAX_NO)
    known = {p.name for p in files}
    BLOG_SRC.mkdir(exist_ok=True)
    for p in files:
        out = clean(p.read_text(encoding='utf-8'), known)
        for bad in ('Source Notes', 'Post Caption', 'Innovation_Patents', 'internal:'):
            assert bad not in out, (p.name, bad)
        (BLOG_SRC / p.name).write_text(out, encoding='utf-8')
    print(f'cleaned {len(files)} articles into {BLOG_SRC}')


# ---------------------------------------------------------------- shared chrome from index.html
INDEX = (ROOT / 'index.html').read_text(encoding='utf-8')
HEAD_ASSETS = INDEX[INDEX.index('<link rel="icon"'):INDEX.index('<script type="application/ld+json">')]
HEADER = INDEX[INDEX.index('<header class="nav"'):INDEX.index('</header>') + len('</header>')]
FOOTER = INDEX[INDEX.index('<footer class="foot">'):INDEX.index('</footer>') + len('</footer>')]


def chrome(block, prefix, current):
    out = re.sub(r'(href|src)="(?!https?:|mailto:|#|\.\./)([^"]+)"', lambda m: f'{m.group(1)}="{prefix}{m.group(2)}"', block)
    out = out.replace(' aria-current="page"', '')
    if current:
        out = out.replace(f'<a href="{prefix}{current}">', f'<a href="{prefix}{current}" aria-current="page">', 1)
    return out


def page(path, title, desc, body, prefix='', current='blog.html', extra_head=''):
    url = SITE + str(path.relative_to(ROOT)).replace('\\', '/')
    doc = f'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<meta name="description" content="{desc}">
<meta property="og:title" content="{title}">
<meta property="og:description" content="{desc}">
<meta property="og:image" content="{SITE}assets/img/share.jpg">
<meta property="og:url" content="{url}">
<meta name="twitter:card" content="summary_large_image">
<meta property="og:type" content="article">
<link rel="canonical" href="{url}">
{chrome(HEAD_ASSETS, prefix, None)}{extra_head}</head>
<body>

{chrome(HEADER, prefix, current)}

<main>

{body}

</main>

{chrome(FOOTER, prefix, None)}

<script src="{prefix}assets/js/main.js" defer></script>
</body>
</html>
'''
    path.parent.mkdir(exist_ok=True)
    path.write_text(doc, encoding='utf-8')


# ---------------------------------------------------------------- step 2: article pages
def parse(md_path):
    t = md_path.read_text(encoding='utf-8')
    no = int(md_path.name.split('_')[0])
    first = t.splitlines()[0]
    title = re.sub(r'^#\s*', '', first)
    title = re.sub(r':\s*My Experiences From The Past: ' + SERIES + r'\s*$', '', title).strip()
    meta = {}
    m = re.search(r'\*\*Category:\*\*\s*(.*?)\s*·\s*\*\*Level:\*\*\s*(.*?)\s*·\s*\*\*Read time:\*\*\s*([^\n]*)', t)
    if m:
        meta = {'category': m.group(1).strip(), 'level': m.group(2).strip(), 'read': m.group(3).strip()}
    hook = ''
    h = re.search(r'## Hook\n(.*?)\n\n', t, re.S)
    if h:
        hook = ' '.join(h.group(1).split())
    body = t.split('\n', 1)[1]
    body = re.sub(r'^\*\*Category:\*\*.*\n', '', body, flags=re.M)
    return {'no': no, 'title': title, 'slug': slug_of(md_path.name), 'stem': md_path.stem, 'body': body, 'hook': hook, **meta}


def plain(md_text):
    return re.sub(r'[`*\[\]]', '', re.sub(r'\]\([^)]*\)', ']', md_text))


def render(md_body, stem):
    """Markdown -> HTML; each mermaid block becomes the SVG drawn by tools/render_blog_figs.js."""
    n = [0]

    def keep(m):
        n[0] += 1
        return f'\n\nFIGBLOCK{n[0]}\n\n'
    md_body = re.sub(r'```mermaid\n(.*?)```', keep, md_body, flags=re.S)
    out = markdown.markdown(md_body, extensions=['fenced_code', 'tables', 'sane_lists'])
    for k in range(1, n[0] + 1):
        img = f'fig/{stem}_fig{k}.svg'
        assert (BLOG_OUT / img).exists(), f'missing {img}: run node tools/render_blog_figs.js'
        out = out.replace(f'<p>FIGBLOCK{k}</p>',
                          f'<figure class="diagram"><a href="{img}" target="_blank" rel="noopener" title="Open full size">'
                          f'<img src="{img}" alt="Diagram {k}" loading="lazy"></a>'
                          f'<figcaption>Tap or click to open the diagram full size</figcaption></figure>')
    out = out.replace('<table>', '<div class="tablewrap"><table>').replace('</table>', '</table></div>')
    return out


GROUPS = [  # (label, keywords) - first match wins
    ('AI accelerator', ('ai ',)),
    ('FPGA & emulation', ('fpga', 'emulation', 'qemu')),
    ('Bring-up', ('bring-up', 'boot')),
    ('CSR & integration', ('csr', 'integration', 'bus', 'interface')),
    ('CI & infrastructure', (' ci ', 'ci/', 'infrastructure', 'process', 'regression', 'performance')),
    ('Verification & debug', ('verification', 'validation', 'testbench', 'debug', 'simulation')),
]


def group(category):
    c = ' ' + (category or '').lower().replace('/', ' / ') + ' '
    for label, keys in GROUPS:
        if any(k in c for k in keys):
            return label
    return 'Engineering'



def build_articles():
    arts = [parse(p) for p in sorted(BLOG_SRC.glob('*.md'), key=lambda p: int(p.name.split('_')[0]))]
    BLOG_OUT.mkdir(exist_ok=True)
    for old in BLOG_OUT.glob('*.html'):
        old.unlink()
    for i, a in enumerate(arts):
        prev = arts[i - 1] if i > 0 else None
        nxt = arts[i + 1] if i + 1 < len(arts) else None
        pn = '<nav class="post__pn" aria-label="More in the series">'
        pn += f'<a href="{prev["slug"]}.html"><small>← #{prev["no"]}</small>{html.escape(prev["title"])}</a>' if prev else '<span></span>'
        pn += f'<a class="next" href="{nxt["slug"]}.html"><small>#{nxt["no"]} →</small>{html.escape(nxt["title"])}</a>' if nxt else '<span></span>'
        pn += '</nav>'
        body = f'''<section class="pagehead pagehead--post">
  <div class="wrap post__wrap">
    <p class="pagehead__crumb"><a href="../index.html">SwapnaLoka</a> <span aria-hidden="true">/</span> <a href="../blog.html">Blog</a> <span aria-hidden="true">/</span> #{a['no']}</p>
    <p class="post__series">{SERIES} · #{a['no']}</p>
    <h1>{html.escape(a['title'])}</h1>
    <p class="post__meta">{html.escape(a.get('category', ''))} · {html.escape(a.get('level', ''))} · {html.escape(a.get('read', ''))} read · by Swapnil Sapre</p>
  </div>
</section>

<section class="section section--post">
  <article class="wrap post__wrap post">
{render(a['body'], a['stem'])}
    <aside class="post__note">Part of <b>{SERIES}</b>, my series in <a href="{NEWSLETTER_URL}" target="_blank" rel="noopener">The Swapnaloka</a> newsletter on LinkedIn. It is written generically: "SoC64", "MCU10" and the repository names are neutral placeholders.</aside>
    {pn}
    <p class="center"><a class="btn btn--ghost" href="../blog.html#series">All articles in the series</a></p>
  </article>
</section>'''
        desc = html.escape((a['hook'][:180] + '…') if len(a['hook']) > 180 else a['hook'], quote=True)
        page(BLOG_OUT / f'{a["slug"]}.html', f'#{a["no"]} {html.escape(a["title"])} · SwapnaLoka Blog', plain(desc), body,
             prefix='../')
    print(f'built {len(arts)} article pages in {BLOG_OUT}')
    return arts


# ---------------------------------------------------------------- step 2b: essay pages
def build_essays():
    essays = load_essays()
    labels = dict(THEMES)
    for i, e in enumerate(essays):
        prev = essays[i - 1] if i > 0 else None
        nxt = essays[i + 1] if i + 1 < len(essays) else None
        pn = '<nav class="post__pn" aria-label="More essays">'
        pn += f'<a href="{prev["slug"]}.html"><small>← Previous essay</small>{plain_title(prev["title"])}</a>' if prev else '<span></span>'
        pn += f'<a class="next" href="{nxt["slug"]}.html"><small>Next essay →</small>{plain_title(nxt["title"])}</a>' if nxt else '<span></span>'
        pn += '</nav>'
        if e['source']:
            note = (f'First published in <a href="{NEWSLETTER_URL}" target="_blank" rel="noopener">The Swapnaloka</a>, my weekly '
                    f'newsletter on LinkedIn. <a href="{e["source"]}" target="_blank" rel="noopener">Read and comment on LinkedIn →</a>')
        else:
            note = (f'An essay from SwapnaLoka. For new editions every week, follow '
                    f'<a href="{NEWSLETTER_URL}" target="_blank" rel="noopener">The Swapnaloka</a> on LinkedIn.')
        body = f'''<section class="pagehead pagehead--post">
  <div class="wrap post__wrap">
    <p class="pagehead__crumb"><a href="../index.html">SwapnaLoka</a> <span aria-hidden="true">/</span> <a href="../blog.html">Blog</a> <span aria-hidden="true">/</span> <a href="../blog.html#essays">Essays</a></p>
    <p class="post__series">{labels.get(e['theme'], 'Essay')} · {e['tag']}</p>
    <h1>{plain_title(e['title'])}</h1>
    <p class="post__meta">{nice_date(e['date'])} · {e['mins']} min read · by Swapnil Sapre</p>
  </div>
</section>

<section class="section section--post">
  <article class="wrap post__wrap post">
{render(e['body'], 'essay-' + e['slug'])}
    <aside class="post__note">{note}</aside>
    {pn}
    <p class="center"><a class="btn btn--ghost" href="../blog.html#essays">All essays</a></p>
  </article>
</section>'''
        page(BLOG_OUT / f'{e["slug"]}.html', f'{plain_title(e["title"])} · SwapnaLoka', html.escape(e['summary'], quote=True),
             body, prefix='../')
    print(f'built {len(essays)} essay pages')
    return essays


def plain_title(t):
    return html.escape(html.unescape(re.sub(r'<[^>]+>', '', t)), quote=False)


# ---------------------------------------------------------------- step 3: blog index
def essay_card(e):
    k, art = ESSAY_ART.get(e['slug'], {'silicon': ('ai', 'Silicon'), 'music': ('music', '&#x266B;'),
                                       'mentoring': ('mentor', '&#x2192;')}.get(e['theme'], ('dharma', '&#x0950;')))
    where = 'Newsletter · ' if e['source'] else ''
    return f'''      <a class="article" href="blog/{e['slug']}.html" data-c="{e['theme']}">
        <span class="article__art article__art--{k}" aria-hidden="true"><span>{art}</span></span>
        <div class="article__body">
          <span class="card__tag">{html.escape(e['tag'])} · {e['mins']} min</span>
          <h4>{plain_title(e['title'])}</h4>
          <p>{html.escape(e['summary'])}</p>
          <span class="card__link">{where}Read the essay →</span>
        </div>
      </a>'''


def build_index(arts, essay_list):
    essays = '\n'.join(essay_card(e) for e in essay_list)
    themes_present = {e['theme'] for e in essay_list}
    echips = '<button class="on" data-f="all">All</button>' + ''.join(
        f'<button data-f="{k}">{html.escape(v)}</button>' for k, v in THEMES if k in themes_present)
    present = {group(a.get('category')) for a in arts}
    groups = [g for g, _ in GROUPS if g in present] + (['Engineering'] if 'Engineering' in present else [])
    chips = '<button class="on" data-f="all">All</button>' + ''.join(
        f'<button data-f="{html.escape(g)}">{html.escape(g)}</button>' for g in groups)
    cards = '\n'.join(f'''      <a class="spost" href="blog/{a['slug']}.html" data-c="{html.escape(group(a.get('category')))}">
        <span class="spost__no">#{a['no']}</span>
        <span class="card__tag">{html.escape(a.get('category', ''))}</span>
        <h4>{html.escape(a['title'])}</h4>
        <p>{html.escape(plain(a['hook'])[:150] + ('…' if len(a['hook']) > 150 else ''))}</p>
        <span class="spost__meta">{html.escape(a.get('level', ''))} · {html.escape(a.get('read', ''))}</span>
      </a>''' for a in arts)
    body = f'''<section class="pagehead">
  <div class="wrap">
    <p class="pagehead__crumb"><a href="index.html">SwapnaLoka</a> <span aria-hidden="true">/</span> Blog</p>
    <h1>The Swapnaloka · Blog</h1>
    <p class="pagehead__lead">{len(essay_list)} essays on chips and systems, music and sport, wisdom and mentoring, and the full engineering series <em>{SERIES}</em>: {len(arts)} long-form articles on bringing up silicon, with diagrams. All of it here in full.</p>
    <p class="pagehead__cta"><a class="btn" href="#essays">Read the essays</a> <a class="btn btn--ghost" href="#series">Read the series</a> <a class="btn btn--ghost" href="{NEWSLETTER_URL}" target="_blank" rel="noopener">Subscribe on LinkedIn</a></p>
  </div>
</section>

<section id="essays" class="section">
  <div class="wrap">
    <p class="eyebrow">Essays · {len(essay_list)}</p>
    <h2>Essays on silicon, rhythm and wisdom</h2>
    <p class="section__lead">Edge AI, silicon strategy and engineering leadership, side by side with tabla and Mridangam, the ghazal, Kho Kho and Kabaddi, Dharma and the verses of the saints. Essays marked <em>Newsletter</em> first appeared in The Swapnaloka on LinkedIn.</p>
    <div class="vfilter vfilter--light" role="group" aria-label="Filter essays by theme">{echips}</div>
    <div class="articles">
{essays}
    </div>
  </div>
</section>

<section id="series" class="section section--tint">
  <div class="wrap">
    <p class="eyebrow">Series · {len(arts)} articles</p>
    <h2>{SERIES}</h2>
    <p class="section__lead">My experiences from the past, one bug and one lesson at a time: SoC bring-up, bus debug, verification craft, CSR contracts, CI for hardware, QEMU and FPGA emulation. Every article has a debug story, 4–5 diagrams, a checklist and the lessons. Read them here in full.</p>
    <div class="vfilter vfilter--light" role="group" aria-label="Filter by topic">{chips}</div>
    <div class="sgrid">
{cards}
    </div>
  </div>
</section>

<section id="follow" class="section">
  <div class="wrap">
    <div class="newsletter">
      <div>
        <h3>Follow The Swapnaloka on LinkedIn</h3>
        <p>A new edition every week: edge AI, SDK-first platforms and verification craft, and sometimes what a saint's verse can teach engineers.</p>
      </div>
      <div class="newsletter__cta">
        <a class="btn" href="{NEWSLETTER_URL}" target="_blank" rel="noopener">Subscribe</a>
        <a class="newsletter__rss" href="feed.xml">or follow by RSS</a>
      </div>
    </div>
  </div>
</section>'''
    page(ROOT / 'blog.html', 'Blog · SwapnaLoka · Swapnil Sapre',
         f'{len(essay_list)} essays on silicon, music and sport, wisdom and mentoring, and the {len(arts)}-article engineering series {SERIES} by Swapnil Sapre.',
         body, prefix='', current='blog.html',
         extra_head=f'<link rel="alternate" type="application/rss+xml" title="SwapnaLoka Blog" href="{SITE}feed.xml">\n')
    print('built blog.html')


# ---------------------------------------------------------------- step 4: feed, sitemap, robots
def esc(t):
    return html.escape(html.unescape(re.sub(r'<[^>]+>', '', t)), quote=False)


def build_meta(arts, essay_list):
    from datetime import datetime, timezone
    from email.utils import format_datetime
    items = []
    for e in sorted(essay_list, key=lambda e: e['date'], reverse=True):
        dt = datetime.fromisoformat(e['date']).replace(hour=9, tzinfo=timezone.utc)
        items.append((dt, esc(e['title']), f'{SITE}blog/{e["slug"]}.html', esc(e['summary'])))
    for a in arts:   # series pages carry no date of their own
        items.append((None, f'#{a["no"]} {esc(a["title"])}', f'{SITE}blog/{a["slug"]}.html', esc(plain(a['hook']))))
    rss = ''
    for dt, t, u, s in items:
        date = f'\n    <pubDate>{format_datetime(dt)}</pubDate>' if dt else ''
        rss += (f'  <item>\n    <title>{t}</title>\n    <link>{u}</link>\n'
                f'    <guid isPermaLink="true">{u}</guid>{date}\n    <description>{s}</description>\n  </item>\n')
    (ROOT / 'feed.xml').write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">\n<channel>\n'
        f'  <title>SwapnaLoka Blog · Swapnil Sapre</title>\n  <link>{SITE}blog.html</link>\n'
        f'  <atom:link href="{SITE}feed.xml" rel="self" type="application/rss+xml"/>\n'
        f'  <description>The Swapnaloka newsletter essays and the engineering series {SERIES}.</description>\n'
        f'  <language>en</language>\n{rss}</channel>\n</rss>\n', encoding='utf-8')
    pages = ['', 'silicon.html', 'advisory.html', 'ventures.html', 'writing.html', 'blog.html', 'music.html']
    pages += [f'blog/{e["slug"]}.html' for e in essay_list] + [f'blog/{a["slug"]}.html' for a in arts]
    urls = ''.join(f'  <url><loc>{SITE}{p}</loc></url>\n' for p in pages)
    (ROOT / 'sitemap.xml').write_text('<?xml version="1.0" encoding="UTF-8"?>\n'
                                      f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{urls}</urlset>\n', encoding='utf-8')
    (ROOT / 'robots.txt').write_text(f'User-agent: *\nAllow: /\nDisallow: /blog_src/\nDisallow: /essays_src/\nDisallow: /tools/\n\nSitemap: {SITE}sitemap.xml\n',
                                     encoding='utf-8')
    print(f'built feed.xml ({len(items)} items), sitemap.xml ({len(pages)} urls), robots.txt')


if __name__ == '__main__':
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else SRC_DEFAULT
    if src.exists():
        sync_sources(src)
    else:
        print(f'{src} not found: building from existing {BLOG_SRC}')
    arts = build_articles()
    essay_list = build_essays()
    build_index(arts, essay_list)
    build_meta(arts, essay_list)
