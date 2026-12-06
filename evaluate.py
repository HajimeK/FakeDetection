"""正解ラベルとの突き合わせ：「通報候補」の適合率と再現率。

正解は counterfeit を陽性、それ以外を陰性とする。
正解ラベルはここでだけ使い、判定ロジック（signals.py / score.py）には使わない。
"""
from pathlib import Path

import pandas as pd

from score import INITIAL_WEIGHTS, WEIGHTS, score_listings

DATA_DIR = Path(__file__).parent / "data"


def evaluate(weights: dict[str, float]) -> dict:
    scored = score_listings(weights)
    truth = pd.read_csv(DATA_DIR / "ground_truth.csv", encoding="utf-8")
    df = scored.merge(truth, on="listing_id", how="left", validate="one_to_one")

    predicted = df["category"] == "通報候補"
    actual = df["label"] == "counterfeit"
    tp = int((predicted & actual).sum())
    fp = int((predicted & ~actual).sum())
    fn = int((~predicted & actual).sum())

    return {
        "precision": tp / (tp + fp) if tp + fp else 0.0,
        "recall": tp / (tp + fn) if tp + fn else 0.0,
        "tp": tp, "fp": fp, "fn": fn,
        "false_reports": df[predicted & ~actual],
        "missed": df[~predicted & actual],
        "table": pd.crosstab(df["label"], df["category"]),
        "df": df,
    }


def print_result(name: str, r: dict) -> None:
    cols = ["listing_id", "label", "category", "score", "seller_name", "title"]
    print(f"===== {name} =====")
    print(f"適合率（誤通報の少なさ）: {r['precision']:.0%}  （通報候補 {r['tp'] + r['fp']}件中、模倣品 {r['tp']}件）")
    print(f"再現率（取りこぼしの少なさ）: {r['recall']:.0%}  （模倣品 {r['tp'] + r['fn']}件中、通報候補 {r['tp']}件）")
    print("\n誤って通報候補になった出品:")
    print(r["false_reports"][cols].to_string(index=False) if len(r["false_reports"]) else "  なし")
    print("\n取りこぼした模倣品:")
    print(r["missed"][cols].to_string(index=False) if len(r["missed"]) else "  なし")
    print("\n正解ラベル × 判定区分:")
    print(r["table"])
    print()


if __name__ == "__main__":
    with pd.option_context("display.width", 200):
        before = evaluate(INITIAL_WEIGHTS)
        print_result("調整前（設計書の初期値）", before)
        if WEIGHTS != INITIAL_WEIGHTS:
            after = evaluate(WEIGHTS)
            print_result("調整後", after)
            changed = {k: f"{INITIAL_WEIGHTS[k]} → {WEIGHTS[k]}" for k in WEIGHTS if WEIGHTS[k] != INITIAL_WEIGHTS[k]}
            print("変更した重み:", changed)
            print(f"適合率 {before['precision']:.0%} → {after['precision']:.0%}、"
                  f"再現率 {before['recall']:.0%} → {after['recall']:.0%}")
