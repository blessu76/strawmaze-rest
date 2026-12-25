import hashlib
import json
import re
import subprocess
import sys
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "vendor"))

from scripts import build_site as site  # noqa: E402
from ipe_web_kit import geo, languages, sitemap  # noqa: E402

# 콘텐츠에 적힌 날짜에서 나온다 — 어느 날 돌려도 같은 결과.
TODAY = site.SITE["lastmod"]
FILES = site.expected_files({"today": TODAY})
# 글자 산출물만 UTF-8 로 읽는다(화면 그림 PNG 는 바이트 그대로).
TEXT = {p: b.decode("utf-8") for p, b in FILES.items() if not p.endswith(".png")}

# 사이트가 실제로 나가는 외부 호스트 — 이 목록 밖으로 나가면 실패.
EXTERNAL_HOSTS = {"ipe.rest", "strawmaze.ipe.rest"}
# 번역이 en 과 똑같아도 되는 고유명사·브랜드 (언어별 미번역 검출 예외).
UNTRANSLATED_OK = {"name", "subname", "appTitle"}
# 언어에 따라 철자가 정당하게 같은 낱말 — 미번역이 아니다.
SHARED_WORDS = {("fr", "journal"), ("de", "journal"), ("es", "journal"), ("pt-BR", "journal")}


class Page(HTMLParser):
    def __init__(self, path):
        super().__init__(convert_charrefs=True)
        self.tags = []
        self.feed(TEXT[path])

    def find(self, tag, **selectors):
        return [
            attrs for name, attrs in self.tags
            if name == tag and all(key in attrs and attrs[key] == value for key, value in selectors.items())
        ]

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))


def page_path(lang, section=""):
    return site.route(lang, section).lstrip("/") + "index.html"


class _LinkTextParser(HTMLParser):
    def __init__(self, text):
        super().__init__(convert_charrefs=True)
        self.links = []
        self._href = None
        self._text = []
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self._href = dict(attrs).get("href")
            self._text = []

    def handle_data(self, data):
        if self._href is not None:
            self._text.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self._href is not None:
            self.links.append({"href": self._href, "text": "".join(self._text).strip()})
            self._href = None


def _labeled_links(path):
    return _LinkTextParser(TEXT[path]).links


class KitTests(unittest.TestCase):
    def test_locked_web_kit(self):
        pkg = ROOT / "vendor/ipe_web_kit"
        lock = dict(line.split("=", 1) for line in (ROOT / "vendor/ipe_web_kit.lock").read_text().splitlines()
                    if line.strip() and not line.startswith("#"))
        self.assertEqual((pkg / "KIT_VERSION").read_text().split(), [lock["tag"], lock["commit"]])
        self.assertEqual(hashlib.sha256((pkg / "MANIFEST.sha256").read_bytes()).hexdigest(), lock["manifest_sha256"])

    def test_kit_source_untouched(self):
        r = subprocess.run([sys.executable, str(ROOT / "vendor/ipe_web_kit/vendor.py"), "verify", str(ROOT)],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)


