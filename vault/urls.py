from django.urls import path

from vault import design_views, views

urlpatterns = [
    path("", views.index, name="index"),
    path("requests", views.add_request, name="add-request"),
    path("requests/choose", views.choose_skills, name="choose-skills"),
    path("requests/<int:request_id>/resend", views.resend, name="resend"),
    path("requests/<int:request_id>/retry", views.retry_request, name="retry"),
    path("designs/<slug:slug>", design_views.detail, name="design"),
    path(
        "designs/<slug:slug>/<int:version>/design.md",
        design_views.download_design_md,
        name="design-md",
    ),
    path(
        "designs/<slug:slug>/<int:version>/SKILL.md",
        design_views.download_skill_md,
        name="skill-md",
    ),
    path(
        "designs/<slug:slug>/<int:version>/original/<int:index>",
        design_views.download_original,
        name="original-file",
    ),
    path("designs/<slug:slug>/<int:version>/hide", design_views.hide, name="hide"),
    path("screenshots/<int:screenshot_id>", design_views.screenshot, name="screenshot"),
    path(
        "screenshots/<int:screenshot_id>/thumbnail",
        design_views.thumbnail,
        name="thumbnail",
    ),
    path("login", views.login, name="login"),
    path("logout", views.logout, name="logout"),
]
