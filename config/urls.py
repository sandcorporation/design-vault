from django.urls import URLPattern, URLResolver, include, path
from sandcorp_kit.auth.resource import resource_urls
from sandcorp_kit.mcp.http import mcp_urls
from sandcorp_kit.storage.http import object_view

urlpatterns: list[URLPattern | URLResolver] = [
    path("", include("sandcorp_kit.core.urls")),
    path("", include(resource_urls())),
    path("", include(mcp_urls())),
    # 서명 URL 객체 입구만 연다. 업로드 시작·완료는 MCP 도구(claim 검사)로만 들어온다.
    path("kit/storage/o/<path:key>", object_view, name="kit-storage-object"),
    path("", include("vault.urls")),
]
