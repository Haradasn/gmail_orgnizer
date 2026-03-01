# Gmail Organizer

Gmail の受信トレイを自動分類するツール。ルールベースでメールをカテゴリ分けし、`Auto/XXX` ラベルを付与する。

## 機能

- **fetch** — Gmail API で受信メールを取得し `emails.json` に保存
- **classify** — 送信者ドメイン・件名キーワードのルールでメールを分類し `classification.json` を生成
- **apply** — 分類結果に基づいて Gmail ラベルを一括適用
- **create-filters** — 分類ルールを Gmail フィルタとして登録し、新着メールをリアルタイムで自動分類

## セットアップ

### 1. Google Cloud Console で OAuth 認証情報を作成

1. [Google Cloud Console](https://console.cloud.google.com/) でプロジェクトを作成
2. Gmail API を有効化
3. OAuth 2.0 クライアント ID を作成（デスクトップアプリ）
4. JSON をダウンロードし、プロジェクトルートに `client_secret_*.json` として配置

### 2. 依存パッケージのインストール

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

## 使い方

### 手動分類（3ステップ）

```bash
# 1. メール取得（デフォルト6ヶ月分）
python3 gmail_classifier.py fetch --months 1

# 2. ルールベースで分類
python3 classify.py

# 3. ラベル適用
python3 gmail_classifier.py apply --dry-run   # プレビュー
python3 gmail_classifier.py apply             # 実行
```

### Gmail フィルタ自動作成

`classify.py` のルールを Gmail フィルタとして登録し、新着メールを自動分類する。

```bash
# プレビュー
python3 gmail_classifier.py create-filters --dry-run

# フィルタ作成
python3 gmail_classifier.py create-filters

# ルール変更後に再作成
python3 gmail_classifier.py create-filters --delete-existing
```

## ルールのカスタマイズ

`classify.py` の `SAMPLE_RULES` は見本です。自分用のルールは `rules_local.py` に書くと、見本の代わりに使われます。このファイルは Git に入りません。

```python
# rules_local.py
RULES = [
    # (カテゴリ, 送信者に含まれる文字列, 件名の正規表現)
    ("Shopping", ["shop.example.com"], [r"ご注文", r"発送"]),
]
```

変更後は `create-filters --delete-existing` で Gmail フィルタを再作成します。
