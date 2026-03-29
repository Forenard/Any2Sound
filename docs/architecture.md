# コード構造・設計

---

## ディレクトリ構成

```
Any2Sound/
├── cli.py                    # CLI エントリポイント
├── requirements.txt          # Python 依存関係
├── src/
│   ├── synthesis.py          # 音声合成
│   ├── analysis.py           # 音声解析
│   └── modes/
│       ├── classic.py        # 従来 SSTV モード
│       └── hd.py             # HD スペクトログラムモード
├── web/
│   ├── main.py               # FastAPI バックエンド
│   └── frontend/             # Svelte フロントエンド
│       ├── src/
│       │   ├── App.svelte
│       │   └── lib/
│       │       ├── api.js
│       │       ├── ModeSelector.svelte
│       │       ├── FileUpload.svelte
│       │       ├── ProgressBar.svelte
│       │       └── WaveformPlayer.svelte
│       ├── package.json
│       ├── vite.config.js
│       └── tailwind.config.cjs
├── docs/                     # ドキュメント
└── mmsstv/                   # 参照実装 (MMSSTV ソース)
```

---

## 信号処理パイプライン

### エンコード（Classic SSTV）

```
PIL Image
    │
    ▼
リサイズ (spec.width × spec.height)
    │
    ▼
RGB → (YCbCr or GBR depending on mode)
    │
    ├─ VIS ヘッダー生成 (encode_vis)
    │       1900Hz leader → 1200Hz break → 1900Hz leader
    │       → start bit → 8 bit mode code → stop bit
    │
    └─ ラインごとに FM 変調 (ToneGenerator.scanline)
            pixel[i] → freq = 1500 + (value/255) * 800 Hz
            位相連続トーン生成（切れ目なし）
    │
    ▼
numpy float32 配列 → soundfile で WAV 書き出し
```

### デコード（Classic SSTV）

```
WAV ファイル
    │
    ▼
Hilbert 変換 → 解析信号
    │
    ▼
瞬時周波数計算: f(t) = d/dt[phase(t)] × sr / (2π)
    │
    ▼
BPF (1300〜2500 Hz) でノイズ除去
    │
    ▼
ピクセル窓ごとに平均周波数を測定
    │
    ▼
freq → pixel value: (freq - 1500) / 800 × 255
    │
    ▼
PIL Image として出力
```

**設計判断**: ゼロクロス法ではなく Hilbert 変換を採用。
Classic SSTV の 1ピクセル窓は ~21 サンプルだが、1500Hz の1周期は 32 サンプル。
ゼロクロス法は2周期以上必要なので機能しない。
Hilbert 変換はサンプル単位の精度で動作する。

### エンコード（HD スペクトログラム）

```
PIL Image [H, W, 3]
    │
    ▼
各行 row[W, 3] を複素スペクトルにマッピング
    │
    ├─ yuv_polar:  bins[k] = Y[k] × exp(j × hue_angle[k])
    ├─ rgb_bands:  bins[1:W+1]=R, bins[W+1:2W+1]=G, bins[2W+1:3W+1]=B
    ├─ yuv_full:   bins[1:W+1]=Y, bins[W+1:2W+1]=U+jV
    └─ raw_rgb:    bins[1:W+1]=(R-0.5)+j(G-0.5)
    │
    ▼
irfft(spectrum, n=FFT_SIZE) → 音声フレーム [FFT_SIZE samples]
    │
    ▼
フレームを連結 (hop_size = FFT_SIZE でオーバーラップなし)
    │
    ▼
グローバル正規化 → WAV 書き出し
```

### デコード（HD スペクトログラム）

```
WAV ファイル
    │
    ▼
FFT_SIZE サンプルごとに切り出し（行 = フレーム）
    │
    ▼
rfft(frame) → 複素スペクトル
    │
    ▼
スキームに応じて bins から RGB を復元
    ├─ yuv_polar:  amp=|bins|, phase=angle(bins) → YUV → RGB
    ├─ rgb_bands:  |bins[各帯域]| → R, G, B
    └─ raw_rgb:    Re+0.5=R, Im+0.5=G, 第2帯域=B
    │
    ▼
PIL Image として出力（always: エラーなし）
```

---

## Web API アーキテクチャ

```
Browser (Svelte)
    │
    ├─ POST /api/jobs          → job_id を返す
    │      multipart: file, action, mode, sample_rate
    │
    ├─ GET  /api/jobs/{id}     → SSE ストリーム
    │      data: {"status","progress","message","done"}
    │      0.4 秒ごとに更新、done=true で終了
    │
    ├─ GET  /api/jobs/{id}/result → ファイルダウンロード
    │
    └─ DELETE /api/jobs/{id}   → 一時ファイル削除

FastAPI (web/main.py)
    │
    ├─ ThreadPoolExecutor (max_workers=2)
    │       ↑ エンコード/デコードは CPU バウンドなので別スレッドで実行
    │
    ├─ Job クラス (スレッドセーフな進捗管理)
    │       status: pending → running → done | error
    │       progress: float 0〜100
    │
    └─ TMP_DIR: システム一時ディレクトリ内の any2sound/ フォルダ
```

---

## 主要クラス・関数

### `src/synthesis.py`

| 名前 | 説明 |
|---|---|
| `ToneGenerator` | 位相連続サイン波生成器。状態として位相を保持 |
| `ToneGenerator.tone(freq, duration_ms)` | 指定周波数のトーンを生成 |
| `ToneGenerator.scanline(pixels, us_per_pixel)` | ピクセル列を FM スキャンラインに変換 |
| `encode_vis(vis_code, gen)` | VIS ヘッダーを生成 |
| `pixel_to_freq(value)` | ピクセル値 → SSTV 周波数 |

### `src/analysis.py`

| 名前 | 説明 |
|---|---|
| `decode_scanline(samples, sr, width, us_per_pixel)` | Hilbert 変換で FM スキャンラインをデコード |
| `measure_freq_zc(samples, sr)` | ゼロクロス法で周波数推定（VIS 検出用） |
| `stft / istft` | 短時間フーリエ変換 |

### `src/modes/classic.py`

| 名前 | 説明 |
|---|---|
| `ModeSpec` | モードパラメータを保持するデータクラス |
| `ClassicEncoder.encode(image, on_progress)` | 画像 → SSTV 音声 |
| `ClassicDecoder.decode(audio, skip_vis)` | 音声 → 画像（常に出力） |

### `src/modes/hd.py`

| 名前 | 説明 |
|---|---|
| `HDModeSpec` | HD モードパラメータ（FFT サイズ、カラースキームなど） |
| `HDEncoder.encode_image(image, on_progress)` | 画像 → スペクトログラム音声 |
| `HDDecoder.decode_image(audio)` | 音声 → 画像（任意の音声を受け付ける） |

---

## 拡張方法

### 新しい Classic SSTV モードを追加

```python
# src/modes/classic.py の MODES 定義の末尾に追加
_reg(ModeSpec(
    name="MyMode",
    vis_code=0xXX,       # 未使用の VIS コード
    width=320, height=256,
    color_mode=ColorMode.GBR,
    us_per_pixel=400.0,
    sync_ms=9.0,
    porch_ms=1.5,
))
```

### 新しい HD モードを追加

```python
# src/modes/hd.py の HD_MODES 定義の末尾に追加
_hd(HDModeSpec(
    name="MyHDMode",
    width=1920, height=1080,
    fft_size=4096,
    sample_rate=48000,
    color_scheme=ColorScheme.YUV_POLAR,
))
```
