# 올리브영 전체 상품 크롤러 스펙 문서

## 프로젝트 개요

올리브영 웹사이트의 전체 카테고리에서 모든 화장품 제품 정보를 수집하고, 상세페이지 이미지에서 OCR로 텍스트를 추출하는 크롤러.

---

## 기술 스택

| 구분 | 기술 | 비고 |
|------|------|------|
| 언어 | Python 3.10+ | 메인 크롤러 |
| 브라우저 자동화 | Playwright (sync API) | |
| 탐지 우회 | playwright-stealth | 캡차 우회 |
| OCR | Pororo | 별도 conda 환경 (Python 3.6) |
| 데이터 저장 | CSV (UTF-8 with BOM) | `utf-8-sig` 인코딩 |

---

## 프로젝트 구조

```
oliveyoung-crawler/
├── src/
│   ├── crawler/
│   │   ├── __init__.py
│   │   ├── category.py          # 카테고리 목록 수집
│   │   ├── product_list.py      # 제품 링크 수집 (페이지네이션)
│   │   └── product_detail.py    # 상세페이지 크롤링
│   ├── ocr/
│   │   └── ocr_worker.py        # OCR 워커 (pororo 환경에서 실행)
│   └── utils/
│       ├── __init__.py
│       ├── browser.py           # Playwright 브라우저 설정 + stealth
│       ├── delay.py             # 랜덤 딜레이
│       └── csv_handler.py       # CSV 저장 (utf-8-sig)
├── data/
│   ├── images/                  # 다운로드된 상세 이미지
│   └── output/                  # 결과 CSV 파일
├── requirements.txt
├── main.py                      # 메인 실행 파일
└── SPEC.md                      # 이 문서
```

---

## 수집 필드

| 필드명 | 설명 | 소스 |
|--------|------|------|
| `product_name` | 제품명 | HTML |
| `brand` | 브랜드 | HTML |
| `price` | 가격 | HTML |
| `volume` | 용량 | HTML |
| `manufacturer_distributor` | 화장품제조업자, 화장품책임판매업자 및 맞춤형화장품판매업자 | HTML 테이블 (상품정보 제공고시) |
| `country_of_origin` | 제조국 | HTML 테이블 (상품정보 제공고시) |
| `ingredients` | 화장품법에 따라 기재해야 하는 모든 성분 | HTML 테이블 (상품정보 제공고시) |
| `functionality_approval` | 기능성 화장품 식품의약품안전처 심사필 여부 | HTML 테이블 (상품정보 제공고시) |
| `product_url` | 제품 상세페이지 링크 | URL |
| `ocr_text` | 상세 이미지에서 추출한 텍스트 | OCR |

---

## 크롤링 작업 순서

### 1단계: 카테고리 목록 수집

- 올리브영 네비게이션 메뉴에서 카테고리 URL 수집
- 수집할 카테고리
    스킨케어
        스킨/토너
        에센스/세럼/앰플
        크림
        로션
        미스트/오일
        스킨케어세트
        스킨케어 디바이스
        
    마스크팩
        시트팩
        패드
        페이셜팩
        코팩
        패치

    클렌징
        클렌징폼/젤
        오일/밤
        워터/밀크
        필링&스크럽
        티슈/패드
        립&아이리무버
        클렌징 디바이스

    선케어
        선크림
        선스틱
        선쿠션
        선스프레이/선패치
        태닝/애프터선

    메이크업
        립메이크업
        베이스메이크업
        아이메이크업

    더모 코스메틱
        스킨케어
        바디케어
        클렌징
        선케어
        마스크팩

    맨즈케어
        스킨케어
        메이크업
        쉐이빙/왁싱
        바디케어
        헤어케어
        프래그런스
        패션/취미
        헬스용품/식품

    헤어케어
        샴푸/린스
        트리트먼트/팩
        두피앰플/토닉
        헤어에센스
        염색약/펌
        헤어기기/브러시
        스타일링

    바디케어
        바디로션/크림
        오일/미스트
        핸드케어
        풋케어
        샤워/입욕
        제모/왁싱
        데오드란트
        베이비

    네일
        일반네일
        젤네일
        네일팁/스티커
        네일케어/리무버

- 결과: 카테고리별 URL 리스트

### 2단계: 카테고리별 제품 링크 수집

- 각 카테고리 페이지 방문
- **페이지네이션 처리** (1페이지 → 2페이지 → ... → 마지막 페이지)
- 각 페이지에서 제품 상세페이지 URL 수집
- 결과: 전체 제품 URL 리스트

### 3단계: 제품 상세페이지 크롤링

각 제품 URL에 대해:

1. **기본 정보 파싱**
   - 제품명, 브랜드, 가격, 용량

2. **"상품설명 더보기" 클릭**
   - 버튼 클릭 후 스크롤을 끝까지 내림
   - 상세 이미지 URL 수집
   - 이미지 다운로드 (`data/images/` 폴더)
   - gif 포맷인 경우 중간 이미지를 다운 받음

