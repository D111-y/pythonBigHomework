"""按评论分词并缓存，覆盖率分母为同一方向的全部有效简中评论。"""
from collections import Counter
from functools import lru_cache
import logging
import re
import threading
import warnings

from dashboard.config import STOPWORDS

# 固定对照相同的词，避免随着品类或推荐方向切换而改变主题定义。
TOPICS = ("剧情", "角色", "战斗", "难度", "地图", "优化")

_JIEBA_LOCK = threading.Lock()
_JIEBA = None
# 词典初始化时不需要逐行展示的过程日志；保留「Prefix dict has been built successfully.」。
_NOISY_JIEBA_LOGS = (
    "Building prefix dict from ",
    "Loading model from cache ",
    "Loading model cost ",
)


class _JiebaInitLogFilter(logging.Filter):
    def filter(self, record):
        return not record.getMessage().startswith(_NOISY_JIEBA_LOGS)


def get_jieba():
    """线程安全地加载 jieba：只屏蔽导入期的弃用警告与三行词典加载过程日志。"""
    global _JIEBA
    if _JIEBA is not None:
        return _JIEBA
    with _JIEBA_LOCK:
        if _JIEBA is None:
            with warnings.catch_warnings():
                warnings.filterwarnings(
                    "ignore", category=UserWarning,
                    message=r"pkg_resources is deprecated.*",
                )
                import jieba
            logging.getLogger("jieba").addFilter(_JiebaInitLogFilter())
            _JIEBA = jieba
    return _JIEBA


@lru_cache(maxsize=3000)
def terms(text):
    jieba = get_jieba()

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
    if words:
        text += " 词频只表示被提及的次数，不等同于情感强度。"
    for group in result.values():
        del group["words"]

    label = {"all": "全部评论", "positive": "好评组", "negative": "差评组"}.get(sentiment, "全部评论")
    if words:
        top_text = "、".join(f"「{word}」{count} 次" for word, count in words[:3])
        term_names = "、".join(f"「{word}」" for word, _ in words[:3])
        data_text = f"当前{label}覆盖 {n:,} 条有效简中评论；出现最多的是{top_text}。"
        if sentiment == "negative":
            conclusion = (
                f"差评组的高频词集中在{term_names}，可作为排查投诉的入口；"
                "但词频只说明被提到得多，不等于这些词本身就是批评或问题原因。"
            )
            direction = (
                f"把{term_names}转成排障和体验检查清单，先核对原评论与缺陷记录，"
                "再按严重度修复；更新后用同一口径复采，观察差评高频词是否减少。"
            )
        elif sentiment == "positive":
            conclusion = (
                f"好评组的高频词集中在{term_names}，可作为正向体验线索；"
                "但词频只说明被提到得多，不等于它们导致了满意。"
            )
            direction = (
                f"从好评高频词中提炼可复用的体验（如{term_names}），"
                "先通过小范围试玩确认哪些体验真正影响推荐意愿，再决定研发投入。"
            )
        else:
            conclusion = (
                f"全部评论的高频词集中在{term_names}，说明这些话题在玩家讨论中出现最多；"
                "但“喜欢、不错”这样的评价词与“剧情、角色”这样的对象词混在一起，"
                "不能直接把字号当成功能优先级。"
            )
            direction = (
                f"把{term_names}当作待验证的体验假设：抽查原评论并做访谈，"
                "转成原型验收点或测试题，再用试玩验证；不要因为某个词字号大就直接增加功能。"
            )
        judgment = (
            "词频只统计出现次数，不是重要性、满意率或情感强度；同一个词可能同时出现在"
            "好评和差评里，长评论也有更多被计到的机会。好评与差评的条数并不相等，"
            "不能直接比较两组原始次数；当前只统计近期、至少 8 个字符的简体中文评论。"
        )
        chart_analysis = {
            "data": data_text, "conclusion": conclusion,
            "judgment": judgment, "direction": direction,
        }
    else:
        chart_analysis = {
            "data": f"当前{label}覆盖 {n:,} 条有效简中评论，但没有可展示的高频词。",
            "conclusion": "样本中没有足够的高频词，无法概括讨论重点。",
            "judgment": "这可能是评论过短、语言筛选或分词后无有效词，不代表玩家没有反馈。",
            "direction": "先扩大有效评论样本，再据此决定玩法或功能方向。",
        }

    return {
        "words": words, "sample_reviews": n, "groups": result, "insight": text,
        "analysis": chart_analysis, "sentiment": sentiment,
        "topics": list(by_topic.values()) if len(sample) else [],
        "story": {"headline": text if words else "当前范围没有可分析的中文词语",
                  "evidence": [], "caveat": "按推荐标签分组，词频反映提及次数，不推断词语本身的情绪。"},
    }
