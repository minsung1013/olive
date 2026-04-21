"""
2단계: 카테고리별 제품 링크 수집

페이지: getMCategoryList.do?dispCatNo={code}
발견된 DOM 구조:
- 제품 컨테이너: ul.cate_prd_list (4개씩 한 행)
- 제품 링크: a[href*="getGoodsDetail"] (이미지 + 이름 = 2개/제품, 중복)
- 페이지당 24개
- 페이지네이션: .pageing 내 a[data-page-no] 속성
- 페이지 URL: pageIdx={n} 파라미터 추가
"""

import logging
import os
import re
import sys
from urllib.parse import urlparse, parse_qs, urlencode, urlunparse

sys.path.insert(
    0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
)

from src.utils.browser import create_browser
from src.utils.delay import random_delay
from src.utils.csv_handler import save_to_csv

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s"
)
logger = logging.getLogger(__name__)

BASE_URL = "https://www.oliveyoung.co.kr"
PAGE_SIZE = 48  # 요청당 상품 개수(기본 24 → 48로 증가)


def collect_product_links(categories: list) -> list:
    """
    카테고리 목록에서 제품 URL 수집.
    categories: list of { main_category, sub_category, url }
    반환: list of { main_category, sub_category, product_url }
    """
    playwright, browser, page = create_browser(headless=False)
    product_links = []

    try:
        for cat in categories:
            cat_url = cat["url"]
            main_cat = cat["main_category"]
            sub_cat = cat["sub_category"]
            logger.info(f"\n[{main_cat} > {sub_cat}]")

            links = _collect_from_category(page, cat_url, main_cat, sub_cat)
            product_links.extend(links)
            logger.info(f"  → {len(links)}개 제품 링크")
            random_delay(2, 4)

    finally:
        browser.close()
        playwright.stop()

    return product_links


def _clean_url(href: str) -> str:
    """트래킹 파라미터 제거, goodsNo만 남긴 깨끗한 URL 반환."""
    try:
        parsed = urlparse(href)
        qs = parse_qs(parsed.query)
        goods_no = qs.get("goodsNo", [None])[0]
        if not goods_no:
            return href
        clean_query = urlencode({"goodsNo": goods_no})
        return urlunparse(parsed._replace(query=clean_query))
    except Exception:
        return href


def _get_goods_no(href: str) -> str:
    m = re.search(r"goodsNo=([A-Za-z0-9]+)", href)
    return m.group(1) if m else ""


def _collect_from_category(page, url: str, main_cat: str, sub_cat: str) -> list:
    """한 카테고리의 모든 페이지에서 제품 링크 수집"""
    links = []
    seen_goods = set()
    page_no = 1

    while True:
        page_url = _build_page_url(url, page_no)
        logger.info(f"  페이지 {page_no}: {page_url[-80:]}")

        try:
            page.goto(page_url, wait_until="load", timeout=30000)
            random_delay(1.5, 3)
            page.wait_for_selector("ul.cate_prd_list", timeout=10000)
        except Exception as e:
            logger.warning(f"  페이지 로드 실패: {e}")
            break

        page_links = _get_product_links(page, seen_goods)

        if not page_links:
            logger.info(f"  페이지 {page_no}: 새 제품 없음 → 종료")
            break

        for href in page_links:
            goods_no = _get_goods_no(href)
            if goods_no and goods_no not in seen_goods:
                seen_goods.add(goods_no)
                links.append(
                    {
                        "main_category": main_cat,
                        "sub_category": sub_cat,
                        "product_url": _clean_url(href),
                    }
                )

        logger.info(
            f"  페이지 {page_no}: {len(page_links)}개 신규 (누적 {len(links)}개)"
        )

        has_next = _has_next_page(page, page_no)
        if not has_next:
            logger.info(f"  마지막 페이지 ({page_no})")
            break

        page_no += 1
        random_delay(1.5, 3)

    return links


def _build_page_url(base_url: str, page_no: int) -> str:
    """pageIdx와 rowsPerPage(48) 파라미터 적용"""
    parsed = urlparse(base_url)
    qs = parse_qs(parsed.query, keep_blank_values=True)
    qs["pageIdx"] = [str(page_no)]
    qs["rowsPerPage"] = [str(PAGE_SIZE)]
    new_query = urlencode({k: v[0] for k, v in qs.items()})
    return urlunparse(parsed._replace(query=new_query))


def _get_product_links(page, seen_goods: set) -> list:
    """현재 페이지의 새로운 제품 링크 추출 (중복 제거)"""
    hrefs = page.evaluate("""
        () => {
            const seen = new Set();
            const result = [];
            document.querySelectorAll('ul.cate_prd_list a[href*="getGoodsDetail"]').forEach(a => {
                const href = a.href;
                const m = href.match(/goodsNo=([A-Za-z0-9]+)/);
                if (m && !seen.has(m[1])) {
                    seen.add(m[1]);
                    result.push(href);
                }
            });
            if (result.length === 0) {
                document.querySelectorAll('.prd_info a[href*="getGoodsDetail"]').forEach(a => {
                    const href = a.href;
                    const m = href.match(/goodsNo=([A-Za-z0-9]+)/);
                    if (m && !seen.has(m[1])) {
                        seen.add(m[1]);
                        result.push(href);
                    }
                });
            }
            return result;
        }
    """)
    return [h for h in hrefs if _get_goods_no(h) not in seen_goods]


def _has_next_page(page, current_page: int) -> bool:
    """다음 페이지 버튼/링크 존재 여부
    getMCategoryList.do: .pageing a[data-page-no] 속성 방식 사용
    """
    try:
        next_page = current_page + 1
        result = page.evaluate(
            """
            (np) => {
                // 1. data-page-no 방식 (getMCategoryList.do)
                if (document.querySelector('.pageing a[data-page-no="' + np + '"]')) return true;
                // 2. next 클래스 버튼 (enabled)
                if (document.querySelector('.pageing a.next:not(.disabled)')) return true;
                // 3. 페이지 번호 텍스트 링크
                for (const a of document.querySelectorAll('.pageing a, .pagination a')) {
                    if (a.textContent.trim() === String(np)) return true;
                }
                return false;
            }
        """,
            next_page,
        )
        return bool(result)
    except Exception:
        return False


if __name__ == "__main__":
    import pandas as pd

    cat_file = "data/output/categories.csv"
    if not os.path.exists(cat_file):
        print(f"{cat_file} 없음. 먼저 1단계(category.py)를 실행하세요.")
        sys.exit(1)

    categories = pd.read_csv(cat_file, encoding="utf-8-sig").to_dict("records")
    print(f"{len(categories)}개 카테고리 로드")

    test_cats = categories[:3]
    print(f"테스트: {len(test_cats)}개 카테고리")

    results = collect_product_links(test_cats)
    print(f"\n총 {len(results)}개 제품 링크 수집")

    save_to_csv(results, "data/output/product_links.csv")
    print("data/output/product_links.csv 저장 완료")
