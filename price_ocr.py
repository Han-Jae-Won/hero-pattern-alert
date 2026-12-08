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


def ocr_raw(im: Image.Image, langs=("ko", "en-US", None), need=r"\d"):
    """Windows OCR 결과(줄·단어·위치 포함). 못 쓰면 None."""
    try:
        from winocr import recognize_pil_sync
    except Exception:
        _warn_once("noocr", "글자 인식 꺼짐: winocr 가 설치되지 않았습니다 (install.bat 다시 실행). "
                            "현재가 표시와 '6봉 7%' 규칙이 빠집니다.")
        return None
    for lang in langs:
        if lang in _BAD_LANGS:
            continue
        try:
            res = recognize_pil_sync(im, lang) if lang else recognize_pil_sync(im)
            if TRACE_ON:
                TRACE.append(f"    ocr {lang} {im.size}: {(_get(res, 'text', '') or '')!r}")
            if re.search(need, _get(res, "text", "") or ""):
                return res
        except Exception as e:  # 언어팩 없음 등 → 그 언어는 이후 건너뜀
            TRACE.append(f"    ocr {lang} {im.size}: 오류 {e}")
            if "Capability" not in str(e) and "language" not in str(e).lower():
                _warn_once(f"ocr-{lang}-err", "OCR(%s) 오류: %s", lang, e)
                continue          # 언어팩 문제가 아닌 일시 오류(그림 크기 등)는 그 언어를 끄지 않음
            _BAD_LANGS.add(lang)
            if "Capability" in str(e) or "language" in str(e).lower():
                _warn_once(f"ocr-{lang}", "글자 인식 언어팩(%s)이 없어 한국어 인식만 씁니다. 설치하려면 "
                                          "ocr_setup.bat 을 관리자 권한으로 실행하세요.", lang or "기본=영어")
            else:
                _warn_once(f"ocr-{lang}", "OCR(%s) 실패: %s", lang, e)
    return None


_BAD_LANGS: set = set()
TRACE: list = []          # 글자 인식 시도 기록 (title_test.bat)
TRACE_ON = False


def ocr_text(im: Image.Image, langs=("ko", "en-US", None), need=r"\d") -> str | None:
    res = ocr_raw(im, langs, need)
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


def ocr_lines(im: Image.Image, langs=("ko", "en-US", None)) -> list[tuple[str, float]]:
    """(줄 글자, 세로 중심 y) 목록. '19 000' 처럼 단어가 갈라져도 한 줄로 본다."""
    res = ocr_raw(im, langs)
    out = []
    for line in (_get(res, "lines", []) or []) if res is not None else []:
        ws = _get(line, "words", []) or []
        ys = [float(_get(_get(w, "bounding_rect", {}) or {}, "y", 0))
              + float(_get(_get(w, "bounding_rect", {}) or {}, "height", 0)) / 2 for w in ws]
        txt = _get(line, "text", "") or " ".join(_get(w, "text", "") for w in ws)
        if ys:
            out.append((txt, sum(ys) / len(ys)))
    return out


def ocr_rows(im: Image.Image) -> list[tuple[str, float, list[tuple[str, float]]]]:
    """단어를 위치로 다시 묶은 줄 목록: (왼→오 순으로 이은 글자, 세로 중심 y, [(단어, 왼쪽 x)]).
    Windows OCR 이 한 줄을 여러 '줄'로 나눠 돌려줘도 같은 높이면 한 줄로 합친다."""
    res = ocr_raw(im)
    ws = []
    for line in (_get(res, "lines", []) or []) if res is not None else []:
        for w in _get(line, "words", []) or []:
            r = _get(w, "bounding_rect", {}) or {}
            h = float(_get(r, "height", 0)) or 1.0
            ws.append((_get(w, "text", ""), float(_get(r, "x", 0)), float(_get(r, "y", 0)) + h / 2, h))
    ws.sort(key=lambda t: t[2])
    rows: list[list] = []
    for t, x, y, h in ws:
        if rows and abs(rows[-1][0] - y) <= max(h, rows[-1][1]) * 0.5:
            r = rows[-1]
            r[2].append((t, x))
            r[0] = (r[0] * (len(r[2]) - 1) + y) / len(r[2])
        else:
            rows.append([y, h, [(t, x)]])
    out = []
    for y, _, words in rows:
        words.sort(key=lambda t: t[1])
        out.append((" ".join(t for t, _ in words), y, words))
    return out


