from django.urls import URLPattern, URLResolver, include, path
from sandcorp_kit.auth.http import social_urls
from sandcorp_kit.auth.resource import resource_urls
from sandcorp_kit.mcp.http import mcp_urls
from sandcorp_kit.storage.http import object_view

urlpatterns: list[URLPattern | URLResolver] = [
    # 사람 로그인은 설정 OIDC 하나뿐이다. 소셜 시작·콜백만 열고 신원 연결(link)은 받지 않는다.
    path("kit/auth/", include(social_urls(link=False))),
    path("", include("sandcorp_kit.core.urls")),
    path("", include(resource_urls())),
    path("", include(mcp_urls())),
    # 서명 URL 객체 입구만 연다. 업로드 시작·완료는 MCP 도구(claim 검사)로만 들어온다.
    path("kit/storage/o/<path:key>", object_view, name="kit-storage-object"),
    path("", include("vault.urls")),
]
