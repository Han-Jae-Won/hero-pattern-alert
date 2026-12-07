"""패턴 라벨링 도구 (2단계).

  python label_tool.py            라벨 없는 것부터 보기
  python label_tool.py --all      전체 보기

단축키
  1 : 패턴 맞음     0 : 아님     2 : 애매 (학습에서 제외)
  ← / → : 이전 / 다음      Delete : 이 이미지 라벨 지우기
  마우스 왼쪽 클릭 : 패턴 기준 위치(그 시점의 봉) 지정
  마우스 오른쪽 클릭 : 기준 위치 지우기 (= 최신 봉 기준)
라벨은 누르는 즉시 captures/labels.csv 에 저장됩니다.
"""
from __future__ import annotations

import argparse
import sys
import tkinter as tk
from pathlib import Path
from tkinter import messagebox

from PIL import Image, ImageTk

import features
import labels_io as L
from capture import load_config

BASE = Path(__file__).resolve().parent
COLORS = {"1": "#d62728", "0": "#1f77b4", "2": "#888888", "": "#444444"}
PANEL_COLORS = ["#ff00ff", "#00aa00", "#ff8800"]


class App:
    def __init__(self, master, rows, labels, root_dir, only_unlabeled):
        self.m = master
        self.rows = rows
        self.labels = labels
        self.root_dir = root_dir
        self.only_unlabeled = tk.BooleanVar(value=only_unlabeled)
        self.i = 0
        self.img = None
        self.scale = 1.0
        self.pattern_x = None  # 이번 이미지에서 클릭한 위치(전체 이미지 픽셀)

        master.title("패턴 라벨링")
        master.geometry("1400x900")

        top = tk.Frame(master)
        top.pack(fill="x", padx=8, pady=4)
        self.lbl_prog = tk.Label(top, font=("맑은 고딕", 11))
        self.lbl_prog.pack(side="left")
        tk.Checkbutton(top, text="라벨 없는 것만", variable=self.only_unlabeled,
                       command=self.jump_first).pack(side="right")

        self.canvas = tk.Canvas(master, bg="white", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True, padx=8)
        self.canvas.bind("<Configure>", lambda e: self.draw())
        self.canvas.bind("<Button-1>", self.on_click)
        self.canvas.bind("<Button-3>", self.on_rclick)

        self.lbl_info = tk.Label(master, justify="left", anchor="w", font=("맑은 고딕", 10))
        self.lbl_info.pack(fill="x", padx=8, pady=(6, 2))
        btns = tk.Frame(master)
        btns.pack(pady=4)
        for text, cmd in [("◀ 이전", self.prev), ("패턴 맞음 (1)", lambda: self.set_label("1")),
                          ("아님 (0)", lambda: self.set_label("0")),
                          ("애매 (2)", lambda: self.set_label("2")),
                          ("다음 ▶", self.next)]:
            tk.Button(btns, text=text, command=cmd, width=14, font=("맑은 고딕", 10)).pack(side="left", padx=3)
        self.lbl_state = tk.Label(master, font=("맑은 고딕", 14, "bold"))
        self.lbl_state.pack(pady=(0, 6))

        for k, v in (("1", "1"), ("0", "0"), ("2", "2"),
                     ("<KP_1>", "1"), ("<KP_0>", "0"), ("<KP_2>", "2")):
            master.bind(k, lambda e, v=v: self.set_label(v))
        master.bind("<Left>", lambda e: self.prev())
        master.bind("<Right>", lambda e: self.next())
        master.bind("<Delete>", lambda e: self.clear_label())

        self.jump_first()

    # ------------------------------------------------------------ 이동
    def visible(self, idx, d=+1):
        # '라벨 없는 것만'은 앞으로 갈 때만 적용 (뒤로 가서 고치기는 항상 가능)
        if d < 0 or not self.only_unlabeled.get():
            return True
        return self.rows[idx]["image"] not in self.labels

    def jump_first(self):
        for idx in range(len(self.rows)):
            if self.visible(idx):
                self.load(idx)
                return
        self.load(min(self.i, len(self.rows) - 1))
        if self.only_unlabeled.get():
            self.lbl_state.config(text="라벨 안 붙인 이미지가 없습니다 (체크를 끄면 전체 보기)",
                                  fg="#2ca02c")

    def step(self, d):
        idx = self.i + d
        while 0 <= idx < len(self.rows):
            if self.visible(idx, d):
                self.load(idx)
                return True
            idx += d
        return False

    def next(self):
        if not self.step(+1):
            self.lbl_state.config(text=self.lbl_state.cget("text") + "   ·   마지막 이미지입니다")

    def prev(self):
        self.step(-1)

    # ------------------------------------------------------------ 표시
    def load(self, idx):
        self.i = idx
        row = self.rows[idx]
        self.img = Image.open(BASE / row["image"]).convert("RGB")
        lab = self.labels.get(row["image"])
        px = lab.get("pattern_x") if lab else ""
        self.pattern_x = int(float(px)) if px not in (None, "") else None
        self.refresh_features()
        self.draw()

    def refresh_features(self):
        row = self.rows[self.i]
        try:
            self.feats = L.compute_for(BASE, row, self.pattern_x, self.img)
        except Exception as e:  # 특징 계산 실패해도 라벨은 붙일 수 있게
            self.feats = {}
            print("특징값 계산 실패:", e)

    def draw(self):
        if self.img is None:
            return
        cw, ch = self.canvas.winfo_width(), self.canvas.winfo_height()
        if cw < 10 or ch < 10:
            return
        W, H = self.img.size
        self.scale = min(cw / W, ch / H)
        disp = self.img.resize((max(1, int(W * self.scale)), max(1, int(H * self.scale))), Image.LANCZOS)
        self.tkimg = ImageTk.PhotoImage(disp)
        c = self.canvas
        c.delete("all")
        c.create_image(0, 0, anchor="nw", image=self.tkimg)
        s = self.scale
        row = self.rows[self.i]
        boxes = L.boxes_of(row)
        for k, b in enumerate(boxes[:3]):
            c.create_rectangle(b.left * s, b.top * s, b.right * s, b.bottom * s,
                               outline=PANEL_COLORS[k], width=1)
        # 기준 위치 + 최근 구간 표시
        xu = self.feats.get("x_used")
        if xu not in (None, "") and boxes:
            top, bot = boxes[0].top * s, boxes[min(2, len(boxes) - 1)].bottom * s
            x0 = (int(xu) - features.WINDOW_PX) * s
            c.create_rectangle(x0, top, int(xu) * s, bot, outline="", fill="#ffff00",
                               stipple="gray25")
            color = "#d62728" if self.pattern_x is not None else "#555555"
            c.create_line(int(xu) * s, top, int(xu) * s, bot, fill=color, width=2,
                          dash=() if self.pattern_x is not None else (4, 3))
        self.update_text()

    def update_text(self):
        row = self.rows[self.i]
        n_lab = sum(1 for r in self.rows if r["image"] in self.labels)
        n_pos = sum(1 for r in self.rows if self.labels.get(r["image"], {}).get("label") == "1")
        self.lbl_prog.config(text=f"{self.i + 1} / {len(self.rows)}   |   라벨 완료 {n_lab}개 "
                                  f"(패턴 {n_pos}개)")
        src = row.get("window_title", "") if row.get("bar") == "import" else ""
        f = self.feats
        fx = "기준 위치: " + ("클릭한 위치" if self.pattern_x is not None else "최신 봉(자동)")
        feat_txt = "    ".join(f"{features.FEATURE_KO[k]} {f.get(k, '-')}" for k in features.FEATURE_NAMES)
        self.lbl_info.config(text=f"{row.get('date', '')} {row.get('bar', '')}  {row.get('code', '')} "
                                  f"{row.get('name', '')}  {src}    ({row['image']})\n{fx}    |    {feat_txt}")
        lab = self.labels.get(row["image"], {}).get("label", "")
        self.lbl_state.config(text=f"현재 라벨: {L.LABEL_KO.get(lab, '없음')}", fg=COLORS.get(lab, "#444"))

    # ------------------------------------------------------------ 입력
    def to_img_x(self, ex):
        return int(ex / self.scale) if self.scale else None

    def on_click(self, e):
        self.pattern_x = self.to_img_x(e.x)
        self.refresh_features()
        self._update_saved_position()
        self.draw()

    def on_rclick(self, e):
        self.pattern_x = None
        self.refresh_features()
        self._update_saved_position()
        self.draw()

    def _update_saved_position(self):
        """이미 라벨이 있으면 위치만 바꿔 다시 저장."""
        img = self.rows[self.i]["image"]
        if img in self.labels:
            old = self.labels[img]
            self.labels[img] = L.make_label(img, old["label"], self.pattern_x, self.feats, old.get("note", ""))
            self.save()

    def set_label(self, v):
        img = self.rows[self.i]["image"]
        note = self.labels.get(img, {}).get("note", "")
        self.labels[img] = L.make_label(img, v, self.pattern_x, self.feats, note)
        self.save()
        self.update_text()
        self.m.after(150, self.next)

    def clear_label(self):
        img = self.rows[self.i]["image"]
        if img in self.labels:
            del self.labels[img]
            self.save()
            self.update_text()

    def save(self):
        try:
            L.save_labels(self.root_dir, self.labels)
        except PermissionError:
            messagebox.showerror("저장 실패", "labels.csv 가 엑셀 등에서 열려 있으면 닫고 다시 눌러 주세요.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--all", action="store_true", help="라벨 붙인 것도 처음부터 모두 보기")
    args = ap.parse_args()
    try:  # 고해상도 화면에서 흐릿하게 보이지 않도록
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    cfg = load_config(BASE / "config.yaml")
    root_dir = BASE / cfg.get("output_dir", "captures")
    rows = L.load_index(BASE, root_dir)
    if not rows:
        print("라벨 붙일 이미지가 없습니다. run.bat 으로 캡처하거나 import.bat 으로 스크린샷을 가져오세요.")
        return 1
    labels = L.load_labels(root_dir)
    master = tk.Tk()
    App(master, rows, labels, root_dir, only_unlabeled=not args.all)
    master.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
