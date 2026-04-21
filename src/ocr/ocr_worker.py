"""
OCR 워커 - pororo conda 환경(Python 3.6)에서 실행됨.
argv[1]: 이미지 경로 목록이 담긴 임시 JSON 파일 경로
stdout: JSON 객체 { path: ocr_text }

WebP 등 imageio가 지원하지 않는 포맷은 PIL로 임시 JPEG 변환 후 처리.
"""

import sys
import json
import os
import tempfile

try:
    from pororo import Pororo
    ocr = Pororo(task="ocr", lang="ko")
except ImportError:
    print(json.dumps({"error": "pororo not available"}, ensure_ascii=False))
    sys.exit(1)

if len(sys.argv) < 2:
    print(json.dumps({"error": "usage: ocr_worker.py <json_file>"}, ensure_ascii=False))
    sys.exit(1)

with open(sys.argv[1], "r", encoding="utf-8") as f:
    image_paths = json.load(f)


def _ensure_readable(path):
    """imageio가 읽을 수 없는 포맷(WebP 등)을 PIL로 임시 JPEG로 변환."""
    # 파일 헤더 확인
    with open(path, "rb") as fp:
        header = fp.read(12)
    is_webp = header[:4] == b"RIFF" and header[8:12] == b"WEBP"
    is_png_sig = header[:8] == b"\x89PNG\r\n\x1a\n"
    is_jpeg = header[:2] == b"\xff\xd8"

    # PNG 서명이 없는데 .png 확장자이거나, WebP인 경우 변환
    ext = os.path.splitext(path)[1].lower()
    needs_convert = is_webp or (ext == ".png" and not is_png_sig)

    if not needs_convert:
        return path, None  # (읽을 경로, 삭제할 임시 파일)

    try:
        from PIL import Image
        img = Image.open(path).convert("RGB")
        tmp = tempfile.NamedTemporaryFile(suffix=".jpg", delete=False)
        tmp.close()
        img.save(tmp.name, "JPEG", quality=95)
        return tmp.name, tmp.name
    except Exception:
        return path, None  # 변환 실패 시 원본 경로로 시도


results = {}

for path in image_paths:
    tmp_file = None
    try:
        read_path, tmp_file = _ensure_readable(path)
        results[path] = ocr(read_path)
    except Exception as e:
        results[path] = {"error": str(e)}
    finally:
        if tmp_file and os.path.exists(tmp_file):
            try:
                os.unlink(tmp_file)
            except Exception:
                pass

# ensure_ascii=True: 한글을 \uXXXX 이스케이프 → 인코딩 무관하게 안전
print(json.dumps(results, ensure_ascii=True))