# ------------------------------------------------------------------ 가격축 (1번 패널 오른쪽 숫자)
def axis_crop(img: Image.Image, boxes) -> tuple[Image.Image, int, int]:
    b1 = boxes[0]
    x0 = b1.right + 2
    if img.width - x0 < 40:          # 패널 오른쪽 끝을 그림 끝까지로 잘못 잡은 경우: 오른쪽 90px 를 가격축으로
        x0 = max(0, img.width - 90)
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
        for prep, langs in ((prepare_axis, ("en-US", None)), (prepare_axis, ("ko",)),
                            (prepare, ("ko", "en-US", None)), (prepare_gray, ("ko",))):
            im = prep(crop, scale)
            words = ocr_lines(im, langs)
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


LAST_QUOTE: dict = {}


def read_quote(img: Image.Image, boxes, cfg: dict | None = None) -> dict:
    if (cfg or {}).get("quote_ocr", True) is False:
        return {}
    try:
        crop = crop_quote(img, boxes, cfg)
        LAST_QUOTE.clear()
        q, text, tried = {}, None, []
        # 숫자 줄은 영어 인식이 한글 인식보다 덜 깨지는 경우가 많아 여러 조합을 시도
        for prep, langs in ((prepare, ("ko", "en-US", None)), (prepare, ("en-US", None)),
                            (prepare_gray, ("en-US", None)), (prepare_gray, ("ko",))):
            t = ocr_text(prep(crop), langs)
            if not t:
                continue
            tried.append(t)
            r = parse_quote(t, color_sign(crop))
            if r and (not q or (r.get("checked") and not q.get("checked"))):
                q, text = r, t
            text = text or t
            if q and q.get("checked"):
                break
        LAST_QUOTE.update(crop=crop, text=" / ".join(tried))
        if not text:
            return {}
        if q:
            q["raw"] = text
        else:
            log.info("현재가 읽기 실패 (인식 글자: %s)", text)
        return q
    except Exception as e:
        log.warning("현재가 읽기 오류: %s", e)
        return {}


CODE_RE = re.compile(r"(?<![\d,.])(\d{6}|\d{4}[A-Za-z]\d)(?![\d,.])")
HANGUL_RE = re.compile(r"[가-힣][가-힣A-Za-z0-9&]*")


TITLE_SKIP = {"키움종합차트", "외국인보유", "주식수", "액면", "자본금", "결산", "시가총액", "유통비율", "백만", "호가",
              "매수", "매도", "강세패턴", "약세패턴", "일주월년", "초틱", "최고", "최저", "평", "신", "전", "주", "일",
              "월", "년", "분", "초", "틱", "시", "고", "저", "코", "거", "유", "관", "정"}
LAST_TITLE: dict = {}


def _title_name(tokens: list[str]) -> str:
    for n in tokens:
        if len(n) >= 2 and n not in TITLE_SKIP and not n.endswith(("패턴", "보유")) and _name_ok(n):
            return n
    return ""


def _name_ok(n: str) -> bool:
    """글자 인식이 깨진 이름(예: '구L월오E', '쬐탈특바이오') 걸러내기:
    한글 사이에 영문이 끼거나, 종목명에 거의 안 쓰는 글자가 섞이면 버린다."""
    if re.search(r"[가-힣][A-Za-z]+[가-힣]", n) or re.search(r"[가-힣][A-Z]$", n):
        return False
    rare = set("쬐뙈똬뛔쀄쮀쒜퉤훼괘쾌꽤뵈쬬쯔쯤쨰챼쳬")
    return not any(c in rare for c in n)


