#!/usr/bin/env python3
"""Build the Askbase site from page bodies, and refuse to publish unbacked numbers.

    python scripts/build_site.py            # build
    python scripts/build_site.py --check    # verify only, write nothing

Pages live in site/pages/<name>.html. The first line carries metadata in an
HTML comment, the rest is the body. The builder wraps the body in the shared
nav and footer, adds schema.org and hreflang, and writes site/<path>/index.html.

The point of this script, beyond assembly, is the number guard. Every figure
that comes from our own measurements is written in a page as a reference, for
example {=xiyan-7b-q4|holdout:en|ex}, and resolved from results/. A reference
with no backing file is a hard error and the build stops.

That rule exists because the alternative has a known failure mode: a number
typed into a page by hand, correct on the day it was typed, silently wrong
after the next run. The house style forbids unverified claims, and this makes
the prohibition mechanical rather than a matter of discipline. A figure quoted
from somebody else's paper or model card is not a reference: it is prose, and it
carries its source link inline.
"""
from __future__ import annotations

import argparse
import html
import json
import os
import pathlib
import re
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
PAGES = SITE / "pages"
RESULTS = ROOT / "results"
# GitHub Pages serves a project repository under /<repo>/, so every root
# relative link needs that prefix. Set both when deploying there; leave them
# empty for a custom domain, where the site sits at the root.
BASE = os.environ.get("SITE_BASE", "https://askbase.besk.tech")
PREFIX = os.environ.get("SITE_PREFIX", "").rstrip("/")

# Primary language is English (decision of 20.10.2026); Russian lives under /ru/.
PRIMARY_LANG = "en"

@dataclass(frozen=True)
class Route:
    path: str      # published path, without leading or trailing slash
    lang: str
    title: str
    desc: str
    twin: str      # the same page in the other language, by ROUTES key
    signed: bool = True   # running text under his name carries the article byline


# Russian pages keep Russian slugs, which is the point of having them: a
# transliterated path is what people search for. That means the two languages do
# not share a path, so hreflang cannot be derived by prefixing "ru/" and the
# pairing is declared here instead. Getting this wrong points every alternate
# link at a page that does not exist.
ROUTES: dict[str, Route] = {
    "index": Route(
        "", "en",
        "Local text-to-SQL app for your own database | Askbase",
        "A desktop application that answers questions about your own database. "
        "The model runs on your machine, so the question and the data never leave it.",
        twin="ru-index", signed=False,
    ),
    "ru-index": Route(
        "ru", "ru",
        "Вопросы к базе без SQL на своём компьютере | Askbase",
        "Настольное приложение, которое отвечает на вопросы к вашей базе данных. "
        "Модель работает на вашем компьютере, вопрос и данные его не покидают.",
        twin="index", signed=False,
    ),
    "install": Route(
        "install", "en",
        "Install Askbase on macOS, signed and notarised",
        "Download the signed and notarised build for macOS on Apple Silicon, "
        "check the disk image yourself, and install the local model it answers with.",
        twin="ru-ustanovka", signed=False,
    ),
    "ru-ustanovka": Route(
        "ru/ustanovka", "ru",
        "Как установить Askbase на macOS: подпись и нотаризация",
        "Скачайте подписанную и нотаризованную сборку для macOS на Apple Silicon, "
        "проверьте образ сами и поставьте локальную модель, которой он отвечает.",
        twin="install", signed=False,
    ),
    "model-ranking": Route(
        "model-ranking", "en",
        "Open text-to-SQL models ranked on a held-out set | Askbase",
        "Six open text-to-SQL models measured under one protocol, published before the "
        "run, on a held-out set frozen with a digest. Every prediction is published.",
        twin="ru-reyting",
    ),
    "ru-reyting": Route(
        "ru/reyting-modeley", "ru",
        "Рейтинг открытых моделей text-to-SQL | Askbase",
        "Шесть открытых моделей text-to-SQL, измеренных по одному протоколу, который "
        "опубликован до прогона, на отложенном наборе с замороженным хешем.",
        twin="model-ranking",
    ),
    "read-only-access": Route(
        "read-only-access", "en",
        "Create a read-only role in PostgreSQL and MySQL | Askbase",
        "Every statement Askbase runs against your database, and ready SQL for a "
        "read-only role in PostgreSQL and MySQL that cannot do anything else.",
        twin="ru-dostup", signed=False,
    ),
    "ru-dostup": Route(
        "ru/dostup-tolko-chtenie", "ru",
        "Роль только на чтение в PostgreSQL и MySQL | Askbase",
        "Какие запросы Askbase выполняет в вашей базе и готовый SQL для роли только "
        "на чтение в PostgreSQL и MySQL, которая больше ничего не умеет.",
        twin="read-only-access", signed=False,
    ),
    "notfound": Route(
        "404", "en", "Askbase: page not found",
        "This page is not here.", twin="ru-notfound", signed=False,
    ),
    "ru-notfound": Route(
        "ru/404", "ru", "Askbase: страница не найдена",
        "Этой страницы здесь нет.", twin="notfound", signed=False,
    ),
    "comparison": Route(
        "comparison", "en",
        "Nine text-to-SQL tools compared | Askbase",
        "What the existing text-to-SQL tools do, under which licence, and where the "
        "model runs. Eight products checked against their own documentation.",
        twin="ru-sravnenie",
    ),
    "where-your-data-goes": Route(
        "where-your-data-goes", "en",
        "Where text-to-SQL tools send your schema | Askbase",
        "Which products send your schema and your questions off your machine and "
        "which do not, product by product, including what we could not confirm.",
        twin="ru-kuda-uhodyat-dannye",
    ),
    "author": Route(
        "author", "en",
        "Vladimir Beskorovainyi, author of Askbase",
        "Vladimir Beskorovainyi, Besk Tech. Who built Askbase, the benchmark it grew "
        "from, and the papers and datasets behind the figures on this site.",
        twin="ru-avtor",
    ),
    "ru-sravnenie": Route(
        "ru/sravnenie", "ru",
        "Сравнение девяти инструментов text-to-SQL | Askbase",
        "Что умеют существующие инструменты text-to-SQL, под какой лицензией и где "
        "работает модель. Восемь продуктов сверены с их собственной документацией.",
        twin="comparison",
    ),
    "ru-kuda-uhodyat-dannye": Route(
        "ru/kuda-uhodyat-dannye", "ru",
        "Куда инструменты text-to-SQL отправляют вашу схему | Askbase",
        "Какие продукты отправляют вашу схему и ваши вопросы за пределы компьютера, "
        "а какие нет, продукт за продуктом, включая то, что проверить не удалось.",
        twin="where-your-data-goes",
    ),
    "ru-avtor": Route(
        "ru/avtor", "ru",
        "Владимир Бескоровайный, автор Askbase",
        "Владимир Бескоровайный, Besk Tech. Кто сделал Askbase, из какого бенчмарка он "
        "вырос, какие статьи и наборы данных стоят за числами на этом сайте.",
        twin="author",
    ),
    # Not signed with the article byline: a privacy notice is a statement by
    # the controller, and a personal signature under it reads as an opinion
    # rather than an undertaking.
    "privacy": Route(
        "privacy", "en",
        "Privacy notice: what the app and site record | Askbase",
        "The application sends nothing anywhere. This site measures visits only after "
        "you agree. What is written where, who holds it, and how to have it removed.",
        twin="ru-konfidentsialnost", signed=False,
    ),
    "ru-konfidentsialnost": Route(
        "ru/konfidentsialnost", "ru",
        "Конфиденциальность: что записывают программа и сайт | Askbase",
        "Приложение не отправляет ничего никуда. Сайт считает посещения только после "
        "вашего согласия. Что где записано, у кого лежит и как это удалить.",
        twin="privacy", signed=False,
    ),
}

