"""처음 한 번 실행하는 위치 설정 + 테스트 캡처.

1) 영웅문 [0600] 키움종합차트 창을 찾는다.
2) 15초 안에 마우스를 '종목코드 입력칸'(예: 006920 이 적힌 칸) 위에 올려두면
   그 위치를 config.yaml 의 code_box_offset 에 저장한다.
3) 현재 화면을 캡처해 패널 분리 결과를 captures/calibrate_panels.png 로 보여준다.

  python calibrate.py screen   영웅문 위쪽 '화면번호 입력칸' 위치 저장 (조건검색·차트 창 자동 열기용)
"""
import dpi  # noqa: F401  멀티 모니터·화면 배율 좌표 (화면 모듈보다 먼저)
import re
import sys
import time
from pathlib import Path

import yaml

import panels

BASE = Path(__file__).resolve().parent
CFG = BASE / "config.yaml"
WAIT = 15   # 마우스를 올려 둘 때까지 기다리는 초


def calibrate_screen_box():
    import win
    from capture import ensure_config
    ensure_config(CFG)
    cfg = yaml.safe_load(CFG.read_text(encoding="utf-8"))
    root = win.find_main_window(cfg, [cfg["window_keyword"], "[0150]"])
    if not root:
        print("영웅문 본창을 못 찾았습니다. 영웅문에 로그인해 두세요.")
        return 1
    print("찾은 영웅문 본창:", win.window_title(root), win.window_rect(root), f"(모니터 {win.monitor_no(root)})")
    auto = win.find_screen_box(root)
    print("자동으로 찾은 입력칸 위치:", auto if auto else "없음")
    win.bring_to_front(root)
    print("\n15초 안에 마우스를 영웅문 맨 위 도구 줄의 '화면번호 입력칸'(0600 같은 번호를 넣는 칸) 위에 올려두세요.")
    for i in range(WAIT, 0, -1):
        print(f"  {i}...", flush=True)
        time.sleep(1)
    mx, my = win.mouse_pos()
    l, t, r, b = win.window_rect(root)
    off = [mx - l, my - t]
    if not (0 <= off[0] <= r - l and 0 <= off[1] <= b - t):
        print("마우스가 영웅문 본창 밖에 있습니다. 다시 실행해 주세요.")
        return 1
    text = CFG.read_text(encoding="utf-8")
    if re.search(r"^\s+box_offset:.*$", text, flags=re.M):
        text = re.sub(r"^(\s+)box_offset:.*$", lambda m: f"{m.group(1)}box_offset: [{off[0]}, {off[1]}]", text,
                      count=1, flags=re.M)
    else:
        text += f"\nscreen_open:\n  auto: true\n  box_offset: [{off[0]}, {off[1]}]\n"
    CFG.write_text(text, encoding="utf-8")
    print("저장했습니다: screen_open.box_offset =", off)
    return 0


def calibrate_period_button():
    import win
    from capture import ensure_config
    ensure_config(CFG)
    cfg = yaml.safe_load(CFG.read_text(encoding="utf-8"))
    hwnd = win.find_chart_window(cfg["window_keyword"])
    if not hwnd:
        print("차트 창을 못 찾았습니다. 영웅문에서 [0600] 차트를 열어 두세요.")
        return 1
    win.bring_to_front(hwnd)
    if cfg.get("chart_maximize", True):
        win.maximize(hwnd)
    print("\n15초 안에 마우스를 차트 맨 위 버튼 줄의 [10] 버튼(분 단위 10) 위에 올려두세요 (클릭하지 마세요).")
    for i in range(WAIT, 0, -1):
        print(f"  {i}...", flush=True)
        time.sleep(1)
    mx, my = win.mouse_pos()
    l, t, r, b = win.window_rect(hwnd)
    off = [mx - l, my - t]
    if not (0 <= off[0] <= r - l and 0 <= off[1] <= b - t):
        print("마우스가 차트 창 밖에 있습니다. 다시 실행해 주세요.")
        return 1
    text = CFG.read_text(encoding="utf-8")
    if re.search(r"^chart_period:\s*$", text, flags=re.M):
        if re.search(r"^\s+button_offset:.*$", text, flags=re.M):
            text = re.sub(r"^(\s+)button_offset:.*$", lambda m: f"{m.group(1)}button_offset: [{off[0]}, {off[1]}]",
                          text, count=1, flags=re.M)
        else:
            text = re.sub(r"^chart_period:\s*$", f"chart_period:\n  button_offset: [{off[0]}, {off[1]}]", text,
                          count=1, flags=re.M)
    else:
        text += f"\nchart_period:\n  auto: true\n  button_offset: [{off[0]}, {off[1]}]\n"
    CFG.write_text(text, encoding="utf-8")
    print("저장했습니다: chart_period.button_offset =", off)
    return 0


