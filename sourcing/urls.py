from django.urls import path

from . import views

urlpatterns = [
    path("", views.roles_index, name="roles"),
    path("roles/<int:role_id>/", views.role_detail, name="role"),
    path(
        "roles/<int:role_id>/candidates/<int:candidate_id>/",
        views.candidate_detail,
        name="role_candidate",
    ),
    path("roles/<int:role_id>/compare/", views.compare, name="compare"),
    path("roles/<int:role_id>/brief/", views.brief, name="brief"),
    path("candidates/<int:candidate_id>/", views.candidate_detail, name="candidate"),
    path("pool/", views.pool, name="pool"),
    path("insights/", views.insights, name="insights"),
    path("health", views.health, name="health"),
    # JSON API
    path("api/preview-jd", views.api_preview_jd, name="api_preview_jd"),
    path("api/roles", views.api_create_role, name="api_create_role"),
    path("api/candidates", views.api_add_candidates, name="api_add_candidates"),
    path("api/roles/<int:role_id>/candidates", views.api_add_candidates, name="api_add_candidates"),
    path("api/roles/<int:role_id>/rescore", views.api_rescore_role, name="api_rescore_role"),
    path("api/roles/<int:role_id>/requirements", views.api_add_requirement, name="api_add_requirement"),
    path("api/roles/<int:role_id>/preview", views.api_role_preview, name="api_role_preview"),
    path("api/matches/<int:match_id>/stage", views.api_set_stage, name="api_set_stage"),
    path("api/requirements/<int:requirement_id>", views.api_update_requirement, name="api_update_requirement"),
    path("api/requirements/<int:requirement_id>/delete", views.api_delete_requirement, name="api_delete_requirement"),
]
