"""Daily devotionals: content/devotionals/*.md -> /devotionals/ pages.

The church-ops box writes one .md per published devotional (front matter +
HTML body) from the monthly Word files in Google Drive, and only for days up
to today, so this builder never sees a future entry. It renders:

  /devotionals/index.html          today's devotional + the archive by month
  /devotionals/<slug>/index.html   one page per devotional

Sealed mode (the live page): church-ops pre-builds EVERY devotional, past
and future, and commits each one encrypted to content/devotionals-sealed/
<date>-<track>.devo (Fernet, key in the DEVOTIONALS_KEY secret). The repo is
public, so nothing future is readable there. This builder decrypts only the
entries dated today or earlier, so a scheduled GitHub Actions run just after
midnight Pacific reveals each new day with no help from the church Mac.
Without the key (e.g. a local build) the devotionals step is skipped and the
existing pages are left exactly as they are.

A second, unlinked copy can be built from content/devotionals-preview/ into
/devotionals-preview/ (noindex, kept out of the sitemap) for checking the
look before launch. Its _preview.yml may set `as_of: YYYY-MM-DD`.

Called from build_pages.py; reuses its shell/template helpers.
"""
from __future__ import annotations

import html
import json
import os
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

TZ = ZoneInfo("America/Los_Angeles")
TRACK_LABEL = {"adults": "Adults", "kids": "Kids & Family"}
_ESC = html.escape
_DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def _parse(md: Path) -> dict | None:
    return _parse_text(md.read_text(encoding="utf-8"))


def _parse_text(raw: str) -> dict | None:
    if not raw.startswith("---"):
        return None
    try:
        _, fm, body = raw.split("---", 2)
        meta = yaml.safe_load(fm) or {}
    except Exception:
        return None
    if not meta.get("title") or not meta.get("date") or not meta.get("slug"):
        return None
    d = meta["date"] if isinstance(meta["date"], date) else date.fromisoformat(str(meta["date"]))
    track = str(meta.get("track") or "adults")
    return {
        "title": str(meta["title"]),
        "date": d,
        "track": track if track in TRACK_LABEL else "adults",
        "scripture": str(meta.get("scripture") or ""),
        "summary": str(meta.get("summary") or ""),
        "slug": str(meta["slug"]),
        "body": body.strip(),
    }


def _sealed_entries(src: Path, as_of: date) -> list[dict] | None:
    """Decrypt the sealed entries dated <= as_of. None = can't (no key or
    no library), meaning: leave the pages alone."""
    key = os.environ.get("DEVOTIONALS_KEY", "").strip()
    if not key:
        return None
    try:
        from cryptography.fernet import Fernet
    except ImportError:
        return None
    f = Fernet(key.encode())
    out = []
    for p in sorted(src.glob("*.devo")):
        try:
            day = date.fromisoformat(p.name[:10])
        except ValueError:
            continue
        if day > as_of:
            continue                      # future: never decrypted
        try:
            text = f.decrypt(p.read_bytes().strip()).decode("utf-8")
        except Exception:
            print(f"  devotionals: could not unlock {p.name}; skipped")
            continue
        e = _parse_text(text)
        if e:
            out.append(e)
    return out


def _borrowed_includes(bp) -> dict[str, str] | None:
    """Without the site engine (the GitHub runner), copy the finished header
    and footer from /blog/index.html, which the church Mac rebuilds with the
    engine. They're identical on every page (absolute links), so the result
    matches what the engine would have written."""
    import re
    try:
        page = (bp.ROOT / "blog" / "index.html").read_text(encoding="utf-8")
    except OSError:
        return None
    blocks = dict(re.findall(r'<!--inc:start "([^"]+)"-->(.*?)<!--inc:end "[^"]+"-->', page, re.S))
    need = {"_includes/header.html", "_includes/footer.html"}
    return blocks if need <= set(blocks) else None


def _listed(bp) -> bool:
    """content/devotionals-launch.yml `listed: true` puts /devotionals/ in the
    sitemap and lets search engines index it. Until then it is reachable only
    by its address (Jordan, 2026-12-02: don't link it anywhere yet)."""
    f = bp.ROOT / "content" / "devotionals-launch.yml"
    try:
        v = (yaml.safe_load(f.read_text(encoding="utf-8")) or {}).get("listed")
    except Exception:
        return False
    # A date means "listed from that day on" (Jordan, 2027-01-02: open it to
    # search on Monday Jan 4, with the first devotional and the home banner).
    if isinstance(v, str):
        try:
            v = date.fromisoformat(v.strip())
        except ValueError:
            return v.strip().lower() in ("true", "yes", "on")
    if isinstance(v, date):
        return datetime.now(TZ).date() >= v
    return bool(v)


