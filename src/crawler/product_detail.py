"""
3단계: 제품 상세페이지 크롤링

실제 DOM 구조 (React/Next.js 앱):
- 제품명: h3[class*="GoodsDetailInfo_title"]
- 브랜드: [class*="btn-brand"]
- 가격: [class*="price-area"] 내부 파싱
- 더보기: [class*="controller"] (텍스트: '상품설명 더보기')
- 상세이미지: [class*="detail"] img, [class*="Detail"] img
- 아코디언: button[class*="Accordion"] (텍스트: '상품정보 제공고시')
- 성분표: [class*="Accordion"] table tr (th/td)
"""

import logging
import os
import re
import sys
import time
from urllib.parse import urljoin

import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from src.utils.browser import create_browser
from src.utils.delay import random_delay
from src.utils.csv_handler import save_to_csv

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

IMAGE_DIR = "data/images"
os.makedirs(IMAGE_DIR, exist_ok=True)


def crawl_product_detail(product_url: str, page, max_retries: int = 2) -> dict:
    """단일 제품 상세 페이지 크롤링. 실패 시 max_retries 횟수 재시도."""
    result = {
        "product_name": "",
        "brand": "",
        "price": "",
        "volume": "",
        "manufacturer_distributor": "",
        "country_of_origin": "",
        "ingredients": "",
        "functionality_approval": "",
        "product_url": product_url,
        "image_paths": "",
    }

    for attempt in range(max_retries + 1):
        try:
            page.goto(product_url, wait_until="load", timeout=30000)
            random_delay(1.5, 3)

            # 페이지 로드 확인 - 제품명 셀렉터가 존재해야 함
            page.wait_for_selector(
                "h3[class*='GoodsDetailInfo_title'], .prd_name",
                timeout=10000
            )
            break  # 성공 시 루프 탈출
        except Exception as e:
            if attempt < max_retries:
                logger.warning(f"  페이지 로드 재시도 ({attempt+1}/{max_retries}): {e}")
                random_delay(3, 5)
            else:
                logger.error(f"상세 크롤링 실패 [{product_url}]: {e}")
                return result

    try:
        random_delay(0.5, 1)

        # 1. 기본 정보
        result["product_name"] = _get_text(page, [
            "h3[class*='GoodsDetailInfo_title']",
            "h1[class*='title']",
            "p.prd_name", ".prd_name",
        ])
        result["brand"] = _get_text(page, [
            "a[class*='btn-brand']",
            "[class*='TopUtils_btn-brand']",
            ".brand", ".prd_brand",
        ])
        result["price"] = _parse_price(page)
        result["volume"] = _get_text(page, [
            "[class*='GoodsDetailInfo_volume']",
            "[class*='prd_volume']", "[class*='capacity']",
        ])

        # 2. 상품설명 더보기 클릭 → 상세이미지 수집
        image_paths = _collect_detail_images(page, product_url)
        result["image_paths"] = "|".join(image_paths)

        # 3. 상품정보 제공고시 클릭 → 테이블 파싱
        notice_data = _parse_product_notice(page)
        result.update(notice_data)

        # 볼륨이 비어있으면 notice 테이블에서 보완
        if not result["volume"] and notice_data.get("_volume_from_notice"):
            result["volume"] = notice_data["_volume_from_notice"]
        result.pop("_volume_from_notice", None)

    except Exception as e:
        logger.error(f"상세 크롤링 오류 [{product_url}]: {e}")

    return result


def _get_text(page, selectors: list) -> str:
    for sel in selectors:
        try:
            el = page.query_selector(sel)
            if el:
                text = el.text_content().strip()
                if text:
                    return text
        except Exception:
            continue
    return ""


def _parse_price(page) -> str:
    """가격 파싱. '36,900원37%22,900원' → '22,900원' (할인가 우선)"""
    price_text = _get_text(page, [
        "[class*='GoodsDetailInfo_price-area']",
        "[class*='price-area']",
        "[class*='prd_price']",
        ".price", ".tx_cur",
    ])
    if not price_text:
        return ""

    # 숫자+원 패턴 모두 추출
    prices = re.findall(r"[\d,]+원", price_text)
    if len(prices) >= 2:
        # 할인가는 마지막이나 더 낮은 금액
        amounts = [(int(p.replace(",", "").replace("원", "")), p) for p in prices]
        amounts.sort(key=lambda x: x[0])
        return amounts[0][1]  # 가장 낮은 금액 = 최종가
    elif prices:
        return prices[0]
    return price_text.strip()[:50]


def _click_more_button(page) -> bool:
    """'상품설명 더보기' 버튼을 찾아 클릭. 성공 여부 반환."""
    selectors = [
        "[class*='controller']",
        "[class*='btn-more']",
        "[class*='more-view']",
        "button[class*='more']",
    ]
    for sel in selectors:
        try:
            els = page.query_selector_all(sel)
            for el in els:
                text = el.text_content() or ""
                if "더보기" in text:
                    el.scroll_into_view_if_needed()
                    el.click()
                    # 콘텐츠 컨테이너 등장 대기 (최대 3초, 실패해도 계속)
                    try:
                        page.wait_for_selector(
                            "#tempHtml2, #speedycat_container_root, iframe[src*='goods']",
                            timeout=3000,
                        )
                    except Exception:
                        page.wait_for_timeout(2000)
                    return True
        except Exception:
            continue
    return False


