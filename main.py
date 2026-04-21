"""
올리브영 전체 크롤러 메인 실행 파일

제품별 처리 순서:
  이미지 다운로드 → OCR → 이미지 삭제
→ 이미지가 쌓이지 않아 디스크 사용량 최소화

중단/재시작 지원:
  oliveyoung_products.csv가 있으면 이미 처리된 URL은 건너뜀
"""

import csv
import json
import logging
import os
import subprocess
import sys
import tempfile

from src.crawler.category import collect_categories
from src.crawler.product_list import collect_product_links
from src.crawler.product_detail import crawl_product_detail
from src.utils.browser import create_browser
from src.utils.csv_handler import save_to_csv
from src.utils.delay import random_delay

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)

OUTPUT_DIR = "data/output"
FINAL_CSV = f"{OUTPUT_DIR}/oliveyoung_products.csv"
SAVE_EVERY = 50  # 제품 N개마다 중간 저장

os.makedirs(OUTPUT_DIR, exist_ok=True)

FINAL_FIELDS = [
    "main_category",
    "sub_category",
    "product_name",
    "brand",
    "price",
    "volume",
    "manufacturer_distributor",
    "country_of_origin",
    "ingredients",
    "functionality_approval",
    "product_url",
    "ocr_text",
]


def run_ocr(image_paths: list) -> dict:
    """pororo 환경에서 OCR 실행 (임시 파일 방식). { path: [text...] } 반환."""
    if not image_paths:
        return {}
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False, encoding="utf-8"
        ) as tmp:
            json.dump(image_paths, tmp, ensure_ascii=False)
            tmp_path = tmp.name

        result = subprocess.run(
            [
                "conda",
                "run",
                "-n",
                "pororo",
                "python",
                "src/ocr/ocr_worker.py",
                tmp_path,
            ],
            capture_output=True,
            timeout=300,
        )
        if result.returncode == 0:
            return json.loads(result.stdout.decode("utf-8"))
        else:
            logger.warning(
                f"OCR 오류: {result.stderr.decode('utf-8', errors='replace')[:200]}"
            )
            return {}
    except Exception as e:
        logger.error(f"OCR 실행 실패: {e}")
        return {}
    finally:
        if tmp_path:
            try:
                os.unlink(tmp_path)
            except Exception:
                pass


def delete_images(image_paths: list):
    """OCR 완료 후 이미지 파일 삭제."""
    for path in image_paths:
        try:
            if os.path.exists(path):
                os.remove(path)
        except Exception as e:
            logger.debug(f"이미지 삭제 실패 {path}: {e}")


