# Any2Sound ドキュメント

画像・動画を音声信号に変換し、逆変換もできる SSTV / HD スペクトログラム変換ツール。

---

## 目次

| ドキュメント | 内容 |
|---|---|
| [setup.md](setup.md) | 環境構築・起動方法 |
| [cli.md](cli.md) | CLI リファレンス |
| [gui.md](gui.md) | GUI (Web) 使い方 |
| [modes.md](modes.md) | 全モード一覧・解説 |
| [glitch.md](glitch.md) | グリッチアート活用ガイド |
| [architecture.md](architecture.md) | コード構造・設計 |
| [roadmap.md](roadmap.md) | 展望・ロードマップ |

---

## プロジェクト概要

```
画像 / 動画
    ↓  エンコード
音声ファイル (.wav)
    ↓  DAW・エフェクトで加工  ← グリッチはここ
    ↓  デコード
画像 / 動画（グリッチ済み）
```

### 対応モード

- **Classic SSTV** — MMSSTV 互換（Scottie, Martin, Robot, PD など全 23 モード）
- **HD Spectrogram** — 独自の高解像度スペクトログラム方式（Full HD 対応）

### 特徴

- **グリッチファースト**: エンコード後の音声にエフェクトをかけると映像がグリッチする
- **Any audio → image**: 任意の音声ファイルをデコードすると必ず映像が出力される
- **ブラウザ GUI** + **CLI** の両方に対応

---

## クイックスタート

```bash
# 1. 環境構築
uv venv
uv pip install -r requirements.txt

# 2. CLI
.venv/Scripts/python cli.py encode --mode "Scottie 1" input.jpg output.wav
.venv/Scripts/python cli.py decode --mode "Scottie 1" output.wav decoded.png

# 3. GUI 起動（別途 Node.js 必要）
cd web/frontend && npm install && npm run dev   # Vite dev server
uv run python -m uvicorn web.main:app --reload  # FastAPI
```

詳細は [setup.md](setup.md) を参照。