def _extract_images_from_frame(ctx) -> list:
    """page 또는 frame에서 상품 상세 이미지 URL 수집. 우선순위 셀렉터 순서대로 시도."""
    return ctx.evaluate("""
        () => {
            const seen = new Set();
            const result = [];

            // 우선순위 셀렉터 목록 (광고 제외, 상세설명 영역 한정)
            // 케이스1: speedycat 방식 (#tempHtml2 > .speedycat-container > img)
            // 케이스2: amc.apglobal.com 방식 (.iPrdViewimg > img 직접 자식)
            const candidates = [
                '#tempHtml2 .speedycat-container img',
                '#tempHtml2 img',
                '#speedycat_container_root img',
                '.iPrdViewimg img',
            ];

            for (const sel of candidates) {
                const imgs = document.querySelectorAll(sel);
                if (imgs.length === 0) continue;
                imgs.forEach(img => {
                    const src = img.getAttribute('src')
                        || img.getAttribute('data-src')
                        || img.getAttribute('data-original')
                        || '';
                    if (!src || src.startsWith('data:')) return;
                    if (seen.has(src)) return;
                    seen.add(src);
                    result.push(src);
                });
                if (result.length > 0) break;  // 첫 번째 히트에서 중단
            }
            return result;
        }
    """)


def _collect_detail_images(page, product_url: str) -> list:
    """'상품설명 더보기' 클릭 후 상세 이미지 다운로드."""
    _click_more_button(page)

    # 단계적 스크롤 - lazy-load 이미지가 viewport에 들어올 수 있도록 천천히
    scroll_step = 500
    current_pos = 0
    total_height = page.evaluate("document.body.scrollHeight")

    while current_pos < total_height:
        current_pos += scroll_step
        page.evaluate(f"window.scrollTo(0, {current_pos})")
        page.wait_for_timeout(300)
        # 새 콘텐츠 로드로 높이가 늘어날 수 있으므로 매번 갱신
        total_height = page.evaluate("document.body.scrollHeight")

    # 맨 아래 도달 후 잠시 대기 (마지막 이미지 로드 완료 여유)
    page.wait_for_timeout(800)

    # 1차: 메인 document에서 수집
    img_urls = _extract_images_from_frame(page)

    # 2차: iframe 내부 탐색 (상품설명이 iframe으로 로드된 경우)
    if not img_urls:
        for frame in page.frames:
            if frame == page.main_frame:
                continue
            frame_url = frame.url or ""
            # about:blank, chrome-extension 등 무관한 frame 제외
            if not frame_url.startswith("http"):
                continue
            try:
                frame_imgs = _extract_images_from_frame(frame)
                if frame_imgs:
                    img_urls = frame_imgs
                    logger.debug(f"  iframe에서 이미지 {len(img_urls)}개 수집: {frame_url}")
                    break
            except Exception:
                continue

    if not img_urls:
        logger.warning(f"  상세 이미지 없음: {product_url}")
        return []

    # 이미지 다운로드
    image_paths = []
    goods_m = re.search(r"goodsNo=([A-Za-z0-9]+)", product_url)
    goods_id = goods_m.group(1) if goods_m else str(int(time.time()))

    for idx, img_url in enumerate(img_urls):
        if not img_url.startswith("http"):
            img_url = urljoin(product_url, img_url)
        ext = _get_ext(img_url)
        local_path = IMAGE_DIR + "/" + f"{goods_id}_{idx:03d}{ext}"
        saved = _download_image(img_url, local_path)
        if saved:
            image_paths.append(saved)

    logger.info(f"  이미지 {len(image_paths)}/{len(img_urls)}개 저장")
    return image_paths


def _get_ext(url: str) -> str:
    url_clean = url.split("?")[0]
    for ext in [".gif", ".jpg", ".jpeg", ".png", ".webp"]:
        if url_clean.lower().endswith(ext):
            return ext
    return ".jpg"


_CONTENT_TYPE_EXT = {
    "image/webp": ".webp",
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/png": ".png",
    "image/gif": ".gif",
}


def _download_image(url: str, path: str) -> str:
    """이미지 다운로드. Content-Type 기반으로 실제 확장자 결정. 저장된 경로 반환 (실패 시 빈 문자열)."""
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        ),
        "Referer": "https://www.oliveyoung.co.kr/",
    }
    try:
        resp = requests.get(url, headers=headers, timeout=15)
        if resp.status_code == 200:
            ct = resp.headers.get("Content-Type", "").split(";")[0].strip().lower()
            real_ext = _CONTENT_TYPE_EXT.get(ct, "")
            if real_ext:
                # 경로의 확장자를 실제 Content-Type 기반으로 교체
                base = os.path.splitext(path)[0]
                path = base + real_ext
            with open(path, "wb") as f:
                f.write(resp.content)
            return path
    except Exception as e:  
        logger.debug(f"이미지 다운로드 실패 {url}: {e}")
    return ""


