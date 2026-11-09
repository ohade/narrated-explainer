"""Reusable token, person and coin drawings with caller-supplied labels."""
from ..narrated_core import C, R, T, SKY, WHITE, INK2, SUN, SUN_INK
from ..build_motion import MG


def token(eid, label="item", alternate_label="result"):
    """A token whose body and labels can be animated independently."""
    return MG(eid,
              R(-56, -23, 112, 46, SKY, r=10).replace("<rect ", f'<rect id="{eid}-body" ', 1),
              T(0, 8, label, 22, WHITE, 700, "middle", on=SKY).replace("<text ", f'<text id="{eid}-a" ', 1),
              T(0, 8, alternate_label, 22, WHITE, 700, "middle", on=INK2).replace("<text ", f'<text id="{eid}-b" opacity="0" ', 1),
              origin="50% 50%")


def person(x, y, fill, eid=None):
    """A silhouette whose group fill can be animated."""
    ida = f' id="{eid}" class="m"' if eid else ""
    return (f'<g{ida} fill="{fill}"><circle cx="{x}" cy="{y}" r="11"/>'
            f'<path d="M{x - 17},{y + 44} q0,-26 17,-26 q17,0 17,26 z"/></g>')


def coin(eid):
    return MG(eid, C(0, 0, 14, SUN, SUN_INK, 3), C(0, 0, 7, "none", SUN_INK, 2), origin="50% 50%")
