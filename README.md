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
| `↑` / `↓` (テンキー `8` / `2`) | 再生速度を上げる / 下げる（設定された選択肢内。NumLock の ON/OFF を問わず動作） |
| `←` / `→` (テンキー `4` / `6`) | 前の動画 / 次の動画へ移動（移動時に速度はデフォルトへ戻る。NumLock の ON/OFF を問わず動作） |
| `Esc` / `Q` | 終了 |

## 設定ファイル (`config/config.yaml`)

| 項目 | 説明 | デフォルト値 |
| --- | --- | --- |
| `video_dir` | 動画フォルダのパス（相対パスの場合は `player.py` 基準） | `videos` |
| `extensions` | 読み込む動画ファイルの拡張子 | `[".mp4", ".avi", ".mov", ".mkv"]` |
| `class_rotation` | クラス順ローテーション再生の設定（`enabled`, `classes`, `separator`, `include_unmatched`）。省略時は無効 | `disgust` 〜 `surprise` の5クラスで有効 |
| `speeds` | 上下キーで切り替える再生速度の選択肢 | `[0.25, 0.5, 1.0]` |
| `default_speed` | 起動時および動画切替時に戻る速度（`speeds` に含める） | `0.5` |
| `trim_by_speed` | 速度ごとの前後カット秒数（元動画基準。数値1つで前後共通、`{start, end}` で個別指定、省略時は `0.0`） | `0.25: {start: 0.3, end: 0.3}` 等 |
| `loop` | `true` で1つの動画をループ再生、`false` で末尾停止 | `true` |
| `autoplay` | `true` で動画切替時に自動再生 | `true` |
| `wrap_around` | `true` で先頭/末尾を越えて循環 | `true` |
| `display_size` | 動画表示の長辺サイズ (px) | `640` |
| `fullscreen` | `true` でフルスクリーン起動 | `false` |
| `font_size_title` | 画面上部ファイル名の文字サイズ | `28` |
| `font_size_status` | 画面下部ステータスの文字サイズ | `16` |
| `background_color` | 背景色 | `"#000000"` |
| `text_color` | 文字色 | `"#FFFFFF"` |

### `trim_by_speed` の記述例

再生速度ごとに、元動画の前後何秒をカットするかを設定します（未指定の速度は前後 `0.0` 秒扱い）。

```yaml
trim_by_speed:
  0.25: {start: 0.3, end: 0.3}  # 前後を個別に指定
  0.5: 0.2                      # 数値1つの場合は前後共通（start: 0.2, end: 0.2）
  1.0: 0.0
```

### `class_rotation` の記述例

クラスごとの動画を順番にローテーション再生する設定です（例: `disgust_000` → `happiness_000` → … → `surprise_000` → `disgust_001` → …）。

```yaml
class_rotation:
  enabled: true                  # false にすると通常のファイル名自然順に戻ります
  classes:                       # ローテーション順序。[] にするとファイル名からクラスを自動検出
    - disgust
    - happiness
    - others
    - repression
    - surprise
  separator: "_"                 # ファイル名からクラス名を判別する区切り文字
  include_unmatched: true        # true: classes 外のファイルを末尾に追加 / false: 除外
```