class ContentTests(unittest.TestCase):
    def test_every_language_and_key(self):
        self.assertEqual(set(site.COPY), set(languages.SUPPORTED))
        keys = set(site.COPY["en"])
        for lang, copy in site.COPY.items():
            with self.subTest(lang=lang):
                self.assertEqual(set(copy), keys)
                self.assertEqual(len(copy["rules"]), 3)
                self.assertEqual(len(copy["steps"]), 6)
                self.assertEqual(len(copy["units"]), 4)
                self.assertEqual(len(copy["enemies"]), 4)

    def test_all_pages_exist(self):
        for lang in languages.SUPPORTED:
            for section in site.SECTIONS:
                with self.subTest(lang=lang, section=section):
                    self.assertIn(page_path(lang, section), FILES)

    def test_home_has_game_metadata(self):
        for lang in languages.SUPPORTED:
            with self.subTest(lang=lang):
                page = Page(page_path(lang))
                self.assertEqual(len(page.find("html", lang=lang)), 1)
                self.assertCountEqual([o["lang"] for o in page.find("option")], languages.SUPPORTED)
                button, = page.find("button", **{"class": "action store"})
                self.assertIn("disabled", button)
                game_json = TEXT[page_path(lang)].split('<script type="application/ld+json">', 1)[1].split("</script>", 1)[0]
                graph = json.loads(game_json)["@graph"]
                game, = [n for n in graph if n.get("@type") == "MobileApplication"]
                self.assertEqual(game["inLanguage"], lang)
                self.assertIn(site.COPY[lang]["name"], game["name"])
                self.assertEqual(game["operatingSystem"], ["iOS", "Android"])

    def test_no_invented_store_or_rating(self):
        for lang in languages.SUPPORTED:
            for section in site.SECTIONS:
                html = TEXT[page_path(lang, section)]
                with self.subTest(lang=lang, section=section):
                    for banned in ("apps.apple.com", "play.google.com", "App Store", "Google Play"):
                        self.assertNotIn(banned, html)
                    self.assertNotIn("TestFlight", html)
                    self.assertNotIn("inflated", html)

    def test_jsonld_has_no_rating_or_offer(self):
        for lang in languages.SUPPORTED:
            with self.subTest(lang=lang):
                graph = json.loads(
                    TEXT[page_path(lang)].split('<script type="application/ld+json">', 1)[1].split("</script>", 1)[0]
                )["@graph"]
                for node in graph:
                    self.assertNotIn("aggregateRating", node)
                    self.assertNotIn("offers", node)
                    self.assertNotIn("numberOfPlayers", node)

    def test_forbidden_terms_absent_everywhere(self):
        joined = "\n".join(TEXT.values())
        for banned in ("Bloom Call", "bloomcall", "무궁화", "Squid"):
            self.assertNotIn(banned, joined)

    def test_play_page_explains_rules(self):
        for lang in languages.SUPPORTED:
            html = TEXT[page_path(lang, "play/")]
            with self.subTest(lang=lang):
                self.assertIn(f"<h1>{site.esc(site.COPY[lang]['how'])}</h1>", html)
                for step in site.COPY[lang]["steps"]:
                    self.assertIn(f"<li>{site.esc(step)}</li>", html)

    def test_journal_present(self):
        for lang in languages.SUPPORTED:
            html = TEXT[page_path(lang, "journal/")]
            with self.subTest(lang=lang):
                self.assertIn(f"<h1>{site.esc(site.COPY[lang]['journal'])}</h1>", html)

    def test_no_privacy_or_terms_pages_in_build(self):
        for path in FILES:
            with self.subTest(path=path):
                self.assertIsNone(re.search(r"(^|/)(privacy|terms)/", path), path)

    def test_no_language_reuses_english_text(self):
        keys = [k for k in site.COPY["en"] if k not in UNTRANSLATED_OK]
        for lang in languages.SUPPORTED:
            if lang == "en":
                continue
            for key in keys:
                if (lang, key) in SHARED_WORDS:
                    continue
                en, other = site.COPY["en"][key], site.COPY[lang][key]
                if isinstance(en, list):
                    for i, (a, b) in enumerate(zip(en, other)):
                        with self.subTest(lang=lang, key=key, i=i):
                            self.assertNotEqual(a, b, f"{lang}.{key}[{i}] is identical to en")
                else:
                    with self.subTest(lang=lang, key=key):
                        self.assertNotEqual(en, other, f"{lang}.{key} is identical to en")

    def test_built_for_another_date(self):
        other = site.expected_files({"today": "2027-01-15"})
        self.assertEqual(set(other), set(FILES))
        self.assertIn("2027-01-15", other["sitemap.xml"].decode("utf-8"))
        self.assertIn(TODAY, FILES["sitemap.xml"].decode("utf-8"))

    def test_no_empty_strings_in_copy(self):
        for lang, copy in site.COPY.items():
            for key, value in copy.items():
                values = value if isinstance(value, list) else [value]
                for text in values:
                    with self.subTest(lang=lang, key=key):
                        self.assertTrue(str(text).strip(), f"{lang}.{key} empty")

    def test_gallery_and_units_present_on_pages(self):
        for lang in languages.SUPPORTED:
            home = TEXT[page_path(lang)]
            play = TEXT[page_path(lang, "play/")]
            with self.subTest(lang=lang):
                self.assertIn(site.esc(site.COPY[lang]["galleryTitle"]), home)
                self.assertIn(site.esc(site.COPY[lang]["unitsTitle"]), play)
                self.assertIn(site.esc(site.COPY[lang]["enemiesTitle"]), play)
                for caption in site.SHOTS:
                    self.assertIn(site.esc(site.COPY[lang][caption]), home)