# Pages that may not be built until our own measurements exist. Listed rather
# than silently missing, so that "the ranking page is not written yet" is a
# visible fact and not an oversight.
BLOCKED: dict[str, str] = {}

REF = re.compile(r"\{=([^|}]+)\|([^|}]+)\|([^}]+)\}")
# A page may be published before the run that fills it. The region marked
# data-when="results" is kept only when every reference inside it resolves;
# otherwise it is dropped and the data-when="pending" region is shown instead.
# Partial data is treated as missing: half a results table is worse than none,
# because a reader cannot tell which half is real.
REGION_OPEN = re.compile(r'<(\w+)[^>]*\sdata-when="(results|pending)"[^>]*>')


def _region(body: str, m: re.Match) -> tuple[int, int, str]:
    """Where the element opened at `m` ends, counting nested tags of its kind.

    Matching the close with `.*?</\1>` stops at the first closing tag of that
    name, and both regions hold a nested div. The results region survived it
    because every reference sits inside the first nested element, but dropping
    the pending region cut it in half and left its closing tag behind: the
    built page carried a stray </div>, on every build, for as long as the
    regions have existed.
    """
    tag = m.group(1)
    opener = re.compile(rf"<{tag}\b", re.I)
    closer = re.compile(rf"</{tag}\s*>", re.I)
    depth, i = 1, m.end()
    while depth:
        o, c = opener.search(body, i), closer.search(body, i)
        if c is None:
            raise Unbacked(f'регион data-when="{m.group(2)}" не закрыт')
        if o is not None and o.start() < c.start():
            depth, i = depth + 1, o.end()
        else:
            depth, i = depth - 1, c.end()
    return m.start(), i, body[m.end():i - len(f"</{tag}>")]


class Unbacked(Exception):
    """A page quotes one of our numbers that no results file provides."""


