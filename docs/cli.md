# CLI リファレンス

```
uv run python cli.py <command> [options]
```

---

## コマンド一覧

### `encode` — 画像/動画 → 音声

```bash
python cli.py encode [--mode MODE] [--sample-rate N] INPUT OUTPUT
```

| 引数 | 説明 |
|---|---|
| `INPUT` | 入力ファイル（画像: jpg/png/bmp、動画: mp4/avi/mkv） |
| `OUTPUT` | 出力 WAV ファイル |
| `--mode MODE` | 変換モード（デフォルト: `Scottie 1`） |
| `--sample-rate N` | サンプルレート Hz（デフォルト: 48000） |

```bash
# 例
python cli.py encode --mode "Scottie 1" photo.jpg sstv.wav
python cli.py encode --mode HD-1080p-yuv photo.png hd.wav
python cli.py encode --mode HD-720p-yuv video.mp4 hd_video.wav
python cli.py encode --mode "PD120" --sample-rate 96000 high.png out.wav
```

---

### `decode` — 音声 → 画像

```bash
python cli.py decode [--mode MODE] [--video] INPUT OUTPUT
```

| 引数 | 説明 |
|---|---|
| `INPUT` | 入力音声ファイル |
| `OUTPUT` | 出力画像ファイル（`--video` 時はディレクトリ） |
| `--mode MODE` | 変換モード（省略時は VIS 自動検出） |
| `--video` | 複数フレームをディレクトリに展開 |

```bash
# 例
python cli.py decode sstv.wav decoded.png                     # 自動検出
python cli.py decode --mode "Scottie 1" sstv.wav decoded.png  # モード指定
python cli.py decode --mode HD-1080p-yuv hd.wav out.png       # HD モード
python cli.py decode --mode HD-720p-yuv --video hd.wav frames/ # 動画展開
python cli.py decode --mode MusicVision music.mp3 visual.png  # 音楽 → 映像
```

---

### `modes` — 利用可能なモード一覧

```bash
python cli.py modes
```

Classic SSTV モード（MMSSTV 互換）と HD スペクトログラムモードの一覧、
各モードの解像度・変換時間・カラースキームを表示する。

---

## `-h` ヘルプ

各コマンドに `-h` を付けると利用可能なモード名一覧も表示される：

```bash
python cli.py encode -h
python cli.py decode -h
```

---

## グリッチワークフロー例

```bash
# 1. 画像 → 音声に変換
python cli.py encode --mode HD-1080p-yuv original.png encoded.wav

# 2. encoded.wav を DAW で加工（ピッチシフト、リバーブ、カットなど）
#    → glitched.wav

# 3. 加工した音声 → 映像に戻す
python cli.py decode --mode HD-1080p-yuv glitched.wav glitched.png

# 任意の音楽ファイルを映像として解釈
python cli.py decode --mode MusicVision song.flac visual.png
```
