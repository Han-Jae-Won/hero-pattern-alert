"""처음 한 번 실행하는 위치 설정 + 테스트 캡처.

1) 영웅문 [0600] 키움종합차트 창을 찾는다.
2) 5초 안에 마우스를 '종목코드 입력칸'(예: 006920 이 적힌 칸) 위에 올려두면
   그 위치를 config.yaml 의 code_box_offset 에 저장한다.
3) 현재 화면을 캡처해 패널 분리 결과를 captures/calibrate_panels.png 로 보여준다.
"""
import re
import sys
import time
from pathlib import Path

import yaml

import panels

BASE = Path(__file__).resolve().parent
CFG = BASE / "config.yaml"


def main():
    import win

    from capture import ensure_config
    ensure_config(CFG)
    cfg = yaml.safe_load(CFG.read_text(encoding="utf-8"))
    hwnd = win.find_chart_window(cfg["window_keyword"])
    if not hwnd:
        print(f"차트 창을 못 찾았습니다. 영웅문에서 [0600] 키움종합차트를 열어 두세요.")
        return 1
    print("찾은 창:", win.window_title(hwnd))
    print("창 위치:", win.window_rect(hwnd))
    win.bring_to_front(hwnd)
    if cfg.get("chart_maximize", True):
        win.maximize(hwnd)      # 실제 돌 때와 같은 전체창 상태에서 위치를 잰다
        print("차트 창을 전체창으로 바꿨습니다:", win.window_rect(hwnd))

    print("\n5초 안에 마우스를 차트의 '종목코드 입력칸' 위에 올려두세요 (클릭하지 마세요).")
    for i in range(5, 0, -1):
        print(f"  {i}...", flush=True)
        time.sleep(1)
    mx, my = win.mouse_pos()
    l, t, r, b = win.window_rect(hwnd)
    off = [mx - l, my - t]
    if not (0 <= off[0] <= r - l and 0 <= off[1] <= b - t):
        print("마우스가 차트 창 밖에 있습니다. 다시 실행해 주세요.")
        return 1
    text = CFG.read_text(encoding="utf-8")
    text = re.sub(r"^code_box_offset:.*$", f"code_box_offset: [{off[0]}, {off[1]}]",
                  text, flags=re.M)
    CFG.write_text(text, encoding="utf-8")
    print("저장했습니다: code_box_offset =", off)

    out = BASE / cfg.get("output_dir", "captures")
    out.mkdir(parents=True, exist_ok=True)
    img = win.capture_screen(hwnd)
    img.save(out / "calibrate_full.png")
    boxes = panels.split_panels(img)
    print(f"\n패널 {len(boxes)}개 찾음:")
    for i, bx in enumerate(boxes, 1):
        print(f"  panel {i}: {bx}")
    panels.draw_debug(img, boxes).save(out / "calibrate_panels.png")
    print(f"확인 이미지: {out / 'calibrate_panels.png'}")
    if len(boxes) < 3:
        print("※ 패널이 3개 미만입니다. 확인 이미지를 보내 주시면 조정하겠습니다.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
