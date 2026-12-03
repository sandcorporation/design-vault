import json

from django.http import HttpRequest, HttpResponse
from django.urls import URLPattern, URLResolver, include, path
from sandcorp_kit.auth.http import social_urls
from sandcorp_kit.auth.resource import protected_resource_metadata, resource_urls
from sandcorp_kit.mcp.http import mcp_urls
from sandcorp_kit.storage.http import object_view


# sandcorp-kit 이슈 #210 반영 판으로 올릴 때 지움.
def _mcp_resource_metadata(request: HttpRequest) -> HttpResponse:
    """키트 메타데이터에 `scopes_supported` 만 더한다. 값은 발급자가 아는 바깥 스코프 이름이다."""
    response = protected_resource_metadata(request, rest="mcp")
    if response.status_code == 200:
        body = json.loads(response.content)
        body["scopes_supported"] = ["design:read", "design:write"]
        response.content = json.dumps(body)
    return response


urlpatterns: list[URLPattern | URLResolver] = [
    # 사람 로그인은 설정 OIDC 하나뿐이다. 소셜 시작·콜백만 열고 신원 연결(link)은 받지 않는다.
    path("kit/auth/", include(social_urls(link=False))),
    path("", include("sandcorp_kit.core.urls")),
    # 키트의 같은 경로보다 앞에 둔다.
    path(".well-known/oauth-protected-resource/mcp", _mcp_resource_metadata),
    path("", include(resource_urls())),
    path("", include(mcp_urls())),
    # 서명 URL 객체 입구만 연다. 업로드 시작·완료는 MCP 도구(claim 검사)로만 들어온다.
    path("kit/storage/o/<path:key>", object_view, name="kit-storage-object"),
    path("", include("vault.urls")),
]
