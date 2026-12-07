"""종목코드·종목명 읽기 시험 (title_test.bat): 그림을 끌어다 놓으면 글자 인식 시도를 전부 보여 줍니다."""
import sys
from pathlib import Path

from PIL import Image

import panels
import price_ocr as P
import screenshot_crop

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
P.TRACE_ON = True
for f in sys.argv[1:]:
    img, _ = screenshot_crop.crop_chart(Image.open(f))
    boxes = panels.split_panels(img)
    P.TRACE.clear()
    print(f"\n■ {Path(f).name}  그림 {img.size}, 1번 패널 {boxes[0]}")
    print("  도구 줄 위치:", P._tool_rows(img, boxes[0].top))
    r = P.read_title(img, boxes, {})
    print("  결과:", r, " 입력칸:", P.LAST_TITLE.get("fields_text"))
    print("  못 쓰는 언어:", P._BAD_LANGS or "없음")
    if r.get("code"):
        print("  코드로 이름 찾기:", repr(P.name_by_code(r["code"])))
    if r.get("name"):
        print("  이름으로 종목 찾기:", P.code_by_name(r["name"]))
    print("\n".join(P.TRACE))
