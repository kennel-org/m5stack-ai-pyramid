# m5stack-ai-pyramid

M5Stack AI Pyramid 向けの運用リポジトリです。  
`AI_Pyramid_Demo_ollama.py` を中心に、オンライン/オフライン自動切替デモと
USB Wi-Fi (RTL8821CU) セットアップ手順を管理しています。

## Main Contents

- `AI_Pyramid_Demo_ollama.py`
  - M5Stack公式デモをベースにした派生スクリプト
  - 日本語対応、外部 Ollama/VOICEVOX 連携、フォールバック対応
- `start_ollama_demo.sh`
  - 起動待機・環境変数読込を含む起動スクリプト
- `scripts/setup_usb_wifi_8821cu.sh`
  - RTL8821CU USB Wi-Fi の設定自動化
- `scripts/rollback_usb_wifi_8821cu.sh`
  - 上記設定のロールバック
- `docs/`
  - 変更点ドキュメント（日英）
  - USB Wi-Fi セットアップ手順（日英）

## Quick Start

1. 環境変数ファイルを作成

```bash
cp .env.example .env.local
```

2. `.env.local` を編集して `OLLAMA_URL` / `VOICEVOX_URL` を設定

3. デモを起動

```bash
bash start_ollama_demo.sh
```

## USB Wi-Fi Setup Docs

- 日本語: `docs/usb-wifi-8821cu.ja.md`
- English: `docs/usb-wifi-8821cu.en.md`
- 利用ドングル製品ページ: TP-Link Archer T2UB Nano/A  
  `https://www.tp-link.com/jp/home-networking/adapter/archer-t2ub-nano/`  
  `https://www.tp-link.com/en/home-networking/adapter/archer-t2ub-nano/`

## Demo Change Docs

- 日本語: `docs/demo-changes.ja.md`
- English: `docs/demo-changes.en.md`

## 謝辞 / Acknowledgements

- Author: [@kennel_org](https://x.com/kennel_org)
- USB Wi-Fi手順の元情報: タカヲさん [@mongonta555](https://x.com/mongonta555)
  - https://zenn.dev/mongonta/articles/2f72bc9da2bec7
