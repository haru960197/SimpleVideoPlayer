#!/usr/bin/env python3
"""実験用 模範動画視聴プレーヤー."""

from __future__ import annotations

import argparse
import math
import re
import sys
import time
import tkinter as tk
from pathlib import Path
from typing import Any

import cv2
import yaml
from PIL import Image, ImageTk

BASE_DIR = Path(__file__).resolve().parent

REQUIRED_KEYS = (
    "video_dir",
    "extensions",
    "speeds",
    "default_speed",
    "loop",
    "autoplay",
    "wrap_around",
    "display_size",
    "fullscreen",
    "font_size_title",
    "font_size_status",
    "background_color",
    "text_color",
)


def load_config(config_path: str | Path) -> dict[str, Any]:
    """YAML設定ファイルを読み込み、バリデーションを行って返す."""
    path = Path(config_path)
    if not path.is_absolute():
        path = BASE_DIR / path
    if not path.is_file():
        raise FileNotFoundError(f"設定ファイルが見つかりません: {path}")

    with path.open("r", encoding="utf-8") as f:
        config = yaml.safe_load(f)

    if not isinstance(config, dict):
        raise ValueError(f"設定ファイルの形式が不正です: {path}")

    missing = [key for key in REQUIRED_KEYS if key not in config]
    if missing:
        raise ValueError(f"設定ファイルに必須項目が不足しています: {', '.join(missing)}")

    raw_speeds = config["speeds"]
    if not isinstance(raw_speeds, list) or not raw_speeds:
        raise ValueError("config の speeds は1つ以上の数値リストで指定してください。")

    try:
        speeds = sorted({float(s) for s in raw_speeds})
    except (TypeError, ValueError) as exc:
        raise ValueError("config の speeds には数値のみを指定してください。") from exc

    if any(s <= 0 or math.isnan(s) or math.isinf(s) for s in speeds):
        raise ValueError("config の speeds は正の有限数で指定してください。")

    try:
        default_speed = float(config["default_speed"])
    except (TypeError, ValueError) as exc:
        raise ValueError("config の default_speed は数値で指定してください。") from exc

    if default_speed not in speeds:
        raise ValueError(
            f"default_speed ({default_speed}) は speeds ({speeds}) の中に含まれている必要があります。"
        )

    video_dir = Path(str(config["video_dir"]))
    if not video_dir.is_absolute():
        video_dir = BASE_DIR / video_dir

    extensions = [
        ext.lower() if str(ext).startswith(".") else f".{str(ext).lower()}"
        for ext in config["extensions"]
    ]

    display_size = int(config["display_size"])
    if display_size <= 0:
        raise ValueError("config の display_size は正の整数で指定してください。")

    return {
        **config,
        "video_dir": video_dir,
        "extensions": extensions,
        "speeds": speeds,
        "default_speed": default_speed,
        "display_size": display_size,
        "loop": bool(config["loop"]),
        "autoplay": bool(config["autoplay"]),
        "wrap_around": bool(config["wrap_around"]),
        "fullscreen": bool(config["fullscreen"]),
        "font_size_title": int(config["font_size_title"]),
        "font_size_status": int(config["font_size_status"]),
    }


def _natural_sort_key(path: Path) -> list[int | str]:
    parts = re.split(r"(\d+)", path.name.lower())
    return [int(part) if part.isdigit() else part for part in parts]


def list_videos(video_dir: Path, extensions: list[str]) -> list[Path]:
    """指定ディレクトリ内の対象動画ファイルを自然順で列挙する."""
    if not video_dir.is_dir():
        raise FileNotFoundError(f"動画ディレクトリが見つかりません: {video_dir}")

    ext_set = set(extensions)
    videos = [
        p for p in video_dir.iterdir()
        if p.is_file() and p.suffix.lower() in ext_set
    ]
    videos.sort(key=_natural_sort_key)

    if not videos:
        raise ValueError(
            f"動画ディレクトリに対象ファイルがありません ({video_dir}, 対象拡張子: {sorted(ext_set)})"
        )
    return videos


def load_frames(video_path: Path, display_size: int) -> tuple[list[Image.Image], float]:
    """動画の全フレームをリサイズ済み PIL Image のリストとして読み込む."""
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return [], 30.0

    try:
        fps = float(cap.get(cv2.CAP_PROP_FPS))
        if fps <= 0 or math.isnan(fps) or math.isinf(fps):
            fps = 30.0

        frames: list[Image.Image] = []
        resample = getattr(Image, "Resampling", Image).BILINEAR

        while True:
            ok, bgr = cap.read()
            if not ok or bgr is None:
                break
            rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
            img = Image.fromarray(rgb)
            w, h = img.size
            if w > 0 and h > 0:
                scale = display_size / max(w, h)
                new_w = max(1, round(w * scale))
                new_h = max(1, round(h * scale))
                if (new_w, new_h) != (w, h):
                    img = img.resize((new_w, new_h), resample)
            frames.append(img)

        return frames, fps
    finally:
        cap.release()