def load_results() -> dict:
    """Published runs, keyed by file stem. The top level of results/ only.

    Not rglob. Subdirectories of results/ hold runs that are deliberately not
    published: results/probe/ is a twenty-question smoke test and results/void/
    holds runs withdrawn with a written reason. Walking the tree made those
    indistinguishable from a measurement, and it was not hypothetical: the
    voided Arctic-7B run, whose own README says "числом не является", resolved
    under exactly the key the ranking page references, and the single thing
    keeping 45.6% off the site was that the same region also wanted a holdout
    key that did not exist yet.

    A duplicate stem is refused rather than resolved by sort order. Two files
    claiming one key is a mistake somewhere, and picking the alphabetically
    later one is how a smoke test with n=20 ends up published as the run.
    """
    out: dict[str, dict] = {}
    seen: dict[str, pathlib.Path] = {}
    for path in sorted(RESULTS.glob("*.summary.json")):
        key = path.name[: -len(".summary.json")]
        if key in seen:
            raise Unbacked(
                f"две сводки под одним именем {key}: {seen[key]} и {path}"
            )
        seen[key] = path
        try:
            out[key] = json.loads(path.read_text())
        except json.JSONDecodeError as e:
            raise Unbacked(f"{path}: нечитаемый JSON: {e}") from e

    # The hand review of each run lives beside its summary, and the ranking
    # page promises to print the share of the evaluator's own false alarms
    # next to the accuracy. Merged under a prefix rather than loaded as its
    # own key, so a page writes {=model|holdout-en|review.false_alarm_share}
    # and the file it comes from is not something the page has to know.
    for path in sorted(RESULTS.glob("*.review.json")):
        key = path.name[: -len(".review.json")]
        if key not in out:
            continue
        try:
            review = json.loads(path.read_text())
        except json.JSONDecodeError as e:
            raise Unbacked(f"{path}: нечитаемый JSON: {e}") from e
        # Nested, not a dotted key: the lookup splits a metric on dots and
        # walks, so a flat key named "review.x" is never found by a page
        # asking for review.x, and the region silently falls back to saying
        # the run has not happened.
        out[key]["review"] = {k: v for k, v in review.items()
                              if not isinstance(v, (list, dict))}
    return out


def split_regions(body: str, results: dict) -> tuple[str, bool]:
    """Keep the results region or the pending one. Returns (body, filled)."""
    regions = {m.group(2): _region(body, m) for m in REGION_OPEN.finditer(body)}
    if "results" not in regions and "pending" not in regions:
        return body, True
    if "results" not in regions or "pending" not in regions:
        raise Unbacked("регионы data-when должны идти парой: results и pending")

    inner = regions["results"][2]
    filled = all(
        dig(results.get(f"{m.group(1).strip()}.{m.group(2).strip()}"),
            m.group(3).strip()) is not None
        for m in REF.finditer(inner)
    ) and REF.search(inner) is not None

    start, end, _ = regions["pending" if filled else "results"]
    return body[:start] + body[end:], filled


def dig(summary: dict | None, metric: str):
    """A field of a summary, or one inside it: "ex_ci.low"."""
    node = summary
    for part in metric.split("."):
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return node


def resolve(body: str, results: dict, page: str) -> str:
    """Replace every {=model|set|metric} with its measured value, or fail.

    The separator follows the language of the page. Russian writes 57,5 and
    the substitution wrote 57.5, so a Russian page carried hand-typed figures
    with a comma next to substituted ones with a full stop, in the same
    sentence. A reader sees sloppiness; the figures are the same.
    """
    missing: list[str] = []
    route = ROUTES.get(page)
    comma = bool(route and route.lang == "ru")

    def localise(s: str) -> str:
        return s.replace(".", ",") if comma else s

    def one(m: re.Match) -> str:
        model, dataset, metric = (g.strip() for g in m.groups())
        key = f"{model}.{dataset}"
        value = dig(results.get(key), metric)
        if value is None:
            missing.append(f"{{={model}|{dataset}|{metric}}}")
            return m.group(0)
        # Accuracies and shares are stored as fractions and read as percent.
        # The interval bounds live inside ex_ci, which is why a metric can be
        # a path: a page that had to quote the point without its interval
        # would quote the point without its interval.
        if isinstance(value, (int, float)) and (
                metric.startswith(("ex", "by_trap."))
                or metric.endswith("_share")
                or metric == "wording_agreement"):
            return localise(f"{value * 100:.1f}")
        return localise(str(value)) if isinstance(value, float) else str(value)

    text = REF.sub(one, body)
    if missing:
        raise Unbacked(
            f"{page}: в странице есть числа без подтверждения в results/: "
            + ", ".join(sorted(set(missing)))
        )
    return text


# Google Analytics 4 with Consent Mode v2. Order is the whole point: the
# consent defaults have to run before gtag.js is fetched, or the first page
# view is sent before anybody has been asked. Measurement is denied until the
# visitor says otherwise, and advertising storage is denied permanently
# because this site does not advertise and has no reason to be able to.
#
# The privacy page was rewritten in the same commit. It used to say the site
# loads no analytics and sets no cookies, and it said that every statement on
# it can be checked in the source. Shipping this tag while that sentence
# stood would have made the page a lie about itself.
GA_ID = "G-WP6XGLYB21"
CONSENT_KEY = "askbase-cookie-consent"
GA = f"""<script>
window.dataLayer = window.dataLayer || [];
function gtag(){{dataLayer.push(arguments);}}
var _c = null; try {{ _c = localStorage.getItem('{CONSENT_KEY}'); }} catch(e){{}}
gtag('consent','default',{{ad_storage:'denied',ad_user_data:'denied',
  ad_personalization:'denied',
  analytics_storage:_c==='accepted'?'granted':'denied',wait_for_update:500}});
gtag('js', new Date());
gtag('config','{GA_ID}');
</script>
<script async src="https://www.googletagmanager.com/gtag/js?id={GA_ID}"></script>"""


