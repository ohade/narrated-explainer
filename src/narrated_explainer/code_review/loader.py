"""Load a per-PR folder: review.json (pinned refs) and content.py (author data), plus the slide order."""
import importlib.util
import os
from ..flavors import read_review_mode
from .order import Order
from . import source


def load_content(pr_dir):
    spec = importlib.util.spec_from_file_location('pr_content', os.path.join(pr_dir, 'content.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def make_order(content, mode='by-commit'):
    return Order(content.HL, content.STOPS, len(content.COMMITS), legend=True,
                 mode=mode, flow=getattr(content, 'FLOW', None))


def load(pr_dir):
    review = source.load_review(pr_dir)
    mode = read_review_mode(review)
    content = load_content(pr_dir)
    order = make_order(content, mode)
    if mode == 'whole-pr':
        source.validate_whole_pr_stops(source.Pinned(review), content.STOPS)
    return content, order


def load_all(pr_dir):
    content, order = load(pr_dir)
    review = source.load_review(pr_dir)
    return review, content, order
