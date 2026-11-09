"""Seeded SVG washes on drawing primitives; text is never filtered."""
import re


def apply(page):
    if 'data-nvideo-watercolor="true"' in page:
        return page
    count = 0
    def paint(match):
        nonlocal count
        opening, body = match.group(1), match.group(2)
        eid = "nvideo-wash" + str(count)
        count += 1
        definition = (f'<defs><filter id="{eid}" x="-5%" y="-5%" width="110%" height="110%">'
                      '<feTurbulence type="fractalNoise" baseFrequency="0.035" numOctaves="3" seed="17" result="grain"/>'
                      '<feDisplacementMap in="SourceGraphic" in2="grain" scale="1.4" xChannelSelector="R" yChannelSelector="G"/>'
                      '</filter></defs>')
        body = re.sub(r'<(rect|circle|ellipse|line|path|polygon|polyline|image)\b([^>]*?)(/?)>',
                      lambda part: f'<{part.group(1)}{part.group(2)} filter="url(#{eid})"{part.group(3)}>', body)
        return opening[:-1] + ' data-nvideo-watercolor="true">' + definition + body + '</svg>'
    return re.sub(r'(<svg\b[^>]*class="cam"[^>]*>)(.*?)</svg>', paint, page, flags=re.S)
