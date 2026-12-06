"""AIの所見（設計書 3-5、任意）。

出品の商品名と説明文を Claude に渡し、「模倣品を示唆する表現があるか（はい／いいえ）と理由を一文で」を返させる。
- APIキーは python-dotenv でプロジェクト直下の .env から ANTHROPIC_API_KEY を読み込む
- キーがない・通信に失敗した場合は空の結果を返し、アプリは止めない
- 結果は output/ai_cache.json にキャッシュし、同じ出品では二度と API を呼ばない
- 判定（スコア）には使わない、おまけの列
"""
import hashlib
import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import anthropic
from dotenv import load_dotenv
from pydantic import BaseModel, Field

ROOT = Path(__file__).parent
CACHE_PATH = ROOT / "output" / "ai_cache.json"
MODEL = "claude-opus-5-5"
PROMPT_VERSION = "v1"  # プロンプトを変えたら上げる（古いキャッシュを使わないため）

load_dotenv(ROOT / ".env")

SYSTEM = (
    "あなたは化粧品ブランドの法務・知財部で、越境ECの出品を確認する担当者を補助しています。"
    "出品の商品名と説明文だけを読み、模倣品（偽物）を示唆する表現があるかを判断してください。"
    "例：replica、1:1 copy、A級品、same as original、OEM・工場直送、正規品をうたうのに不自然な表現、外部決済への誘導。"
    "正規品の転売や並行輸入、比較広告、一般的な宣伝文句だけなら「いいえ」とします。"
    "理由は日本語の一文で、根拠になった表現を引用してください。"
)


class Finding(BaseModel):
    suggests_counterfeit: bool = Field(description="模倣品を示唆する表現があれば true")
    reason: str = Field(description="判断の理由。日本語の一文")


def api_key_available() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY"))


def _cache_key(title: str, description: str) -> str:
    raw = json.dumps([MODEL, PROMPT_VERSION, title, description], ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _load_cache() -> dict:
    if CACHE_PATH.exists():
        return json.loads(CACHE_PATH.read_text(encoding="utf-8"))
    return {}


def _save_cache(cache: dict) -> None:
    CACHE_PATH.parent.mkdir(exist_ok=True)
    CACHE_PATH.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")


def _ask(client: anthropic.Anthropic, title: str, description: str) -> dict | None:
    """1件を判定する。失敗したら None（その行の所見は空になる）。"""
    try:
        response = client.beta.messages.parse(
            model=MODEL,
            max_tokens=1024,
            system=SYSTEM,
            messages=[{"role": "user", "content": f"商品名：{title}\n説明文：{description}"}],
            output_format=Finding,
            output_config={"effort": "low"},  # 短い分類なので浅い思考で十分
            # 安全分類で拒否された場合に、サーバー側で別モデルに切り替えて続行する
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
    except anthropic.APIError as e:
        print(f"AIの所見を取得できませんでした（{title}）：{e}")
        return None
    if response.stop_reason == "refusal" or response.parsed_output is None:
        return None
    return response.parsed_output.model_dump()


def review_listings(items: list[tuple[str, str]]) -> list[dict | None]:
    """(商品名, 説明文) の一覧を判定する。キーがなければすべて None。"""
    if not api_key_available():
        return [None] * len(items)

    cache = _load_cache()
    keys = [_cache_key(t, d) for t, d in items]
    todo = [(k, t, d) for k, (t, d) in zip(keys, items) if k not in cache]

    if todo:
        client = anthropic.Anthropic()  # ANTHROPIC_API_KEY を環境変数（.env から読み込み済み）から使う
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda x: _ask(client, x[1], x[2]), todo))
        for (k, _, _), result in zip(todo, results):
            if result is not None:  # 失敗した分はキャッシュせず、次回やり直す
                cache[k] = result
        _save_cache(cache)

    return [cache.get(k) for k in keys]


def format_finding(finding: dict | None) -> str:
    if finding is None:
        return ""
    return ("はい：" if finding["suggests_counterfeit"] else "いいえ：") + finding["reason"]


if __name__ == "__main__":
    from load import load_listings

    df = load_listings()
    if not api_key_available():
        print("ANTHROPIC_API_KEY が .env にないため、AIの所見は空になります。")
    findings = review_listings(list(zip(df["title"], df["description"])))
    for lid, title, f in zip(df["listing_id"], df["title"], findings):
        print(f"{lid}  {title[:30]:<30}  {format_finding(f)}")
