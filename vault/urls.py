from django.urls import path

from vault import views

urlpatterns = [
    path("", views.index, name="index"),
    path("requests", views.add_request, name="add-request"),
    path("requests/choose", views.choose_skills, name="choose-skills"),
    path("requests/<int:request_id>/resend", views.resend, name="resend"),
    path("requests/<int:request_id>/retry", views.retry_request, name="retry"),
    path("login", views.login, name="login"),
    path("logout", views.logout, name="logout"),
]