def _human(d: date) -> str:
    return f"{_DAYS[d.weekday()]}, {d:%B} {d.day}, {d.year}"


def _pill(track: str) -> str:
    return f'<span class="devo-pill devo-pill--{track}">{TRACK_LABEL[track]}</span>'


def build(bp, ctx=None, *, preview: bool = False) -> int:
    """bp is the build_pages module (for ROOT, templates, shell, bake)."""
    name = "devotionals-preview" if preview else "devotionals"
    src = bp.ROOT / "content" / name
    sealed = bp.ROOT / "content" / "devotionals-sealed"
    out = bp.ROOT / name
    use_sealed = not preview and sealed.exists()
    if not src.exists() and not use_sealed:
        return 0

    as_of = datetime.now(TZ).date()
    cfg = src / "_preview.yml"
    if preview and cfg.is_file():
        try:
            v = (yaml.safe_load(cfg.read_text(encoding="utf-8")) or {}).get("as_of")
            if v:
                as_of = v if isinstance(v, date) else date.fromisoformat(str(v))
        except Exception:
            pass

    if use_sealed:
        got = _sealed_entries(sealed, as_of)
        if got is None:
            print("  devotionals: no DEVOTIONALS_KEY here; pages left as they are")
            return 0
        entries = got
    else:
        entries = [e for e in (_parse(f) for f in sorted(src.glob("*.md"))) if e]
    # Belt and braces: never show a future day even if a file slipped through.
    entries = [e for e in entries if e["date"] <= as_of]
    entries.sort(key=lambda e: (e["date"], e["track"]), reverse=True)

    hidden = preview or not _listed(bp)

    borrowed = None if ctx is not None else _borrowed_includes(bp)
    if ctx is None and borrowed is None:
        print(f"  {name}: no engine and no built header/footer to copy; pages left as they are")
        return 0

    def bake(raw: str) -> str:
        if hidden:
            raw = raw.replace('<meta name="robots" content="index, follow">',
                              '<meta name="robots" content="noindex, nofollow">')
        if ctx is not None:
            return bp.build_page(raw, ctx)
        for inc, block in borrowed.items():
            tag = f'<!--#include file="{inc}" -->'
            raw = raw.replace(tag, f'{tag}\n<!--inc:start "{inc}"-->{block}<!--inc:end "{inc}"-->')
        return raw

    written = 0

    def write(path: Path, text: str):
        nonlocal written
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.is_file() or path.read_text(encoding="utf-8") != text:
            path.write_text(text, encoding="utf-8")
            written += 1

    # Single pages, with previous/next in date order.
    chrono = list(reversed(entries))
    for i, e in enumerate(chrono):
        prev_e = chrono[i - 1] if i > 0 else None
        next_e = chrono[i + 1] if i + 1 < len(chrono) else None
        nav = '<nav class="devo-nav">'
        nav += (f'<a class="devo-nav__prev" href="../{prev_e["slug"]}/"><small>&larr; Previous</small>{_ESC(prev_e["title"])}</a>'
                if prev_e else '<span></span>')
        nav += '<a class="devo-nav__all" href="../">All devotionals</a>'
        nav += (f'<a class="devo-nav__next" href="../{next_e["slug"]}/"><small>Next &rarr;</small>{_ESC(next_e["title"])}</a>'
                if next_e else '<span></span>')
        nav += "</nav>"
        body = bp._fill(
            bp._load_template("devo-post"),
            index_href="../",
            pill=_pill(e["track"]),
            date=_human(e["date"]),
            title=_ESC(e["title"]),
            scripture=_ESC(e["scripture"]),
            body=e["body"],
            nav=nav,
        )
        desc = e["summary"] or f'{TRACK_LABEL[e["track"]]} devotional for {_human(e["date"])}.'
        page = bp._blog_page_shell(
            "../../", title=f'{e["title"]} | Daily Devotional | The River Church',
            desc=desc, canonical=f'{name}/{e["slug"]}/', og_type="article", body_html=body,
            article_schema=None if preview else {
                "@context": "https://schema.org", "@type": "Article",
                "headline": e["title"], "datePublished": e["date"].isoformat(),
                "url": f'{bp.BASE_URL}/{name}/{e["slug"]}/',
                "publisher": {"@type": "Organization", "name": "The River Church"},
            })
        write(out / e["slug"] / "index.html",
              bake(page.replace('href="../../css/custom.css">',
                                'href="../../css/custom.css">\n  <link rel="stylesheet" href="../../css/devotionals.css">')))

    # Index: today's (or the latest) + archive grouped by month.
    if entries:
        top = entries[0]
        label = "Today&rsquo;s Devotional" if top["date"] == as_of else f'Latest &middot; {_DAYS[top["date"].weekday()]}&rsquo;s Devotional'
        featured = bp._fill(
            bp._load_template("devo-featured"),
            label=label, pill=_pill(top["track"]), date=_human(top["date"]),
            href=f'{top["slug"]}/', title=_ESC(top["title"]),
            scripture=_ESC(top["scripture"]), summary=_ESC(top["summary"]),
        )
    else:
        featured = ('<div class="devo-featured devo-featured--empty"><p>Our daily devotionals begin '
                    'Monday, January 4, 2027. Check back then!</p></div>')

    groups: list[str] = []
    months: list[tuple[str, str]] = []
    month_key = None
    rows: list[str] = []
    for e in entries:
        k = (e["date"].year, e["date"].month)
        if k != month_key:
            if rows:
                groups.append("".join(rows) + "</ol></section>")
            month_key, rows = k, [f'<section class="devo-month" data-month="{e["date"]:%Y-%m}"><h2>{e["date"]:%B %Y}</h2><ol class="devo-list">']
            months.append((f'{e["date"]:%Y-%m}', f'{e["date"]:%B %Y}'))
        rows.append(
            f'<li class="devo-row" data-track="{e["track"]}">'
            f'<a href="{e["slug"]}/"><span class="devo-row__date">{e["date"]:%a %b} {e["date"].day}</span>'
            f'{_pill(e["track"])}<span class="devo-row__title">{_ESC(e["title"])}</span>'
            f'<span class="devo-row__ref">{_ESC(e["scripture"])}</span></a></li>')
    if rows:
        groups.append("".join(rows) + "</ol></section>")

    month_pills = "".join(f'<button type="button" data-month="{k}">{_ESC(v)}</button>' for k, v in months)
    body = bp._fill(bp._load_template("devo-index"), featured=featured, month_pills=month_pills,
                    archive="\n".join(groups) or '<p class="blog-empty">Past devotionals will appear here.</p>')
    page = bp._blog_page_shell(
        "../", title="Daily Devotionals | The River Church",
        desc="A daily devotional from The River Church: adults on Monday, Wednesday and Friday, "
             "kids and families on Tuesday and Thursday.",
        canonical=f"{name}/", og_type="website", body_html=body)
    write(out / "index.html",
          bake(page.replace('href="../css/custom.css">',
                            'href="../css/custom.css">\n  <link rel="stylesheet" href="../css/devotionals.css">')))

    # Remove pages for entries that no longer exist.
    keep = {e["slug"] for e in entries}
    for d in out.iterdir() if out.exists() else []:
        if d.is_dir() and d.name not in keep and (d / "index.html").is_file():
            (d / "index.html").unlink()
            try:
                d.rmdir()
            except OSError:
                pass
            written += 1

    print(f"  {name}: {len(entries)} entr(y/ies) up to {as_of} -> {written} page(s) updated")
    return written


