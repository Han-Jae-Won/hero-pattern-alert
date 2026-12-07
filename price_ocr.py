"""4단계: 차트 위쪽 시세줄(현재가 / 전일대비 / 등락률)을 캡처 그림에서 글자 인식으로 읽기.

  python price_ocr.py 그림.png [...]    읽은 결과 확인 (자른 부분은 captures/quote_check/ 에 저장)

글자 인식은 Windows 에 들어 있는 OCR(Windows.Media.Ocr)을 winocr 패키지로 씁니다.
  설치: install.bat (또는  python -m pip install winocr)
winocr 가 없거나 읽기에 실패해도 알림은 그대로 가고, 현재가 줄만 빠집니다.

읽는 위치: 1번 패널 바로 위 줄(예: "27,350▲  6,300  +29.93%  1,479,843 ...").
위치가 어긋나면 config.yaml 의 quote_row 를 조정하세요.
"""
from __future__ import annotations

import logging
import re
import sys
from pathlib import Path

import numpy as np
from PIL import Image

log = logging.getLogger("price")
_warned = set()

DEFAULT_ROW = {"top": 26, "bottom": 3, "width": 360}   # 1번 패널 위쪽 기준 px

NUM = r"\d{1,3}(?:,\d{3})+|\d+"
PCT = re.compile(r"([+\-−]?)\s*(\d{1,2}[.,]\d{2})\s*[%X×x]")   # %가 X로 읽히는 경우 포함


def _warn_once(key: str, msg: str, *args):
    if key not in _warned:
        _warned.add(key)
        log.warning(msg, *args)


def crop_quote(img: Image.Image, boxes, cfg: dict | None = None) -> Image.Image:
    row = dict(DEFAULT_ROW)
    row.update((cfg or {}).get("quote_row") or {})
    top = boxes[0].top if boxes else int(img.height * 0.1)
    y0, y1 = max(0, top - int(row["top"])), max(1, top - int(row["bottom"]))
    x0 = boxes[0].left if boxes else 8          # 왼쪽 창 테두리(세로줄)는 빼고
    return img.convert("RGB").crop((x0, y0, min(img.width, x0 + int(row["width"])), y1))


def prepare(crop: Image.Image, scale: int = 3) -> Image.Image:
    """흰 바탕 + 검은 글자로 바꾸고 크게 키운다 (작은 HTS 글꼴 인식률 향상)."""
    a = np.asarray(crop).astype(np.int16)
    dark = a.min(-1) < 150                     # 빨강·파랑·검정 글자 모두 어둡게 잡힘
    out = np.where(dark, 0, 255).astype(np.uint8)
    im = Image.fromarray(out, "L")
    return im.resize((im.width * scale, im.height * scale), Image.NEAREST).convert("RGB")


def color_sign(crop: Image.Image) -> int:
    """글자 색으로 상승(+1, 빨강)/하락(-1, 파랑)/보합(0) 추정."""
    a = np.asarray(crop).astype(np.int16)
    w = a.shape[1] // 2                         # 앞쪽 절반(현재가·대비·등락률)만
    r, g, b = a[:, :w, 0], a[:, :w, 1], a[:, :w, 2]
    red = ((r > 150) & (g < 110) & (b < 110)).sum()
    blue = ((b > 150) & (r < 110) & (g < 140)).sum()
    if max(red, blue) < 10:
        return 0
    return 1 if red > blue else -1


def _get(o, k, default=None):
    return o.get(k, default) if isinstance(o, dict) else getattr(o, k, default)


def ocr_raw(im: Image.Image):
    """Windows OCR 결과(줄·단어·위치 포함). 못 쓰면 None."""
    try:
        from winocr import recognize_pil_sync
    except Exception:
        _warn_once("noocr", "글자 인식 꺼짐: winocr 가 설치되지 않았습니다 (install.bat 다시 실행). "
                            "현재가 표시와 '6봉 7%' 규칙이 빠집니다.")
        return None
    for lang in ("ko", "en-US", None):
        try:
            res = recognize_pil_sync(im, lang) if lang else recognize_pil_sync(im)
            if re.search(r"\d", _get(res, "text", "") or ""):
                return res
        except Exception as e:  # 언어팩 없음 등
            _warn_once(f"ocr-{lang}", "OCR(%s) 실패: %s", lang, e)
    return None


def ocr_text(im: Image.Image) -> str | None:
    res = ocr_raw(im)
    return _get(res, "text") if res is not None else None