def _parse_product_notice(page) -> dict:
    """'상품정보 제공고시' 아코디언 클릭 후 테이블 파싱."""
    result = {
        "manufacturer_distributor": "",
        "country_of_origin": "",
        "ingredients": "",
        "functionality_approval": "",
        "_volume_from_notice": "",
    }

    # 아코디언 버튼 찾아서 클릭
    try:
        # '상품정보 제공고시' 텍스트가 있는 아코디언 버튼 찾기
        btns = page.query_selector_all("button[class*='Accordion'], button[class*='accordion'], [class*='accordion-btn']")
        clicked = False
        for btn in btns:
            text = btn.text_content() or ""
            if "제공고시" in text:
                btn.click()
                page.wait_for_timeout(1000)
                clicked = True
                break

        if not clicked:
            # 탭 클릭 방식 시도
            try:
                page.click("text=상품 상세 정보", timeout=3000)
                page.wait_for_timeout(1000)
            except Exception:
                pass
    except Exception as e:
        logger.debug(f"아코디언 클릭 오류: {e}")

    # 테이블 파싱 - Accordion 컨테이너 안의 table
    field_map = [
        (["화장품제조업자", "화장품책임판매업자", "맞춤형화장품판매업자"], "manufacturer_distributor"),
        (["제조국"], "country_of_origin"),
        (["기재해야 하는 모든 성분", "모든 성분", "전성분"], "ingredients"),
        (["기능성 화장품", "심사필"], "functionality_approval"),
        (["내용물의 용량", "용량 또는 중량", "중량"], "_volume_from_notice"),
    ]

    # 이미 파싱된 쌍 추적 (중복 방지)
    seen_pairs = set()

    table_rows = page.evaluate("""
        () => {
            const result = [];
            // Accordion 컨테이너 내 모든 table tr
            const containers = document.querySelectorAll('[class*="Accordion"], [class*="accordion"]');
            const processed = new Set();

            for (const cont of containers) {
                const rows = cont.querySelectorAll('table tr');
                rows.forEach(tr => {
                    const cells = tr.querySelectorAll('th, td');
                    if (cells.length < 2) return;
                    const key = cells[0].textContent.trim();
                    const val = cells[1].textContent.trim();
                    const pair = key + '|' + val.slice(0, 50);
                    if (!processed.has(pair)) {
                        processed.add(pair);
                        result.push({ key, val });
                    }
                });
            }
            return result;
        }
    """)

    for row in table_rows:
        key = row["key"]
        val = row["val"]
        pair = (key, val[:30])
        if pair in seen_pairs:
            continue
        seen_pairs.add(pair)

        for keywords, field in field_map:
            if any(kw in key for kw in keywords):
                if not result[field]:
                    result[field] = val
                else:
                    result[field] += " | " + val
                break

    return result


def crawl_all_products(product_links: list) -> list:
    """전체 제품 목록 크롤링."""
    playwright, browser, page = create_browser(headless=False)
    results = []

    try:
        for i, item in enumerate(product_links):
            url = item["product_url"]
            logger.info(f"[{i+1}/{len(product_links)}] {url}")

            detail = crawl_product_detail(url, page)
            detail["main_category"] = item.get("main_category", "")
            detail["sub_category"] = item.get("sub_category", "")
            results.append(detail)
            random_delay(2, 4)

    finally:
        browser.close()
        playwright.stop()

    return results


if __name__ == "__main__":
    import pandas as pd

    links_file = "data/output/product_links.csv"
    if not os.path.exists(links_file):
        print(f"{links_file} 없음. 먼저 2단계(product_list.py)를 실행하세요.")
        sys.exit(1)

    df = pd.read_csv(links_file, encoding="utf-8-sig")
    product_links = df.to_dict("records")
    print(f"{len(product_links)}개 제품 링크 로드")

    # 테스트: 처음 3개만
    test_links = product_links[:3]
    print(f"테스트: {len(test_links)}개 제품")

    results = crawl_all_products(test_links)

    print(f"\n총 {len(results)}개 제품 크롤링 완료")
    print("-" * 60)
    for r in results:
        print(f"\n  제품명: {r['product_name']}")
        print(f"  브랜드: {r['brand']}")
        print(f"  가격: {r['price']}")
        print(f"  용량: {r['volume']}")
        print(f"  제조국: {r['country_of_origin']}")
        print(f"  성분(앞 50자): {r['ingredients'][:50]}")
        print(f"  이미지: {len(r['image_paths'].split('|'))}개")

    save_to_csv(results, "data/output/products_test.csv")
    print("\ndata/output/products_test.csv 저장 완료")
