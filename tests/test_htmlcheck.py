import pytest

from vault.htmlcheck import example_html_violations

SAFE = """<!doctype html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter&amp;display=swap">
<style>
@import url("https://fonts.googleapis.com/css2?family=Inter");
@font-face { font-family: x; src: url(https://fonts.gstatic.com/s/x.woff2) format("woff2"); }
body { background: url(data:image/png;base64,iVBORw0KGgo=) #fff; fill: url(#g); }
.card::after { content: "→"; }
</style></head>
<body><h1 style="color:#111">Sample</h1><a href="#price">가격</a><a href="">처음</a>
<img src="data:image/svg+xml,%3Csvg/%3E" alt=""
 srcset="data:image/png;base64,AA== 1x, data:image/png;base64,BB== 2x">
<svg viewBox="0 0 10 10"><defs><linearGradient id="g"></linearGradient></defs>
<rect fill="url(#g)"/><use href="#g"/><use xlink:href="#g"/></svg>
<table><tr><td>표</td></tr></table><input placeholder="이메일"><button type="button">시작</button>
</body></html>"""


def test_safe_page_passes() -> None:
    assert example_html_violations(SAFE) == []


@pytest.mark.parametrize(
    "fragment",
    [
        "<script>alert(1)</script>",
        "<SCRIPT src=data:text/javascript,1></SCRIPT>",
        "<svg><script>alert(1)</script></svg>",
        "<div onclick='x()'></div>",
        "<img src='data:image/png;base64,AA==' OnErRoR=x>",
        "<body onload=x>",
        "<a href='javascript:alert(1)'>x</a>",
        "<a href=' JaVaScRiPt:alert(1)'>x</a>",
        "<a href='java&#x09;script:alert(1)'>x</a>",
        "<a href='jav&#x0A;ascript&colon;alert(1)'>x</a>",
        "<div data-x='&#106;avascript:alert(1)'></div>",
        "<form></form>",
        "<input formaction=https://evil.example.com/>",
        "<iframe></iframe>",
        "<object></object>",
        "<embed>",
        "<base href='https://fonts.googleapis.com/'>",
        "<meta http-equiv='ReFresh' content='0;url=#a'>",
        "<meta http-equiv=set-cookie content=a>",
        "<noscript><meta http-equiv=refresh content=0></noscript>",
        "<template><img src=//evil.example.com></template>",
        "<svg><animate attributeName=href values=x /></svg>",
        "<svg><set attributeName=href to=x /></svg>",
        "<math><mi></mi></math>",
        "<svg><animateColor attributeName=fill values=red /></svg>",
        "<svg><animateTransform attributeName=transform /></svg>",
        "<svg><animateMotion path='M0 0' /></svg>",
        "<svg><discard /></svg>",
        "<svg><mpath href='#p' /></svg>",
        "<svg><foreignObject><p>x</p></foreignObject></svg>",
        "<svg><use href='data:image/svg+xml,%3Csvg/%3E#a'/></svg>",
        "<svg><use xlink:href='data:image/svg+xml;base64,PHN2Zy8+#a'/></svg>",
        "<svg><use href='https://fonts.gstatic.com/s.svg#a'/></svg>",
        "<img src='https://evil.example.com/x.png'>",
        "<img src='//evil.example.com/x.png'>",
        "<img src='/x.png'>",
        "<img src='x.png'>",
        "<a href='https://example.com/'>x</a>",
        "<a href='https://fonts.googleapis.com.evil.example.com/'>x</a>",
        "<a href='https://fonts.googleapis.com@evil.example.com/'>x</a>",
        "<a href='https://fonts.googleapis.com\\@evil.example.com/'>x</a>",
        "<a href='http://fonts.googleapis.com/'>x</a>",
        "<img src='data:text/html,<p>'>",
        "<img srcset='data:image/png;base64,AA== 1x, https://evil.example.com/2.png 2x'>",
        "<video poster='https://evil.example.com/p.png'></video>",
        "<table background='https://evil.example.com/b.png'></table>",
        "<svg><use xlink:href='https://evil.example.com/s.svg#a'/></svg>",
        "<svg><image href='https://evil.example.com/i.png'/></svg>",
        "<a ping='https://evil.example.com/'>x</a>",
        "<svg><rect fill='url(https://evil.example.com/x.svg#a)'/></svg>",
        "<div style='background:url(https://evil.example.com/a.png)'></div>",
        "<div style='background:URL( \"//evil.example.com/a.png\" )'></div>",
        "<div style='background:u\\72l(https://evil.example.com/a.png)'></div>",
        "<div style='background:url(\\68ttps://evil.example.com/a.png)'></div>",
        "<style>a{background:url(/local.png)}</style>",
        "<style>@import 'https://evil.example.com/a.css';</style>",
        "<style>@\\69mport url(https://evil.example.com/a.css);</style>",
        "<style>@media screen { a { background: url(x.png) } }</style>",
        "<style>a{background:image-set('https://evil.example.com/a.png' 1x)}</style>",
        "<style>a{background:-webkit-image-set('a.png' 1x)}</style>",
        "<style>:root{--u:'//evil.example.com/a'} a{background:image-set(var(--u) 1x)}</style>",
        "<style>a{background:url(var(--u))}</style>",
        "<style>a{background:url('a.png)}</style>",
        "<style>a{width:expression(alert(1))}</style>",
        "<svg><style>a{background:url(https://evil.example.com/a)}</style></svg>",
        "<iframe srcdoc='<p>'></iframe>",
        "<plaintext>",
    ],
)
def test_dangerous_fragment_is_refused(fragment: str) -> None:
    assert example_html_violations(f"<!doctype html><body>{fragment}") != []


def test_frameset_document_is_refused() -> None:
    # `<body>` 뒤의 frameset 은 브라우저도 버린다 — 문서 자체가 frameset 인 때를 본다.
    page = "<!doctype html><frameset><frame src=https://evil.example.com/></frameset>"
    assert example_html_violations(page) != []


@pytest.mark.parametrize("page", ["<p>\x00</p>", "<p>\ud800</p>"])
def test_unreadable_characters_are_refused(page: str) -> None:
    assert example_html_violations(page) == ["characters"]


def test_size_limit() -> None:
    assert example_html_violations("<p>" + "가" * 33_000) == []
    assert example_html_violations("<p>" + "가" * 35_000) != []