class DiscoveryTests(unittest.TestCase):
    def test_links_alternates_and_cache_busting(self):
        for lang in languages.SUPPORTED:
            for section in site.SECTIONS:
                path = page_path(lang, section)
                route = site.route(lang, section)
                page = Page(path)
                with self.subTest(lang=lang, section=section):
                    self.assertEqual(len(page.find("link", rel="canonical", href=site.BASE + route)), 1)
                    alternates = {t["hreflang"]: t["href"] for t in page.find("link", rel="alternate")}
                    self.assertEqual(alternates, {**site.alternate_urls(section), "x-default": site.BASE + site.route("en", section)})
                    for tag, attribute in (("a", "href"), ("option", "value"), ("link", "href"), ("script", "src"), ("img", "src")):
                        for attrs in page.find(tag):
                            target = urlsplit(attrs.get(attribute, ""))
                            if not target.path.startswith("/") or target.netloc:
                                continue
                            dest = target.path.lstrip("/")
                            real = FILES.get(dest + "index.html") if target.path.endswith("/") else FILES.get(dest)
                            self.assertIsNotNone(real, target.path)
                            if target.path.startswith("/assets/"):
                                self.assertTrue(target.query.startswith("v="), target.path)

    def test_og_meta_on_every_indexable_page(self):
        for path, text in TEXT.items():
            if not path.endswith(".html") or path == "404.html":
                continue
            with self.subTest(path=path):
                for prop in ("og:title", "og:description", "og:image"):
                    self.assertIn(f'property="{prop}"', text)
                self.assertIn('name="twitter:card"', text)
                image = Page(path).find("meta", property="og:image")
                self.assertTrue(image and image[0]["content"].startswith(site.BASE + "/assets/"), image)

    def test_sitemap_and_robots(self):
        conn = geo.load(ROOT / "geo.json")
        self.assertEqual(conn["host"], site.DOMAIN)
        ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        root = ET.fromstring(TEXT["sitemap.xml"])
        self.assertEqual(root.tag, "{%s}urlset" % ns["s"])
        locs = [e.text for e in root.findall("s:url/s:loc", ns)]
        expected = [site.BASE + site.route(lang, section) for section in site.SECTIONS for lang in languages.SUPPORTED]
        self.assertCountEqual(locs, expected)
        self.assertEqual(sitemap.check(sitemap.parse_urlset(TEXT["sitemap.xml"]), langs=list(languages.SUPPORTED)), [])
        self.assertEqual(TEXT["robots.txt"], geo.render_robots(conn))
        self.assertIn(f"Sitemap: {site.BASE}/sitemap.xml", TEXT["robots.txt"])
        self.assertFalse(any(re.search(r"/(privacy|terms)/$", loc) for loc in locs))
        self.assertEqual(TEXT["CNAME"].strip(), site.DOMAIN)
        self.assertIn(f"{site.BASE}/play/", TEXT["llms.txt"])

    def test_404_is_noindex(self):
        page = Page("404.html")
        self.assertEqual(len(page.find("meta", name="robots", content="noindex,follow")), 1)

    # 공통 문서의 기대 주소를 시험에 직접 적는다(함수에서 가져오지 않는다).
    SHARED_TERMS_KO = "https://ipe.rest/ko/legal/terms/"
    SHARED_PRIVACY_KO = "https://ipe.rest/ko/legal/privacy/"
    SHARED_TERMS_EN = "https://ipe.rest/en/legal/terms/"
    SHARED_PRIVACY_EN = "https://ipe.rest/en/legal/privacy/"

    def test_footer_links_go_to_shared_documents(self):
        pages = [(lang, page_path(lang, section)) for lang in languages.SUPPORTED for section in site.SECTIONS]
        pages.append(("en", "404.html"))
        for lang, path in pages:
            with self.subTest(lang=lang, path=path):
                ko = lang == "ko"
                terms_href = self.SHARED_TERMS_KO if ko else self.SHARED_TERMS_EN
                privacy_href = self.SHARED_PRIVACY_KO if ko else self.SHARED_PRIVACY_EN
                self.assertIn({"href": terms_href, "text": site.COPY[lang]["terms"]}, _labeled_links(path))
                self.assertIn({"href": privacy_href, "text": site.COPY[lang]["privacy"]}, _labeled_links(path))
                self.assertNotIn("https://ipe.rest/legal/", TEXT[path])
                self.assertNotIn("https://ipe.rest/privacy/", TEXT[path])

    def test_no_internal_policy_links(self):
        forbidden = re.compile(r'(?:^|/)\.?\.?/?(?:privacy|terms)/$')
        for path, text in TEXT.items():
            hrefs = re.findall(r'(?:href|src|loc)="([^"]+)"', text)
            for url in hrefs:
                parsed = urlsplit(url)
                if parsed.netloc == "ipe.rest":
                    continue
                with self.subTest(path=path, url=url):
                    self.assertIsNone(
                        forbidden.search(parsed.path) or forbidden.search(parsed.path + "/"),
                        f"{path}: 자체 정책 링크 {url}",
                    )
        pattern = re.compile(r'strawmaze\.ipe\.rest(?:/[a-z]{2})?/(?:privacy|terms)/')
        for path, text in TEXT.items():
            with self.subTest(path=path):
                self.assertIsNone(pattern.search(text), path)

    def test_external_links_are_allowlisted(self):
        for path, text in TEXT.items():
            if not path.endswith((".html", ".txt", ".xml")):
                continue
            for attr in re.findall(r'(?:href|src|loc)="(https?://[^"]+)"', text):
                host = urlsplit(attr).netloc
                with self.subTest(path=path, url=attr):
                    self.assertIn(host, EXTERNAL_HOSTS)

    def test_no_python_files_in_site(self):
        for path in FILES:
            self.assertFalse(path.endswith(".py"), path)

    def test_no_tracking_or_analytics(self):
        joined = "\n".join(TEXT.values())
        for banned in ("google-analytics", "googletagmanager", "gtag(", "GA4", "firebase"):
            with self.subTest(banned=banned):
                self.assertNotIn(banned, joined)


