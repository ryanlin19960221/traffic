import json
import re
from collections import Counter
from functools import lru_cache
from math import sqrt
from pathlib import Path

from langchain_community.vectorstores import FAISS
from langchain_core.embeddings import Embeddings

CORPUS = Path(__file__).resolve().parents[1] / "data" / "legal.json"


def terms(text):
    words = re.findall(r"[a-z0-9]+|[\u4e00-\u9fff]+", text.lower())
    return Counter(token for word in words for n in (1, 2, 3)
                   for i in range(len(word) - n + 1) if (token := word[i:i+n]))


class CharacterEmbeddings(Embeddings):
    def __init__(self, texts):
        self.vocabulary = sorted({term for text in texts for term in terms(text)})

    def embed_query(self, text):
        counts = terms(text)
        dense = [sqrt(counts.get(term, 0)) * len(term) for term in self.vocabulary]
        scale = sqrt(sum(x*x for x in dense)) or 1
        return [x / scale for x in dense]

    def embed_documents(self, texts):
        return [self.embed_query(text) for text in texts]


@lru_cache(maxsize=1)
def index():
    rules = json.loads(CORPUS.read_text(encoding="utf-8"))
    texts = [f"{r['title']} {r['summary']} {r['tags']}" for r in rules]
    return FAISS.from_texts(texts, CharacterEmbeddings(texts), metadatas=rules)


def retrieve(query, limit=4):
    if not query.strip():
        return []
    return [doc.metadata for doc, distance in index().similarity_search_with_score(query, k=limit)
            if distance < 1.93]


def recommendations(summary):
    if summary["oi_pct"] is None:
        return [dict(stage="補充資料", text="取得影片同期號誌時制，確認待轉機車放行時段後重新分析。", sources=[])]
    if not (summary["confirmed_overflow_frames"] or summary["ttc_events"] or summary["pet_events"]):
        return [dict(stage="持續觀測", text="擴大觀測時段，抽查待轉區邊界、停等軌跡與行穿線淨空。", sources=["R191", "R185"])]
    return [
        dict(stage="短期 · 檢查號誌", text="複核停等與放行時序。符合丁字路口條件時，可評估待轉機慢車綠燈早開，並檢查行人放行及清道時間。", sources=["R191", "R185"]),
        dict(stage="中期 · 評估標線配置", text="量測道路斷面，評估車道重配與偏心左轉方案。確認大車轉彎包絡、尖峰流量及機車轉向規定，再選擇可行方案。", sources=["S99", "G1"]),
        dict(stage="長期 · 評估行人設施", text="調查行人需求、過街距離與視距，評估庇護設施及轉角重整，並檢核待轉與直行動線。", sources=["R185", "G1"]),
    ]


def make_assessment(result):
    advice = recommendations(result["summary"])
    query = "待轉區溢流 機車停等 號誌早開 行人穿越 車道配置" if len(advice) > 1 else "機車待轉區 行人穿越"
    hits = {r["id"]: r for r in retrieve(query, limit=3)}
    cited = {rid for item in advice for rid in item["sources"]}
    for rule in json.loads(CORPUS.read_text(encoding="utf-8")):
        if rule["id"] in cited:
            hits[rule["id"]] = rule
    return dict(recommendations=advice, sources=list(hits.values()))


def local_llm(model, result, assessment):
    from urllib.request import Request, urlopen

    if not re.fullmatch(r"[\w./:-]+", model):
        raise ValueError("請輸入已安裝的 Ollama 模型名稱")
    context = dict(mode=result["mode"], metrics=result["summary"], evidence=assessment)
    payload = dict(model=model, stream=False, system=(
        "以繁體中文起草待工程師複核的改善摘要。只用提供的證據，引用原有來源 ID，"
        "清楚標示模擬或未驗證，缺資料時明示缺項，不推測現場條件，不宣告合規。"),
        prompt=json.dumps(context, ensure_ascii=False))
    request = Request("http://127.0.0.1:11434/api/generate", data=json.dumps(payload).encode("utf-8"),
                      headers={"Content-Type": "application/json"})
    with urlopen(request, timeout=60) as response:
        return json.load(response)["response"]

