import math
import re
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from urllib.parse import unquote, urlsplit

_TOKEN_PATTERN = re.compile(r"[^\W_]+", re.UNICODE)
_STOPWORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "collect",
        "discover",
        "find",
        "for",
        "from",
        "in",
        "of",
        "on",
        "the",
        "to",
        "web",
        "website",
        "websites",
    }
)
_DEFAULT_SYNONYMS: dict[str, tuple[str, ...]] = {
    "job": (
        "jobs",
        "career",
        "careers",
        "opening",
        "openings",
        "position",
        "positions",
        "role",
        "roles",
        "vacancy",
        "vacancies",
        "recruitment",
        "hiring",
    ),
    "career": (
        "careers",
        "job",
        "jobs",
        "opening",
        "openings",
        "position",
        "positions",
        "role",
        "roles",
    ),
    "engineer": ("engineering", "engineers"),
    "engineering": ("engineer", "engineers"),
    "ai": ("artificial intelligence", "machine learning"),
}


@dataclass(frozen=True, slots=True)
class RelevanceWeights:
    """Relative weights for URL and page-text relevance signals."""

    path: float = 0.4
    title: float = 0.3
    anchor_text: float = 0.2
    meta_description: float = 0.1

    def __post_init__(self) -> None:
        values = (
            self.path,
            self.title,
            self.anchor_text,
            self.meta_description,
        )
        if any(not math.isfinite(weight) or weight < 0 for weight in values):
            raise ValueError("Relevance weights must be finite and non-negative")
        if sum(values) <= 0:
            raise ValueError("At least one relevance weight must be positive")


@dataclass(frozen=True, slots=True)
class RelevanceScore:
    """Numerical relevance and a deterministic explanation of its evidence."""

    score: float
    matched_keywords: tuple[str, ...]
    explanation: tuple[str, ...]


class URLRelevanceScorer:
    """Score URL candidates using objective terms and configurable field weights."""

    def __init__(
        self,
        weights: RelevanceWeights | None = None,
        synonyms: Mapping[str, Iterable[str]] | None = None,
    ) -> None:
        self._weights = weights or RelevanceWeights()
        self._synonyms = self._normalize_synonyms(synonyms or {})

    def score(
        self,
        url: str,
        objective: str,
        *,
        title: str = "",
        anchor_text: str | Iterable[str] = "",
        meta_description: str = "",
    ) -> RelevanceScore:
        """Return a 0–100 relevance score with per-field matching details."""

        objective_terms = [
            token for token in self._tokenize(objective) if token not in _STOPWORDS
        ]
        objective_terms = list(dict.fromkeys(objective_terms))
        if not objective_terms:
            raise ValueError("Objective must contain at least one meaningful keyword")

        concepts = [
            (term, {term, *self._synonyms.get(term, ())}) for term in objective_terms
        ]
        anchors = anchor_text if isinstance(anchor_text, str) else " ".join(anchor_text)
        fields = (
            ("path", "path", " ".join(self._tokenize(unquote(urlsplit(url).path)))),
            ("title", "title", title),
            ("anchor text", "anchor_text", anchors),
            ("meta description", "meta_description", meta_description),
        )

        weights = {
            "path": self._weights.path,
            "title": self._weights.title,
            "anchor_text": self._weights.anchor_text,
            "meta_description": self._weights.meta_description,
        }
        total_weight = sum(weights.values())
        weighted_coverage = 0.0
        matched_terms: set[str] = set()
        explanations = []

        for label, field_name, text in fields:
            tokens = set(self._tokenize(text))
            matches = [
                (term, sorted(variants & tokens))
                for term, variants in concepts
                if variants & tokens
            ]
            coverage = len(matches) / len(concepts)
            weighted_coverage += weights[field_name] * coverage
            matched_terms.update(term for term, _ in matches)

            if matches:
                details = "; ".join(
                    term
                    if term in found_terms
                    else f"{term} matched {', '.join(found_terms)}"
                    for term, found_terms in matches
                )
                explanations.append(
                    f"{label}: matched {len(matches)}/{len(concepts)} concepts "
                    f"({details})"
                )
            else:
                explanations.append(
                    f"{label}: matched 0/{len(concepts)} objective concepts"
                )

        score_value = round(100 * weighted_coverage / total_weight, 2)
        explanations.append(
            f"overall: {score_value:.2f}/100 using configured weighted keyword coverage"
        )

        return RelevanceScore(
            score=score_value,
            matched_keywords=tuple(
                term for term in objective_terms if term in matched_terms
            ),
            explanation=tuple(explanations),
        )

    @staticmethod
    def _tokenize(value: str) -> list[str]:
        normalized = unicodedata.normalize("NFKC", value).casefold()
        return _TOKEN_PATTERN.findall(normalized)

    @classmethod
    def _normalize_synonyms(
        cls,
        synonyms: Mapping[str, Iterable[str]],
    ) -> dict[str, set[str]]:
        normalized = {
            key: {token for value in values for token in cls._tokenize(value)}
            for key, values in _DEFAULT_SYNONYMS.items()
        }

        for key, values in synonyms.items():
            key_tokens = cls._tokenize(key)
            if len(key_tokens) != 1:
                raise ValueError("Synonym keys must each be one keyword")

            expansions: set[str] = set()
            for value in values:
                expansions.update(cls._tokenize(value))
            normalized[key_tokens[0]] = expansions

        return normalized
