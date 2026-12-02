"""연결(link)을 여는 시험용 urlconf — 앱 콜백에 보낼 연결 시도를 만들 때만 쓴다."""

from django.urls import include, path
from sandcorp_kit.auth.http import social_urls

urlpatterns = [path("kit/auth/", include(social_urls()))]
