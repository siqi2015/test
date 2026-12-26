"""Offline extraction of FEED reading text. Never render, load resources or run JS."""
import json
import re

from lxml import etree, html


class Gap(ValueError):
    """Safe, stable reason code for an evidence gap."""


def require(ok, reason):
    if not ok:
        raise Gap(reason)


def parse(markup):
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


def chart(script):
    """Only decode the JSON literal for a reviewed label/bar/value widget."""
    src = script.text or ""
    marker = re.search(r"\.innerHTML\s*=\s*", src)
    require("attachShadow" in src and marker, "unrecognized_chart")
    try:
        fragment, end = json.JSONDecoder().raw_decode(src[marker.end():])
    except ValueError:
        raise Gap("unrecognized_chart") from None
    require(isinstance(fragment, str) and src[marker.end()+end:].lstrip().startswith(";"),
            "unrecognized_chart")
    nodes = parse(fragment).xpath("//body/*")
    require(len(nodes) == 1 and len(nodes[0]) >= 3, "unrecognized_chart")
    widget = nodes[0]
    require(all(n.tag in {"div", "span", "b", "strong", "small"} and not hidden(n)
                for n in widget.iter()), "unrecognized_chart")
    lines = ["【配图文字】", text(widget[0])]
    for row in widget[1:-1]:
        require(len(row) == 3 and text(row[0]) and not text(row[1]) and text(row[2]),
                "unrecognized_chart")
        lines.append(f"- {text(row[0])}　{text(row[2])}")
    lines.append(text(widget[-1]))
    return "\n".join(lines)


def extract(markup, visual=None):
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
    for n in list(body.xpath(".//img|.//svg|.//canvas|.//picture")):
        if n.tag == "img" and "source-arrow" in n.get("class", "").split() and not n.get("alt"):
            n.drop_tree()
            continue
        require(visual == "redundant", "visual_unverified")
        n.drop_tree()
    # Leave the original order intact when replacing verified dynamic figures.
    for script in list(root.xpath("//script")):
        if script.get("type") in ("application/ld+json", "application/json"):
            script.drop_tree()
            continue
        src = (script.text or "").strip()
        if script.xpath("ancestor::figure") and "attachShadow" in src:
            if visual == "redundant":
                script.drop_tree()
                continue
            require(visual == "verified_widget", "visual_unverified")
            label = chart(script)
            script.clear(keep_tail=True)
            script.tag, script.text = "pre", label
        elif not script.get("src") and re.fullmatch(
                r'document\.querySelectorAll\("\.page"\)\.forEach\(function\(p\)\{p\.classList\.add\("active"\)\}\);?', src):
            script.drop_tree()
        else:
            raise Gap("unverified_script")

    for n in body.xpath(".//div|.//span"):
        if "widget-mount" in n.get("class", "").split() and not text(n):
            require(visual == "redundant" or (visual == "verified_widget"
                    and n.xpath("ancestor::figure//pre[starts-with(.,'【配图文字】')]")),
                    "unverified_widget")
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
    import hashlib
    from pathlib import Path

    cli = argparse.ArgumentParser(description="Preview one authorized offline file, never for automatic submission.")
    cli.add_argument("page", type=Path)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--visual", choices=("verified_widget", "redundant"))
    args = cli.parse_args()
    with args.page.open("rb") as stream:
        raw = stream.read(8 * 1024 * 1024 + 1)
    if len(raw) > 8 * 1024 * 1024:
        cli.error("file_too_large")
    try:
        result = extract(raw.decode("utf-8-sig"), args.visual)
    except (ValueError, RuntimeError, OverflowError) as exc:
        cli.error(str(exc) if isinstance(exc, Gap) else "parse_failed")
    with args.out.open("x", encoding="utf8") as target:
        target.write(result + "\n")
    print(json.dumps({"sha256": hashlib.sha256(raw).hexdigest(), "preview_chars": len(result),
                      "sent": False}))
