"""侵害スコア・推定被害額・優先度・判定区分（設計書 3-2〜3-4）。"""
from pathlib import Path

import pandas as pd

from load import load_listings, load_reference
from signals import add_signals

OUTPUT_DIR = Path(__file__).parent / "output"

# 3-2. 重み（最初は手で決め、ステップ4の評価で調整する）
INITIAL_WEIGHTS = {
    "sig_price": 0.30,
    "sig_variant": 0.30,
    "sig_unauthorized": 0.15,
    "sig_risk_words": 0.25,
    "sig_seller": 0.15,
    "sig_impersonation": 0.25,
}
# ステップ4の評価で調整した重み（調整前後の比較は evaluate.py で見られる）
WEIGHTS = {
    **INITIAL_WEIGHTS,
    # 「replica」「OEM」などは出品者自身が模倣品と認めている表現なので、最も強い証拠として扱う
    "sig_risk_words": 0.40,
    # 商標を意図的に崩して検索や監視を逃れようとしている点を、より重く見る
    "sig_variant": 0.35,
}

# 3-3. 代替率：模倣品を買った人のうち、本来なら正規品を買っていた割合（仮定）
SUBSTITUTION_RATE = 0.3

# 3-4. 判定区分のしきい値
REPORT_THRESHOLD = 70
REVIEW_THRESHOLD = 40

SIGNAL_LABELS = {
    "sig_price": "価格の乖離",
    "sig_variant": "商標の変形",
    "sig_unauthorized": "未許可の商標使用",
    "sig_risk_words": "危険な言葉",
    "sig_seller": "出品者の特徴",
    "sig_impersonation": "なりすまし",
}


def classify(score: float) -> str:
    if score >= REPORT_THRESHOLD:
        return "通報候補"
    if score >= REVIEW_THRESHOLD:
        return "要確認"
    return "対象外"


def explain(row: pd.Series, authorized: set[str], weights: dict[str, float]) -> str:
    """どのシグナルが何点だったかを、日本語の箇条書きで返す。"""
    details = {
        "sig_price": f"正規価格 {row.official_price_jpy:,}円 に対し {row.price_jpy:,}円"
                     f"（{row.price_jpy / row.official_price_jpy:.0%}）",
        "sig_variant": f"商品名「{row.title}」は正規化すると商標と一致する",
        "sig_unauthorized": f"商標をそのまま使っているが「{row.seller_name}」は正規の販売者ではない",
        "sig_risk_words": f"「{row.risk_words_found}」を含む",
        "sig_seller": "、".join(
            s for s, cond in [
                (f"登録{row.seller_age_days}日の新しいアカウント", row.seller_age_days < 90),
                ("同じ出品者に疑わしい出品が複数ある", row.sig_seller - (0.5 if row.seller_age_days < 90 else 0) > 0),
            ] if cond
        ),
        "sig_impersonation": "「公式／official」を名乗るが正規の販売者ではない",
    }
    lines = []
    for col, label in SIGNAL_LABELS.items():
        value = row[col]
        if value > 0:
            points = 100 * weights[col] * value
            lines.append(f"・{label}（{value:.1f} → +{points:.0f}点）：{details[col]}")
    if not lines:
        if row.seller_name in authorized:
            return "・正規の販売者"
        return "・該当するシグナルなし"
    return "\n".join(lines)


def score_listings(weights: dict[str, float] | None = None) -> pd.DataFrame:
    weights = weights or WEIGHTS
    ref = load_reference()
    marks = ref["trademarks"]["mark"].tolist()
    authorized = set(ref["authorized_sellers"]["seller_name"])
    df = add_signals(load_listings(), marks, authorized)

    weighted = sum(df[col] * w for col, w in weights.items())
    df["score"] = (100 * weighted.clip(upper=1)).round(1)
    df["est_damage_jpy"] = (df["est_monthly_units"] * df["official_price_jpy"] * SUBSTITUTION_RATE).round()
    df["priority"] = (df["est_damage_jpy"] * df["score"] / 100).round()
    df["category"] = df["score"].apply(classify)
    df["reasons"] = df.apply(explain, axis=1, authorized=authorized, weights=weights)
    return df.sort_values("priority", ascending=False).reset_index(drop=True)


if __name__ == "__main__":
    df = score_listings()
    OUTPUT_DIR.mkdir(exist_ok=True)
    # Excel で開いても文字化けしないよう BOM 付き UTF-8
    df.to_csv(OUTPUT_DIR / "scored.csv", index=False, encoding="utf-8-sig")

    cols = ["listing_id", "category", "score", "est_damage_jpy", "priority", "seller_name", "title"]
    with pd.option_context("display.max_rows", None, "display.width", 200):
        print(df[cols].to_string(index=False))
    print("\n区分ごとの件数：", df["category"].value_counts().to_dict())
    print(f"\n保存しました：{OUTPUT_DIR / 'scored.csv'}")
    print("\n--- 上位1件の疑わしい理由 ---")
    print(df.loc[0, "listing_id"], df.loc[0, "title"])
    print(df.loc[0, "reasons"])
