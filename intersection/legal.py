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


def recommendations(summary, tracks=(), usage=(), metric_box=None):
    items = []

    def add(stage, text, sources):
        items.append(dict(stage=stage, text=text, sources=sources))

    overflow = summary.get("confirmed_overflow_frames")
    peak, capacity = summary.get("peak_waiting_bikes"), summary.get("capacity")
    full = bool(capacity and peak is not None and peak >= capacity)
    target = metric_box or "分析範圍內的待轉框"
    if overflow:
        add("保留並調整", f"{target} 建議保留。優先沿不妨礙直行與轉彎的方向加寬，避免向路口中央延伸。若側向空間不足，改評估移位或調整放行時序。", ["R191","G1"])
    elif full:
        add("保留容量", f"{target} 暫不縮框。若入口排隊但框內仍有空位，先調整進入角度，讓機車能分散停放。", ["R191"])

    groups = {}
    for box in usage:
        protected = (overflow or full) and (not metric_box or metric_box == box["box"])
        if box["motor_crossings"] >= 2:
            groups.setdefault("移位", []).append(box["box"])
        if protected:
            continue
        if box["stopped"]:
            groups.setdefault("保留", []).append(box["box"])
        elif box["entered"]:
            groups.setdefault("檢討", []).append(box["box"])
        else:
            groups.setdefault("暫留", []).append(box["box"])
    actions = {
        "移位": "優先比對汽車行駛軌跡，將重疊側的框線往安全側退移。若退移會壓縮停等空間，評估整框平移，避開大型車轉彎範圍。",
        "保留": "優先保留待轉空間。即使評估開放直接左轉，也可保留待轉框，供不便切入內側的騎士使用。",
        "檢討": "暫留待轉框。若尖離峰均少有待轉需求，且有合法、安全的直接左轉路徑，可先評估解除強制兩段式左轉。確認機車及慢車都不再需要分段通行後，再由主管機關評估撤框並同步調整標誌。",
        "暫留": "暫不撤框或縮框，先確認框位與實際待轉方向相符，避免將短片中未拍到的需求視為零。",
    }
    for action, names in groups.items():
        add(action, "、".join(names) + "　" + actions[action], ["R191"])
    if summary.get("ttc_events") or summary.get("pet_events"):
        add("降低交會衝突", "若交會集中在轉彎處，沿實際轉彎路徑評估劃設行車導引線，避免引導車流穿過待轉框。若集中在放行初期，優先檢討放行順序。", ["G1"])
    if usage or overflow or full:
        add("待轉框畫法", "需重繪時，採線寬 15 公分的白色長方形框，框內可加註「待轉區」。前緣不超出橫交道路路面邊緣，後緣與行穿線原則上至少相隔 50 公分。", ["R191"])
    if not items:
        add("保留現有動線", "先維持現有動線，暫不撤除待轉區。若要開放機車直接左轉，先確認進口車道允許機車通行，且有足夠的換道距離與安全左轉時機。", [])
    return items


def result_advice(result):
    return recommendations(result.get("summary") or {}, usage=result.get("box_usage") or (),
                           metric_box=result.get("metric_box"))


def make_assessment(result):
    advice = result_advice(result)
    query = "待轉區溢流 機車停等 號誌早開 行人穿越 車道配置" if result["summary"].get("confirmed_overflow_frames") else "機車待轉區 行人穿越"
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