def prepare_gray(crop: Image.Image, scale: int = 3) -> Image.Image:
    """회색조 + 대비 늘리기 + 부드럽게 확대 (작은 한글 글꼴은 흑백보다 잘 읽히는 경우가 많음)."""
    from PIL import ImageOps
    g = ImageOps.autocontrast(crop.convert("L"), cutoff=1)
    return g.resize((g.width * scale, g.height * scale), Image.LANCZOS).convert("RGB")


def _parse_title(rows, scale: int, panel_top: int, width: int) -> dict:
    """rows = ocr_rows 결과. 코드 = 제목 줄 아래에서 6자리(0009K0 형) 코드,
    이름 = 1번 패널 범례 줄의 왼쪽 1/4 안 첫 한글 낱말 (오른쪽 'Para SAR 강세패턴' 같은 지표 이름 제외)."""
    out = {"code": "", "name": "",
           "_lines": [(" ".join(f"{w}@x{x / scale:.0f}" for w, x in ws), y) for _, y, ws in rows]}
    def fix(t):
        return t.replace("O", "0").replace("o", "0") if re.search(r"\d", t) else t
    code_row = None
    for i, (t, y, words) in enumerate(rows):
        if "[" in t[:8] or y / scale >= panel_top - 2:        # 맨 윗줄 [0600] 제목, 범례 줄 제외
            continue
        cands = [fix(w) for w, _ in words] + [fix(t).replace(" ", "")]
        for c in cands:
            m = CODE_RE.search(c)
            if m:
                out["code"], code_row = m.group(1).upper(), i
                break
        if out["code"]:
            break
    legend = [r for r in rows if abs(r[1] / scale - panel_top) <= 12 or r[1] / scale >= panel_top - 3]
    if legend:
        lg = min(legend, key=lambda r: abs(r[1] / scale - (panel_top + 8)))
        left = [w for w, x in lg[2] if x / scale <= width * 0.25]
        out["name"] = _title_name(HANGUL_RE.findall(" ".join(left)))
    if not out["name"] and code_row is not None:      # 도구 줄 종목명 칸 (코드 바로 오른쪽)
        ws = rows[code_row][2]
        idx = next((k for k, (w, _) in enumerate(ws) if out["code"][-2:] in fix(w).upper()), -1)
        out["name"] = _title_name(HANGUL_RE.findall(" ".join(w for w, _ in ws[idx + 1:idx + 4])))
    for t, _, _ in rows:
        dm = re.search(r"(?<![\d,.])(\d{2})\s*[/|lI1]\s*(\d{2})(?![\d,])", fix(t).replace("/ ", "/"))
        if dm and 1 <= int(dm.group(1)) <= 12 and 1 <= int(dm.group(2)) <= 31 and "/" in t:
            out["month_day"] = (int(dm.group(1)), int(dm.group(2)))
    return out


def code_by_name(name: str, timeout: float = 3.0) -> tuple[str, str]:
    """종목명 → (코드, 정확한 이름). 네이버 증권 종목 검색(이름만 보냄). 이름이 정확히 같을 때만. 실패하면 ("", "")."""
    import json
    import urllib.parse
    import urllib.request
    if not name:
        return "", ""
    url = "https://ac.stock.naver.com/ac?" + urllib.parse.urlencode({"q": name, "target": "stock"})
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            items = json.loads(r.read().decode("utf-8")).get("items") or []
        q = name.replace(" ", "")
        items = [(str(it.get("name") or ""), str(it.get("code") or "")) for it in items]
        items = [(n, c) for n, c in items if CODE_RE.fullmatch(c)]
        for nm, cd in items:
            if nm.replace(" ", "") == q:
                return cd, nm
        # 앞 글자가 가려진 이름(예: '루온' → '이루온'): 그렇게 끝나는 종목이 딱 하나일 때만
        part = [(n, c) for n, c in items if n.replace(" ", "").endswith(q) and len(n.replace(" ", "")) - len(q) <= 2]
        if len(q) >= 2 and len(part) == 1:
            return part[0][1], part[0][0]
        TRACE.append(f"  이름 검색 '{name}': 일치 없음 (후보 {[n for n, _ in items[:5]]})")
    except Exception as e:
        TRACE.append(f"  이름 검색 '{name}' 실패: {e}")
    return "", ""