def sitemap_urls(bp) -> list[dict]:
    """Public /devotionals/ URLs for sitemap.xml (never the preview)."""
    if not _listed(bp):
        return []
    today = datetime.now(TZ).date()
    sealed = bp.ROOT / "content" / "devotionals-sealed"
    src = bp.ROOT / "content" / "devotionals"
    if sealed.exists():
        entries = _sealed_entries(sealed, today) or []
    elif src.exists():
        entries = [e for e in (_parse(f) for f in sorted(src.glob("*.md"))) if e and e["date"] <= today]
    else:
        return []
    urls = [{"loc": f"{bp.BASE_URL}/devotionals/", "lastmod": today.isoformat()}]
    for e in entries:
        urls.append({"loc": f'{bp.BASE_URL}/devotionals/{e["slug"]}/', "lastmod": e["date"].isoformat()})
    return urls


# ─── home page banner ─────────────────────────────────────────────────────
# Jordan, 2027-01-02: a banner at the top of the home page pointing to the
# latest devotional, live from the first reveal (Mon Jan 4, 12:05am). It is
# driven by the PUBLISHED /devotionals/ pages, so it needs no key, shows up
# only once a day has actually been revealed, and every build (the nightly
# reveal on GitHub, any build on the church Mac) keeps it current.