3. **"상품정보 제공고시" 클릭**
   - 아코디언 UI 펼치기 (접혀있는 경우)
   - 테이블 파싱하여 데이터 추출:
     - 화장품제조업자, 화장품책임판매업자 및 맞춤형화장품판매업자
     - 제조국
     - 화장품법에 따라 기재해야 하는 모든 성분
     - 기능성 화장품 식품의약품안전처 심사필 여부

4. **제품 URL 저장**

### 4단계: OCR 처리

- 다운로드된 이미지를 OCR 워커에 전달
- **별도 conda 환경(pororo)에서 실행**
- 결과를 메인 크롤러로 반환

### 5단계: 최종 CSV 저장

- 모든 데이터를 CSV로 저장
- 인코딩: `utf-8-sig` (엑셀 한글 호환)

---

## OCR 환경 분리

### 이유

- Pororo는 Python 3.6 이하에서만 작동
- Playwright는 Python 3.10+ 필요
- 따라서 두 환경을 분리하여 subprocess로 통신

### OCR 워커 통신 방식

**stdin/stdout + JSON 방식 사용**

```python
# 메인 크롤러에서 호출
import subprocess
import json

def run_ocr(image_paths: list[str]) -> dict:
    result = subprocess.run(
        ["conda", "run", "-n", "pororo", "python", "src/ocr/ocr_worker.py"],
        input=json.dumps(image_paths),
        capture_output=True,
        text=True
    )
    return json.loads(result.stdout)
```

```python
# src/ocr/ocr_worker.py (pororo 환경에서 실행)
import sys
import json
from pororo import Pororo

ocr = Pororo(task="ocr", lang="ko")

image_paths = json.loads(sys.stdin.read())
results = {}

for path in image_paths:
    try:
        results[path] = ocr(path)
    except Exception as e:
        results[path] = {"error": str(e)}

print(json.dumps(results, ensure_ascii=False))
```

### 기존 환경 정보

- conda 환경 이름: `pororo`
- Python 버전: 3.6
- 설치된 패키지: pororo, pytorch 등등

---

## Playwright 설정

### 탐지 우회 (playwright-stealth)

```python
from playwright.sync_api import sync_playwright
from playwright_stealth import stealth_sync

def create_browser():
    playwright = sync_playwright().start()
    browser = playwright.chromium.launch(
        headless=False,  # 디버깅 시 True로 변경
    )
    context = browser.new_context(
        viewport={"width": 1920, "height": 1080},
        user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    )
    page = context.new_page()
    stealth_sync(page)  # 탐지 우회 적용
    return playwright, browser, page
```

### 주요 액션

| 상황 | Playwright 액션 |
|------|-----------------|
| 페이지 이동 | `page.goto(url)` |
| 클릭 | `page.click(selector)` |
| 스크롤 | `page.evaluate("window.scrollTo(0, document.body.scrollHeight)")` |
| 대기 | `page.wait_for_selector(selector)` 또는 `page.wait_for_timeout(ms)` |
| 텍스트 추출 | `page.locator(selector).text_content()` |
| 속성 추출 | `page.locator(selector).get_attribute("href")` |

---

## 차단 방지

1. **요청 간격**: 각 요청 사이 2~5초 랜덤 딜레이
2. **User-Agent**: 일반 브라우저 UA 사용
3. **headless=False**: 필요시 브라우저 직접 표시
4. **playwright-stealth**: 자동화 탐지 우회

```python
import random
import time

def random_delay(min_sec=2, max_sec=5):
    delay = random.uniform(min_sec, max_sec)
    time.sleep(delay)
```

---

## CSV 저장

```python
import pandas as pd

def save_to_csv(data: list[dict], filepath: str):
    df = pd.DataFrame(data)
    df.to_csv(filepath, encoding="utf-8-sig", index=False)
```

---

## 의존성 (requirements.txt)

```
playwright
playwright-stealth
pandas
requests
```
### 메인 가상환경 만들어서 실행 (Oliveyoung_2026)


### 설치 명령어

```bash
pip install -r requirements.txt
playwright install chromium
```

---

## 실행 방법

```bash
# 메인 크롤러 실행
python main.py

# 또는 단계별 실행
python -m src.crawler.category      # 1단계: 카테고리 수집
python -m src.crawler.product_list  # 2단계: 제품 링크 수집
python -m src.crawler.product_detail # 3단계: 상세 정보 수집
```

---

## 주의사항

1. **"상품설명 더보기" 클릭 필수**: 클릭하지 않으면 상세 이미지가 로드되지 않음
2. **"상품정보 제공고시" 클릭 필수**: 아코디언 UI라 펼쳐야 내용이 DOM에 로드됨
3. **이미지 lazy loading**: 스크롤하면서 viewport에 들어와야 로드됨
4. **OCR 환경**: pororo conda 환경이 미리 설정되어 있어야 함
5. **캡차 대응**: playwright-stealth로 우회, 안 되면 headless=False + 딜레이 증가
