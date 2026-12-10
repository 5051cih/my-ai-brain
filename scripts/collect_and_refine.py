"""Reddit / HackerNews AI 게시물을 수집해 Gemini로 실전 팁만 추려 daily_tips/YYYY-MM-DD.md로 저장."""
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests
from google import genai
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

SUBREDDITS = ["ClaudeAI", "LocalLLaMA"]
HN_QUERIES = ["Claude", "LLM", "AI agent", "prompt"]
HN_MIN_POINTS = 20
MAX_PER_SOURCE = 15
# Reddit API 규칙: <platform>:<app id>:<version> 형식 UA
HEADERS = {"User-Agent": "linux:my-ai-brain-collector:v1.1"}

PROMPT = """아래는 오늘 수집한 AI 커뮤니티 게시물 목록이다.
광고, 홍보, 단순 뉴스, 잡담은 모두 제외하고 **실전에서 바로 쓸 수 있는 프롬프트와 자동화 기법**만 추출해라.

출력은 한국어 마크다운으로:
## 실전 프롬프트
- **제목**: 설명 (출처 링크)
  ```
  프롬프트 원문 (있는 경우)
  ```
## 자동화 기법
- **제목**: 무엇을, 어떻게 (출처 링크)
## Claude Code 트렌드
- 한 줄 요약 (출처 링크)

해당 항목이 없으면 "해당 없음"이라고 쓴다. 게시물에 없는 내용을 지어내지 마라.

---
{posts}
"""


def make_session() -> requests.Session:
    s = requests.Session()
    s.headers.update(HEADERS)
    # 429/5xx 일시 장애는 지수 백오프로 재시도
    retry = Retry(total=3, backoff_factor=2, status_forcelist=[429, 500, 502, 503, 504], allowed_methods=None)
    s.mount("https://", HTTPAdapter(max_retries=retry))
    return s


def fetch_reddit(s: requests.Session) -> list[str]:
    # Reddit은 익명 RSS/JSON을 데이터센터 IP(GitHub Actions 포함)에서 차단하므로 OAuth 앱 인증 필수
    cid, secret = os.environ.get("REDDIT_CLIENT_ID"), os.environ.get("REDDIT_CLIENT_SECRET")
    if not (cid and secret):
        print("[warn] REDDIT_CLIENT_ID/SECRET 미설정 → Reddit 건너뜀", file=sys.stderr)
        return []
    try:
        tok = s.post(
            "https://www.reddit.com/api/v1/access_token",
            auth=(cid, secret), data={"grant_type": "client_credentials"}, timeout=30,
        )
        tok.raise_for_status()
        auth = {"Authorization": f"bearer {tok.json()['access_token']}"}
    except (requests.RequestException, KeyError) as e:
        print(f"[warn] Reddit 인증 실패: {e}", file=sys.stderr)
        return []

    items = []
    for sub in SUBREDDITS:
        try:
            r = s.get(f"https://oauth.reddit.com/r/{sub}/top", params={"t": "day", "limit": MAX_PER_SOURCE},
                      headers=auth, timeout=30)
            r.raise_for_status()
        except requests.RequestException as e:
            print(f"[warn] r/{sub} 수집 실패: {e}", file=sys.stderr)
            continue
        for c in r.json()["data"]["children"]:
            d = c["data"]
            items.append(f"### [r/{sub}] {d['title']}\nhttps://www.reddit.com{d['permalink']}\n{d.get('selftext', '')[:1500]}")
    return items


def fetch_hn(s: requests.Session) -> list[str]:
    since = int(time.time()) - 86400
    seen, items = set(), []
    for q in HN_QUERIES:
        try:
            r = s.get("https://hn.algolia.com/api/v1/search", timeout=30, params={
                "query": q, "tags": "story", "hitsPerPage": MAX_PER_SOURCE,
                "numericFilters": f"created_at_i>{since},points>{HN_MIN_POINTS}",
            })
            r.raise_for_status()
        except requests.RequestException as e:
            print(f"[warn] HN '{q}' 수집 실패: {e}", file=sys.stderr)
            continue
        for h in r.json()["hits"]:
            if h["objectID"] in seen:
                continue
            seen.add(h["objectID"])
            link = h.get("url") or f"https://news.ycombinator.com/item?id={h['objectID']}"
            items.append(f"### [HackerNews] {h['title']}\n{link}\n{(h.get('story_text') or '')[:1500]}")
    return items


def main() -> None:
    s = make_session()
    posts = fetch_reddit(s) + fetch_hn(s)
    if not posts:
        sys.exit("수집된 게시물이 없습니다.")

    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    resp = client.models.generate_content(
        model="gemini-3.5-flash-lite",  # 2.5-flash는 신규 사용자에게 404
        contents=PROMPT.format(posts="\n\n".join(posts)),
    )

    today = datetime.now(timezone(timedelta(hours=9))).strftime("%Y-%m-%d")  # KST 기준 날짜
    out = Path(__file__).resolve().parent.parent / "daily_tips" / f"{today}.md"
    out.parent.mkdir(exist_ok=True)
    out.write_text(f"# AI 실전 팁 - {today}\n\n{resp.text}\n", encoding="utf-8")
    print(f"저장 완료: {out} (게시물 {len(posts)}개)")


if __name__ == "__main__":
    main()
