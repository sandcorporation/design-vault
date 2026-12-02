"""example_html 거부 목록. 모든 입구가 `example_html_violations` 하나를 거친다.

파서는 브라우저와 같은 WHATWG 알고리즘(lexbor)을 쓴다. 문자열 정규식으로 태그를 찾지 않는다.
"""

import re
from collections.abc import Iterable, Iterator

import tinycss2
from selectolax.lexbor import LexborHTMLParser
from tinycss2.ast import Node

MAX_BYTES = 100 * 1024
_MAX_REPORTED = 20

_TAGS = frozenset(
    {
        "script",
        "form",
        "iframe",
        "object",
        "embed",
        "base",
        # 아래는 위를 감추거나 대신하는 것들
        "applet",
        "frame",
        "frameset",
        "fencedframe",
        "portal",
        "noscript",
        "noembed",
        "noframes",
        "plaintext",
        "template",
        "math",
        # SVG: 속성을 나중에 바꾸거나(애니메이션), 다른 문법의 내용을 끼우는 것들
        "animate",
        "animatecolor",
        "animatemotion",
        "animatetransform",
        "mpath",
        "set",
        "discard",
        "foreignobject",
    }
)
_REFUSED_ATTRS = frozenset({"srcdoc", "xml:base"})
_URL_ATTRS = frozenset(
    {
        "action",
        "archive",
        "background",
        "cite",
        "codebase",
        "data",
        "formaction",
        "href",
        "icon",
        "longdesc",
        "manifest",
        "ping",
        "poster",
        "profile",
        "src",
        "usemap",
        "xlink:href",
    }
)
_SRCSET_ATTRS = frozenset({"srcset", "imagesrcset"})
_CSS_ATTRS = frozenset(
    {
        "clip-path",
        "cursor",
        "fill",
        "filter",
        "marker",
        "marker-end",
        "marker-mid",
        "marker-start",
        "mask",
        "stroke",
        "style",
    }
)
_IMAGE_FUNCTIONS = frozenset(
    {"image", "image-set", "-webkit-image-set", "cross-fade", "-webkit-cross-fade"}
)
_SUBSTITUTIONS = frozenset({"var", "env", "attr"})
_DATA_TYPES = ("image/", "font/", "application/font", "application/x-font")
_FONT_HOSTS = re.compile(r"https://fonts\.(?:googleapis|gstatic)\.com(?:[/?#]|$)", re.IGNORECASE)
_ASCII_SPACE = " \t\n\f\r"
_EDGE = "".join(map(chr, range(0x21)))


def example_html_violations(html: str) -> list[str]:
    """거부 사유 목록. 비어 있으면 통과."""
    if len(html.encode(errors="surrogatepass")) > MAX_BYTES:
        return ["size"]
    if "\x00" in html or any("\ud800" <= char <= "\udfff" for char in html):
        return ["characters"]
    found: dict[str, None] = {}
    root = LexborHTMLParser(html).root
    for node in root.traverse(include_text=False) if root is not None else ():
        tag = (node.tag or "").lower()
        attributes = {name.lower(): value or "" for name, value in node.attributes.items()}
        for reason in _element(tag, attributes):
            found[reason] = None
        if tag == "style":
            for reason in _css(node.text(deep=True)):
                found[reason] = None
        if len(found) >= _MAX_REPORTED:
            break
    return list(found)


def _element(tag: str, attributes: dict[str, str]) -> Iterator[str]:
    if tag in _TAGS:
        yield f"tag:{tag}"
    equiv = attributes.get("http-equiv")
    if tag == "meta" and equiv is not None and equiv.strip().lower() != "content-type":
        yield "meta:http-equiv"
    for name, value in attributes.items():
        if name.startswith("on"):
            yield "attr:on*"
        if name in _REFUSED_ATTRS:
            yield f"attr:{name}"
        if _is_script_url(value):
            yield "javascript:"
        if name in _URL_ATTRS and not _url_allowed(value):
            yield f"url:{name}"
        if name in _SRCSET_ATTRS and not all(map(_url_allowed, _srcset_urls(value))):
            yield f"url:{name}"
        if name in _CSS_ATTRS:
            yield from _css(value)
        # `<use>` 는 가리킨 문서를 통째로 끼운다 — 문서 안 조각만 받는다.
        if tag == "use" and name in ("href", "xlink:href"):
            target = value.strip(_EDGE)
            if target and not target.startswith("#"):
                yield f"url:{name}"