def name_candidates(q: str, timeout: float = 3.0) -> list[tuple[str, str]]:
    """네이버 종목 검색 후보 [(이름, 코드)] (이름만 보냄)."""
    import json
    import urllib.parse
    import urllib.request
    if not q:
        return []
    url = "https://ac.stock.naver.com/ac?" + urllib.parse.urlencode({"q": q, "target": "stock"})
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            items = json.loads(r.read().decode("utf-8")).get("items") or []
        items = [(str(it.get("name") or ""), str(it.get("code") or "")) for it in items]
        return [(n, c) for n, c in items if CODE_RE.fullmatch(c)]
    except Exception:
        return []


def ocr_name_variant(name: str) -> str:
    """한글 OCR 이 자주 틀리는 글자 바로잡기: 첫소리 ㅁ↔ㅇ (미→이, 몬→온), EI→티, 머→어 는 그대로 두고 후보로만."""
    t = re.sub(r"E[Il1]", "티", name.replace(" ", ""))
    out = []
    for ch in t:
        o = ord(ch) - 0xAC00
        if 0 <= o < 11172 and o // 588 == 6:          # 첫소리 ㅁ → ㅇ
            ch = chr(0xAC00 + 11 * 588 + o % 588)
        out.append(ch)
    return "".join(out)


def _swap_initial(t: str, a: int, b: int) -> str:
    out = []
    for ch in t:
        o = ord(ch) - 0xAC00
        if 0 <= o < 11172 and o // 588 == a:
            ch = chr(0xAC00 + b * 588 + o % 588)
        out.append(ch)
    return "".join(out)


def code_by_name_fuzzy(name: str) -> tuple[str, str]:
    """글자 인식이 몇 글자 틀린 이름 → (코드, 이름). 비슷한 후보가 하나로 뚜렷할 때만. 실패하면 ("", "")."""
    import difflib
    q = name.replace(" ", "")
    v = ocr_name_variant(q)
    v2 = _swap_initial(v, 5, 16)          # 첫소리 ㄹ → ㅌ (아톤 → 마론 처럼)
    cands: dict[str, str] = {}
    for query in dict.fromkeys([v, v2, v[:3], q[:2], v[:2]]):
        if len(query) >= 2:
            for n, c in name_candidates(query):
                cands[c] = n
    if not cands:
        return "", ""

    def score(n):
        n = n.replace(" ", "")
        return max(difflib.SequenceMatcher(None, n, x).ratio() for x in (q, v, v2))
    ranked = sorted(((score(n), c, n) for c, n in cands.items()), reverse=True)
    best = ranked[0]
    second = ranked[1][0] if len(ranked) > 1 else 0
    if best[0] >= 0.6 and best[0] - second >= 0.1:
        return best[1], best[2]
    TRACE.append(f"  비슷한 이름 '{name}': 뚜렷한 후보 없음 {[(round(a, 2), n) for a, _, n in ranked[:3]]}")
    return "", ""


