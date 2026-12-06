"""模倣品トリアージ画面（設計書 4）。起動：streamlit run app.py"""
import pandas as pd
import streamlit as st

from ai_review import api_key_available, format_finding, review_listings
from evaluate import evaluate
from score import INITIAL_WEIGHTS, REPORT_THRESHOLD, REVIEW_THRESHOLD, SUBSTITUTION_RATE, WEIGHTS, score_listings

st.set_page_config(page_title="HANAMI 模倣品トリアージ", layout="wide")

CATEGORY_ORDER = ["通報候補", "要確認", "対象外"]
CATEGORY_MARK = {"通報候補": "● 通報候補", "要確認": "◐ 要確認", "対象外": "○ 対象外"}


@st.cache_data
def load_scored() -> pd.DataFrame:
    df = score_listings()
    # AIの所見（任意）：.env に ANTHROPIC_API_KEY がない・通信に失敗した場合は空欄のまま
    findings = review_listings(list(zip(df["title"], df["description"])))
    df["ai_finding"] = [format_finding(f) for f in findings]
    return df


@st.cache_data
def load_evaluation() -> tuple[dict, dict]:
    return evaluate(INITIAL_WEIGHTS), evaluate(WEIGHTS)


def yen(value: float) -> str:
    return f"{value:,.0f}円"


df = load_scored()

# --- 上部の数字 ---------------------------------------------------------------
st.title("HANAMI 模倣品トリアージ")
st.caption("どれから手をつければ一番被害を減らせるか、なぜ疑わしいかを一覧で確認する（データはすべて架空）")

report = df[df["category"] == "通報候補"]
c1, c2, c3 = st.columns(3)
c1.metric("対象件数", f"{len(df)}件")
c2.metric("通報候補", f"{len(report)}件", f"要確認 {(df['category'] == '要確認').sum()}件", delta_color="off")
c3.metric("推定被害額の合計（月）", yen(report["est_damage_jpy"].sum()), "通報候補の合計", delta_color="off")

tab_priority, tab_seller, tab_eval = st.tabs(["優先順位", "出品者", "評価"])

# --- 優先順位 -----------------------------------------------------------------
with tab_priority:
    selected_categories = st.multiselect(
        "表示する区分", CATEGORY_ORDER, default=["通報候補", "要確認"],
    )
    view = df[df["category"].isin(selected_categories)].reset_index(drop=True)

    left, right = st.columns([3, 2], gap="large")
    with left:
        table = pd.DataFrame({
            "区分": view["category"].map(CATEGORY_MARK),
            "スコア": view["score"],
            "推定被害額（月）": view["est_damage_jpy"],
            "優先度": view["priority"],
            "出品者": view["seller_name"],
            "商品名": view["title"],
            "モール": view["platform"],
            "AIの所見": view["ai_finding"],
        })
        event = st.dataframe(
            table,
            hide_index=True,
            width="stretch",
            height=min(38 + 35 * len(table), 640),
            on_select="rerun",
            selection_mode="single-row",
            key="priority_table",
            column_config={
                "スコア": st.column_config.ProgressColumn("スコア", min_value=0, max_value=100, format="%.0f"),
                "推定被害額（月）": st.column_config.NumberColumn(format="localized"),
                "優先度": st.column_config.NumberColumn(format="localized"),
            },
        )
        st.caption(
            f"優先度 ＝ 推定被害額 × スコア ÷ 100。推定被害額 ＝ 推定月間販売数 × 正規価格 × 代替率 {SUBSTITUTION_RATE}。"
            "行を選ぶと右に疑わしい理由が出ます。"
        )
        if not api_key_available():
            st.caption("AIの所見：APIキーが設定されていないため空欄です（判定はルールだけで完結しています）。")

    with right:
        if view.empty:
            st.info("表示する区分を選んでください。")
        else:
            rows = event.selection.rows
            row = view.iloc[rows[0] if rows else 0]
            st.subheader(f"{row.listing_id}　{row.title}")
            st.markdown(f"**{CATEGORY_MARK[row.category]}**　スコア **{row.score:.0f}** / 100")
            d1, d2 = st.columns(2)
            d1.metric("出品価格", yen(row.price_jpy), f"正規価格 {yen(row.official_price_jpy)}", delta_color="off")
            d2.metric("推定被害額（月）", yen(row.est_damage_jpy), f"推定 {row.est_monthly_units}個/月", delta_color="off")
            st.markdown("**疑わしい理由**")
            st.markdown("\n".join("- " + line.lstrip("・") for line in row.reasons.splitlines()))
            if row.ai_finding:
                st.markdown("**AIの所見**（参考。スコアには使っていません）")
                st.markdown(row.ai_finding)
            st.markdown("**出品の情報**")
            st.markdown(
                f"- 出品者：{row.seller_name}（登録 {row.seller_age_days}日）\n"
                f"- モール：{row.platform}／発送：{row.ship_from}\n"
                f"- 説明文：{row.description}"
            )
            if not rows:
                st.caption("一覧で行を選ぶと切り替わります（今は優先度1位を表示）。")

