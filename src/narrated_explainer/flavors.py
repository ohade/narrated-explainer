"""Fixed intake choices; language interpretation stays with the skill."""

MODES = ("by-commit", "whole-pr")
FORMS = {"material": "page", "code-review": "deck", "report-video": "video"}
PURPOSES = {"material": "material", "tutorial": "material", "animation": "material",
            "code-review": "code-review", "report-video": "report-video"}


def author_review_mode(mode: str | None) -> str:
    """New authoring must choose its teaching order."""
    if mode not in MODES:
        raise ValueError("Choose by-commit or whole-pr before authoring a review")
    return mode


def read_review_mode(review: dict) -> str:
    """Historical manifests without a mode retain their by-commit order."""
    return author_review_mode(review["mode"] if "mode" in review else "by-commit")


def select_intake(kind: str, *, flavor: str | None = None,
                  mode: str | None = None) -> dict:
    """Resolve an explicit purpose, without guessing from files on disk."""
    if kind not in PURPOSES:
        raise ValueError("Choose material, tutorial, animation, code-review or report-video")
    selected = flavor if flavor is not None else PURPOSES[kind]
    if selected not in FORMS:
        raise ValueError("Choose material, code-review or report-video")
    form = "deck" if selected == "material" and kind == "tutorial" else FORMS[selected]
    return {"flavor": selected, "form": form,
            "mode": author_review_mode(mode) if selected == "code-review" else None,
            "narration": True}