def table_scopes(body: str) -> str:
    """Give every table header cell a scope, unless it already has one.

    Seven of the twenty-seven header cells on the site had one, and the rest
    left a screen reader to guess which header belongs to a cell. It is done
    here rather than in the page sources because it is mechanical: a header
    inside thead labels a column, one that opens a row in tbody labels that
    row, and a rule applied in one place cannot be forgotten on the next
    table somebody writes.
    """
    def mark(fragment: str, scope: str) -> str:
        return re.sub(r"<th(?![^>]*\bscope=)", f'<th scope="{scope}"', fragment)

    def in_thead(m: re.Match) -> str:
        return m.group(1) + mark(m.group(2), "col") + m.group(3)

    body = re.sub(r"(<thead[^>]*>)(.*?)(</thead>)", in_thead, body, flags=re.S)

    def in_tbody(m: re.Match) -> str:
        return m.group(1) + mark(m.group(2), "row") + m.group(3)

    return re.sub(r"(<tbody[^>]*>)(.*?)(</tbody>)", in_tbody, body, flags=re.S)


def url_of(route: Route) -> str:
    """Site path for a route, with the leading and trailing slash.

    The home page has an empty path, and naive f"/{path}/" turns that into
    "//", which a browser reads as a protocol relative URL to another host.
    """
    return f"/{route.path}/" if route.path else "/"


CRUMB_LAST = re.compile(r'<nav class="crumbs"[^>]*>.*?</a>\s*/\s*([^<]+?)\s*</nav>', re.S)
META_COMMENT = re.compile(r"^<!--meta\s*(\{.*?\})\s*-->", re.S)


def page_meta(body: str) -> dict:
    """The page's own meta comment, as a dict.

    It was parsed only by the tests, so the dates sitting in every page file
    reached neither the page nor the sitemap. A reader and a crawler both
    benefit from knowing when a page was last checked, and the date is already
    written down.
    """
    m = META_COMMENT.match(body)
    if not m:
        return {}
    try:
        return json.loads(m.group(1))
    except json.JSONDecodeError:
        return {}


def head(route: Route, meta: dict | None = None, body: str = "") -> str:
    lang, title, desc = route.lang, route.title, route.desc
    meta = meta or {}
    # The canonical guarded the empty path and the two alternates did not, so
    # both home pages declared their alternate and x-default at
    # https://askbase.besk.tech// , a URL that is not the canonical one and not
    # the one anything links to. url_of exists for exactly this and was not
    # used here.
    url = f"{BASE}/{url_of(route).lstrip('/')}"
    twin = ROUTES[route.twin]
    alt_url = f"{BASE}/{url_of(twin).lstrip('/')}"
    other_lang = twin.lang
    # x-default points at the primary language, which is English.
    default_url = url if lang == PRIMARY_LANG else alt_url
    schema = {
        "@context": "https://schema.org",
        "@type": "WebPage",
        "name": title,
        "description": desc,
        "inLanguage": lang,
        "url": url,
        "isPartOf": {"@type": "WebSite", "name": "Askbase", "url": f"{BASE}/"},
    }
    published, checked = meta.get("published"), meta.get("checked")
    if published:
        schema["datePublished"] = published
    # A page without its own check date was last touched when it was written.
    if checked or published:
        schema["dateModified"] = checked or published

    # The breadcrumb is on the page already, in nav.crumbs. Declaring it lets a
    # search result show the trail instead of the bare URL, and the label comes
    # from the visible one so the two cannot drift apart.
    blocks = [schema]
    crumb = CRUMB_LAST.search(body)
    if crumb:
        home = ROUTES["index" if lang == PRIMARY_LANG else "ru-index"]
        blocks.append({
            "@context": "https://schema.org",
            "@type": "BreadcrumbList",
            "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "Askbase",
                 "item": f"{BASE}{url_of(home)}"},
                {"@type": "ListItem", "position": 2,
                 "name": html.unescape(crumb.group(1)), "item": url},
            ],
        })
    ld = "\n".join(
        f'<script type="application/ld+json">{json.dumps(b, ensure_ascii=False)}</script>'
        for b in blocks
    )

    # The not-found page is a real file at a real path, so without this it is
    # indexable: a crawler that follows a stale link lands on /404/ and may
    # keep it. It stays crawlable, because the links on it are the way out.
    robots = ('<meta name="robots" content="noindex, follow">\n'
              if route.path.endswith("404") else "")
    locale = "ru_RU" if lang == "ru" else "en_GB"
    card = "og-ru.png" if lang == "ru" else "og.png"
    alt_locale = "en_GB" if lang == "ru" else "ru_RU"
    og_alt = OG_ALT[lang]
    return f"""<!doctype html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
{GA}
<script>document.documentElement.classList.add("js")</script>
<meta name="viewport" content="width=device-width, initial-scale=1">
{robots}<title>{title}</title>
<meta name="description" content="{desc}">
<link rel="canonical" href="{url}">
<link rel="alternate" hreflang="{lang}" href="{url}">
<link rel="alternate" hreflang="{other_lang}" href="{alt_url}">
<link rel="alternate" hreflang="x-default" href="{default_url}">
<link rel="icon" href="/assets/icon.svg" type="image/svg+xml">
<link rel="icon" href="/assets/favicon-32.png" sizes="32x32">
<link rel="apple-touch-icon" href="/assets/apple-touch-icon.png">
<meta property="og:type" content="website">
<meta property="og:site_name" content="Askbase">
<meta property="og:title" content="{title}">
<meta property="og:description" content="{desc}">
<meta property="og:url" content="{url}">
<meta property="og:locale" content="{locale}">
<meta property="og:locale:alternate" content="{alt_locale}">
<meta property="og:image" content="{BASE}/assets/{card}">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="{og_alt}">
<meta name="twitter:card" content="summary_large_image">
<link rel="stylesheet" href="/assets/fonts.css">
<link rel="stylesheet" href="/assets/style.css">
{ld}
</head>
<body>
"""