def _is_script_url(value: str) -> bool:
    """브라우저는 스킴 안의 탭·개행과 앞 공백을 버린다 — 공백·제어문자를 모두 빼고 본다."""
    squeezed = "".join(c for c in value if c.isprintable() and not c.isspace()).lower()
    return "javascript:" in squeezed or "vbscript:" in squeezed


def _url_allowed(value: str) -> bool:
    """빈 값·문서 안 조각·`data:`(그림·글꼴)·Google Fonts 둘만. 상대 주소도 거부한다."""
    url = value.strip(_EDGE)
    if not url or url.startswith("#"):
        return True
    if url[:5].lower() == "data:":
        media_type = re.split("[;,]", url[5:], maxsplit=1)[0].strip().lower()
        return media_type.startswith(_DATA_TYPES)
    if "\\" in url or not url.isprintable():
        return False
    return _FONT_HOSTS.match(url) is not None


def _srcset_urls(value: str) -> Iterator[str]:
    """HTML 규격의 srcset 나누기 — `data:` 안의 쉼표를 주소의 일부로 본다."""
    position, length = 0, len(value)
    while position < length:
        while position < length and value[position] in _ASCII_SPACE + ",":
            position += 1
        start = position
        while position < length and value[position] not in _ASCII_SPACE:
            position += 1
        url = value[start:position]
        if url.endswith(","):
            url = url.rstrip(",")
        else:
            depth = 0
            while position < length and not (value[position] == "," and depth == 0):
                depth += {"(": 1, ")": -1}.get(value[position], 0)
                position += 1
        if url:
            yield url


def _css(source: str) -> Iterator[str]:
    """토큰 단위로 본다(이스케이프는 토크나이저가 푼다). 깊은 중첩에 대비해 스택으로 돈다."""
    stack: list[tuple[list[Node], bool]] = [(tinycss2.parse_component_value_list(source), False)]
    while stack:
        nodes, in_image = stack.pop()
        importing = False
        for node in nodes:
            if node.type in ("whitespace", "comment"):
                continue
            if importing and not _import_allowed(node):
                yield "css:@import"
            importing = node.type == "at-keyword" and node.lower_value == "import"
            yield from _css_node(node, in_image)
            if node.type == "function":
                name = node.lower_name
                # `type("image/png")` 의 글은 주소가 아니다
                inside = name in _IMAGE_FUNCTIONS or (in_image and name != "type")
                stack.append((node.arguments, inside))
            elif node.type in ("{} block", "() block", "[] block"):
                stack.append((node.content, in_image))


def _import_allowed(node: Node) -> bool:
    """`@import` 바로 뒤. 주소 글은 여기서, `url(...)` 은 `_css_node` 가 본다."""
    if node.type == "string":
        return _url_allowed(str(node.value))
    return bool(node.type == "url" or (node.type == "function" and node.lower_name == "url"))


def _css_node(node: Node, in_image: bool) -> Iterator[str]:
    if node.type == "error":
        yield "css:parse"
    elif node.type == "url" or (node.type == "string" and in_image):
        if not _url_allowed(node.value):
            yield "css:url"
    elif node.type == "function":
        name = node.lower_name
        if name == "expression":
            yield "css:expression"
        if name in ("url", "src") and not _single_allowed_string(node.arguments):
            yield "css:url"
        if in_image and name in _SUBSTITUTIONS:
            yield "css:url"


def _single_allowed_string(arguments: Iterable[Node]) -> bool:
    values = [node for node in arguments if node.type not in ("whitespace", "comment")]
    return bool(len(values) == 1 and values[0].type == "string" and _url_allowed(values[0].value))