def name_by_code(code: str, timeout: float = 3.0) -> str:
    """종목코드 → 종목명 (네이버 증권 공개 정보, 코드만 보냄). 실패하면 ""."""
    import json
    import urllib.request
    if not code:
        return ""
    def title_page(raw: bytes):      # 네이버 증권 종목 페이지 제목 '모헨즈 : 네이버페이 증권'
        for enc in ("utf-8", "euc-kr", "cp949"):
            try:
                txt = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        else:
            return ""
        m = re.search(r"<title>\s*([^<:]+?)\s*:", txt)
        return m.group(1).strip() if m else ""

    urls = [(f"https://m.stock.naver.com/api/stock/{code}/basic",
             lambda b: json.loads(b.decode("utf-8")).get("stockName")),
            (f"https://polling.finance.naver.com/api/realtime/domestic/stock/{code}",
             lambda b: (json.loads(b.decode("utf-8")).get("datas") or [{}])[0].get("stockName")),
            (f"https://finance.naver.com/item/main.naver?code={code}", title_page)]
    for url, pick in urls:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                nm = pick(r.read())
            if nm:
                TRACE.append(f"  이름 찾기 {code}: {nm} ({url.split('/')[2]})")
                return str(nm)
        except Exception as e:
            TRACE.append(f"  이름 찾기 {code} 실패 ({url.split('/')[2]}): {e}")
            continue
    return ""


TOOL_FIELDS = {"code": (74, 134), "name": (196, 264), "date": (740, 783)}   # 도구 줄 입력칸 x 범위 (차트 그림 기준 px)


def _tool_rows(img: Image.Image, top: int) -> tuple[int, int] | None:
    """도구 줄(종목코드 칸 있는 줄)의 입력칸 위·아래 테두리 y. 흰 입력칸이 가장 많이 걸치는 높이를 고른다."""
    a = np.asarray(img.convert("L")).astype(np.int16)
    best, rows = 0, None
    for d in range(-5, 6):
        r1, r2 = top - 43 + d, top - 29 + d
        if r1 < 0 or r2 >= a.shape[0]:
            continue
        n = int(((a[r1] > 225) & (a[r2] > 225)).sum())
        if n > best:
            best, rows = n, (r1, r2)
    return rows if best > 100 else None


_LOOK = str.maketrans({"O": "0", "o": "0", "D": "0", "Q": "0", "U": "0", "u": "0", "l": "1", "I": "1", "|": "1", "i": "1",
                       "S": "5", "s": "5", "B": "8", "Z": "2", "z": "2", "G": "6", "b": "6", "q": "9", "g": "9"})


CODE_CANDS: list = []


def _code_cands(t: str) -> list[str]:
    """읽은 글자에서 가능한 종목코드 후보 전부 (7자리로 읽히면 앞·뒤 6자리 둘 다)."""
    t = re.sub(r"\s+", "", t)
    out = []
    for i in range(0, max(1, len(t) - 5)):
        w = t[i:i + 6]
        if len(w) < 6:
            break
        cand = w[:4].translate(_LOOK) + (w[4] if w[4].isalpha() and w[4].upper() not in "OILSBZDQGU" else
                                         w[4].translate(_LOOK)) + w[5].translate(_LOOK)
        cand = cand.upper()
        if CODE_RE.fullmatch(cand) and cand not in out:
            out.append(cand)
    # 앞에 테두리 '1' 이 붙은 7자리면 뒤쪽 6자리를 먼저
    if len(out) > 1 and t[:1] in "1lI|":
        out = out[1:] + out[:1]
    return out


def _fix_code(t: str) -> str:
    """종목코드 칸 글자: 숫자와 닮은 글자(O→0, l→1, S→5…)를 숫자로. 다섯째 자리 영문(0009K0)은 살린다."""
    t = re.sub(r"\s+", "", t)
    for i in range(0, max(1, len(t) - 5)):
        w = t[i:i + 6]
        if len(w) < 6:
            break
        cand = w[:4].translate(_LOOK) + (w[4] if w[4].isalpha() and w[4].upper() not in "OILSBZDQGU" else
                                         w[4].translate(_LOOK)) + w[5].translate(_LOOK)
        if CODE_RE.fullmatch(cand):
            return cand.upper()
    return t.translate(_LOOK)


