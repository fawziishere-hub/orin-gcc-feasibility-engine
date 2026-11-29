from django.contrib import admin

from .models import Candidate, Match, Requirement, Role


class RequirementInline(admin.TabularInline):
    model = Requirement
    extra = 0
    fields = ("kind", "label", "detail", "weight", "is_must_have", "origin", "order")


@admin.register(Role)
class RoleAdmin(admin.ModelAdmin):
    list_display = ("title", "client", "city", "country", "seniority", "status", "created_at")
    list_filter = ("status", "work_model", "seniority", "country")
    search_fields = ("title", "client", "city")
    inlines = [RequirementInline]


@admin.register(Candidate)
class CandidateAdmin(admin.ModelAdmin):
    list_display = ("full_name", "current_title", "city", "country", "years_experience",
                    "work_authorization", "updated_at")
    list_filter = ("work_authorization", "country", "open_to_relocation")
    search_fields = ("full_name", "current_title", "current_company", "email", "skills")


@admin.register(Match)
class MatchAdmin(admin.ModelAdmin):
    list_display = ("role", "candidate", "score", "verdict", "stage", "scored_at")
    list_filter = ("stage", "verdict", "role")
    search_fields = ("candidate__full_name", "role__title")


@admin.register(Requirement)
class RequirementAdmin(admin.ModelAdmin):
    list_display = ("role", "kind", "label", "weight", "is_must_have", "origin")
    list_filter = ("kind", "is_must_have", "origin")
    search_fields = ("label", "role__title")