def load_done_urls() -> set:
    """이미 처리된 URL 집합 반환 (재시작 지원)."""
    if not os.path.exists(FINAL_CSV):
        return set()
    done = set()
    try:
        with open(FINAL_CSV, encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                url = row.get("product_url", "").strip()
                if url:
                    done.add(url)
        logger.info(f"이미 처리된 제품 {len(done)}개 발견 → 건너뜀")
    except Exception:
        pass
    return done


def append_to_csv(row: dict):
    """FINAL_CSV에 행 추가 (파일 없으면 헤더 포함 생성)."""
    file_exists = os.path.exists(FINAL_CSV)
    with open(FINAL_CSV, "a", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FINAL_FIELDS, extrasaction="ignore", quoting=csv.QUOTE_ALL)
        if not file_exists:
            writer.writeheader()
        writer.writerow(row)


def crawl_with_ocr(product_links: list):
    """제품별 크롤링 → OCR → 이미지 삭제 파이프라인."""
    done_urls = load_done_urls()
    todo = [p for p in product_links if p["product_url"] not in done_urls]
    logger.info(f"처리할 제품: {len(todo)}개 (전체 {len(product_links)}개 중)")

    if not todo:
        logger.info("모두 처리 완료.")
        return

    playwright, browser, page = create_browser(headless=False)
    processed = 0

    try:
        for i, item in enumerate(todo):
            url = item["product_url"]
            logger.info(f"[{i + 1}/{len(todo)}] {url}")

            # 3단계: 상세 크롤링 + 이미지 다운로드
            detail = crawl_product_detail(url, page)
            detail["main_category"] = item.get("main_category", "")
            detail["sub_category"] = item.get("sub_category", "")

            # 4단계: OCR
            image_paths = [p for p in detail.get("image_paths", "").split("|") if p]
            ocr_result = run_ocr(image_paths)

            texts = []
            for path in image_paths:
                t = ocr_result.get(path, [])
                if isinstance(t, list):
                    texts.extend(str(x) for x in t)
                elif isinstance(t, str) and t:
                    texts.append(t)
            detail["ocr_text"] = " ".join(texts).strip()

            # 콘솔로 수집 결과와 OCR 요약을 즉시 출력
            ocr_preview = detail["ocr_text"][:200].replace("\n", " ")
            pct = (i + 1) / len(todo) * 100
            print(f"\n{'=' * 60}", flush=True)
            print(f"[{i + 1}/{len(todo)}]  {pct:.1f}%", flush=True)
            print(f"  제품명 : {detail.get('product_name', '')}", flush=True)
            print(f"  브랜드 : {detail.get('brand', '')}", flush=True)
            print(f"  가격   : {detail.get('price', '')}", flush=True)
            print(f"  이미지 : {len(image_paths)}장", flush=True)
            print(f"  OCR    : {ocr_preview if ocr_preview else '(없음)'}", flush=True)
            print(f"  URL    : {url}", flush=True)
            print(f"{'=' * 60}", flush=True)

            # 이미지 삭제
            delete_images(image_paths)

            # CSV에 즉시 기록
            append_to_csv(detail)
            processed += 1

            if processed % SAVE_EVERY == 0:
                print(f"\n[SAVE] {processed}개 처리 완료 → {FINAL_CSV}", flush=True)

            random_delay(2, 4)

    finally:
        browser.close()
        playwright.stop()
        logger.info(f"\n총 {processed}개 제품 처리 완료")


def main():
    # 1단계: 카테고리 수집 (CSV 있으면 재사용)
    cats_csv = f"{OUTPUT_DIR}/categories.csv"
    if os.path.exists(cats_csv):
        import pandas as pd

        categories = pd.read_csv(cats_csv, encoding="utf-8-sig").to_dict("records")
        logger.info(f"카테고리 CSV 재사용: {len(categories)}개")
    else:
        logger.info("=" * 50)
        logger.info("1단계: 카테고리 URL 수집")
        logger.info("=" * 50)
        categories = collect_categories()
        save_to_csv(categories, cats_csv)
        logger.info(f"카테고리 {len(categories)}개 수집 완료")

    if not categories:
        logger.error("카테고리 수집 실패. 종료.")
        sys.exit(1)

    # 2단계: 제품 링크 수집 (CSV 있으면 재사용)
    links_csv = f"{OUTPUT_DIR}/product_links.csv"
    if os.path.exists(links_csv):
        import pandas as pd

        product_links = pd.read_csv(links_csv, encoding="utf-8-sig").to_dict("records")
        logger.info(f"제품링크 CSV 재사용: {len(product_links)}개")
    else:
        logger.info("=" * 50)
        logger.info("2단계: 제품 링크 수집")
        logger.info("=" * 50)
        product_links = collect_product_links(categories)
        save_to_csv(product_links, links_csv)
        logger.info(f"제품 링크 {len(product_links)}개 수집 완료")

    if not product_links:
        logger.error("제품 링크 수집 실패. 종료.")
        sys.exit(1)

    # 3+4+5단계: 제품별 크롤링 → OCR → 이미지 삭제 → CSV 저장
    logger.info("=" * 50)
    logger.info("3+4단계: 제품별 상세 크롤링 + OCR (이미지 즉시 삭제)")
    logger.info("=" * 50)
    crawl_with_ocr(product_links)

    logger.info(f"\n최종 CSV: {FINAL_CSV}")


if __name__ == "__main__":
    main()
