"""Offline extraction of FEED reading text. Never render, load resources or run JS."""
import hashlib
import json
import re
from functools import lru_cache

from lxml import etree, html


EXTRACTOR_VERSION = "feed-static-2"


class Gap(ValueError):
    """Safe, stable reason code for an evidence gap."""


def require(ok, reason):
    if not ok:
        raise Gap(reason)


@lru_cache(maxsize=1)
def check_parser():
    """Some lxml builds reject HTML5 landmarks even on well-formed input."""
    try:
        html.document_fromstring("<main><section><figure></figure></section></main>",
                                 parser=html.HTMLParser(no_network=True, recover=False))
    except etree.LxmlError:
        raise Gap("parser_unsupported_html5") from None
    return {"lxml": etree.LXML_VERSION, "libxml2": etree.LIBXML_VERSION}


def parse(markup):
    check_parser()
    parser = html.HTMLParser(no_network=True, recover=False, remove_comments=True)
    try:
        return html.document_fromstring(markup, parser=parser)
    except (etree.LxmlError, ValueError):
        raise Gap("invalid_html") from None


def clean(text):
    return " ".join(text.split())


def text(node):
    return clean(node.text_content())


def hidden(node):
    style = re.sub(r"\s+", "", node.get("style", "").lower())
    return ("hidden" in node.attrib or node.get("aria-hidden", "").lower() == "true"
            or "display:none" in style or "visibility:hidden" in style
            or node.tag in {"style", "template", "noscript"})


def table(node):
    require(not node.xpath(".//table|.//*[@rowspan or @colspan]"), "complex_table")
    rows = node.xpath("./tr|./thead/tr|./tbody/tr|./tfoot/tr")
    require(len(rows) >= 2 and all(c.tag == "th" for c in rows[0]), "missing_headers")
    keys = [text(c) for c in rows[0]]
    require(keys and all(keys) and len(set(keys)) == len(keys), "missing_headers")
    lines = [text(el) for el in node.xpath("./caption")]
    for row in rows[1:]:
        require(len(row) == len(keys) and all(c.tag in ("td", "th") for c in row),
                "ragged_table")
        lines.append(" | ".join(f"{k}：{text(c)}" for k, c in zip(keys, row)))
    return "\n".join(lines)


# Digests of reviewed, content-free renderer code only. Changed code needs review.
_FIT = "b78155691fa5177da44ae85ba18bf77a30f1a9edc729a99feeac9c3670ce3a98"
_VIEWER = "f86b148fba1dae2a58706eb08cf5387c3ef3002798fefd074e941d803d794609"
_MOUNT = re.compile(
    r'\(function\(\)\{var h=document\.getElementById\("([\w-]+)"\);'
    r'if\(h\)\{var r=h\.attachShadow\(\{mode:"open"\}\);r\.innerHTML=',
    re.ASCII)
_SIMPLE = "r.attachShadow();r.innerHTML="


