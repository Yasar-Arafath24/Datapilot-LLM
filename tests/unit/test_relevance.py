import pytest

from datapilot.discovery.relevance import (
    RelevanceWeights,
    URLRelevanceScorer,
)


def test_relevance_scorer_ranks_matching_career_url_above_about_page() -> None:
    scorer = URLRelevanceScorer()
    objective = "Collect AI engineer job requirements from company career websites"

    career = scorer.score(
        "https://example.com/careers/ai-engineer",
        objective,
        title="AI Engineer Careers",
        anchor_text="Explore open positions",
        meta_description=(
            "Requirements for our artificial intelligence engineering roles"
        ),
    )
    about = scorer.score(
        "https://example.com/about",
        objective,
        title="About Our Company",
        anchor_text="Learn about our mission",
        meta_description="Company history and leadership",
    )

    assert 0 <= career.score <= 100
    assert career.score > about.score
    assert {"ai", "engineer", "job"}.issubset(career.matched_keywords)


def test_relevance_scorer_explains_each_weighted_signal() -> None:
    result = URLRelevanceScorer().score(
        "https://example.com/jobs/ai-engineer",
        "AI engineer job",
        title="AI Engineer",
        anchor_text=("Jobs", "Machine Learning Engineer"),
        meta_description="Open engineering positions",
    )

    assert result.score > 0
    assert len(result.explanation) == 5
    assert result.explanation[0].startswith("path:")
    assert result.explanation[1].startswith("title:")
    assert result.explanation[2].startswith("anchor text:")
    assert result.explanation[3].startswith("meta description:")
    assert result.explanation[4].startswith("overall:")


def test_relevance_weights_are_configurable() -> None:
    path_only = URLRelevanceScorer(
        weights=RelevanceWeights(
            path=1,
            title=0,
            anchor_text=0,
            meta_description=0,
        )
    )

    with_title = path_only.score(
        "https://example.com/jobs",
        "AI engineer job",
        title="AI Engineer Jobs",
    )
    without_title = path_only.score(
        "https://example.com/jobs",
        "AI engineer job",
        title="Completely unrelated heading",
    )

    assert with_title.score == without_title.score


def test_relevance_scorer_accepts_objective_specific_synonyms() -> None:
    scorer = URLRelevanceScorer(synonyms={"scientist": ("researcher", "research")})

    result = scorer.score(
        "https://example.com/opening/researcher",
        "AI scientist opening",
    )

    assert "scientist" in result.matched_keywords
    assert "opening" in result.matched_keywords


def test_relevance_scorer_is_deterministic() -> None:
    scorer = URLRelevanceScorer()
    arguments = {
        "url": "https://example.com/jobs/ai-engineer",
        "objective": "AI Engineer Jobs",
        "title": "AI engineer",
        "anchor_text": "Open roles",
    }

    assert scorer.score(**arguments) == scorer.score(**arguments)


@pytest.mark.parametrize(
    "objective",
    ["", "the and from"],
)
def test_relevance_scorer_rejects_objectives_without_keywords(
    objective: str,
) -> None:
    with pytest.raises(ValueError, match="meaningful keyword"):
        URLRelevanceScorer().score("https://example.com/", objective)


@pytest.mark.parametrize(
    "arguments",
    [
        {"path": -1},
        {"title": float("inf")},
        {
            "path": 0,
            "title": 0,
            "anchor_text": 0,
            "meta_description": 0,
        },
    ],
)
def test_relevance_weights_reject_invalid_values(
    arguments: dict[str, float],
) -> None:
    with pytest.raises(ValueError, match="weight"):
        RelevanceWeights(**arguments)


def test_relevance_scorer_rejects_multiword_synonym_keys() -> None:
    with pytest.raises(ValueError, match="one keyword"):
        URLRelevanceScorer(synonyms={"machine learning": ("ML",)})
