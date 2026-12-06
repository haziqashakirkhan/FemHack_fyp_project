"""Section-based TF-IDF RAG pipeline over Sahulat_Data_Pack/clean/sahulat_policies_faq.md."""

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
import re
from typing import Any

from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS, TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from app.core.config import get_settings

TOKEN_RE = re.compile(r"[a-z0-9]+")
STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "do", "does",
    "for", "from", "how", "i", "if", "in", "is", "it", "me", "my", "of",
    "on", "or", "sahulat", "the", "to", "what", "when", "where", "which", "with", "you", "your",
}


@dataclass(frozen=True)
class PolicySection:
    """One Markdown section parsed from sahulat_policies_faq.md."""

    section: str
    content: str
    full_text: str


def _normalize_tokens(text: str) -> set[str]:
    tokens = set()
    for tok in TOKEN_RE.findall(text.lower()):
        if tok in STOPWORDS or len(tok) <= 1:
            continue
        # Lightweight plural normalization so 'refunds'/'refund', 'hours'/'hour' match
        if len(tok) > 4 and tok.endswith("s"):
            tokens.add(tok[:-1])
        tokens.add(tok)
    return tokens


def load_policy_sections(faq_path: Path | None = None) -> list[PolicySection]:
    """Load and split sahulat_policies_faq.md into meaningful ## heading sections."""
    path = faq_path or (get_settings().resolved_data_dir / "sahulat_policies_faq.md")
    if not path.exists():
        raise FileNotFoundError(f"Policy FAQ document not found: {path}")

    raw_lines = path.read_text(encoding="utf-8").splitlines()
    sections: list[PolicySection] = []
    current_title: str | None = None
    buffer: list[str] = []

    for line in raw_lines:
        stripped = line.strip()
        if stripped.startswith("## "):
            if current_title and buffer:
                content = "\n".join(buffer).strip()
                sections.append(
                    PolicySection(
                        section=current_title,
                        content=content,
                        full_text=f"{current_title}\n{content}",
                    )
                )
            current_title = stripped[3:].strip()
            buffer = []
        elif current_title is not None and stripped:
            buffer.append(stripped)

    if current_title and buffer:
        content = "\n".join(buffer).strip()
        sections.append(
            PolicySection(
                section=current_title,
                content=content,
                full_text=f"{current_title}\n{content}",
            )
        )

    return sections


URDU_POLICY_SYNONYMS: dict[str, str] = {
    "wapas": "refund",
    "paise wapas": "refund",
    "واپسی": "refund",
    "رقم واپسی": "refund",
    "منسوخ": "cancellation",
    "منسوخی": "cancellation",
    "mansookh": "cancellation",
    "پالیسی": "policy",
    "ادائیگی": "payment",
    "فیس": "fee",
    "ڈاکٹر": "health",
}


def _expand_urdu_policy_terms(question: str) -> str:
    lowered = question.lower()
    extras = [eng for ur, eng in URDU_POLICY_SYNONYMS.items() if ur in lowered]
    return f"{question} {' '.join(extras)}".strip() if extras else question


class PolicyRAGService:
    """In-memory TF-IDF + lexical overlap retriever grounded in sahulat_policies_faq.md."""

    def __init__(self, faq_path: Path | None = None, min_score: float = 0.20):
        self.sections = load_policy_sections(faq_path)
        self.min_score = min_score
        self.vectorizer = TfidfVectorizer(
            ngram_range=(1, 2),
            stop_words=list(ENGLISH_STOP_WORDS | {"sahulat"}),
        )
        corpus = [s.full_text for s in self.sections]
        self.matrix = self.vectorizer.fit_transform(corpus) if corpus else None
        self.section_tokens = [_normalize_tokens(s.full_text) for s in self.sections]

    def retrieve(self, question: str, top_k: int = 3) -> list[dict[str, Any]]:
        """Return top-k policy sections above threshold, or [] when out of scope."""
        if not question or not question.strip() or self.matrix is None or not self.sections:
            return []

        expanded = _expand_urdu_policy_terms(question)
        q_vec = self.vectorizer.transform([expanded])
        tfidf_scores = cosine_similarity(q_vec, self.matrix).flatten()
        q_tokens = _normalize_tokens(expanded)

        scored: list[tuple[float, PolicySection]] = []
        for idx, sec in enumerate(self.sections):
            sec_toks = self.section_tokens[idx]
            overlap = len(q_tokens & sec_toks)
            overlap_bonus = (overlap / max(len(q_tokens), 1)) * 0.25 if q_tokens else 0.0
            combined = float(tfidf_scores[idx]) + overlap_bonus
            # Require at least some lexical or vector match above threshold
            if combined >= self.min_score and (float(tfidf_scores[idx]) > 0.0 or overlap > 0):
                scored.append((combined, sec))

        scored.sort(key=lambda item: item[0], reverse=True)
        return [
            {
                "section": sec.section,
                "content": sec.content,
                "score": round(score, 4),
            }
            for score, sec in scored[:top_k]
        ]


@lru_cache
def get_policy_rag_service() -> PolicyRAGService:
    """Cached singleton PolicyRAGService loaded from the configured clean data directory."""
    return PolicyRAGService()