_BANNER_START = "<!--devo-banner:start-->"
_BANNER_END = "<!--devo-banner:end-->"
_HEADER_END = '<!--inc:end "_includes/header.html"-->'

_BANNER_CSS = """<style>
.devo-banner{background:var(--color-bg-accent,#3b4f4c);color:var(--color-text-light,#f5f2ec);border-bottom:1px solid rgba(0,0,0,.08)}
.devo-banner a{display:flex;flex-wrap:wrap;align-items:center;justify-content:center;gap:.35rem .75rem;max-width:1100px;margin:0 auto;padding:.7rem 16px;color:inherit;text-decoration:none;text-align:center;line-height:1.35}
.devo-banner__label{font-family:var(--font-display,inherit);text-transform:uppercase;letter-spacing:.08em;font-size:.78rem;color:var(--color-accent,#cfa861);font-weight:600}
.devo-banner__title{font-weight:600}
.devo-banner__cta{white-space:nowrap;border-bottom:1px solid currentColor;font-size:.92rem}
.devo-banner a:hover .devo-banner__cta,.devo-banner a:focus-visible .devo-banner__cta{color:var(--color-accent,#cfa861)}
</style>"""


def _latest_published(pages_dir: Path) -> dict | None:
    import re
    best = None
    for d in pages_dir.iterdir() if pages_dir.is_dir() else []:
        m = re.match(r"(\d{4}-\d{2}-\d{2})-", d.name)
        if m and (d / "index.html").is_file() and (best is None or d.name > best.name):
            best = d
    if best is None:
        return None
    page = (best / "index.html").read_text(encoding="utf-8")
    title = re.search(r"<h1>(.*?)</h1>", page, re.S)
    track = re.search(r'devo-pill--(\w+)', page)
    return {"slug": best.name, "date": date.fromisoformat(best.name[:10]),
            "title": title.group(1).strip() if title else "",
            "track": track.group(1) if track else ""}


def home_banner(bp, pages: str = "devotionals", home: Path | None = None) -> bool:
    """Put (or refresh, or remove) the latest-devotional banner in the home
    page. Returns True if index.html changed."""
    home = home or bp.ROOT / "index.html"
    try:
        text = home.read_text(encoding="utf-8")
    except OSError:
        return False
    latest = _latest_published(bp.ROOT / pages)
    today = datetime.now(TZ).date()
    block = ""
    if latest and latest["date"] <= today and latest["title"]:
        when = ("Today&rsquo;s Devotional" if latest["date"] == today
                else f'{_DAYS[latest["date"].weekday()]}&rsquo;s Devotional')
        who = TRACK_LABEL.get(latest["track"])
        label = f"{when} &middot; {who}" if who else when
        block = (f'{_BANNER_START}\n{_BANNER_CSS}\n'
                 f'<div class="devo-banner"><a href="/{pages}/{latest["slug"]}/">'
                 f'<span class="devo-banner__label">{label}</span>'
                 f'<span class="devo-banner__title">{latest["title"]}</span>'
                 f'<span class="devo-banner__cta">Read it &rarr;</span></a></div>\n{_BANNER_END}')
    s, e = text.find(_BANNER_START), text.find(_BANNER_END)
    if s != -1 and e != -1:
        e += len(_BANNER_END)
        if block:
            new = text[:s] + block + text[e:]
        else:   # no devotional (any more): remove the block and the newline we added
            new = text[:s - 1 if s and text[s - 1] == "\n" else s] + text[e:]
    elif block and _HEADER_END in text:
        new = text.replace(_HEADER_END, f"{_HEADER_END}\n{block}", 1)
    else:
        new = text
    if new != text:
        home.write_text(new, encoding="utf-8")
        print(f"  home banner: {'-> ' + latest['slug'] if block else 'removed'}")
        return True
    return False