def ocr_words(im: Image.Image) -> list[tuple[str, float]]:
    """(단어, 세로 중심 y) 목록."""
    res = ocr_raw(im)
    out = []
    for line in (_get(res, "lines", []) or []) if res is not None else []:
        for w in _get(line, "words", []) or []:
            r = _get(w, "bounding_rect", {}) or {}
            out.append((_get(w, "text", ""), float(_get(r, "y", 0)) + float(_get(r, "height", 0)) / 2))
    return out


def ocr_lines(im: Image.Image) -> list[tuple[str, float]]:
    """(줄 글자, 세로 중심 y) 목록. '19 000' 처럼 단어가 갈라져도 한 줄로 본다."""
    res = ocr_raw(im)
    out = []
    for line in (_get(res, "lines", []) or []) if res is not None else []:
        ws = _get(line, "words", []) or []
        ys = [float(_get(_get(w, "bounding_rect", {}) or {}, "y", 0))
              + float(_get(_get(w, "bounding_rect", {}) or {}, "height", 0)) / 2 for w in ws]
        txt = _get(line, "text", "") or " ".join(_get(w, "text", "") for w in ws)
        if ys:
            out.append((txt, sum(ys) / len(ys)))
    return out


# ------------------------------------------------------------------ 가격축 (1번 패널 오른쪽 숫자)
def axis_crop(img: Image.Image, boxes) -> tuple[Image.Image, int, int]:
    b1 = boxes[0]
    x0 = b1.right + 2
    return img.convert("RGB").crop((x0, b1.top, img.width, b1.bottom)), x0, b1.top


def fit_axis(points: list[tuple[float, float]]) -> tuple[float, float] | None:
    """(y, 가격) 점들 → 가격 = a*y + b. 어긋난 점은 빼고 맞춘다. 위로 갈수록 비싸야 함(a<0)."""
    pts = [(y, v) for y, v in points if v > 0]
    for _ in range(3):
        if len(pts) < 3:
            return None
        ys, vs = np.array([p[0] for p in pts]), np.array([p[1] for p in pts])
        a, b = np.polyfit(ys, vs, 1)
        if a >= 0:
            return None
        res = np.abs(vs - (a * ys + b))
        tol = max(abs(a) * 3, np.median(np.abs(np.diff(np.sort(vs)))) * 0.2 if len(vs) > 1 else 0)
        if res.max() <= tol:
            return float(a), float(b)
        pts = [p for p, r in zip(pts, res) if r < res.max()]
    return None


def prepare_axis(crop: Image.Image, scale: int = 3) -> Image.Image:
    """가격축 전용: 세로 색 막대·현재가 빨간 상자·가로 눈금선을 지우고 숫자만 남긴다."""
    a = np.asarray(crop.convert("RGB")).astype(np.int16)
    dark = a.min(-1) < 150
    sat = (a.max(-1) - a.min(-1)) > 80              # 빨강·파랑 (현재가 상자, LC/HC 막대·글자)
    dark &= ~sat
    h, w = dark.shape
    if h and w:
        dark[:, dark.mean(0) > 0.5] = False          # 세로 선
        dark[dark.mean(1) > 0.5, :] = False          # 가로 선
    out = np.where(dark, 0, 255).astype(np.uint8)
    im = Image.fromarray(out, "L")
    return im.resize((im.width * scale, im.height * scale), Image.LANCZOS).convert("RGB")


AXIS_NUM = re.compile(r"\d{1,3}(?:[, ]\d{3})+|\d{3,}")
LAST_AXIS: dict = {}       # 마지막 가격축 읽기 결과 (판정 도구가 원인 표시에 씀)


def read_axis(img: Image.Image, boxes, cfg: dict | None = None, scale: int = 3):
    """1번 패널 가격축 숫자를 읽어 '이미지 y → 가격' 식(a, b)을 돌려준다. 실패하면 None."""
    LAST_AXIS.clear()
    if (cfg or {}).get("quote_ocr", True) is False or not boxes:
        LAST_AXIS["why"] = "config 에서 quote_ocr: false"
        return None
    try:
        crop, _, top = axis_crop(img, boxes)
        best, tried = None, []
        for prep in (prepare_axis, prepare):
            im = prep(crop, scale)
            words = ocr_lines(im)
            pts = []
            for t, yc in words:
                if "%" in t or ":" in t:            # 등락률·LC/HC 줄
                    continue
                t = t.replace("O", "0").replace("o", "0").replace(".", ",")
                m = AXIS_NUM.search(t)              # 앞의 눈금 '-' 등은 무시
                if m:
                    pts.append((top + yc / scale, float(_to_int(m.group(0)))))
            tried.append((im, words, pts))
            best = fit_axis(pts)
            if best is not None:
                break
        LAST_AXIS.update(crop=crop, tried=tried, ocr=_ocr_ok(),
                         why=None if best else
                         ("winocr 미설치 (install.bat)" if not _ocr_ok()
                          else f"숫자 {max(len(t[2]) for t in tried)}개만 읽힘"))
        if best is None:
            log.info("가격축 읽기 실패: %s", LAST_AXIS["why"])
        return best
    except Exception as e:
        LAST_AXIS["why"] = f"오류 {e}"
        log.warning("가격축 읽기 오류: %s", e)
        return None


