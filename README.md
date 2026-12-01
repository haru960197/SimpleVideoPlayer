# 実験用 模範動画視聴プレーヤー

キーボード中心で素早く操作できるシンプルな動画プレーヤーです。

## セットアップ

Python 仮想環境（`.venv`）を作成し、必要なパッケージをインストールします。

```bash
./setup.sh
```

## 起動方法

```bash
./run.sh
```

別の設定ファイルを指定して起動する場合:

```bash
./run.sh --config path/to/config.yaml
```

## キーボード操作

| キー | 操作 |
| --- | --- |
| `Space` | 再生 / 停止の切り替え |
| `↑` / `↓` | 再生速度を上げる / 下げる（設定された選択肢内） |
| `←` / `→` | 前の動画 / 次の動画へ移動（移動時に速度はデフォルトへ戻る） |
| `Esc` / `Q` | 終了 |

## 設定ファイル (`config/config.yaml`)

| 項目 | 説明 | デフォルト値 |
| --- | --- | --- |
| `video_dir` | 動画フォルダのパス（相対パスの場合は `player.py` 基準） | `videos` |
| `extensions` | 読み込む動画ファイルの拡張子 | `[".mp4", ".avi", ".mov", ".mkv"]` |
| `speeds` | 上下キーで切り替える再生速度の選択肢 | `[0.25, 0.5, 0.75, 1.0]` |
| `default_speed` | 起動時および動画切替時に戻る速度（`speeds` に含める） | `1.0` |
| `loop` | `true` で1つの動画をループ再生、`false` で末尾停止 | `true` |
| `autoplay` | `true` で動画切替時に自動再生 | `true` |
| `wrap_around` | `true` で先頭/末尾を越えて循環 | `true` |
| `display_size` | 動画表示の長辺サイズ (px) | `640` |
| `fullscreen` | `true` でフルスクリーン起動 | `false` |
| `font_size_title` | 画面上部ファイル名の文字サイズ | `28` |
| `font_size_status` | 画面下部ステータスの文字サイズ | `16` |
| `background_color` | 背景色 | `"#000000"` |
| `text_color` | 文字色 | `"#FFFFFF"` |