def _unhighlight(crop: Image.Image) -> Image.Image:
    """선택(블록)된 글자: 파란/어두운 바탕에 흰 글자인 부분을 흰 바탕·검은 글자로 바꾼다."""
    a = np.asarray(crop.convert("RGB")).astype(np.int16)
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    hl = ((b - r) > 50) | (a.max(-1) < 90)          # 파란 선택 바탕 또는 아주 어두운 바탕
    cols = np.where(hl.mean(0) > 0.3)[0]
    rows = np.where(hl.mean(1) > 0.3)[0]
    out = a.copy()
    if len(cols) >= max(8, a.shape[1] * 0.25) and len(rows) >= a.shape[0] * 0.4:
        x0, x1, y0, y1 = cols.min(), cols.max() + 1, rows.min(), rows.max() + 1
        # 흰 글자 = 빨강 성분 높음 (파란 바탕 R≈20~40) → 빨강 성분을 뒤집어 흰 바탕·검은 글자(번짐은 회색으로 유지)
        rr = r[y0:y1, x0:x1].astype(float)
        lo, hi = np.percentile(rr, 30), max(np.percentile(rr, 98), np.percentile(rr, 30) + 1)
        v = 255 - np.clip((rr - lo) / (hi - lo), 0, 1) * 255
        for k in (0, -1):                           # 선택 영역 테두리(밝은 경계 줄)는 글자가 아님
            if v[k, :].mean() < 110:
                v[k, :] = 255
            if v[:, k].mean() < 110:
                v[:, k] = 255
        out[y0:y1, x0:x1] = v[..., None]
    return Image.fromarray(out.astype(np.uint8))


def _trim_text(crop: Image.Image) -> Image.Image:
    """입력칸 테두리(세로줄)·드롭다운 화살표를 빼고 글자 부분만 (테두리가 '1'로 읽히는 것 방지)."""
    g = np.asarray(crop.convert("L")).astype(int)
    h, w = g.shape
    ink = g < 140
    full = ink.mean(0) > 0.7                     # 거의 꽉 찬 세로줄 = 테두리
    cols = [c for c in range(w) if ink[2:h - 2, c].any() and not full[c]]
    if len(cols) < 4:
        return crop
    gaps = [i for i in range(1, len(cols)) if cols[i] - cols[i - 1] > 6]
    # 테두리 바로 옆 열은 버리고, 글자 덩어리 중 가장 넓은 것
    groups, start = [], 0
    for gi in gaps + [len(cols)]:
        groups.append(cols[start:gi])
        start = gi
    grp = max(groups, key=len)
    x0, x1 = max(0, grp[0] - 2), min(w, grp[-1] + 3)
    for b in range(x0, grp[0]):                  # 글자 왼쪽에 붙은 테두리 열 제외
        if full[b]:
            x0 = b + 1
    return crop.crop((x0, 0, x1, h))


def _tile_text(crop: Image.Image, sc: int, pad: int) -> Image.Image | None:
    g = np.asarray(crop.convert("L")).astype(int)
    h, w = g.shape
    inner = g[2:h - 2, 2:w - 2]
    ink = inner < 140
    cols = np.where(ink.mean(0) > 0.05)[0]
    rows = np.where(ink.mean(1) > 0.03)[0]
    # 세로 테두리·드롭다운 화살표(거의 꽉 찬 세로줄) 제외
    cols = [c for c in cols if ink[:, c].mean() < 0.8]
    if len(cols) < 4 or len(rows) < 4:
        return None
    x0, x1 = cols[0] + 2, cols[-1] + 3
    # 오른쪽 드롭다운 화살표와 떨어진 경우 가장 큰 덩어리만
    gaps = [i for i in range(1, len(cols)) if cols[i] - cols[i - 1] > 6]
    if gaps:
        x1 = cols[gaps[0] - 1] + 3
    y0, y1 = rows[0] + 1, rows[-1] + 4
    t = prepare_gray(crop.crop((x0, y0, x1, y1)), sc)
    W = t.width * 3 + pad * 4
    out = Image.new("RGB", (W, t.height + pad * 2), "white")
    for k in range(3):
        out.paste(t, (pad + k * (t.width + pad), pad))
    return out


