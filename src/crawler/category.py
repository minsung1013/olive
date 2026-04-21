"""
1단계: 올리브영 카테고리 URL 수집

발견된 DOM 구조:
- 네비게이션 링크 href = javascript:common.link.moveCategory('{code}', ...)
- t_1st_category_type: URL인코딩 된 '대_대카테고리명'
- t_2nd_category_type: URL인코딩 된 '중_서브카테고리명'
- 실제 카테고리 URL: /store/display/getMCategoryList.do?dispCatNo={code}
  (getBestList.do 는 전체 베스트셀러 페이지라 카테고리 무관하게 동일 결과 반환)
"""

import logging
import os
import re
import sys
from urllib.parse import unquote

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from src.utils.browser import create_browser
from src.utils.delay import random_delay
from src.utils.csv_handler import save_to_csv

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)

BASE_URL = "https://www.oliveyoung.co.kr"
MAIN_URL = "https://www.oliveyoung.co.kr/store/main/getBestList.do"

TARGET_CATEGORIES = {
    "스킨케어": [
        "스킨/토너", "에센스/세럼/앰플", "크림", "로션",
        "미스트/오일", "스킨케어세트", "스킨케어 디바이스",
    ],
    "마스크팩": ["시트팩", "패드", "페이셜팩", "코팩", "패치"],
    "클렌징": [
        "클렌징폼/젤", "오일/밤", "워터/밀크", "필링&스크럽",
        "티슈/패드", "립&아이리무버", "클렌징 디바이스",
    ],
    "선케어": ["선크림", "선스틱", "선쿠션", "선스프레이/선패치", "태닝/애프터선"],
    "메이크업": ["립메이크업", "베이스메이크업", "아이메이크업"],
    "더모 코스메틱": ["스킨케어", "바디케어", "클렌징", "선케어", "마스크팩"],
    "맨즈케어": [
        "스킨케어", "메이크업", "쉐이빙/왁싱", "바디케어",
        "헤어케어", "프래그런스", "패션/취미", "헬스용품/식품",
    ],
    "헤어케어": [
        "샴푸/린스", "트리트먼트/팩", "두피앰플/토닉", "헤어에센스",
        "염색약/펌", "헤어기기/브러시", "스타일링",
    ],
    "바디케어": [
        "바디로션/크림", "오일/미스트", "핸드케어", "풋케어",
        "샤워/입욕", "제모/왁싱", "데오드란트", "베이비",
    ],
    "네일": ["일반네일", "젤네일", "네일팁/스티커", "네일케어/리무버"],
}


def _normalize(text):
    return " ".join(text.strip().split())


def _decode_cat_param(encoded):
    """
    URL 인코딩된 카테고리 파라미터에서 이름 추출.
    '대_스킨케어' -> '스킨케어'
    '중_스킨/토너' -> '스킨/토너'
    """
    decoded = unquote(encoded)
    # '대_', '중_' 접두어 제거
    decoded = re.sub(r'^[대중소]_', '', decoded)
    return _normalize(decoded)


def _parse_move_category_href(href):
    """
    href = "javascript:common.link.moveCategory('100000100010013', 'Cat...', 'Drawer', {...})"
    Returns (code, main_cat, sub_cat) or None
    """
    if 'moveCategory(' not in href:
        return None

    code_m = re.search(r"moveCategory\('(\d+)'", href)
    if not code_m:
        return None
    code = code_m.group(1)

    main_m = re.search(r"t_1st_category_type:\s*'([^']+)'", href)
    main_cat = _decode_cat_param(main_m.group(1)) if main_m else ""

    sub_m = re.search(r"t_2nd_category_type:\s*'([^']+)'", href)
    sub_cat = _decode_cat_param(sub_m.group(1)) if sub_m else ""

    return (code, main_cat, sub_cat)


def _build_category_url(code):
    return f"{BASE_URL}/store/display/getMCategoryList.do?dispCatNo={code}"


def collect_categories():
    """
    올리브영 GNB에서 모든 서브카테고리 URL 수집.
    반환: list of { main_category, sub_category, url }
    """
    playwright, browser, page = create_browser(headless=False)
    categories = []

    try:
        logger.info("올리브영 접속 중...")
        page.goto(MAIN_URL, wait_until="networkidle", timeout=30000)
        random_delay(2, 3)

        # 페이지의 모든 <a> href 수집 (DOM에 있는 모든 것, 숨겨진 것 포함)
        all_hrefs = page.evaluate("""
            () => {
                const result = [];
                document.querySelectorAll('a').forEach(a => {
                    const href = a.getAttribute('href') || '';
                    const text = a.textContent.trim().replace(/\\s+/g, ' ');
                    if (href && text) result.push({ href, text });
                });
                return result;
            }
        """)
        logger.info(f"전체 링크 수: {len(all_hrefs)}개")

        # moveCategory 링크 파싱
        found_pairs = set()
        target_set = {
            (mc, sc)
            for mc, subs in TARGET_CATEGORIES.items()
            for sc in subs
        }

        for item in all_hrefs:
            href = item["href"]
            parsed = _parse_move_category_href(href)
            if not parsed:
                continue
            code, main_cat, sub_cat = parsed

            # 타겟 카테고리와 매칭
            if (main_cat, sub_cat) in target_set and (main_cat, sub_cat) not in found_pairs:
                url = _build_category_url(code)
                categories.append({
                    "main_category": main_cat,
                    "sub_category": sub_cat,
                    "url": url,
                    "category_code": code,
                })
                found_pairs.add((main_cat, sub_cat))
                logger.info(f"  [OK] {main_cat} > {sub_cat} (code={code})")

        # 결과 요약
        total = len(target_set)
        logger.info(f"\n--- 수집 결과 ---")
        logger.info(f"수집 완료: {len(found_pairs)} / {total}")

        missing = [
            f"{mc} > {sc}"
            for mc, sc in sorted(target_set - found_pairs)
        ]
        if missing:
            logger.warning(f"미수집 ({len(missing)}개):")
            for m in missing:
                logger.warning(f"  ✗ {m}")

            # 디버그: 실제 링크 텍스트에서 유사 항목 찾기
            for mc, sc in sorted(target_set - found_pairs):
                logger.debug(f"  찾는 중: main='{mc}', sub='{sc}'")
                for item in all_hrefs:
                    if item["text"] == sc:
                        logger.debug(f"    텍스트 일치 링크: {item['href'][:100]}")

    except Exception as e:
        logger.error(f"카테고리 수집 오류: {e}", exc_info=True)
        raise
    finally:
        browser.close()
        playwright.stop()

    return categories


if __name__ == "__main__":
    results = collect_categories()

    print(f"\n총 {len(results)}개 카테고리 URL 수집 완료")
    print("-" * 70)
    for r in results:
        print(f"  {r['main_category']:15s} > {r['sub_category']:20s}  {r['url']}")

    if results:
        out_path = "data/output/categories.csv"
        save_to_csv(results, out_path)
        print(f"\n저장 완료: {out_path}")
