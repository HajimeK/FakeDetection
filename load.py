"""データの読み込み：出品一覧に正規価格を結合する。"""
from pathlib import Path

import pandas as pd

DATA_DIR = Path(__file__).parent / "data"


def load_listings() -> pd.DataFrame:
    """listings に brand_master を product_id で結合した DataFrame を返す。"""
    listings = pd.read_csv(DATA_DIR / "listings.csv", encoding="utf-8")
    brand = pd.read_csv(DATA_DIR / "brand_master.csv", encoding="utf-8")
    df = listings.merge(
        brand[["product_id", "product_name", "official_price_jpy"]],
        on="product_id",
        how="left",
        validate="many_to_one",
    )
    return df


def load_reference() -> dict[str, pd.DataFrame]:
    """判定に使う参照データ（商標・正規の販売者）を返す。"""
    return {
        "trademarks": pd.read_csv(DATA_DIR / "trademarks.csv", encoding="utf-8"),
        "authorized_sellers": pd.read_csv(DATA_DIR / "authorized_sellers.csv", encoding="utf-8"),
    }


if __name__ == "__main__":
    df = load_listings()
    print(f"件数: {len(df)}")
    print(f"正規価格の欠損: {df['official_price_jpy'].isna().sum()}")
    with pd.option_context("display.max_columns", None, "display.width", 200):
        print(df.head())
