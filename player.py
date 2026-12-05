#!/usr/bin/env python3
"""実験用 模範動画視聴プレーヤー."""

from __future__ import annotations

import argparse
from itertools import zip_longest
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


def _parse_non_negative_float(value: Any, label: str) -> float:
    """真偽値を除外して非負の有限浮動小数点数をパースする."""
    if isinstance(value, bool):
        raise ValueError(f"config の {label} には数値を指定してください。")
    try:
        parsed = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"config の {label} には数値を指定してください。") from exc
    if parsed < 0 or math.isnan(parsed) or math.isinf(parsed):
        raise ValueError(f"config の {label} は 0 以上の有限数で指定してください。")
    return parsed


def _parse_trim_by_speed(
    raw_trim: Any, speeds: list[float]
) -> dict[float, tuple[float, float]]:
    """速度ごとの前後カット秒数設定をパース・検証する."""
    if raw_trim is None:
        return {s: (0.0, 0.0) for s in speeds}
    if not isinstance(raw_trim, dict):
        raise ValueError("config の trim_by_speed は速度をキーとしたマップ形式で指定してください。")

    parsed: dict[float, tuple[float, float]] = {}
    for raw_k, raw_v in raw_trim.items():
        if isinstance(raw_k, bool):
            raise ValueError("config の trim_by_speed のキーには正の数値を指定してください。")
        try:
            speed_key = float(raw_k)
        except (TypeError, ValueError) as exc:
            raise ValueError("config の trim_by_speed のキーには数値を指定してください。") from exc
        if speed_key <= 0 or math.isnan(speed_key) or math.isinf(speed_key):
            raise ValueError("config の trim_by_speed のキーは正の有限数で指定してください。")

        if isinstance(raw_v, dict):
            unknown_keys = set(raw_v.keys()) - {"start", "end"}
            if unknown_keys:
                raise ValueError(
                    f"trim_by_speed[{speed_key}] に不明なキーが含まれています: {', '.join(sorted(map(str, unknown_keys)))}"
                )
            start = _parse_non_negative_float(
                raw_v.get("start", 0.0), f"trim_by_speed[{speed_key}].start"
            )
            end = _parse_non_negative_float(
                raw_v.get("end", 0.0), f"trim_by_speed[{speed_key}].end"
            )
            parsed[speed_key] = (start, end)
        elif isinstance(raw_v, (int, float)) and not isinstance(raw_v, bool):
            val = _parse_non_negative_float(raw_v, f"trim_by_speed[{speed_key}]")
            parsed[speed_key] = (val, val)
        else:
            raise ValueError(
                f"config の trim_by_speed[{speed_key}] は数値または {{start, end}} で指定してください。"
            )

    return {s: parsed.get(s, (0.0, 0.0)) for s in speeds}


def _parse_class_rotation(raw_rotation: Any) -> dict[str, Any]:
    """クラス別ローテーション再生設定をパース・検証する."""
    defaults: dict[str, Any] = {
        "enabled": False,
        "classes": [],
        "separator": "_",
        "include_unmatched": True,
    }
    if raw_rotation is None:
        return defaults
    if isinstance(raw_rotation, bool):
        return {**defaults, "enabled": raw_rotation}
    if not isinstance(raw_rotation, dict):
        raise ValueError(
            "config の class_rotation はマップ形式または真偽値で指定してください。"
        )

    allowed_keys = {"enabled", "classes", "separator", "include_unmatched"}
    unknown_keys = set(raw_rotation.keys()) - allowed_keys
    if unknown_keys:
        raise ValueError(
            f"class_rotation に不明なキーが含まれています: {', '.join(sorted(map(str, unknown_keys)))}"
        )

    raw_enabled = raw_rotation.get("enabled", True)
    enabled = True if raw_enabled is None else raw_enabled
    if not isinstance(enabled, bool):
        raise ValueError("config の class_rotation.enabled には真偽値 (true / false) を指定してください。")

    raw_classes = raw_rotation.get("classes")
    classes: list[str] = []
    if raw_classes is not None:
        if not isinstance(raw_classes, list):
            raise ValueError("config の class_rotation.classes は文字列のリストで指定してください。")
        seen_lower: set[str] = set()
        for item in raw_classes:
            if not isinstance(item, str):
                raise ValueError("config の class_rotation.classes の各要素は文字列で指定してください。")
            stripped = item.strip()
            if not stripped:
                raise ValueError("config の class_rotation.classes に空文字列は指定できません。")
            key = stripped.lower()
            if key in seen_lower:
                raise ValueError(
                    f"config の class_rotation.classes に重複したクラス名があります: {stripped}"
                )
            seen_lower.add(key)
            classes.append(stripped)

    raw_separator = raw_rotation.get("separator", "_")
    if raw_separator is None:
        separator = "_"
    elif isinstance(raw_separator, str):
        separator = raw_separator
    else:
        raise ValueError("config の class_rotation.separator は文字列で指定してください。")

    raw_include_unmatched = raw_rotation.get("include_unmatched", True)
    if raw_include_unmatched is None:
        include_unmatched = True
    elif isinstance(raw_include_unmatched, bool):
        include_unmatched = raw_include_unmatched
    else:
        raise ValueError(
            "config の class_rotation.include_unmatched には真偽値 (true / false) を指定してください。"
        )

    return {
        "enabled": enabled,
        "classes": classes,
        "separator": separator,
        "include_unmatched": include_unmatched,
    }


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

    trim_by_speed = _parse_trim_by_speed(config.get("trim_by_speed"), speeds)
    class_rotation = _parse_class_rotation(config.get("class_rotation"))

    return {
        **config,
        "video_dir": video_dir,
        "extensions": extensions,
        "speeds": speeds,
        "default_speed": default_speed,
        "trim_by_speed": trim_by_speed,
        "class_rotation": class_rotation,
        "display_size": display_size,
        "loop": bool(config["loop"]),
        "autoplay": bool(config["autoplay"]),
        "wrap_around": bool(config["wrap_around"]),
        "fullscreen": bool(config["fullscreen"]),
        "font_size_title": int(config["font_size_title"]),
        "font_size_status": int(config["font_size_status"]),
    }