def _ocr_ok() -> bool:
    try:
        import winocr  # noqa: F401
        return True
    except Exception:
        return False


def save_axis_debug(out_dir: Path, stem: str) -> Path | None:
    """가격축 읽기 실패 시 원인 확인용 그림·글자 저장."""
    if not LAST_AXIS.get("tried"):
        return None
    out_dir.mkdir(parents=True, exist_ok=True)
    LAST_AXIS["crop"].save(out_dir / f"{stem}_axis.png")
    lines = []
    for i, (im, words, pts) in enumerate(LAST_AXIS["tried"], 1):
        im.save(out_dir / f"{stem}_axis_prep{i}.png")
        lines.append(f"[방법 {i}] 읽은 글자: " + " | ".join(f"{t}@{y:.0f}" for t, y in words))
        lines.append(f"         숫자: " + ", ".join(f"y{y:.0f}={v:,.0f}" for y, v in pts))
    f = out_dir / f"{stem}_axis.txt"
    f.write_text("\n".join(lines), encoding="utf-8")
    return f


def _to_int(s: str) -> int:
    return int(s.replace(",", "").replace(" ", ""))


def parse_quote(text: str, sign_hint: int = 0) -> dict:
    """'27,350 ▲ 6,300 +29.93% 1,479,843 ...' → 현재가·대비·등락률. 못 읽으면 {}."""
    t = text.replace("O", "0").replace("o", "0").replace("l", "1").replace("I", "1")
    m = PCT.search(t)
    if not m:
        return {}
    pct = float(m.group(2).replace(",", "."))
    head = re.sub(r"(\d)[.](\d{3})(?!\d)", r"\1,\2", t[:m.start()])   # 쉼표가 점으로 읽힌 경우
    nums = re.findall(NUM, head)
    if len(nums) < 2:
        return {}
    chg = _to_int(nums[-1])
    sign = -1 if m.group(1) in ("-", "−") else (1 if m.group(1) == "+" else sign_hint)
    # 화살표(▲)가 숫자로 잘못 읽혀 붙거나, 테두리가 숫자로 읽혀 앞에 끼는 경우
    # → 등락률과 맞아떨어지는 값을 현재가로 고른다
    cands = []
    for s_ in nums[:-1]:
        v = _to_int(s_)
        cands += [v] + ([v // 10] if v >= 10 else [])
    cands = [c for c in cands if c > 0] or [0]
    price = max(_to_int(n) for n in nums[:-1]) if len(nums) > 1 else cands[0]
    cands.sort(key=lambda c: c != price)
    if pct > 0 and chg > 0:
        for p in cands:
            for sg in ((sign,) if sign else (1, -1)):
                prev = p - sg * chg
                if prev > 0 and abs(chg / prev * 100 - pct) <= max(0.06, pct * 0.01):
                    price, sign = p, sg
                    break
            else:
                continue
            break
        else:
            return {"price": price, "change": sign * chg, "pct": sign * pct, "checked": False}
    return {"price": price, "change": sign * chg, "pct": sign * pct,
            "checked": pct > 0 or chg == 0}


def read_quote(img: Image.Image, boxes, cfg: dict | None = None) -> dict:
    if (cfg or {}).get("quote_ocr", True) is False:
        return {}
    try:
        crop = crop_quote(img, boxes, cfg)
        text = ocr_text(prepare(crop))
        if not text:
            return {}
        q = parse_quote(text, color_sign(crop))
        if q:
            q["raw"] = text
        else:
            log.info("현재가 읽기 실패 (인식 글자: %s)", text)
        return q
    except Exception as e:
        log.warning("현재가 읽기 오류: %s", e)
        return {}


CODE_RE = re.compile(r"(?<![\d,.])(\d{6}|\d{4}[A-Z]\d)(?![\d,.])")
HANGUL_RE = re.compile(r"[가-힣][가-힣A-Za-z0-9&]*")


def read_title(img: Image.Image, boxes, cfg: dict | None = None) -> dict:
    """차트 위쪽에서 종목코드·종목명을 읽는다 (시뮬 테스트용).
    코드 = 종목코드 입력칸이 있는 도구 줄, 이름 = 1번 패널 왼쪽 위 범례(잘리지 않은 전체 이름),
    못 읽으면 도구 줄의 종목명 칸. 반환 {"code":.., "name":..} (못 읽은 칸은 "")."""
    out = {"code": "", "name": ""}
    if (cfg or {}).get("quote_ocr", True) is False or not boxes:
        return out
    t = dict({"tool_top": 50, "tool_bottom": 26, "tool_width": 420, "legend_height": 17, "legend_width": 200},
             **((cfg or {}).get("title_row") or {}))
    b1 = boxes[0]
    rgb = img.convert("RGB")
    try:
        tool = rgb.crop((0, max(0, b1.top - int(t["tool_top"])), min(img.width, int(t["tool_width"])),
                         max(1, b1.top - int(t["tool_bottom"]))))
        tool_txt = (ocr_text(prepare(tool)) or "").replace("O", "0").replace("o", "0")
        m = CODE_RE.search(tool_txt.replace(" ", ""))
        if m:
            out["code"] = m.group(1)
        legend = rgb.crop((b1.left, b1.top, min(img.width, b1.left + int(t["legend_width"])),
                           b1.top + int(t["legend_height"])))
        leg_txt = ocr_text(prepare(legend)) or ""
        names = HANGUL_RE.findall(leg_txt)
        if not names:   # 도구 줄의 종목명 칸 ('신' 같은 표시는 빼고)
            names = [n for n in HANGUL_RE.findall(tool_txt.split(out["code"])[-1] if out["code"] else tool_txt)
                     if len(n) >= 2 and n not in ("일주월년", "초틱")]
        if names:
            out["name"] = names[0]
        # 도구 줄 오른쪽 날짜 칸 (예: 02/27) → 차트 기준 날짜
        right = rgb.crop((int(img.width * 0.6), max(0, b1.top - int(t["tool_top"])), img.width,
                          max(1, b1.top - int(t["tool_bottom"]))))
        dm = re.search(r"(?<!\d)(\d{1,2})\s*[/.\-]\s*(\d{1,2})(?!\d)", ocr_text(prepare(right)) or "")
        if dm and 1 <= int(dm.group(1)) <= 12 and 1 <= int(dm.group(2)) <= 31:
            out["month_day"] = (int(dm.group(1)), int(dm.group(2)))
        if not (out["code"] and out["name"]):
            log.info("종목 읽기 일부 실패 (도구 줄: %s / 범례: %s)", tool_txt, leg_txt)
    except Exception as e:
        log.warning("종목 읽기 오류: %s", e)
    return out


WEEK = "월화수목금토일"


def date_text(d) -> str:
    """date/datetime/'2026-12-07' → '2026-12-07(월)'."""
    import datetime as dt
    if isinstance(d, str):
        try:
            d = dt.date.fromisoformat(d[:10])
        except ValueError:
            return d
    if isinstance(d, dt.datetime):
        d = d.date()
    return f"{d:%Y-%m-%d}({WEEK[d.weekday()]})" if isinstance(d, dt.date) else ""


def quote_text(q: dict) -> str:
    """알림용 한 줄. 예: 27,350원 ▲6,300 (+29.93%)"""
    if not q:
        return ""
    if q["change"] == 0:
        s = f"{q['price']:,}원 보합 (0.00%)"
    else:
        arrow = "▲" if q["change"] > 0 else "▼"
        s = f"{q['price']:,}원 {arrow}{abs(q['change']):,} ({q['pct']:+.2f}%)"
    return s if q.get("checked", True) else s + " (글자 인식, 확인 필요)"


def main(argv=None):
    import panels
    import screenshot_crop
    from capture import load_config

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    argv = sys.argv[1:] if argv is None else argv
    base = Path(__file__).resolve().parent
    cfg = load_config(base / "config.yaml")
    out = base / cfg.get("output_dir", "captures") / "quote_check"
    out.mkdir(parents=True, exist_ok=True)
    if not argv:
        print(__doc__)
        return 1
    for f in argv:
        img, _ = screenshot_crop.crop_chart(Image.open(f))
        boxes = panels.split_panels(img)
        crop = crop_quote(img, boxes, cfg)
        crop.save(out / f"{Path(f).stem}_quote.png")
        prepare(crop).save(out / f"{Path(f).stem}_quote_ocr.png")
        q = read_quote(img, boxes, cfg)
        print(f"{Path(f).name}: {quote_text(q) or '못 읽음'}   (인식 글자: {q.get('raw', '-')})")
    print(f"자른 부분: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
