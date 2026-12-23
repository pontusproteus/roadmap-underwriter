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


def stage_of(book: Book) -> Stage:
    return book.stage or Stage.VALIDATING


def review_rule(stage: Stage, goal: str = "") -> str:
    rule = _REVIEW[stage]
    if goal.strip():
        rule += f' The team says what it is trying to find out right now is: "{goal.strip()}". Make sure your assumptions and questions bear on that.'
    return rule


def summary_rule(book: Book) -> str:
    stage = stage_of(book)
    lines = [f"Product stage: {LABELS[stage].lower()}. {DESCRIPTIONS[stage]}"]
    if book.learning_goal.strip():
        lines.append(f"What the team is trying to find out right now: {book.learning_goal.strip()}")
    if _NEXT_STEPS[stage]:
        lines.append(_NEXT_STEPS[stage])
    return "\n".join(lines)