# Alt text for the social card. A card without it is an unlabelled image to a
# screen reader and to anything that reads a link preview aloud.
OG_ALT = {
    "en": "Askbase: a question in plain words, the table it returned and the SQL behind it",
    "ru": "Askbase: вопрос обычными словами, полученная таблица и запрос, которым она посчитана",
}


# The article byline from the house style, used verbatim on signed running text.
# Two bylines exist and a third is never invented; this is the article one.
BYLINE = {
    "en": (
        '<div class="byline"><span>Vladimir Beskorovainyi, Enterprise AI Architect &amp; CTO, '
        'author of the Amazon bestseller &ldquo;Enterprise AI: The KATA Way&rdquo;, '
        'founder of Besk Tech (<a href="https://besk.tech">besk.tech</a>)</span></div>'
    ),
    "ru": (
        '<div class="byline"><span>Владимир Бескоровайный, архитектор корпоративного ИИ и CTO, '
        'автор бестселлера Amazon &laquo;Enterprise AI: The KATA Way&raquo;, '
        'основатель Besk Tech (<a href="https://besk.tech">besk.tech</a>)</span></div>'
    ),
}

# The hero demo, one block per language so the two never drift apart. The SQL is
# the same in both: it is the product's output, not copy.
_SQL = (
    "<span class=\"ln\"><span class=\"kw\">SELECT</span> r.name, <span class=\"kw\">COUNT</span>(*) <span class=\"kw\">AS</span> n</span><span class=\"ln\"><span class=\"kw\">FROM</span> clients c</span><span class=\"ln\"><span class=\"kw\">JOIN</span> regions r <span class=\"kw\">ON</span> r.id = c.region_id</span><span class=\"ln\"><span class=\"kw\">WHERE</span> c.dt_reg &gt;= '2026-09-01'</span><span class=\"ln\">  <span class=\"kw\">AND</span> c.dt_reg &lt;  '2026-10-01'</span><span class=\"ln\"><span class=\"kw\">GROUP BY</span> r.name <span class=\"lim\">LIMIT 1000</span></span>"
)

_ROWS = (
    "<tr><td>Manchester</td><td class=\"num\">412</td></tr><tr><td>Leeds</td><td class=\"num\">188</td></tr><tr><td>Bristol</td><td class=\"num\">94</td></tr><tr><td>Cardiff</td><td class=\"num\">71</td></tr>"
)

_LOCK = ('<svg viewBox="0 0 24 24" fill="none" aria-hidden="true">'
         '<rect x="4" y="10" width="16" height="10" rx="2.5" stroke="currentColor" stroke-width="1.5"/>'
         '<path d="M8 10V7.5a4 4 0 0 1 8 0V10" stroke="currentColor" stroke-width="1.5"/></svg>')