def fingerprint(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def unpack(script):
    """Read a single constant string. Never evaluate code, expressions or URLs."""
    src = (script.text or "").strip()
    match = _MOUNT.match(src)
    figure = script.xpath("ancestor::figure[1]")[0]
    if match:
        hosts = script.getroottree().xpath("//*[@id=$host]", host=match[1])
        require(len(hosts) == 1 and figure in hosts[0].iterancestors()
                and "widget-mount" in hosts[0].get("class", "").split()
                and not len(hosts[0]) and not text(hosts[0]), "unverified_widget")
        target = hosts[0]
        tail = src[match.end():]
    else:
        require(src.startswith(_SIMPLE), "unverified_script")
        target = script
        tail = src[len(_SIMPLE):]
    try:
        fragment, end = json.JSONDecoder().raw_decode(tail)
    except (ValueError, RecursionError):
        raise Gap("unrecognized_chart") from None
    rest = tail[end:]
    allowed_tail = fingerprint(rest) == _FIT if match else rest == ";"
    require(allowed_tail, "unverified_script")
    require(isinstance(fragment, str) and "\x00" not in fragment, "unrecognized_chart")
    page = parse(fragment)
    body = page.find("body")
    require(body is not None and len(body) == 1 and not clean(body.text or "")
            and not clean(body[0].tail or "") and not page.xpath("//head/*"), "unrecognized_chart")
    widget = body[0]
    require(all(n.tag in {"div", "span", "b", "strong", "small", "p", "em", "br",
                          "table", "thead", "tbody", "tfoot", "caption", "tr", "th", "td"}
                and not hidden(n) and not any(k.startswith("on") for k in n.attrib)
                for n in widget.iter()), "unrecognized_chart")
    return target, widget


def chart(widget, review):
    """Keep explicit group boundaries. Style-only marks are never measurements."""
    for t in list(widget.xpath(".//table")):
        value = table(t)
        t.clear(keep_tail=True)
        t.tag, t.text = "pre", value
    require(text(widget), "unrecognized_chart")
    gaps = 0
    lines = ["【配图文字】"]

    def visit(node, level):
        nonlocal gaps
        indent = "  " * level
        if node.tag == "pre" or node.tag == "table":
            value = node.text if node.tag == "pre" else table(node)
            lines.extend(indent + s for s in value.splitlines())
            return
        if not text(node):
            if node.tag != "br":
                gaps += 1
            return
        if not len(node):
            lines.append(indent + text(node))
            return
        # Preserve the label/bar/printed-value format. Width is decoration here.
        if (len(node) == 3 and not clean(node.text or "") and not any(
                clean(c.tail or "") for c in node) and not len(node[0]) and not len(node[2])
                and text(node[0]) and not text(node[1]) and text(node[2])
                and re.search(r"\d", text(node[2]))
                and node[1].tag == "div"):
            lines.append(indent + "- " + text(node[0]) + "　" + text(node[2]))
            return
        # A short heading and its siblings form a group. Do not invent step numbers.
        grouped = (node is not widget and node.tag == "div" and len(node) > 1
                   and not len(node[0]) and text(node[0]) and not clean(node.text or ""))
        if clean(node.text or ""):
            lines.append(indent + clean(node.text))
        for i, child in enumerate(node):
            if grouped and i == 0:
                lines.append(indent + "- " + text(child))
            else:
                visit(child, level + (1 if grouped else 0))
            if clean(child.tail or ""):
                lines.append(indent + clean(child.tail))

    visit(widget, 0)
    if gaps:
        require(review is not None, "visual_relation_unverified")
        review.append({"kind": "visual_relation_unverified", "marks": gaps})
    return "\n".join(lines)


def figures(root, body, visual, review):
    """Review is for local previews only. Normal conversion requires attestation."""
    positions = {n: i for i, n in enumerate(body.iter("figure"))}
    for script in list(root.xpath("//script")):
        if script.get("type") in ("application/ld+json", "application/json"):
            script.drop_tree()
            continue
        require("src" not in script.attrib, "unverified_script")
        src = (script.text or "").strip()
        parent = script.xpath("ancestor::figure[1]")
        if parent and "attachShadow" in src:
            target, widget = unpack(script)
            if visual == "redundant":
                script.drop_tree()
                continue
            require(review is not None or visual == "verified_widget", "visual_unverified")
            if review is not None:
                review.append({"kind": "widget", "figure": positions[parent[0]]})
            label = chart(widget, review)
            target.clear(keep_tail=True)
            target.tag, target.text = "pre", label
            if script is not target:
                script.drop_tree()
        elif (fingerprint(src) == _VIEWER
              and script.xpath("ancestor::figure[1]//img[@onclick='__openViewer(this.src)']")):
            script.drop_tree()
        elif re.fullmatch(
                r'document\.querySelectorAll\("\.page"\)\.forEach\(function\(p\)\{p\.classList\.add\("active"\)\}\);?', src):
            script.drop_tree()
        else:
            raise Gap("unverified_script")

    for n in body.xpath(".//div|.//span"):
        if "widget-mount" in n.get("class", "").split():
            require(visual == "redundant", "unverified_widget")
    for n in list(body.xpath(".//img|.//svg|.//canvas|.//picture")):
        if n.tag == "img" and "source-arrow" in n.get("class", "").split() and not n.get("alt"):
            n.drop_tree()
            continue
        if review is not None:
            where = n.xpath("ancestor::figure[1]")
            info = {"kind": "visual_unverified", "element": n.tag,
                    "figure": positions.get(where[0]) if where else None}
            if n.tag == "img" and n.get("src"):
                # Position and a fingerprint let the owner recover the original asset.
                info["src_sha256"] = fingerprint(n.get("src"))
            review.append(info)
        else:
            require(visual == "redundant", "visual_unverified")
        n.drop_tree()


def preview(markup):
    """Return candidate text and separate diagnostics, never a completeness claim."""
    review = []
    value = _extract(markup, None, review)
    return value, review


def extract(markup, visual=None):
    return _extract(markup, visual, None)


def _extract(markup, visual, review):
    root = parse(markup)
    bodies = root.xpath("//body")
    require(len(bodies) == 1, "no_body")
    body = bodies[0]
    # A source can be hidden by stylesheet or script even if present in markup.
    # The trusted index carries the verification of the page version and layout.
    require(not hidden(body), "hidden_body")
    for n in list(body.iterdescendants()):
        if hidden(n):
            n.drop_tree()
    require(not body.xpath(".//iframe|.//object|.//embed|.//video|.//audio"), "embedded_media")
    figures(root, body, visual, review)
    for t in list(body.xpath(".//table")):
        value = table(t)
        t.clear(keep_tail=True)
        t.tag, t.text = "pre", value

    # HTML landmarks, line breaks and column labels carry meaning for C3.
    lines, current = [], []
    blocks = {"article", "main", "section", "div", "p", "header", "footer", "blockquote",
              "ul", "ol", "li", "figure", "figcaption", "pre", "br", "hr", "dl", "dt", "dd",
              "h1", "h2", "h3", "h4", "h5", "h6"}
    def flush():
        value = clean("".join(current))
        if value:
            lines.append(value)
        current.clear()

    def walk(n):
        # Adjacent source anchors otherwise collapse into one misleading citation.
        separate = n.tag in blocks or "source-item" in n.get("class", "").split()
        if separate:
            flush()
        if n.tag == "pre":
            lines.append(n.text_content().strip())
            return
        if n.tag == "li":
            parent = n.getparent()
            if parent.tag == "ol":
                require(parent.get("start", "1").isdigit() and "reversed" not in parent.attrib
                        and "value" not in n.attrib, "complex_list")
                current.append(f"{int(parent.get('start', '1')) + parent.index(n)}. ")
            else:
                current.append("- ")
        elif n.tag in {"strong", "b"}:
            current.append("**")
        elif n.tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            current.append("#" * int(n.tag[1]) + " ")
        if n.text:
            current.append(n.text)
        for child in n:
            walk(child)
            if child.tail:
                current.append(child.tail)
        if n.tag in {"strong", "b"}:
            current.append("**")
        if separate:
            flush()

    walk(body)
    flush()
    require(any(line.strip() and not line.startswith("#") for line in lines), "no_body_text")
    return "\n".join(lines)


if __name__ == "__main__":
    import argparse
    from pathlib import Path

    cli = argparse.ArgumentParser(description="Preview one authorized offline file, never for automatic submission.")
    cli.add_argument("page", type=Path, nargs="?")
    cli.add_argument("--check", action="store_true", help="Probe the installed HTML parser")
    cli.add_argument("--review", action="store_true", help="Local unverified text and visual gaps")
    cli.add_argument("--out", type=Path)
    cli.add_argument("--visual", choices=("verified_widget", "redundant"))
    args = cli.parse_args()
    if args.check:
        try:
            print(json.dumps(check_parser()))
        except Gap as exc:
            cli.error(str(exc))
        cli.exit()
    if not args.page or not args.out or (args.review and args.visual):
        cli.error("provide PAGE --out PATH and at most one of --review or --visual")
    with args.page.open("rb") as stream:
        raw = stream.read(8 * 1024 * 1024 + 1)
    if len(raw) > 8 * 1024 * 1024:
        cli.error("file_too_large")
    try:
        markup = raw.decode("utf-8-sig")
        if args.review:
            result, review = preview(markup)
        else:
            result, review = extract(markup, args.visual), []
    except (ValueError, RuntimeError, OverflowError) as exc:
        cli.error(str(exc) if isinstance(exc, Gap) else "parse_failed")
    with args.out.open("x", encoding="utf8") as target:
        target.write(result + "\n")
    print(json.dumps({"extractor": EXTRACTOR_VERSION, "sha256": hashlib.sha256(raw).hexdigest(),
                      "preview_chars": len(result), "review": review, "sent": False}))
