# セットアップ・起動方法

## 必要なもの

| ツール | バージョン | 用途 |
|---|---|---|
| Python | 3.11 以上 | バックエンド全般 |
| uv | 最新 | Python 仮想環境・パッケージ管理 |
| Node.js | 20 以上 | フロントエンドビルド |
| npm | 10 以上 | フロントエンドパッケージ管理 |

---

## Python 環境のセットアップ

```bash
# プロジェクトルートで実行
uv venv
uv pip install -r requirements.txt
```

### インストールされるパッケージ

| パッケージ | 用途 |
|---|---|
| numpy, scipy | DSP・FFT・Hilbert変換 |
| Pillow | 画像 I/O |
| soundfile | 音声ファイル読み書き |
| av (PyAV) | 動画ファイル対応 (FFmpeg バインディング) |
| fastapi, uvicorn | Web API サーバー |
| python-multipart | ファイルアップロード |
| tqdm | CLI プログレスバー |

---

## CLI の使い方

仮想環境の Python を直接指定：

```bash
.venv/Scripts/python cli.py encode --mode "Scottie 1" input.jpg output.wav
.venv/Scripts/python cli.py decode output.wav decoded.png
```

または `uv run` でアクティベート不要：

```bash
uv run python cli.py modes
uv run python cli.py encode --mode HD-1080p-yuv input.png output.wav
```

---

## GUI の起動

### 開発環境（推奨）

ターミナルを **2つ** 開いて同時に起動する。

**ターミナル 1 — FastAPI バックエンド**
```bash
# プロジェクトルートで
uv run python -m uvicorn web.main:app --reload --port 8000
```

**ターミナル 2 — Vite フロントエンド**
```bash
cd web/frontend
npm install        # 初回のみ
npm run dev        # http://localhost:5173 で起動
```

ブラウザで `http://localhost:5173` を開く。

### 本番ビルド

```bash
# フロントエンドをビルド
cd web/frontend
npm run build
# → web/frontend/dist/ に出力される

# FastAPI が dist/ を静的ファイルとして配信
uv run python -m uvicorn web.main:app --host 0.0.0.0 --port 8000
# → http://localhost:8000 でフロント+バックが同一ポートで動く
```

---

## ディレクトリ構成

```
Any2Sound/
├── cli.py                  # CLI エントリポイント
├── requirements.txt        # Python 依存
├── src/
│   ├── synthesis.py        # 音声合成（位相連続トーン生成）
│   ├── analysis.py         # 音声解析（瞬時周波数 / STFT）
│   └── modes/
│       ├── classic.py      # 従来 SSTV 全モード
│       └── hd.py           # HD スペクトログラムモード
├── web/
│   ├── main.py             # FastAPI アプリ
│   └── frontend/           # Svelte + Vite
│       ├── src/
│       │   ├── App.svelte
│       │   └── lib/        # コンポーネント群
│       ├── package.json
│       └── vite.config.js
├── docs/                   # このドキュメント群
└── mmsstv/                 # 参照実装 (MMSSTV LGPL ソース)
```