def _ask(lang: str) -> str:
    """The hero demo: three steps shown one at a time in a fixed frame."""
    w = {
        "en": {
            "aria": "How Askbase answers a question",
            "db": "<span class=\"pre\">connected to </span><b>analytics</b> &middot; read-only",
            "steps": ("Question", "Query", "Answer"),
            "q": "How many new customers came from each region in September?",
            "th": ("Region", "Customers"),
            "said": "<b>What it counted.</b> Customers whose registration date falls in "
                 "September 2026, grouped by region. Customers with no region are not in the answer.",
            "foot": "Model and data stay on this computer",
            "play": "PLAY", "stop": "PAUSE",
        },
        "ru": {
            "aria": "Как Askbase отвечает на вопрос",
            "db": "<span class=\"pre\">база </span><b>analytics</b> &middot; только чтение",
            "steps": ("Вопрос", "Запрос", "Ответ"),
            "q": "Сколько новых клиентов пришло из каждого региона в сентябре?",
            "th": ("Регион", "Клиентов"),
            "said": "<b>Что посчитано.</b> Клиенты с датой регистрации в сентябре 2026 года, "
                 "с группировкой по региону. Клиенты без региона в ответ не попали.",
            "foot": "Модель и данные остаются на этом компьютере",
            "play": "ПУСК", "stop": "ПАУЗА",
        },
    }[lang]
    # The attribute is a plain string rather than an escape inside the
    # f-string: a backslash in an f-string is a syntax error before Python
    # 3.12, and this project supports 3.11.
    current = ' aria-current="step"'
    rail = "".join(
        f'<button type="button" data-step="{i}"{current if i == 0 else ""}>'
        f'<span class="t"></span><span class="s">{i + 1}. {name}</span></button>'
        for i, name in enumerate(w["steps"])
    )
    return f"""<figure class="ask" tabindex="0" aria-label="{w['aria']}">
  <div class="chrome"><span class="dot"></span>Askbase<span class="db">{w['db']}</span></div>
  <div class="rail">{rail}</div>
  <div class="panes">
    <div class="pane" data-on>
      <p class="plabel">{w['steps'][0]}</p>
      <p class="q"><span class="text" data-q="{w['q']}">{w['q']}</span><span class="caret"></span></p>
    </div>
    <div class="pane">
      <p class="plabel">{w['steps'][1]}</p>
      <pre class="sql">{_SQL}</pre>
    </div>
    <div class="pane">
      <p class="plabel">{w['steps'][2]}</p>
      <table><thead><tr><th>{w['th'][0]}</th><th class="num">{w['th'][1]}</th></tr></thead>
      <tbody>{_ROWS}</tbody></table>
      <p class="said">{w['said']}</p>
    </div>
  </div>
  <figcaption class="bar">{_LOCK}<span>{w['foot']}</span>
    <button class="pause" type="button" aria-pressed="false" data-play="{w['play']}" data-stop="{w['stop']}">{w['stop']}</button>
  </figcaption>
</figure>"""


ASK = {"en": _ask("en"), "ru": _ask("ru")}


MARK = (
    '<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><rect x="2.5" y="2.5" width="19" height="19" rx="5" stroke="#fff" stroke-opacity=".5"/><path d="M6.8 9.2h7.2" stroke="#fff" stroke-width="1.7" stroke-linecap="round"/><path d="M6.8 12.5h10.4" stroke="#fff" stroke-opacity=".7" stroke-width="1.7" stroke-linecap="round"/><path d="M6.8 15.8h4.8" stroke="#fff" stroke-opacity=".4" stroke-width="1.7" stroke-linecap="round"/><rect x="15.6" y="7.6" width="1.6" height="3.2" rx=".8" fill="#fff"/></svg>'
)

DL_ICON = (
    '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M16.4 12.6c0-2.4 2-3.5 2-3.6-1.1-1.6-2.8-1.8-3.4-1.8-1.4-.1-2.8.9-3.5.9s-1.8-.9-3-.8C7 7.3 5.6 8.2 4.8 9.6c-1.6 2.8-.4 6.9 1.1 9.1.8 1.1 1.7 2.3 2.8 2.3 1.1-.1 1.6-.7 2.9-.7s1.8.7 3 .7 2-1.1 2.7-2.2c.9-1.3 1.2-2.5 1.2-2.6 0 0-2.3-.9-2.3-3.6zM14.2 5.6c.6-.8 1-1.8.9-2.8-.9 0-2 .6-2.6 1.4-.6.7-1.1 1.7-.9 2.7 1 .1 2-.5 2.6-1.3z"/></svg>'
)

GH_ICON = (
    '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M12 2C6.48 2 2 6.58 2 12.25c0 4.53 2.87 8.37 6.84 9.73.5.1.68-.22.68-.49 0-.24-.01-.87-.01-1.71-2.78.62-3.37-1.37-3.37-1.37-.45-1.18-1.11-1.5-1.11-1.5-.91-.64.07-.63.07-.63 1 .07 1.53 1.06 1.53 1.06.89 1.57 2.34 1.12 2.91.86.09-.66.35-1.12.63-1.38-2.22-.26-4.56-1.14-4.56-5.05 0-1.12.39-2.03 1.03-2.75-.1-.26-.45-1.3.1-2.71 0 0 .84-.28 2.75 1.05a9.3 9.3 0 0 1 5 0c1.91-1.33 2.75-1.05 2.75-1.05.55 1.41.2 2.45.1 2.71.64.72 1.03 1.63 1.03 2.75 0 3.92-2.34 4.79-4.57 5.04.36.32.68.94.68 1.9 0 1.37-.01 2.47-.01 2.81 0 .27.18.6.69.49A10.03 10.03 0 0 0 22 12.25C22 6.58 17.52 2 12 2z"/></svg>'
)

# Nav and footer are built per language so that every link inside a language
# stays inside it. A visitor who lands on a Russian page and clicks through
# should not silently end up reading English.
SKIP = {
    "en": '<a class="skip" href="#content">Skip to content</a>\n',
    "ru": '<a class="skip" href="#content">Перейти к содержанию</a>\n',
}