def _natural_sort_key_str(text: str) -> list[int | str]:
    parts = re.split(r"(\d+)", text.lower())
    return [int(part) if part.isdigit() else part for part in parts]


def _natural_sort_key(path: Path) -> list[int | str]:
    return _natural_sort_key_str(path.name)


def order_videos_by_class_rotation(
    videos: list[Path],
    classes: list[str],
    separator: str = "_",
    include_unmatched: bool = True,
) -> list[Path]:
    """動画リストをクラスごとのラウンドロビン順（ローテーション順）に並べ替える."""
    sorted_videos = sorted(videos, key=_natural_sort_key)
    sep_lower = separator.lower()

    if classes:
        class_order = [c.lower() for c in classes]
        match_candidates = sorted(class_order, key=len, reverse=True)
        buckets: dict[str, list[Path]] = {c: [] for c in class_order}
        unmatched: list[Path] = []

        for video in sorted_videos:
            stem_lower = video.stem.lower()
            matched_class: str | None = None
            for cls in match_candidates:
                if sep_lower:
                    if stem_lower == cls or stem_lower.startswith(cls + sep_lower):
                        matched_class = cls
                        break
                else:
                    if stem_lower.startswith(cls):
                        matched_class = cls
                        break
            if matched_class is not None:
                buckets[matched_class].append(video)
            else:
                unmatched.append(video)

        ordered: list[Path] = [
            video
            for group in zip_longest(*(buckets[c] for c in class_order))
            for video in group
            if video is not None
        ]
        if include_unmatched:
            ordered.extend(unmatched)
        return ordered

    auto_buckets: dict[str, list[Path]] = {}
    for video in sorted_videos:
        stem_lower = video.stem.lower()
        if sep_lower:
            cls_key = stem_lower.split(sep_lower, 1)[0]
        else:
            match = re.match(r"^([^\d]+)", stem_lower)
            cls_key = match.group(1) if match else stem_lower
        auto_buckets.setdefault(cls_key, []).append(video)

    sorted_keys = sorted(auto_buckets.keys(), key=_natural_sort_key_str)
    return [
        video
        for group in zip_longest(*(auto_buckets[k] for k in sorted_keys))
        for video in group
        if video is not None
    ]


