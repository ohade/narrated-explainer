"""Static asset and content security policy checks."""
import re
from html.parser import HTMLParser

class AssetCollector(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.references = []
        self.css = []
        self.csp = []
        self.in_style = False
        self.saw_script = False

    def handle_starttag(self, tag, attrs):
        attributes = {name.lower(): value or "" for name, value in attrs}
        tag = tag.lower()
        if tag == "style":
            self.in_style = True
        if tag == "meta" and attributes.get("http-equiv", "").lower() == "content-security-policy":
            self.csp.append((attributes.get("content", ""), self.saw_script))
        if tag == "script":
            self.saw_script = True
        if attributes.get("style"):
            self.css.append(attributes["style"])
        if tag == "script" and attributes.get("src"):
            self.references.append(("script src", attributes["src"]))
        if tag == "link" and attributes.get("href"):
            self.references.append(("link href", attributes["href"]))
        if tag in {"img", "source", "audio", "video", "track"}:
            if attributes.get("src"):
                self.references.append((f"{tag} src", attributes["src"]))
            if attributes.get("srcset"):
                self.references.append((f"{tag} srcset", attributes["srcset"]))
        if tag == "video" and attributes.get("poster"):
            self.references.append(("video poster", attributes["poster"]))
        if tag == "input" and attributes.get("type", "").lower() == "image" and attributes.get("src"):
            self.references.append(("input image src", attributes["src"]))
        if tag in {"iframe", "object", "embed"}:
            self.references.append((f"forbidden active element {tag}", attributes.get("src") or attributes.get("data") or tag))
        if tag == "base" and attributes.get("href"):
            self.references.append(("base href", attributes["href"]))
        if tag == "meta" and attributes.get("http-equiv", "").lower() == "refresh":
            self.references.append(("meta refresh", attributes.get("content", "")))

    def handle_endtag(self, tag):
        if tag.lower() == "style":
            self.in_style = False

    def handle_data(self, data):
        if self.in_style:
            self.css.append(data)


def external_asset_issues(source):
    parser = AssetCollector()
    parser.feed(source)
    issues = []
    for label, reference in parser.references:
        if label.endswith("srcset") or not reference.strip().lower().startswith("data:"):
            issues.append(f"{label}={reference!r}")
    css = "\n".join(parser.css)
    for match in re.finditer(r"url\(\s*([^)]*?)\s*\)", css, re.I):
        reference = match.group(1).strip().strip("\"'")
        if reference and not reference.lower().startswith("data:") and not reference.startswith("#"):
            issues.append(f"CSS url={reference!r}")
    if re.search(r"@import\b", css, re.I):
        issues.append("CSS @import")
    return issues


def content_security_policy_issues(source):
    parser = AssetCollector()
    parser.feed(source)
    if len(parser.csp) != 1:
        return [f"expected exactly one CSP meta element, found {len(parser.csp)}"]
    policy, after_script = parser.csp[0]
    issues = []
    if after_script:
        issues.append("CSP meta appears after executable script content")
    directives = {}
    for raw_directive in policy.split(";"):
        fields = raw_directive.strip().split()
        if not fields:
            continue
        name, values = fields[0].lower(), {value.lower() for value in fields[1:]}
        if name in directives:
            issues.append(f"duplicate CSP directive {name}")
        directives[name] = values
    for name in ("default-src", "connect-src", "object-src", "base-uri", "form-action"):
        if directives.get(name) != {"'none'"}:
            issues.append(f"{name} must be exactly 'none'")
    allowed = {
        "script-src": {"'unsafe-inline'"},
        "style-src": {"'unsafe-inline'"},
        "img-src": {"data:"},
        "font-src": {"data:"},
        "media-src": {"data:"},
    }
    for name, permitted in allowed.items():
        values = directives.get(name)
        if values is None:
            issues.append(f"missing explicit CSP directive {name}")
        elif not values or not values <= permitted:
            issues.append(f"{name} allows unsupported sources: {sorted(values - permitted)}")
    return issues
