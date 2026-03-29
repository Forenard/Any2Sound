# モード一覧

---

## Classic SSTV モード（MMSSTV 互換）

### 周波数定義

| 信号 | 周波数 |
|---|---|
| 同期パルス | 1200 Hz |
| 黒 (輝度最小) | 1500 Hz |
| 白 (輝度最大) | 2300 Hz |
| VIS ビット 1 | 1100 Hz |
| VIS ビット 0 | 1300 Hz |

### VIS ヘッダー構造

```
1900 Hz  300 ms   リーダー
1200 Hz   10 ms   ブレーク
1900 Hz  300 ms   リーダー
1200 Hz   30 ms   スタートビット
d0〜d7   30 ms 各  モードコード (1=1100Hz, 0=1300Hz)
1200 Hz   30 ms   ストップビット
合計: 910 ms
```

---

### Robot モード

| モード | VIS | 解像度 | 時間 | カラー方式 |
|---|---|---|---|---|
| Robot B/W 8 | 0x02 | 160×120 | 8s | モノクロ |
| Robot B/W 12 | 0x06 | 160×120 | 12s | モノクロ |
| Robot 24 | 0x04 | 160×120 | 24s | YCbCr差分 |
| Robot 36 | 0x08 | 320×240 | 36s | YCbCr差分 |
| Robot 72 | 0x0C | 320×240 | 72s | YCbCr差分 |

Robot カラーモードのライン構造:
```
[Sync 9ms][Porch 3ms][Y scan][Gap 4.5ms][Cb or Cr scan (半水平解像度)]
偶数行: Cb、奇数行: Cr
```

---

### Scottie モード

| モード | VIS | 解像度 | 時間 | µs/px |
|---|---|---|---|---|
| Scottie 1 | 0x3C | 320×256 | 110s | 432 |
| Scottie 2 | 0x38 | 320×256 | 71s | 275 |
| Scottie DX | 0x4C | 320×256 | 269s | 1080 |

ライン構造（GBR 順）:
```
[Sep 1.5ms @ 1500Hz][G scan][Sep 1.5ms][B scan][Sync 9ms @ 1200Hz][R scan]
```
> Scottie の特徴: Sync が B と R の間にある（Martin と逆）

---

### Martin モード

| モード | VIS | 解像度 | 時間 | µs/px |
|---|---|---|---|---|
| Martin 1 | 0xAC | 320×256 | 114s | 457.6 |
| Martin 2 | 0xA8 | 320×256 | 58s | 228.8 |

ライン構造（GBR 順）:
```
[Sync 4.862ms @ 1200Hz][Porch 0.572ms][G scan][Porch][B scan][Porch][R scan]
```
> Martin の特徴: Sync がライン先頭にある

---

### SC2 モード

| モード | VIS | 解像度 | 時間 |
|---|---|---|---|
| SC2-180 | 0x30 | 320×256 | 182s |
| SC2-120 | 0x28 | 320×256 | 122s |
| SC2-60 | 0x20 | 320×256 | 62s |

---

### PD モード（高解像度 YCbCr）

| モード | VIS | 解像度 | 時間 |
|---|---|---|---|
| PD50 | 0x5D | 320×256 | 50s |
| PD90 | 0x63 | 320×256 | 90s |
| PD120 | 0x5F | 640×496 | 126s |
| PD160 | 0x62 | 512×400 | 161s |
| PD180 | 0x60 | 640×496 | 187s |
| PD240 | 0x61 | 640×496 | 248s |
| PD290 | 0x5E | 800×616 | 289s |

PD のライン構造（2行を1つの音声ラインにまとめる）:
```
[Sync 20ms][Porch 2.08ms][Y_even scan][Y_odd scan][Cb scan][Cr scan]
```

---

### P モード

| モード | VIS | 解像度 | 時間 |
|---|---|---|---|
| P3 | 0x71 | 640×496 | 203s |
| P5 | 0x72 | 640×496 | 305s |
| P7 | 0x73 | 640×496 | 406s |

---

## HD スペクトログラムモード（独自）

### 動作原理

```
各画像行 → 1つの音声フレーム (FFT_SIZE サンプル)
周波数ビン → 画像の列（ピクセル）
振幅・位相 → 色情報
```

ホップサイズ = FFT サイズ（オーバーラップなし）のとき、各行は完全に独立。
→ 音声の切り貼り = 映像の行単位カット（グリッチに最適）

### カラースキーム

| スキーム | エンコード | グリッチ効果 |
|---|---|---|
| `yuv_polar` | 振幅=輝度、位相=色相角 | ピッチシフト → 色相回転 |
| `rgb_bands` | R\|G\|B を周波数帯に分割 | ピッチシフト → チャンネル入れ替え |
| `yuv_full` | Y低帯域、U+jV高帯域 | 色再現精度が高い |
| `raw_rgb` | Re=R、Im=G、第2帯域=B | 最もダイレクトなピクセル操作 |

### プリセット一覧

| モード | 解像度 | スキーム | FFT | 時間/枚 |
|---|---|---|---|---|
| HD-1080p-yuv | 1920×1080 | yuv_polar | 4096 | ~92s |
| HD-1080p-rgb | 1920×1080 | rgb_bands | 12288 | ~277s |
| HD-1080p-raw | 1920×1080 | raw_rgb | 4096 | ~92s |
| HD-720p-yuv | 1280×720 | yuv_polar | 4096 | ~61s |
| HD-720p-rgb | 1280×720 | rgb_bands | 8192 | ~123s |
| HD-480p-fast | 854×480 | yuv_polar | 2048 | ~10s |
| MusicVision | 512×256 | yuv_polar | 2048 | ~12s |

### カスタムモードの作成

```python
from src.modes.hd import HDModeSpec, ColorScheme, HD_MODES

my_mode = HDModeSpec(
    name="MyMode",
    width=800,
    height=600,
    fft_size=2048,
    sample_rate=48000,
    color_scheme=ColorScheme.YUV_POLAR,
)
HD_MODES["MyMode"] = my_mode
```
