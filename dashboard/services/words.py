"""按评论分词并缓存，覆盖率分母为同一方向的全部有效简中评论。"""
from collections import Counter
from functools import lru_cache
import re

from dashboard.config import STOPWORDS

# 固定对照相同的词，避免随着品类或推荐方向切换而改变主题定义。
TOPICS = ("剧情", "角色", "战斗", "难度", "地图", "优化")


@lru_cache(maxsize=3000)
def terms(text):
    import jieba

    cleaned = re.sub(r"\[/?[^\]\n]{1,100}\]|https?://\S+", " ", text)
    return tuple(w for w in jieba.cut(cleaned)
                 if re.fullmatch(r"[\u4e00-\u9fff]{2,}", w) and w not in STOPWORDS)


def word_profile(reviews, sentiment):
    sample = reviews[reviews.是否中文 & reviews.has_text & reviews.文本长度.ge(8)]
    subsets = {"positive": sample[sample.是否好评], "negative": sample[~sample.是否好评]}
    result = {}
    all_words = Counter()
    by_topic = {term: {"term": term} for term in TOPICS}
    for key, sub in subsets.items():
        count = Counter()
        coverage = Counter()
        for text in sub.评测正文.dropna():
            tokens = terms(text)
            count.update(tokens)
            coverage.update(dict.fromkeys(tokens, 1))
        all_words.update(count)
        for term, row in by_topic.items():
            row[key] = round(100 * coverage[term] / len(sub), 1) if len(sub) else None
        result[key] = {
            "count": len(sub),
            "terms": [
                {"term": word, "mentions": count[word], "reviews": n,
                 "coverage_pct": round(n * 100 / len(sub), 1)}
                for word, n in coverage.most_common(10)
            ],
            "words": count.most_common(100),
        }
    selected = result.get(sentiment)
    n = selected["count"] if selected else len(sample)
    words = selected["words"] if selected else all_words.most_common(100)
    text = f"{n:,} 条有效简中评论" + ("，高频词为" + "、".join(w for w, _ in words[:3]) + "。" if words else "，没有可展示的词。")
    for group in result.values():
        del group["words"]
    return {
        "words": words, "sample_reviews": n, "groups": result, "insight": text,
        "topics": list(by_topic.values()) if len(sample) else [],
        "story": {"headline": text if words else "当前范围没有可分析的中文词语",
                  "evidence": [], "caveat": "按推荐标签分组，词频反映提及次数，不推断词语本身的情绪。"},
    }