def _format_speed(speed: float) -> str:
    return f"{speed:g}"


class Player(tk.Tk):
    """キーボード中心のシンプルな実験用動画プレーヤー."""

    def __init__(self, config: dict[str, Any], videos: list[Path]) -> None:
        super().__init__()
        self.config_data = config
        self.videos = videos

        self.speeds: list[float] = config["speeds"]
        self.default_speed: float = config["default_speed"]
        self.default_speed_idx = self.speeds.index(self.default_speed)
        self.speed_idx = self.default_speed_idx

        self.loop: bool = config["loop"]
        self.autoplay: bool = config["autoplay"]
        self.wrap_around: bool = config["wrap_around"]
        self.display_size: int = config["display_size"]

        bg = config["background_color"]
        fg = config["text_color"]

        self.title("Video Player")
        self.configure(bg=bg)
        if config["fullscreen"]:
            self.attributes("-fullscreen", True)

        self.current_index = 0
        self.frames: list[Image.Image] = []
        self.fps = 30.0
        self.pos = 0.0
        self.playing = False
        self.last_time = time.perf_counter()
        self.current_frame_idx = -1
        self._current_photo: ImageTk.PhotoImage | None = None
        self._after_id: str | None = None

        self._build_ui(bg, fg, config["font_size_title"], config["font_size_status"])
        self._bind_keys()

        self.open_index(0)
        self.focus_force()
        self.after(50, self.focus_force)
        self._schedule_tick(1)

    def _build_ui(self, bg: str, fg: str, title_size: int, status_size: int) -> None:
        top_frame = tk.Frame(self, bg=bg, padx=24, pady=16)
        top_frame.pack(fill=tk.X)

        self.filename_label = tk.Label(
            top_frame,
            text="",
            bg=bg,
            fg=fg,
            font=("Sans", title_size, "bold"),
            anchor="center",
        )
        self.filename_label.pack(fill=tk.X)

        self.counter_label = tk.Label(
            top_frame,
            text="",
            bg=bg,
            fg="#AAAAAA",
            font=("Sans", max(12, status_size - 2)),
            anchor="center",
        )
        self.counter_label.pack(fill=tk.X, pady=(4, 0))

        center_frame = tk.Frame(self, bg=bg, padx=24, pady=8)
        center_frame.pack(expand=True, fill=tk.BOTH)

        self.video_label = tk.Label(
            center_frame,
            bg=bg,
            fg="#FF6666",
            font=("Sans", status_size),
        )
        self.video_label.pack(expand=True)

        bottom_frame = tk.Frame(self, bg=bg, padx=24, pady=16)
        bottom_frame.pack(fill=tk.X)

        self.status_label = tk.Label(
            bottom_frame,
            text="",
            bg=bg,
            fg=fg,
            font=("Sans", status_size),
            anchor="center",
        )
        self.status_label.pack(fill=tk.X)

        hint_size = max(10, status_size - 4)
        self.hint_label = tk.Label(
            bottom_frame,
            text="Space: 再生/停止   ↑↓: 速度変更   ←→: 前/次の動画   Esc / Q: 終了",
            bg=bg,
            fg="#888888",
            font=("Sans", hint_size),
            anchor="center",
        )
        self.hint_label.pack(fill=tk.X, pady=(6, 0))

    def _bind_keys(self) -> None:
        self.bind("<space>", self._on_toggle_play)
        self.bind("<Up>", self._on_speed_up)
        self.bind("<Down>", self._on_speed_down)
        self.bind("<Right>", self._on_next_video)
        self.bind("<Left>", self._on_prev_video)
        self.bind("<Escape>", self._on_quit)
        self.bind("<q>", self._on_quit)
        self.bind("<Q>", self._on_quit)
        self.protocol("WM_DELETE_WINDOW", self._quit)

    @property
    def current_speed(self) -> float:
        return self.speeds[self.speed_idx]

    def open_index(self, index: int) -> None:
        total = len(self.videos)
        if self.wrap_around:
            index %= total
        else:
            if index < 0 or index >= total:
                return

        self.current_index = index
        video_path = self.videos[self.current_index]

        # 動画切替時に速度をデフォルト値へ戻す
        self.speed_idx = self.default_speed_idx
        self.pos = 0.0
        self.current_frame_idx = -1
        self._current_photo = None
        self.last_time = time.perf_counter()

        self.frames, self.fps = load_frames(video_path, self.display_size)
        self.playing = self.autoplay and bool(self.frames)

        self.filename_label.config(text=video_path.name)
        self.counter_label.config(text=f"{self.current_index + 1} / {total}")

        if self.frames:
            self._show_frame(0)
        else:
            self.video_label.config(image="", text=f"読み込みに失敗しました: {video_path.name}")

        self._update_status_label()

    def _show_frame(self, frame_idx: int) -> None:
        if frame_idx == self.current_frame_idx or not self.frames:
            return
        self.current_frame_idx = frame_idx
        photo = ImageTk.PhotoImage(self.frames[frame_idx])
        self._current_photo = photo
        self.video_label.config(image=photo, text="")

    def _update_status_label(self) -> None:
        if not self.frames:
            state_text = "■ 読込エラー"
        elif self.playing:
            state_text = "▶ 再生中"
        else:
            state_text = "⏸ 停止"

        speed_parts = [
            f"[x{_format_speed(s)}]" if i == self.speed_idx else f"x{_format_speed(s)}"
            for i, s in enumerate(self.speeds)
        ]
        speed_text = "  ".join(speed_parts)
        self.status_label.config(text=f"{state_text}   |   速度: {speed_text}")

    def _on_toggle_play(self, _event: tk.Event | None = None) -> str:
        if not self.frames:
            return "break"
        if not self.playing and not self.loop:
            duration = len(self.frames) / self.fps
            if self.pos >= duration:
                self.pos = 0.0
        self.playing = not self.playing
        self.last_time = time.perf_counter()
        self._update_status_label()
        return "break"

    def _on_speed_up(self, _event: tk.Event | None = None) -> str:
        if self.speed_idx < len(self.speeds) - 1:
            self._advance_pos_before_speed_change()
            self.speed_idx += 1
            self._update_status_label()
        return "break"

    def _on_speed_down(self, _event: tk.Event | None = None) -> str:
        if self.speed_idx > 0:
            self._advance_pos_before_speed_change()
            self.speed_idx -= 1
            self._update_status_label()
        return "break"

    def _advance_pos_before_speed_change(self) -> None:
        now = time.perf_counter()
        if self.playing and self.frames:
            self.pos += (now - self.last_time) * self.current_speed
        self.last_time = now

    def _on_next_video(self, _event: tk.Event | None = None) -> str:
        self.open_index(self.current_index + 1)
        return "break"

    def _on_prev_video(self, _event: tk.Event | None = None) -> str:
        self.open_index(self.current_index - 1)
        return "break"

    def _on_quit(self, _event: tk.Event | None = None) -> str:
        self._quit()
        return "break"

    def _quit(self) -> None:
        if self._after_id is not None:
            try:
                self.after_cancel(self._after_id)
            except tk.TclError:
                pass
            self._after_id = None
        self.destroy()

    def _schedule_tick(self, delay_ms: int) -> None:
        if self._after_id is None:
            self._after_id = self.after(delay_ms, self._tick)

    def _tick(self) -> None:
        self._after_id = None
        now = time.perf_counter()

        if self.playing and self.frames:
            dt = now - self.last_time
            self.last_time = now
            self.pos += dt * self.current_speed

            num_frames = len(self.frames)
            duration = num_frames / self.fps

            if self.loop:
                if duration > 0:
                    self.pos %= duration
                frame_idx = min(int(self.pos * self.fps), num_frames - 1)
            else:
                if self.pos >= duration:
                    self.pos = duration
                    frame_idx = num_frames - 1
                    self.playing = False
                    self._update_status_label()
                else:
                    frame_idx = min(int(self.pos * self.fps), num_frames - 1)

            self._show_frame(frame_idx)
            delay_ms = max(1, int(1000 / self.fps / 2))
        else:
            self.last_time = now
            delay_ms = 50

        self._schedule_tick(delay_ms)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="実験用 模範動画視聴プレーヤー")
    parser.add_argument(
        "--config",
        default="config/config.yaml",
        help="YAML設定ファイルのパス (デフォルト: config/config.yaml)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        config = load_config(args.config)
        videos = list_videos(config["video_dir"], config["extensions"])
    except (FileNotFoundError, ValueError, yaml.YAMLError) as exc:
        print(f"設定または動画の読み込みエラー: {exc}", file=sys.stderr)
        return 1

    app = Player(config, videos)
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