def _ocr_field(crop: Image.Image, pattern: re.Pattern | None) -> str:
    """입력칸 하나만 잘라 여러 방법으로 읽어 보고 pattern 에 맞는 첫 결과."""
    from PIL import ImageOps
    crop = _unhighlight(crop)
    if pattern is CODE_RE:
        crop = _trim_text(crop)
    first = ""
    for prep, sc, pad in ((prepare_gray, 4, 20), (prepare, 4, 20), (prepare_gray, 6, 40),
                          (prepare_gray, 3, 80), (prepare, 8, 60), ("tile", 4, 30)):
        if prep == "tile":     # 글자 부분만 잘라 넓은 흰 바탕에 3번 반복 (짧은 칸 하나는 인식이 안 되는 경우 대비)
            im = _tile_text(crop, sc, pad)
            if im is None:
                continue
        else:
            im = ImageOps.expand(prep(crop, sc), border=pad, fill="white")
        t = ((ocr_text(im, ("ko", None), r"[가-힣]") if pattern is HANGUL_RE
              else ocr_text(im, ("en-US", "ko", None))) or "").strip()
        TRACE.append(f"  [{getattr(prep, '__name__', prep)} x{sc}] {im.size} → {t!r}")
        if not t:
            continue
        first = first or t
        tt = _fix_code(t) if pattern is CODE_RE else (
            t.replace("O", "0").replace("o", "0") if pattern is not None and pattern is not HANGUL_RE else t)
        if pattern is None:
            return t
        if pattern is CODE_RE:
            cands = _code_cands(t)
            if cands:
                CODE_CANDS[:] = cands
                return cands[0]
            continue
        m = pattern.search(tt.replace(" ", ""))
        if m:
            return m.group(0)
    return "" if pattern is not None else first


def read_tool_fields(img: Image.Image, boxes, cfg: dict | None = None) -> dict:
    """도구 줄의 종목코드 칸·종목명 칸·날짜 칸을 각각 따로 잘라 읽는다 (작은 그림·카톡 그림 대비)."""
    out = {}
    if not boxes:
        return out
    rows = _tool_rows(img, boxes[0].top)
    if rows is None:
        return out
    y0, y1 = rows[0] - 1, rows[1] + 2
    f = dict(TOOL_FIELDS, **((cfg or {}).get("tool_fields") or {}))
    rgb = img.convert("RGB")
    crops = {k: rgb.crop((int(x0), y0, min(img.width, int(x1)), y1)) for k, (x0, x1) in f.items()}
    LAST_TITLE["fields"] = crops
    CODE_CANDS.clear()
    code = _ocr_field(crops["code"], CODE_RE)
    if len(CODE_CANDS) > 1:          # 후보가 여럿이면 실제 있는 종목코드(이름이 나오는 것)를 고른다
        for c in CODE_CANDS:
            if name_by_code(c):
                code = c
                break
    if code:
        out["code"] = code.upper()
    out["code_cands"] = list(CODE_CANDS)
    nm = _title_name(HANGUL_RE.findall(_ocr_field(crops["name"], HANGUL_RE)))
    if nm:
        out["name_box"] = nm
    dt_ = _ocr_field(crops["date"], re.compile(r"(\d{2})/(\d{2})"))
    if dt_:
        m_, d_ = map(int, dt_.split("/"))
        if 1 <= m_ <= 12 and 1 <= d_ <= 31:
            out["month_day"] = (m_, d_)
    LAST_TITLE["fields_text"] = {"code": code, "name": nm, "date": dt_}
    return out