# --- 出品者 -------------------------------------------------------------------
with tab_seller:
    st.markdown("**1社を止めれば何件消えるか**：通報候補・要確認の出品を、出品者ごとにまとめました。")
    suspicious = df[df["category"] != "対象外"]
    sellers = (
        suspicious.groupby("seller_name")
        .agg(
            疑わしい出品=("listing_id", "count"),
            うち通報候補=("category", lambda s: (s == "通報候補").sum()),
            推定被害額=("est_damage_jpy", "sum"),
            最高スコア=("score", "max"),
            登録日数=("seller_age_days", "first"),
            モール=("platform", lambda s: "、".join(sorted(s.unique()))),
        )
        .sort_values("推定被害額", ascending=False)
        .reset_index()
        .rename(columns={"seller_name": "出品者", "推定被害額": "推定被害額（月）"})
    )
    st.dataframe(
        sellers,
        hide_index=True,
        width="stretch",
        column_config={
            "推定被害額（月）": st.column_config.ProgressColumn(
                format="localized", min_value=0, max_value=float(sellers["推定被害額（月）"].max()),
            ),
            "最高スコア": st.column_config.NumberColumn(format="%.0f"),
        },
    )
    top = sellers.iloc[0]
    st.caption(
        f"最も被害が大きい「{top['出品者']}」を止めると、{top['疑わしい出品']}件・"
        f"月 {yen(top['推定被害額（月）'])} 分の出品がまとめて消えます。"
    )

# --- 評価 ---------------------------------------------------------------------
with tab_eval:
    before, after = load_evaluation()
    st.markdown(
        "正解ラベル（評価専用。判定ロジックには使っていない）と突き合わせた、**通報候補**の精度です。"
        "模倣品（counterfeit）を陽性、それ以外を陰性としています。"
    )
    e1, e2, e3 = st.columns(3)
    e1.metric(
        "適合率（誤通報の少なさ）", f"{after['precision']:.0%}",
        f"調整前 {before['precision']:.0%}", delta_color="off",
    )
    e2.metric(
        "再現率（取りこぼしの少なさ）", f"{after['recall']:.0%}",
        f"調整前 {before['recall']:.0%}", delta_color="off",
    )
    e3.metric("誤通報", f"{after['fp']}件", f"取りこぼし {after['fn']}件", delta_color="off")

    labels = {
        "sig_price": "価格の乖離", "sig_variant": "商標の変形", "sig_unauthorized": "未許可の商標使用",
        "sig_risk_words": "危険な言葉", "sig_seller": "出品者の特徴", "sig_impersonation": "なりすまし",
    }
    weights_table = pd.DataFrame({
        "シグナル": [labels[k] for k in WEIGHTS],
        "調整前": [INITIAL_WEIGHTS[k] for k in WEIGHTS],
        "調整後": [WEIGHTS[k] for k in WEIGHTS],
    })
    w_col, t_col = st.columns(2, gap="large")
    with w_col:
        st.markdown("**重み（1回だけ調整）**")
        st.dataframe(weights_table, hide_index=True, width="stretch")
        st.caption(f"判定区分：{REPORT_THRESHOLD}点以上＝通報候補、{REVIEW_THRESHOLD}〜{REPORT_THRESHOLD - 1}点＝要確認、それ未満＝対象外")
    with t_col:
        st.markdown("**正解ラベル × 判定区分**")
        st.dataframe(after["table"].reindex(columns=CATEGORY_ORDER, fill_value=0), width="stretch")

    cols = {"listing_id": "ID", "label": "正解", "category": "区分", "score": "スコア", "seller_name": "出品者", "title": "商品名"}
    st.markdown("**取りこぼした模倣品**")
    if after["missed"].empty:
        st.write("なし")
    else:
        st.dataframe(after["missed"][list(cols)].rename(columns=cols), hide_index=True, width="stretch")
    st.markdown("**誤って通報候補になった出品**")
    if after["false_reports"].empty:
        st.write("なし")
    else:
        st.dataframe(after["false_reports"][list(cols)].rename(columns=cols), hide_index=True, width="stretch")