def calibrate_condition_spot(key: str, what: str):
    """조건검색 창([0150]) 안의 위치를 condition.<key> 로 저장 (5 = 조건식 이름, 6 = 검색 버튼)."""
    import win
    import condition_list
    from capture import ensure_config
    ensure_config(CFG)
    cfg = yaml.safe_load(CFG.read_text(encoding="utf-8"))
    kw = condition_list.cond_keyword(cfg)
    hwnd = win.find_chart_window(kw)
    if not hwnd:
        hwnd = win.open_screen(cfg, kw)
    if not hwnd:
        print(f"조건검색 창 {kw} 을 못 찾았습니다. 영웅문에서 열어 두세요.")
        return 1
    win.bring_to_front(hwnd)
    print(f"\n15초 안에 마우스를 {kw} 창의 {what} 위에 올려두세요 (클릭하지 마세요).")
    for i in range(WAIT, 0, -1):
        print(f"  {i}...", flush=True)
        time.sleep(1)
    mx, my = win.mouse_pos()
    l, t, r, b = win.window_rect(hwnd)
    off = [mx - l, my - t]
    if not (0 <= off[0] <= r - l and 0 <= off[1] <= b - t):
        print("마우스가 조건검색 창 밖에 있습니다. 다시 실행해 주세요.")
        return 1
    text = CFG.read_text(encoding="utf-8")
    text = re.sub(rf"^\s+{key}:.*\n?", "", text, flags=re.M)
    add = f"  {key}: [{off[0]}, {off[1]}]"
    if re.search(r"^condition:\s*$", text, flags=re.M):
        text = re.sub(r"^condition:\s*$", "condition:\n" + add, text, count=1, flags=re.M)
    else:
        text += "\ncondition:\n" + add + "\n"
    CFG.write_text(text, encoding="utf-8")
    print(f"저장했습니다: condition.{key} = {off}")
    print("condition_test.bat 으로 조건식 선택·검색·종목 읽기를 확인해 보세요.")
    return 0


def calibrate_login_button():
    import win
    import autostart
    from capture import ensure_config
    ensure_config(CFG)
    cfg = yaml.safe_load(CFG.read_text(encoding="utf-8"))
    a = autostart.acfg(cfg)
    a["wait_login_window"] = 5
    h = autostart.wait_login_form(a)
    if not h:
        print("로그인 창을 못 찾았습니다. 영웅문 로그인 창을 띄워 둔 채 다시 실행하세요.")
        return 1
    win.bring_to_front(h)
    print("로그인 창:", win.window_title(h), win.window_rect(h))
    print("\n15초 안에 마우스를 로그인 창의 '로그인' 버튼 위에 올려두세요 (클릭하지 마세요).")
    for i in range(WAIT, 0, -1):
        print(f"  {i}...", flush=True)
        time.sleep(1)
    mx, my = win.mouse_pos()
    l, t, r, b = win.window_rect(h)
    off = [mx - l, my - t]
    if not (0 <= off[0] <= r - l and 0 <= off[1] <= b - t):
        print("마우스가 로그인 창 밖에 있습니다. 다시 실행해 주세요.")
        return 1
    text = CFG.read_text(encoding="utf-8")
    if re.search(r"^\s+login_button_offset:.*$", text, flags=re.M):
        text = re.sub(r"^(\s+)login_button_offset:.*$", lambda m: f"{m.group(1)}login_button_offset: [{off[0]}, {off[1]}]",
                      text, count=1, flags=re.M)
    elif re.search(r"^autostart:\s*$", text, flags=re.M):
        text = re.sub(r"^autostart:\s*$", f"autostart:\n  login_button_offset: [{off[0]}, {off[1]}]", text,
                      count=1, flags=re.M)
    else:
        text += f"\nautostart:\n  login_button_offset: [{off[0]}, {off[1]}]\n"
    CFG.write_text(text, encoding="utf-8")
    print("저장했습니다: autostart.login_button_offset =", off)
    return 0


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if len(sys.argv) > 1 and sys.argv[1] == "screen":
        return calibrate_screen_box()
    if len(sys.argv) == 1:
        print("1 = 차트의 종목코드 입력칸 위치 (처음 한 번)")
        print("2 = 영웅문 맨 위 '화면번호 입력칸' 위치 (조건검색·차트 창 자동 열기가 안 될 때)")
        print("3 = 영웅문 로그인 창의 '로그인' 버튼 위치 (자동 로그인이 버튼을 못 누를 때, 로그인 창을 띄워 둔 채)")
        print("4 = 차트의 [10] 분봉 버튼 위치 (10분봉 자동 전환이 버튼을 못 찾을 때)")
        print("5 = [0150] 조건검색 창에서 쓸 '조건식 이름' 위치 (조건식 자동 선택이 안 될 때)")
        print("6 = [0150] 조건검색 창의 '검색' 버튼 위치 (검색 버튼을 못 누를 때)")
        sel = input("번호를 고르세요 [1]: ").strip()
        if sel == "5":
            return calibrate_condition_spot("condition_offset", "쓸 조건식 이름")
        if sel == "6":
            return calibrate_condition_spot("search_button_offset", "'검색' 버튼")
        if sel == "4":
            return calibrate_period_button()
        if sel == "2":
            return calibrate_screen_box()
        if sel == "3":
            return calibrate_login_button()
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

    print("\n15초 안에 마우스를 차트의 '종목코드 입력칸' 위에 올려두세요 (클릭하지 마세요).")
    for i in range(WAIT, 0, -1):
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
