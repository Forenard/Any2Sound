# GUI 使い方

ブラウザベースの GUI で、CLI と同等の操作をビジュアルに行える。

---

## 起動

```bash
# ターミナル 1: バックエンド
uv run python -m uvicorn web.main:app --reload --port 8000

# ターミナル 2: フロントエンド (開発時)
cd web/frontend
npm run dev
```

→ `http://localhost:5173` をブラウザで開く

---

## 画面構成

```
┌─────────────────────────────────────────┐
│  ANY2SOUND   SSTV / HD Spectrogram      │  ← ヘッダー
├─────────────────────────────────────────┤
│  [Image/Video → Audio] [Audio → Image] │  ← タブ
├──────────────────┬──────────────────────┤
│  Mode selector   │  Sample Rate         │  ← 共通設定
├──────────────────┴──────────────────────┤
│  Input (drop zone)  │  Output           │
│  [Encode/Decode]    │  Waveform / Image │
│  Progress bar       │  Download button  │
└─────────────────────────────────────────┘
```

---

## エンコード手順 (Image/Video → Audio タブ)

1. **Mode** でモードを選択（デフォルト: Scottie 1）
2. **Sample Rate** を選択
3. 入力エリアに画像または動画をドロップ（またはクリックして選択）
4. **Encode** ボタンをクリック
5. プログレスバーで進捗を確認
6. 完了後、波形プレーヤーで音声を確認 → **Download WAV**

---

## デコード手順 (Audio → Image タブ)

1. 入力エリアに音声ファイル（WAV, FLAC など）をドロップ
2. **Auto-detect VIS** にチェックがある場合は自動でモード判定
   - チェックを外すと手動でモードを指定できる
3. **Decode** ボタンをクリック
4. 完了後、デコード結果画像が表示 → **Download PNG**

> **グリッチ活用**: DAW で加工した WAV をデコードするとグリッチ映像が得られる。
> 任意の音楽ファイルを `HD-1080p-yuv` や `MusicVision` モードでデコードすると
> その音楽に対応したビジュアルが生成される。

---

## API エンドポイント

GUI のバックエンドは REST API として直接使うこともできる。

| メソッド | パス | 説明 |
|---|---|---|
| `POST` | `/api/jobs` | ジョブ作成（multipart/form-data） |
| `GET` | `/api/jobs/{id}` | SSE 進捗ストリーム |
| `GET` | `/api/jobs/{id}/result` | 結果ファイルダウンロード |
| `DELETE` | `/api/jobs/{id}` | ジョブ削除・一時ファイル削除 |
| `GET` | `/api/modes` | 利用可能なモード一覧 (JSON) |

```bash
# curl でエンコードする例
curl -X POST http://localhost:8000/api/jobs \
  -F "file=@photo.jpg" \
  -F "action=encode" \
  -F "mode=Scottie 1" \
  -F "sample_rate=48000"
# → {"job_id": "a1b2c3d4"}

# 進捗を SSE で監視
curl -N http://localhost:8000/api/jobs/a1b2c3d4

# 結果ダウンロード
curl -O http://localhost:8000/api/jobs/a1b2c3d4/result
```
