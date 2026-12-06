"""シグナルの計算（設計書 3-1）。各シグナルは 0〜1 のスコアを返す。

判定には正解ラベル（ground_truth.csv）を使わない。
"""
import re

import pandas as pd

# ---------------------------------------------------------------------------
# 1. 価格の乖離
# ---------------------------------------------------------------------------
PRICE_STRONG = 0.5  # 正規価格の50%未満 → 強い
PRICE_MEDIUM = 0.7  # 正規価格の70%未満 → 中程度


def price_deviation(price: float, official_price: float) -> float:
    """正規価格に対する比率から、価格の乖離スコアを返す。"""
    ratio = price / official_price
    if ratio < PRICE_STRONG:
        return 1.0
    if ratio < PRICE_MEDIUM:
        return 0.5
    return 0.0


# ---------------------------------------------------------------------------
# 2. 商標の変形
# ---------------------------------------------------------------------------
# 見た目が似た文字を、商標で使われる文字に戻す
LOOKALIKE = str.maketrans({"l": "I", "1": "I", "4": "A", "0": "O"})
SEPARATORS = re.compile(r"[\s\-‐－_]+")


def normalize(text: str) -> str:
    """似た文字の置き換えと、空白・ハイフンの除去をして大文字にそろえる。"""
    return SEPARATORS.sub("", text.translate(LOOKALIKE)).upper()


def contains_mark(text: str, mark: str) -> bool:
    """商標がそのまま（大文字・小文字は区別しない）含まれるか。"""
    return mark.upper() in text.upper()


def trademark_variant(title: str, marks: list[str]) -> float:
    """正規化すると商標と一致するが、元の文字列には商標がそのまま無い → 変形。"""
    for mark in marks:
        if mark.upper() in normalize(title) and not contains_mark(title, mark):
            return 1.0
    return 0.0


# ---------------------------------------------------------------------------
# 3. 未許可の商標使用
# ---------------------------------------------------------------------------
def unauthorized_use(title: str, seller: str, marks: list[str], authorized: set[str]) -> float:
    """商標がそのまま使われているのに、正規の販売者ではない。"""
    if seller in authorized:
        return 0.0
    return 1.0 if any(contains_mark(title, m) for m in marks) else 0.0


# ---------------------------------------------------------------------------
# 4. 危険な言葉
# ---------------------------------------------------------------------------
RISK_WORDS = [
    "replica", "1:1", "a-grade", "same as original", "inspired by",
    "oem", "factory", "公式アウトレット",
]
# 外部決済への誘導
EXTERNAL_PAYMENT = re.compile(r"決済.*(リンク|こちら)|(リンク|こちら).*決済")


def find_risk_words(text: str) -> list[str]:
    """タイトル・説明文に含まれる危険な言葉の一覧を返す。"""
    lower = text.lower()
    hits = [w for w in RISK_WORDS if w in lower]
    if EXTERNAL_PAYMENT.search(text):
        hits.append("外部決済への誘導")
    return hits


def risk_words(text: str) -> float:
    """危険な言葉が1つで0.6、2つ以上で1.0。"""
    n = len(find_risk_words(text))
    return 0.0 if n == 0 else (0.6 if n == 1 else 1.0)


# ---------------------------------------------------------------------------
# 5. なりすまし
# ---------------------------------------------------------------------------
OFFICIAL_WORDS = ["公式", "official"]


def impersonation(title: str, seller: str, authorized: set[str]) -> float:
    """出品者名かタイトルに「公式／official」を含むが、正規の販売者ではない。"""
    if seller in authorized:
        return 0.0
    text = f"{seller} {title}".lower()
    return 1.0 if any(w in text for w in OFFICIAL_WORDS) else 0.0


# ---------------------------------------------------------------------------
# 6. 出品者の特徴（ほかのシグナルの結果を使うので、出品一覧全体で計算する）
# ---------------------------------------------------------------------------
NEW_ACCOUNT_DAYS = 90
SUSPICIOUS_THRESHOLD = 0.5  # ほかのシグナルのどれかがこれ以上なら「疑わしい出品」
REPEAT_COUNT = 2


def seller_profile(df: pd.DataFrame, authorized: set[str]) -> pd.Series:
    """登録90日未満で0.5、同じ出品者の疑わしい出品が2件以上で0.5（合計で最大1.0）。"""
    other = df[["sig_price", "sig_variant", "sig_unauthorized", "sig_risk_words", "sig_impersonation"]]
    suspicious = (other >= SUSPICIOUS_THRESHOLD).any(axis=1)
    suspicious_count = suspicious.groupby(df["seller_name"]).transform("sum")

    new_account = (df["seller_age_days"] < NEW_ACCOUNT_DAYS).astype(float) * 0.5
    repeat = (suspicious_count >= REPEAT_COUNT).astype(float) * 0.5
    score = new_account + repeat
    return score.where(~df["seller_name"].isin(authorized), 0.0)


# ---------------------------------------------------------------------------
# まとめて計算
# ---------------------------------------------------------------------------
SIGNAL_COLUMNS = [
    "sig_price", "sig_variant", "sig_unauthorized",
    "sig_risk_words", "sig_seller", "sig_impersonation",
]


def add_signals(df: pd.DataFrame, marks: list[str], authorized: set[str]) -> pd.DataFrame:
    """出品一覧に6つのシグナル列を追加した DataFrame を返す。"""
    df = df.copy()
    text = df["title"] + " " + df["description"]
    df["sig_price"] = [price_deviation(p, o) for p, o in zip(df["price_jpy"], df["official_price_jpy"])]
    df["sig_variant"] = [trademark_variant(t, marks) for t in df["title"]]
    df["sig_unauthorized"] = [
        unauthorized_use(t, s, marks, authorized) for t, s in zip(df["title"], df["seller_name"])
    ]
    df["sig_risk_words"] = [risk_words(t) for t in text]
    df["risk_words_found"] = [", ".join(find_risk_words(t)) for t in text]
    df["sig_impersonation"] = [
        impersonation(t, s, authorized) for t, s in zip(df["title"], df["seller_name"])
    ]
    df["sig_seller"] = seller_profile(df, authorized)
    return df


if __name__ == "__main__":
    from load import load_listings, load_reference

    ref = load_reference()
    marks = ref["trademarks"]["mark"].tolist()
    authorized = set(ref["authorized_sellers"]["seller_name"])
    result = add_signals(load_listings(), marks, authorized)
    with pd.option_context("display.max_rows", None, "display.width", 200):
        print(result[["listing_id", "seller_name", "title", *SIGNAL_COLUMNS]].to_string(index=False))
