"""BM25 keyword scoring, used alongside semantic search (hybrid retrieval).

Embeddings capture meaning but can under-rank exact terms such as names,
codes and numbers ("Kestrel-7", "5.8"). BM25 catches those. No extra
dependency: the scoring is a few lines of standard Okapi BM25.
"""
import math
import re
from collections import Counter

_TOKEN = re.compile(r"[a-z0-9]+(?:[-.][a-z0-9]+)*")
STOPWORDS = frozenset(
    "a an and are as at be by did do does for from had has have how in is it its of on or "
    "that the their them there these this to was were what when where which who whom why "
    "will with you your get each about".split()
)


def stem(token: str) -> str:
    """Light plural stemming so "laws" matches "law" and "properties" matches
    "property". Only plain words are changed; codes and numbers stay exact."""
    if len(token) <= 3 or not token.isalpha():
        return token
    if token.endswith("ies") and len(token) > 4:
        return token[:-3] + "y"
    if token.endswith("es") and token[:-2].endswith(("ss", "sh", "ch", "x", "z")):
        return token[:-2]
    if token.endswith("s") and not token.endswith(("ss", "us", "is")):
        return token[:-1]
    return token


def tokenize(text: str) -> list[str]:
    tokens = []
    for token in _TOKEN.findall(text.lower()):
        if token in STOPWORDS:
            continue
        tokens.append(stem(token))
        if "-" in token:  # "kestrel-7" also matches "kestrel"
            tokens.extend(stem(p) for p in token.split("-") if p and p not in STOPWORDS)
    return tokens


class BM25:
    def __init__(self, texts: list[str], k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.docs = [Counter(tokenize(t)) for t in texts]
        self.lengths = [sum(d.values()) for d in self.docs]
        self.avg_length = (sum(self.lengths) / len(self.lengths)) if self.docs else 0.0
        self.df = Counter(term for d in self.docs for term in d)
        n = self.n = len(self.docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in self.df.items()}

    def matches_rare_term(self, query: str, doc_index: int, max_share: float = 0.1) -> bool:
        """True if the chunk contains a distinctive query word (a name, code or number)
        that appears in at most `max_share` of the document's chunks."""
        limit = max(1, int(self.n * max_share))
        doc = self.docs[doc_index]
        return any(
            len(t) >= 3 and t in doc and self.df[t] <= limit for t in set(tokenize(query))
        )

    def scores(self, query: str) -> list[float]:
        terms = [t for t in set(tokenize(query)) if t in self.idf]
        out = []
        for doc, length in zip(self.docs, self.lengths):
            score = 0.0
            norm = self.k1 * (1 - self.b + self.b * length / (self.avg_length or 1))
            for term in terms:
                tf = doc.get(term, 0)
                if tf:
                    score += self.idf[term] * tf * (self.k1 + 1) / (tf + norm)
            out.append(score)
        return out
