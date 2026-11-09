#!/usr/bin/env python3
"""Build a by-commit or whole-PR code-review deck from a per-PR folder.

Usage: python3 build.py <pr-dir>
Reads  <pr-dir>/review.json (pinned refs), content.py (scenes, stops, narration, cue anchors), cues.json,
       audio/slide-<n>.mp3 (one clip per slide, reused or recorded elsewhere), outline.md (frozen English).
Writes code/, build/added.json, build/tree-data.json (pinned git reads), narration.json and deck.html.
"""
import json
import os
import sys

from . import hl_slides, loader, render, source


def narration(content, order):
    """narration.json: one entry per deck slide, from the content file."""
    narr = {'_note': content.META['narration_note']}
    for i, (kind, n) in enumerate(order.items):
        if kind == 'hl':
            narr[str(i + 1)] = content.HL[n]['narr']
        elif kind == 'ov':
            narr[str(i + 1)] = content.OVERVIEW['narr']
        else:
            narr[str(i + 1)] = next(st['narr'] for st in content.STOPS if st['slide'] == n)
    return narr


def build(pr_dir):
    pr_dir = os.path.abspath(pr_dir)
    review, content, order = loader.load_all(pr_dir)
    pin = source.Pinned(review)
    if order.mode == 'by-commit':
        for st in content.STOPS:
            assert pin.full(st['sha']) in pin.commits, 'stop %s names a commit outside the frozen list' % st['slide']
    assert [pin.full(c[1]) for c in content.COMMITS] == pin.commits, 'content COMMITS differ from review.json commits'
    source.extract(pin, content.STOPS, pr_dir, whole_pr=order.mode == 'whole-pr')
    tree = source.write_tree_data(pin, [c[1] for c in content.COMMITS], pr_dir)
    json.dump(narration(content, order), open(os.path.join(pr_dir, 'narration.json'), 'w'), indent=1, ensure_ascii=False)
    hls = hl_slides.all_slides(pr_dir, content, order) if content.HL else {}
    if order.mode == 'whole-pr':
        from .whole_pr import WholePRDeck
        deck = WholePRDeck(pr_dir, content, order, tree)
    else:
        deck = render.Deck(pr_dir, content, order, tree)
    page = deck.page(hls)
    open(os.path.join(pr_dir, 'deck.html'), 'w', encoding='utf-8').write(page)
    print('written deck.html', len(page), 'slides', order.total)


if __name__ == '__main__':
    build(sys.argv[1])
