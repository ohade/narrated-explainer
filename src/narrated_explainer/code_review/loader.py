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


def make_order(content):
    return Order(content.HL, content.STOPS, len(content.COMMITS), legend=True)


def load(pr_dir):
    review = source.load_review(pr_dir)
    if read_review_mode(review) == 'whole-pr':
        raise ValueError('whole-pr review mode is not supported yet')
    content = load_content(pr_dir)
    return content, make_order(content)


def load_all(pr_dir):
    content, order = load(pr_dir)
    review = source.load_review(pr_dir)
    return review, content, order
