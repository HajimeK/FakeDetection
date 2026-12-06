"""シグナルのテスト。`python test_signals.py` でも pytest でも実行できる。"""
from load import load_listings, load_reference
from signals import (
    SIGNAL_COLUMNS,
    add_signals,
    impersonation,
    price_deviation,
    risk_words,
    trademark_variant,
    unauthorized_use,
)

MARKS = ["HANAMI", "ハナミ", "花見コスメ"]
AUTHORIZED = {"HANAMI Official Store", "Tokyo Beauty Direct", "Sakura Trading Asia"}


def _scored():
    ref = load_reference()
    return add_signals(
        load_listings(),
        ref["trademarks"]["mark"].tolist(),
        set(ref["authorized_sellers"]["seller_name"]),
    ).set_index("listing_id")


# --- 関数単位 ---------------------------------------------------------------
def test_price_deviation():
    assert price_deviation(1200, 6600) == 1.0  # 18%：強い
    assert price_deviation(3900, 6600) == 0.5  # 59%：中程度
    assert price_deviation(6200, 6600) == 0.0  # 94%：乖離なし


def test_trademark_variant():
    for title in ["HANAMl Moist Serum", "H4NAMI UV Milk", "HANA MI Replica", "HANA-MI", "HANAM1"]:
        assert trademark_variant(title, MARKS) == 1.0, title
    for title in ["HANAMI モイストセラム", "Cherry Blossom Night Cream", "花見系 保湿美容液"]:
        assert trademark_variant(title, MARKS) == 0.0, title


def test_unauthorized_use():
    assert unauthorized_use("HANAMI 公式 SALE", "hanami.vn.official", MARKS, AUTHORIZED) == 1.0
    assert unauthorized_use("HANAMI モイストセラム", "HANAMI Official Store", MARKS, AUTHORIZED) == 0.0
    assert unauthorized_use("HANAMl Serum", "BeautyKing Global", MARKS, AUTHORIZED) == 0.0  # 変形は別シグナル


def test_risk_words():
    assert risk_words("Replica of Japanese best seller.") == 0.6
    assert risk_words("OEM factory supply.") == 1.0
    assert risk_words("公式アウトレット。決済はこちらのリンクから。") == 1.0
    assert risk_words("正規品。夜のスキンケアに。") == 0.0


def test_impersonation():
    assert impersonation("HANAMI ナイトクリーム", "hanami.vn.official", AUTHORIZED) == 1.0
    assert impersonation("HANAMI Cleansing Balm (Official Distributor)", "Sakura Trading Asia", AUTHORIZED) == 0.0


# --- 実データで、どの出品が何点になったか -----------------------------------------
def test_listings_variant():
    df = _scored()
    for lid in ["L004", "L008", "L007"]:  # HANAMl / H4NAMI / HANA MI
        assert df.loc[lid, "sig_variant"] == 1.0, lid
    assert df.loc["L011", "sig_variant"] == 0.0  # 正規の HANAMI


def test_listings_impersonation():
    df = _scored()
    assert df.loc["L003", "sig_impersonation"] == 1.0  # hanami.vn.official
    assert df.loc["L024", "sig_impersonation"] == 1.0


def test_authorized_sellers_all_zero():
    df = _scored()
    authorized_rows = df[df["seller_name"].isin(AUTHORIZED)]
    assert len(authorized_rows) == 5
    assert (authorized_rows[SIGNAL_COLUMNS] == 0).all().all(), authorized_rows[SIGNAL_COLUMNS]


def test_seller_profile():
    df = _scored()
    assert df.loc["L002", "sig_seller"] == 1.0  # BeautyKing Global：45日＋疑わしい出品4件
    assert df.loc["L001", "sig_seller"] == 0.0  # 900日・1件


if __name__ == "__main__":
    tests = [(n, f) for n, f in globals().items() if n.startswith("test_")]
    for name, fn in tests:
        fn()
        print(f"OK  {name}")
    print(f"\n{len(tests)} 件すべて成功")
