# Any2Sound — CLAUDE.md

Claude Code 向けプロジェクトコンテキスト。

---

## プロジェクト概要

画像・動画を SSTV 方式で音声信号に変換し、逆変換もできるツール。
**グリッチアート**を主な用途として設計されており、変換後の音声を DAW で加工すると
デコード結果の映像にグリッチ効果が生じる。

---

## 重要なコマンド

```bash
# Python 仮想環境（uv）
uv venv                          # 初回のみ
uv pip install -r requirements.txt

# CLI
uv run python cli.py modes
uv run python cli.py encode --mode "Scottie 1" input.jpg output.wav
uv run python cli.py decode output.wav decoded.png

# GUI バックエンド
uv run python -m uvicorn web.main:app --reload --port 8000

# GUI フロントエンド（別ターミナル）
cd web/frontend && npm install && npm run dev
```

---

## アーキテクチャサマリー

```
cli.py                 コマンドラインインターフェース
src/
  synthesis.py         ToneGenerator: 位相連続FM音声合成、VISヘッダー生成
  analysis.py          decode_scanline: Hilbert変換による瞬時周波数復調
  modes/
    classic.py         MMSSTV互換の全23モード (Scottie/Martin/Robot/PD/P/SC2)
    hd.py              HDスペクトログラムモード (FFTベース、Full HD対応)
web/
  main.py              FastAPI: ジョブキュー + SSE進捗 + ファイル配信
  frontend/            Svelte 5 + Vite + Tailwind CSS + WaveSurfer.js
```

---

## 設計上の重要な決定

### Hilbert変換でFMデコード
Classic SSTVの1ピクセル窓は ~21 サンプル（1500Hzの1周期=32サンプル）。
ゼロクロス法では最低2周期必要なため使えない。Hilbert変換を使う。

### VIS後のオフセットは 910ms
VISヘッダーの正確な長さ = 300+10+300+30+(8×30)+30 = **910ms**。
660ms（間違い）や300ms（短すぎ）にしないこと。

### HDモードはオーバーラップなし
`hop_size = fft_size`（デフォルト）で各フレームが完全に独立。
これにより音声の切り貼り = 映像の行カットが直接対応する（グリッチ設計）。

### デコーダは常に出力
`ClassicDecoder.decode()` と `HDDecoder.decode_image()` は
どんな音声入力でもエラーを返さず、必ず画像を生成する。

---

## ファイルを編集するとき

### 新しい Classic SSTV モードを追加
→ `src/modes/classic.py` の `_reg(ModeSpec(...))` ブロックに追加

### 新しい HD モードを追加
→ `src/modes/hd.py` の `_hd(HDModeSpec(...))` ブロックに追加
→ `rgb_bands` スキームは `fft_size >= width * 6 + 2` が必要

### Web API にエンドポイントを追加
→ `web/main.py` に FastAPI ルートを追加

### フロントエンドコンポーネントを追加
→ `web/frontend/src/lib/` に `.svelte` ファイルを追加
→ `App.svelte` で import して使う

---

## やってはいけないこと

- `requirements.txt` を直接 `pip install` しない → 必ず `uv pip install`
- グローバル Python 環境を汚さない → `.venv/` を使う
- `decode_scanline` をゼロクロス法に戻さない → 窓が小さすぎて動かない
- `vis_end_ms` を 660 に戻さない → 910ms が正しい値
- Classic SSTV の `sync_ms` と `porch_ms` を混同しない
  - Scottie: sync=9ms（B-R間）、porch=1.5ms（各チャンネル前）
  - Martin: sync=4.862ms（行頭）、porch=0.572ms（各チャンネル前）

---

## テスト方法

```bash
# 基本的なラウンドトリップテスト
uv run python -c "
from PIL import Image
from src.modes.classic import ClassicEncoder, ClassicDecoder
import numpy as np

img = Image.new('RGB', (320, 256))
enc = ClassicEncoder('Scottie 1', 48000)
audio = enc.encode(img)
dec = ClassicDecoder('Scottie 1', 48000)
out = dec.decode(audio, skip_vis=True)
print('OK, mean:', np.array(out).mean())
"

# HD モードテスト
uv run python -c "
from PIL import Image
from src.modes.hd import HDEncoder, HDDecoder
img = Image.new('RGB', (512, 256))
enc = HDEncoder('MusicVision')
audio = enc.encode_image(img)
dec = HDDecoder('MusicVision')
out = dec.decode_image(audio)
print('OK:', out.size)
"
```

---

## 参照実装

`mmsstv/` ディレクトリに MMSSTV の LGPL ソースコードがある。
タイミング値やモードパラメータの確認に使うこと（ビルドは C++ Builder 必須）。
