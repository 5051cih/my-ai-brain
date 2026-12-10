"""Reddit / HackerNews AI 피드를 수집해 Gemini로 실전 팁만 추려 daily_tips/YYYY-MM-DD.md로 저장."""
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import feedparser
import requests
from google import genai

FEEDS = {
    "r/ClaudeAI": "https://www.reddit.com/r/ClaudeAI/top/.rss?t=day",
    "r/LocalLLaMA": "https://www.reddit.com/r/LocalLLaMA/top/.rss?t=day",
    "HackerNews AI": "https://hnrss.org/newest?q=AI+OR+LLM+OR+Claude&points=50",
}
MAX_PER_FEED = 15
# Reddit은 기본 UA를 차단하므로 식별 가능한 UA 필요
HEADERS = {"User-Agent": "my-ai-brain-collector/1.0"}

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


def fetch(name: str, url: str) -> list[str]:
    try:
        resp = requests.get(url, headers=HEADERS, timeout=30)
        resp.raise_for_status()
    except requests.RequestException as e:
        print(f"[warn] {name} 수집 실패: {e}", file=sys.stderr)
        return []
    items = []
    for entry in feedparser.parse(resp.content).entries[:MAX_PER_FEED]:
        summary = entry.get("summary", "")[:1500]
        items.append(f"### [{name}] {entry.get('title', '')}\n{entry.get('link', '')}\n{summary}")
    return items


def main() -> None:
    posts = [p for name, url in FEEDS.items() for p in fetch(name, url)]
    if not posts:
        sys.exit("수집된 게시물이 없습니다.")

    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    resp = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=PROMPT.format(posts="\n\n".join(posts)),
    )

    today = datetime.now(timezone(timedelta(hours=9))).strftime("%Y-%m-%d")  # KST 기준 날짜
    out = Path(__file__).resolve().parent.parent / "daily_tips" / f"{today}.md"
    out.parent.mkdir(exist_ok=True)
    out.write_text(f"# AI 실전 팁 - {today}\n\n{resp.text}\n", encoding="utf-8")
    print(f"저장 완료: {out} (게시물 {len(posts)}개)")


if __name__ == "__main__":
    main()
