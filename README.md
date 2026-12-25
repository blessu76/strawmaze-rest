# strawmaze-rest — strawmaze.ipe.rest

「Strawmaze - Farm Tower Defense / 허수아비 밭」 소개 웹(ipe_web_kit · GitHub Pages).

## GitHub Pages — 처음 배포 순서

1. **GitHub 레포를 만든다.** (예: `strawmaze-rest`, 공개)
2. **시크릿 `IPE_WEB_KIT_DEPLOY_KEY` 를 넣는다.** 비공개 킷 레포의 **읽기 전용 deploy key** 입니다(Settings → Secrets and variables → Actions). 값은 이름만 여기 적고 커밋하지 않습니다.
3. **Pages 소스를 GitHub Actions 로 설정한다.** (Settings → Pages → Build and deployment → Source: **GitHub Actions**) 그래야 `Deploy Strawmaze to GitHub Pages` 워크플로가 `check` 게이트를 통과한 뒤 배포합니다.
4. **커스텀 도메인을 설정한다.** Actions 배포에서는 `public/CNAME` 파일이 아니라 **레포의 Pages 설정**이 도메인을 정합니다(Settings → Pages → Custom domain: `strawmaze.ipe.rest`). `public/CNAME` 은 참고용 사본으로만 둡니다.
5. **push 한다.** `main` 에 올리면 워크플로가 `check`(킷·빌드·geo 검사·시험)를 통과한 뒤 배포합니다.
6. **HTTPS 를 켠다.** 인증서가 준비되면 Settings → Pages → **Enforce HTTPS** 를 켭니다.

배포 뒤 확인: `https://strawmaze.ipe.rest/`(영어 기본), `/ko/…`·`/ja/…` 등 12개 언어, `/sitemap.xml`, `/robots.txt`, `/404.html`.

## 로컬 빌드와 검사

Python 3.9 이상이 필요합니다. 비공개 웹킷은 로컬에 설치하고 `vendor/ipe_web_kit.lock`으로 버전을 고정합니다.

```sh
python3 scripts/kit_lock.py sync --kit ~/Developer/ipe_web_kit
python3 scripts/build_site.py
bash scripts/check.sh
python3 -m http.server 8000 --bind 127.0.0.1 --directory _site
```

- 문구는 `content/copy.json`(12개 언어), 화면 스타일과 언어 진입 처리는 `assets/`.
- 화면 그림은 0.1.8 실제 캡처에서 고른 5장(웹용으로 줄임)이다 — `assets/screens/`. 아이콘은 `assets/design/`.
- 정적 생성물은 `_site/`(gitignore, CI 가 빌드)로 나옵니다. 커밋되는 정적 파일은 `public/`(CNAME · .nojekyll).
- `geo.json` 이 robots.txt · sitemap 언어 목록의 정본입니다. 바꾸면 `python3 scripts/build_site.py` 로 다시 빌드합니다.
- `content/site.json` 의 `lastmod` 가 sitemap 의 `lastmod` 입니다. 빌드는 어느 날 돌려도 같은 결과가 나오고, `python3 scripts/build_site.py --today 2027-01-15` 처럼 날짜를 넘겨 덮어쓸 수 있습니다.
- `--out` 은 레포 안이나 시스템 임시 폴더만 받습니다(레포 루트·홈·파일시스템 루트는 거절).

## GitHub Pages (요약)

출력물은 `_site/`(CI 빌드)에 있습니다. Pages 소스가 GitHub Actions로 설정되면 **Deploy Strawmaze to GitHub Pages** 워크플로가 `check` 게이트를 통과한 뒤 배포합니다. 비공개 킷은 `IPE_WEB_KIT_DEPLOY_KEY` 시크릿(읽기 전용 deploy key)으로 받습니다. 자세한 순서는 위 「처음 배포 순서」를 따릅니다.

## ipe.rest 공통 문서

약관·처리방침은 이 사이트가 자체 페이지를 두지 않고 ipe.rest 공통 문서로 링크합니다(ko → `/ko/legal/…`, 그 밖 언어 → `/en/legal/…`).

## check.sh 가 하는 일

1. `scripts/kit_lock.py check` — `vendor/ipe_web_kit/` 가 잠금과 같은지.
2. `scripts/build_site.py` — `_site/` 생성.
3. `python3 -m ipe_web_kit.geocheck _site --config geo.json` — GEO 규칙(h1 · canonical · OG · JSON-LD · sitemap · robots) 검사. 문제가 있으면 종료 코드 1이라 check.sh 가 멈춥니다.
4. `python3 -m unittest discover -s tests`.