class GeoCheckTests(unittest.TestCase):
    def test_built_site_passes_geocheck(self):
        with tempfile.TemporaryDirectory() as tmp:
            for path, data in FILES.items():
                out = Path(tmp) / path
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(data)
            r = subprocess.run([sys.executable, "-m", "ipe_web_kit.geocheck", tmp, "--config", str(ROOT / "geo.json")],
                               capture_output=True, text=True, env={"PYTHONPATH": str(ROOT / "vendor"), "PATH": "/usr/bin:/bin"})
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_stale_detection(self):
        with tempfile.TemporaryDirectory() as tmp:
            for path, data in FILES.items():
                out = Path(tmp) / path
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(data)
            r = subprocess.run([sys.executable, str(ROOT / "scripts/build_site.py"), "--check", "--out", tmp],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_stale_output_fails_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            for path, data in FILES.items():
                out = Path(tmp) / path
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(data)
            (Path(tmp) / "sitemap.xml").write_bytes(b"stale")
            r = subprocess.run([sys.executable, str(ROOT / "scripts/build_site.py"), "--check", "--out", tmp],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)


class SafetyTests(unittest.TestCase):
    def test_out_refuses_dangerous_paths(self):
        for bad in (str(ROOT), str(Path.home()), "/"):
            with self.subTest(path=bad):
                with self.assertRaises(SystemExit):
                    site.safe_out_dir(bad)

    def test_out_refuses_outside_repo_and_tmp(self):
        with self.assertRaises(SystemExit):
            site.safe_out_dir("/opt/ipe-not-a-build-dir")

    def test_out_allows_temp_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "site"
            self.assertEqual(site.safe_out_dir(str(target)), target.resolve())


class LayoutTests(unittest.TestCase):
    def test_layout_css(self):
        css = (ROOT / "assets/strawmaze.css").read_text(encoding="utf-8")
        rules = {sel.strip(): " ".join(body.split()) for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css)}
        self.assertIn("display: flex;", rules["body"])
        self.assertIn("flex-direction: column;", rules["body"])
        self.assertIn("min-height: 100dvh;", rules["body"])
        self.assertIn("flex: 1 0 auto;", rules["main"])
        self.assertIn("word-break: keep-all;", rules[":lang(ko) body"])
        self.assertIn("overflow-wrap: break-word;", rules["body"])


if __name__ == "__main__":
    unittest.main()