def list_videos(
    video_dir: Path,
    extensions: list[str],
    class_rotation: dict[str, Any] | None = None,
) -> list[Path]:
    """指定ディレクトリ内の対象動画ファイルを並べて列挙する."""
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

    if class_rotation and class_rotation.get("enabled"):
        videos = order_videos_by_class_rotation(
            videos,
            classes=class_rotation.get("classes", []),
            separator=class_rotation.get("separator", "_"),
            include_unmatched=class_rotation.get("include_unmatched", True),
        )
        if not videos:
            raise ValueError(
                f"class_rotation の設定に一致する動画がありません ({video_dir}, classes: {class_rotation.get('classes', [])})"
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


def compute_trim_frame_range(
    num_frames: int, fps: float, trim_start: float, trim_end: float
) -> tuple[int, int]:
    """前後カット秒数から再生するフレーム範囲 [start_frame, end_frame_excl) を計算する."""
    if num_frames <= 0:
        return 0, 0
    start_frame = int(round(trim_start * fps))
    end_cut_frames = int(round(trim_end * fps))
    end_frame_excl = num_frames - end_cut_frames
    if start_frame >= end_frame_excl:
        center = max(0, min(num_frames - 1, (start_frame + end_frame_excl) // 2))
        return center, center + 1
    return max(0, start_frame), min(num_frames, end_frame_excl)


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
        self.trim_by_speed: dict[float, tuple[float, float]] = config["trim_by_speed"]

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
            text="Space: 再生/停止  ↑↓(Num8/2): 速度  ←→(Num4/6): 前/次  Esc/Q: 終了",
            bg=bg,
            fg="#888888",
            font=("Sans", hint_size),
            anchor="center",
        )
        self.hint_label.pack(fill=tk.X, pady=(6, 0))

    def _bind_keys(self) -> None:
        self.bind("<space>", self._on_toggle_play)
        for seq in ("<Up>", "<KP_Up>", "<KP_8>"):
            self.bind(seq, self._on_speed_up)
        for seq in ("<Down>", "<KP_Down>", "<KP_2>"):
            self.bind(seq, self._on_speed_down)
        for seq in ("<Right>", "<KP_Right>", "<KP_6>"):
            self.bind(seq, self._on_next_video)
        for seq in ("<Left>", "<KP_Left>", "<KP_4>"):
            self.bind(seq, self._on_prev_video)
        self.bind("<Escape>", self._on_quit)
        self.bind("<q>", self._on_quit)
        self.bind("<Q>", self._on_quit)
        self.protocol("WM_DELETE_WINDOW", self._quit)

    @property
    def current_speed(self) -> float:
        return self.speeds[self.speed_idx]

    def _current_trim_bounds(self) -> tuple[int, int, float, float]:
        """現在の再生速度に応じたフレーム範囲と秒数範囲を返す."""
        trim_start, trim_end = self.trim_by_speed.get(self.current_speed, (0.0, 0.0))
        start_frame, end_frame_excl = compute_trim_frame_range(
            len(self.frames), self.fps, trim_start, trim_end
        )
        start_sec = start_frame / self.fps
        end_sec = end_frame_excl / self.fps
        return start_frame, end_frame_excl, start_sec, end_sec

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
        self.current_frame_idx = -1
        self._current_photo = None
        self.last_time = time.perf_counter()

        self.frames, self.fps = load_frames(video_path, self.display_size)
        self.playing = self.autoplay and bool(self.frames)

        self.filename_label.config(text=video_path.name)
        self.counter_label.config(text=f"{self.current_index + 1} / {total}")

        if self.frames:
            start_frame, _, start_sec, _ = self._current_trim_bounds()
            self.pos = start_sec
            self._show_frame(start_frame)
        else:
            self.pos = 0.0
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
            start_frame, _, start_sec, end_sec = self._current_trim_bounds()
            if self.pos >= end_sec:
                self.pos = start_sec
                self._show_frame(start_frame)
        self.playing = not self.playing
        self.last_time = time.perf_counter()
        self._update_status_label()
        return "break"

    def _change_speed(self, delta: int) -> None:
        new_idx = self.speed_idx + delta
        if not (0 <= new_idx < len(self.speeds)):
            return
        self._advance_pos_before_speed_change()
        self.speed_idx = new_idx
        if self.frames:
            start_frame, end_frame_excl, start_sec, end_sec = self._current_trim_bounds()
            if self.pos < start_sec:
                self.pos = start_sec
            elif self.pos >= end_sec:
                self.pos = start_sec if self.loop else end_sec

            if self.pos >= end_sec:
                frame_idx = end_frame_excl - 1
            else:
                frame_idx = min(
                    start_frame + int((self.pos - start_sec) * self.fps),
                    end_frame_excl - 1,
                )
            self._show_frame(frame_idx)
        self._update_status_label()

    def _on_speed_up(self, _event: tk.Event | None = None) -> str:
        self._change_speed(1)
        return "break"

    def _on_speed_down(self, _event: tk.Event | None = None) -> str:
        self._change_speed(-1)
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

            start_frame, end_frame_excl, start_sec, end_sec = self._current_trim_bounds()
            seg_duration = end_sec - start_sec

            if self.loop:
                offset = (self.pos - start_sec) % seg_duration if seg_duration > 0 else 0.0
                self.pos = start_sec + offset
                frame_idx = min(
                    start_frame + int(offset * self.fps),
                    end_frame_excl - 1,
                )
            else:
                if self.pos >= end_sec:
                    self.pos = end_sec
                    frame_idx = end_frame_excl - 1
                    self.playing = False
                    self._update_status_label()
                else:
                    if self.pos < start_sec:
                        self.pos = start_sec
                    frame_idx = min(
                        start_frame + int((self.pos - start_sec) * self.fps),
                        end_frame_excl - 1,
                    )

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
        videos = list_videos(
            config["video_dir"],
            config["extensions"],
            config["class_rotation"],
        )
    except (FileNotFoundError, ValueError, yaml.YAMLError) as exc:
        print(f"設定または動画の読み込みエラー: {exc}", file=sys.stderr)
        return 1

    app = Player(config, videos)
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