NAV = {
    "en": """<nav class="nav" aria-label="Main navigation">
  <a class="brand" href="{self_home}" aria-label="Askbase, home">
    {MARK}
    Askbase
  </a>
  <ul>
    <li><a href="/model-ranking/">Model ranking</a></li>
    <li><a href="/comparison/">Other tools</a></li>
    <li><a href="/where-your-data-goes/">Your data</a></li>
    <li><a href="/install/">Install</a></li>
  </ul>
  <div class="right">
    <span class="lang"><a href="{self}" aria-current="page">EN</a> / <a href="{twin}" hreflang="ru" lang="ru">RU</a></span>
    <a class="btn primary small" href="/install/">{DL}Download</a>
  </div>
</nav>
""",
    "ru": """<nav class="nav" aria-label="Основная навигация">
  <a class="brand" href="{self_home}" aria-label="Askbase, на главную">
    {MARK}
    Askbase
  </a>
  <ul>
    <li><a href="/ru/reyting-modeley/">Рейтинг моделей</a></li>
    <li><a href="/ru/sravnenie/">Другие инструменты</a></li>
    <li><a href="/ru/kuda-uhodyat-dannye/">Ваши данные</a></li>
    <li><a href="/ru/ustanovka/">Установка</a></li>
  </ul>
  <div class="right">
    <span class="lang"><a href="{twin}" hreflang="en" lang="en">EN</a> / <a href="{self}" aria-current="page">RU</a></span>
    <a class="btn primary small" href="/ru/ustanovka/">{DL}Скачать</a>
  </div>
</nav>
""",
}

FOOT = {
    "en": """
<footer>
  <div class="wrap">
    <span>Vladimir Beskorovainyi, Besk Tech (<a href="https://besk.tech">besk.tech</a>)</span>
    <span><a href="/install/">Install</a> · <a href="/model-ranking/">Model ranking</a> · <a href="/read-only-access/">Read-only access</a> · <a href="/privacy/">Privacy</a> · <a href="https://github.com/beskvladimir-create/askbase">GitHub</a> · <a href="mailto:admin@besk.tech?subject=Askbase">Contact us</a> · <a href="/author/">Author</a> · <a href="https://arxiv.org/abs/2606.29733">Paper</a></span>
  </div>
</footer>
""",
    "ru": """
<footer>
  <div class="wrap">
    <span>Владимир Бескоровайный, Besk Tech (<a href="https://besk.tech">besk.tech</a>)</span>
    <span><a href="/ru/ustanovka/">Установка</a> · <a href="/ru/reyting-modeley/">Рейтинг моделей</a> · <a href="/ru/dostup-tolko-chtenie/">Только чтение</a> · <a href="/ru/konfidentsialnost/">Приватность</a> · <a href="https://github.com/beskvladimir-create/askbase">GitHub</a> · <a href="mailto:admin@besk.tech?subject=Askbase">Написать</a> · <a href="/ru/avtor/">Автор</a> · <a href="https://arxiv.org/abs/2606.29733">Статья</a></span>
  </div>
</footer>
""",
}

# The banner. Two buttons and no dark pattern: refusing is the same size and
# the same prominence as accepting, because a choice that is harder to refuse
# than to accept is not consent. It renders only when no choice is stored, so
# a visitor is asked once, and the stored choice is what the consent default
# above reads on the next page.
BANNER = {
    "en": """
<div class="consent" id="consent" hidden>
  <p>This site measures visits with Google Analytics, and only if you agree. Nothing is measured until you choose, and the application itself sends nothing anywhere whatever you pick. <a href="/privacy/">What is recorded</a>.</p>
  <div class="consent-buttons">
    <button type="button" class="btn small" data-consent="denied">Decline</button>
    <button type="button" class="btn primary small" data-consent="accepted">Accept</button>
  </div>
</div>
""",
    "ru": """
<div class="consent" id="consent" hidden>
  <p>Сайт считает посещения через Google Analytics, и только с вашего согласия. До вашего выбора не считается ничего, а само приложение не отправляет никуда ничего при любом выборе. <a href="/ru/konfidentsialnost/">Что записывается</a>.</p>
  <div class="consent-buttons">
    <button type="button" class="btn small" data-consent="denied">Отказаться</button>
    <button type="button" class="btn primary small" data-consent="accepted">Принять</button>
  </div>
</div>
""",
}

TAIL = """<script src="/assets/app.js" defer></script>
</body>
</html>
"""

_OLD_FOOTER_UNUSED = """
<footer class="foot">
  <div class="wrap">
    <p class="micro">Besk Tech</p>
  </div>
</footer>
<script src="/assets/app.js" defer></script>
</body>
</html>
"""


def with_prefix(html: str) -> str:
    """Prefix every root relative link, so the site works under /<repo>/."""
    if not PREFIX:
        return html
    for attr in ('href="', 'src="', 'content="'):
        html = re.sub(
            rf'{re.escape(attr)}/(?!/)',       # "/..." but not "//host"
            f'{attr}{PREFIX}/',
            html,
        )
    # canonical and og:url already carry the absolute BASE, so undo those
    return html.replace(f'{BASE}{PREFIX}/', f'{BASE}/').replace(f'"{PREFIX}{BASE}', f'"{BASE}')


