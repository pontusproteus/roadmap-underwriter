"""Product stage: how mature the product is, and what the review should ask of it.

The scoring rules are the same at every stage, so a rating always means the
same thing. What changes is what the model is asked to look for, how the
summary frames next steps, and whether the app shows letter ratings by default.
"""

from __future__ import annotations

from roadmap_underwriter.models import Book, Stage

LABELS = {
    Stage.EXPLORING: "Exploring",
    Stage.VALIDATING: "Validating",
    Stage.SCALING: "Scaling",
}

DESCRIPTIONS = {
    Stage.EXPLORING: "Working out whether there's a real problem and what might be useful. Few or no users yet.",
    Stage.VALIDATING: "Testing whether people want it and will use or pay for it.",
    Stage.SCALING: "An established product deciding where to invest next.",
}

_REVIEW = {
    Stage.EXPLORING: (
        "This product is at an early, exploratory stage: the team is working out whether there is a real "
        "problem and what might be useful, and has few or no users. Don't judge it as a funded commercial "
        "product. For demand, ask whether there are signs of a real, painful problem for a specific person, "
        "not whether there is a large paying market. Expect most assumptions to be untested, and say so "
        "without treating it as a failing. Prefer questions about who has the problem and how they cope today."
    ),
    Stage.VALIDATING: (
        "This product is testing whether people want it and will use or pay for it. Judge demand on evidence "
        "of real use, willingness to pay and alternatives people already have."
    ),
    Stage.SCALING: (
        "This is an established product deciding where to invest next. Weigh competitive position, effort, "
        "dependencies and the cost of delay as heavily as demand."
    ),
}

_NEXT_STEPS = {
    Stage.EXPLORING: (
        "The product is exploratory, so make next_steps the cheapest tests that would teach the team the most: "
        "a conversation, a prototype shown to five people, a manual version of the feature. Not market research "
        "or launch plans. Don't present untested assumptions as failings; at this stage they're the next things to learn."
    ),
    Stage.VALIDATING: "",
    Stage.SCALING: "Where they matter, include next steps about competitive moves, delivery cost and dependencies.",
}


# What's riding on it. A side project built for its own sake isn't judged like a company's
# make-or-break investment: the same scoring rules, a different conversation.
STAKES = {
    "side": ("Side project", "Your own time, built for its own sake and curiosity about where it could go."),
    "team": ("Team bet", "A team's time and budget; a wrong call costs weeks of work."),
    "company": ("Company bet", "A significant investment; a wrong call is expensive for the business."),
}
_STAKES_RULE = {
    "side": (
        "This is a side project: the maker builds it in their own time, for the enjoyment of it and curiosity about "
        "its potential, not as a business investment. Don't judge it as a funded venture or a studio's make-or-break "
        "bet, and don't warn about wasted money or company risk. Effort means the maker's own time, which is worth "
        "something but isn't a budget. Demand matters as far as the maker wants other people to use it. Ask what would "
        "make it worth their time and what they're curious to find out, not about markets, revenue or investors."
    ),
    "team": "A team is putting its own time and budget into this, so a wrong call costs weeks of a team's work.",
    "company": "This is a significant company investment: a wrong call is expensive, so weigh evidence for demand, "
               "competition and cost carefully.",
}
BUILD = {
    "solo-ai": ("One person with AI coding help", "Built by one person using AI coding tools."),
    "small": ("Small team", "Two to five people."),
    "large": ("Larger team", "More than five people, with separate roles."),
}
_BUILD_RULE = {
    "solo-ai": (
        "It's built by one person using AI coding tools. Judge effort on that basis: what used to take a team weeks "
        "can take one person days. Don't assume a large team, long build or testing cycles, or handoffs."
    ),
    "small": "It's built by a small team of two to five people.",
    "large": "It's built by a larger team with separate roles.",
}


def context_rule(stakes: str = "", build: str = "") -> str:
    """What's at stake and how it's built, as a sentence or two for any prompt. Empty if not said."""
    return " ".join(r for r in (_STAKES_RULE.get(stakes, ""), _BUILD_RULE.get(build, "")) if r)


def stage_of(book: Book) -> Stage:
    return book.stage or Stage.VALIDATING


def review_rule(stage: Stage, goal: str = "", stakes: str = "", build: str = "") -> str:
    rule = _REVIEW[stage]
    if context_rule(stakes, build):
        rule += " " + context_rule(stakes, build)
    if goal.strip():
        rule += f' The team says what it is trying to find out right now is: "{goal.strip()}". Make sure your assumptions and questions bear on that.'
    return rule


def summary_rule(book: Book) -> str:
    stage = stage_of(book)
    lines = [f"Product stage: {LABELS[stage].lower()}. {DESCRIPTIONS[stage]}"]
    if context_rule(book.stakes, book.build):
        lines.append(context_rule(book.stakes, book.build))
    if book.learning_goal.strip():
        lines.append(f"What the team is trying to find out right now: {book.learning_goal.strip()}")
    if _NEXT_STEPS[stage]:
        lines.append(_NEXT_STEPS[stage])
    return "\n".join(lines)