def read_title(img: Image.Image, boxes, cfg: dict | None = None) -> dict:
    """차트 위쪽(창 제목~1번 패널 범례)을 통째로 글자 인식해 종목코드·종목명·날짜 칸을 찾는다.
    그림 크기(카톡으로 줄어든 그림 등)에 상관없이 줄 단위로 찾는다.
    코드 = 6자리(또는 0009K0 형태) 숫자, 이름 = 맨 아래 줄(1번 패널 범례)의 첫 한글 낱말,
    없으면 코드 바로 뒤 한글(도구 줄 종목명 칸). 반환 {"code","name"[, "month_day"]}."""
    out = {"code": "", "name": ""}
    LAST_TITLE.clear()
    if (cfg or {}).get("quote_ocr", True) is False or not boxes:
        return out
    b1 = boxes[0]
    try:
        ph = b1.bottom - b1.top
        y1 = min(img.height, b1.top + max(12, int(ph * 0.065)))      # 범례 줄까지
        head = img.convert("RGB").crop((0, 0, img.width, y1))
        scale = 3 if img.width <= 1300 else 2
        best = None
        for prep in (prepare_gray, prepare):      # 회색조 먼저, 안 되면 흑백
            im = prep(head, scale)
            r = _parse_title(ocr_rows(im), scale, b1.top, img.width)
            r["_image"] = im
            if best is None or (bool(r["code"]) + bool(r["name"])) > (bool(best["code"]) + bool(best["name"])):
                best = r
            if r["code"] and r["name"]:
                break
        LAST_TITLE.update(image=best.pop("_image"), lines=best.pop("_lines"), panel_top=b1.top)
        out.update(best)
        # 입력칸을 하나씩 따로 읽은 결과가 있으면 그것을 우선 (통째 인식은 흰 입력칸 글자를 자주 놓침)
        tf = read_tool_fields(img, boxes, cfg)
        if tf.get("code"):
            out["code"] = tf["code"]
        if tf.get("month_day"):
            out["month_day"] = tf["month_day"]
        nb = tf.get("name_box", "")
        out["name_box"] = nb
        if nb and not out["name"]:
            out["name"] = nb     # 범례(전체 이름)를 못 읽었을 때만 입력칸 이름(잘려 있을 수 있음)
        LAST_TITLE.update(result=dict(out))
        if not (out["code"] and out["name"]):
            log.info("종목 읽기 일부 실패: %s", " | ".join(t for t, _ in LAST_TITLE.get("lines", [])))
    except Exception as e:
        LAST_TITLE["error"] = str(e)
        log.warning("종목 읽기 오류: %s", e)
    return out


def save_title_debug(out_dir: Path, stem: str) -> Path | None:
    """종목명 읽기 확인용: 글자 인식에 넣은 그림과 읽은 글자."""
    if LAST_TITLE.get("image") is None:
        return None
    out_dir.mkdir(parents=True, exist_ok=True)
    LAST_TITLE["image"].save(out_dir / f"{stem}_title.png")
    for k, c in (LAST_TITLE.get("fields") or {}).items():
        prepare_gray(_unhighlight(c), 4).save(out_dir / f"{stem}_field_{k}.png")   # 글자 인식에 넣은 모양
    if LAST_QUOTE.get("crop") is not None:
        LAST_QUOTE["crop"].save(out_dir / f"{stem}_quote.png")
    f = out_dir / f"{stem}_title.txt"
    f.write_text("결과: %s\nwinocr: %s\n시세 줄 읽은 글자: %s\n" % (LAST_TITLE.get("result"), _ocr_ok(), LAST_QUOTE.get("text"))
                 + f"입력칸 따로 읽기: {LAST_TITLE.get('fields_text')}\n"
                 + f"1번 패널 위쪽 y={LAST_TITLE.get('panel_top')} (아래 y 는 3배 확대 기준)\n"
                 + "\n".join(f"y{y:5.0f}: {t}" for t, y in LAST_TITLE.get("lines", [])), encoding="utf-8")
    return f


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
