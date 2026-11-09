"""Build-time syntax colouring (Java, SQL). Returns segments that cover the line exactly, so decoded text is unchanged."""
import re

JAVA_KW = set(('abstract assert boolean break byte case catch char class const continue default do double else enum '
               'extends final finally float for goto if implements import instanceof int interface long native new '
               'package private protected public return short static strictfp super switch synchronized this throw '
               'throws transient try void volatile while record var true false null yield').split())
JAVA = re.compile(r'(?P<cm>//.*$)|(?P<bc>/\*.*?\*/)|(?P<str>"(?:\\.|[^"\\])*")|(?P<chr>\'(?:\\.|[^\'\\])\')'
                  r'|(?P<ann>@[A-Za-z_]\w*)|(?P<num>\b\d[\d_]*(?:\.\d+)?[lLdDfF]?\b)|(?P<id>[A-Za-z_$][\w$]*)'
                  r'|(?P<op>&&|\|\||==|!=|<=|>=|\+\+|--|->|::|[=!<>+\-*/%?&|^~:])|(?P<ws>\s+)|(?P<p>.)')
SQL_KW = set(('select from join left right inner outer on where and or not exists in is null as interval '
              'current_date current_timestamp group by order having limit distinct case when then else end').split())
SQL = re.compile(r"(?P<cm>--.*$)|(?P<str>'(?:''|[^'])*')|(?P<num>\b\d+\b)|(?P<id>[A-Za-z_][\w]*)"
                 r"|(?P<op><=|>=|<>|!=|[=<>+\-*/])|(?P<ws>\s+)|(?P<p>.)")
CONST = re.compile(r'^[A-Z][A-Z0-9_]*$')


def java(src):
    toks = [(m.start(), m.end(), m.lastgroup) for m in JAVA.finditer(src)]
    out, prev = [], None
    for n, (s, e, kind) in enumerate(toks):
        text = src[s:e]
        cls = kind
        if kind == 'chr':
            cls = 'str'
        elif kind == 'bc':
            cls = 'cm'
        elif kind == 'op' and text in '<>':
            # generic brackets are punctuation; a spaced < or > is a comparison
            left = src[s - 1:s] if s else ''
            right = src[e:e + 1]
            cls = 'op' if (left == ' ' and right == ' ') else 'p'
        elif kind == 'id':
            nxt = next((src[q:r] for q, r, k in toks[n + 1:] if k != 'ws'), '')
            if text in JAVA_KW:
                cls = 'kw'
            elif prev == '::':
                cls = 'fn'
            elif nxt == '(' and prev != 'new':
                cls = 'fn'
            elif CONST.match(text) and (len(text) > 1):
                cls = 'const'
            elif text[0].isupper():
                cls = 'type'
            else:
                cls = 'id'
        if kind != 'ws':
            prev = text
        out.append((s, e, cls))
    return out


def sql(src):
    toks = [(m.start(), m.end(), m.lastgroup) for m in SQL.finditer(src)]
    out = []
    for n, (s, e, kind) in enumerate(toks):
        text = src[s:e]
        cls = kind
        if kind == 'id':
            nxt = next((src[q:r] for q, r, k in toks[n + 1:] if k != 'ws'), '')
            if text.lower() in SQL_KW:
                cls = 'kw'
            elif nxt == '(':
                cls = 'fn'
            else:
                cls = 'id'
        out.append((s, e, cls))
    return out


def segments(src, lang):
    segs = sql(src) if lang == 'sql' else java(src)
    assert ''.join(src[s:e] for s, e, _ in segs) == src
    return segs