def build(check_only: bool) -> int:
    results = load_results()
    if not PAGES.exists():
        print(f"нет каталога {PAGES}", file=sys.stderr)
        return 1

    # Two lists, not one, and never a substring match to tell them apart. The
    # gate used to read `"без подтверждения" in p or "нечитаемый" in p` over a
    # list of sentences, so rewording a message in `resolve` silently turned a
    # blocked publish into exit 0. That is the same shape as reading a dict key
    # a library has renamed, which already cost this project a dead safety
    # check: the condition keeps compiling and stops meaning anything.
    #
    # Every Unbacked is fatal by construction now. A page nobody has written
    # yet, or one missing its byline, is not: that is work outstanding, not a
    # false number going out.
    built, fatal, soft, pending = [], [], [], []
    lastmod: dict[str, str] = {}
    for name, route in ROUTES.items():
        path = route.path
        src = PAGES / f"{name}.html"
        if not src.exists():
            # relative_to raises when PAGES is not under ROOT, which happens
            # in tests and would turn "this page is not written yet" into a
            # traceback. Reporting a problem must not be able to fail.
            try:
                where = src.relative_to(ROOT)
            except ValueError:
                where = src
            soft.append(f"{name}: текст страницы не написан ({where})")
            continue
        body = src.read_text(encoding="utf-8")
        meta = page_meta(body)
        body = re.sub(r"^<!--meta.*?-->\s*", "", body, flags=re.S)
        if route.signed and "<!--byline-->" not in body:
            soft.append(f"{name}: нет метки <!--byline-->, подписанная страница пойдёт без автора")
            continue
        body = body.replace("<!--byline-->", BYLINE[route.lang])
        body = body.replace("<!--ASK-->", ASK[route.lang])
        try:
            body, filled = split_regions(body, results)
            if not filled:
                pending.append(name)
            body = resolve(body, results, name)
        except Unbacked as e:
            fatal.append(f"{name}: {e}")
            # The stale page is removed, not left behind. Skipping the write
            # kept the previous build's file in site/, so a page whose number
            # lost its backing went on being served with the old number, and
            # deploy_site.sh, which gates only on the exit code, published it.
            if not check_only:
                stale = SITE / path / "index.html"
                stale.unlink(missing_ok=True)
            continue
        if not check_only:
            out = SITE / path / "index.html"
            out.parent.mkdir(parents=True, exist_ok=True)
            home = ROUTES["index" if route.lang == "en" else "ru-index"]
            nav = (NAV[route.lang]
                   .replace("{MARK}", MARK).replace("{GH}", GH_ICON).replace("{DL}", DL_ICON)
                   .replace("{self_home}", url_of(home))
                   .replace("{twin}", url_of(ROUTES[route.twin]))
                   .replace("{self}", url_of(route)))
            body = table_scopes(body)
            # Landmarks: the page had a nav and a footer and nothing saying
            # where the content itself starts, so a keyboard reader walked the
            # whole menu on every page to reach it.
            page = with_prefix(head(route, meta, body) + SKIP[route.lang] + nav
                              + f'<main id="content">{body}</main>'
                              + FOOT[route.lang] + BANNER[route.lang] + TAIL)
            out.write_text(page, encoding="utf-8")
            if name == "notfound":
                # The host serves the not-found page from /404.html at the root.
                # Without that file a visitor gets the platform's default page.
                (SITE / "404.html").write_text(page, encoding="utf-8")
        built.append(path)
        lastmod[path] = meta.get("checked") or meta.get("published") or ""
        if path.endswith("404"):
            built.pop()   # exists as a file, never in the sitemap

    for name, why in BLOCKED.items():
        soft.append(f"{name}: не собирается намеренно, {why}")

    print(f"собрано страниц: {len(built)}")
    for p in built:
        print(f"  /{p}/" if p not in ("", "/") else "  / (главная)")
    if pending:
        print("\nсобрано, но ждёт прогона:")
        for p in pending:
            print(f"  {p}: таблица результатов пуста, заполнится из results/")
    if soft:
        print("\nне собрано:")
        for p in soft:
            print(f"  {p}")
    if fatal:
        print("\nне собрано, числа без подтверждения:")
        for p in fatal:
            print(f"  {p}")
        print(f"\nсборка остановлена: {len(fatal)} страниц с неподтверждёнными числами",
              file=sys.stderr)
        return 1
    if not check_only:
        write_meta(built, lastmod)
    return 0


def write_meta(built: list[str], lastmod: dict[str, str] | None = None) -> None:
    # Trailing slash, to match the canonical link on every page. A sitemap that
    # lists /comparison while the page declares /comparison/ reports two URLs
    # for one page.
    lastmod = lastmod or {}
    urls = "\n".join(
        f"  <url><loc>{BASE}/{p + '/' if p.strip('/') else ''}</loc>"
        + (f"<lastmod>{lastmod[p]}</lastmod>" if lastmod.get(p) else "")
        + "</url>"
        for p in sorted(built)
    )
    (SITE / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"{urls}\n</urlset>\n",
        encoding="utf-8",
    )
    (SITE / "robots.txt").write_text(
        f"User-agent: *\nAllow: /\nSitemap: {BASE}/sitemap.xml\n", encoding="utf-8"
    )
    tpl = SITE / "llms.tpl.txt"
    if tpl.exists():
        (SITE / "llms.txt").write_text(
            tpl.read_text(encoding="utf-8").replace("{DATE}", date.today().isoformat()),
            encoding="utf-8",
        )


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="verify only, write nothing")
    raise SystemExit(build(ap.parse_args().check))
