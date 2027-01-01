from django.contrib import admin

from .models import (
    FAQ,
    ContactMessage,
    OrganizationSettings,
    Page,
    SiteImage,
    Testimonial,
)


@admin.register(Page)
class PageAdmin(admin.ModelAdmin):
    list_display = ("title", "slug", "is_published", "updated_at")
    list_filter = ("is_published",)
    search_fields = ("title", "content")
    prepopulated_fields = {"slug": ("title",)}


@admin.register(FAQ)
class FAQAdmin(admin.ModelAdmin):
    list_display = ("question", "category", "order", "is_published")
    list_filter = ("category", "is_published")
    list_editable = ("order", "is_published")
    search_fields = ("question", "answer")


@admin.register(Testimonial)
class TestimonialAdmin(admin.ModelAdmin):
    list_display = (
        "author_name",
        "author_role",
        "mission_field",
        "is_published",
        "created_at",
    )
    list_filter = ("is_published", "mission_field")
    search_fields = ("author_name", "content")


@admin.register(SiteImage)
class SiteImageAdmin(admin.ModelAdmin):
    list_display = ("key", "description", "has_image", "alt_text")
    search_fields = ("key", "description")

    @admin.display(boolean=True, description="Tem imagem?")
    def has_image(self, obj):
        return bool(obj.image or obj.external_url)


@admin.register(ContactMessage)
class ContactMessageAdmin(admin.ModelAdmin):
    list_display = ("name", "email", "subject", "is_read", "created_at")
    list_filter = ("is_read",)
    search_fields = ("name", "email", "subject", "message")
    readonly_fields = ("name", "email", "subject", "message", "created_at")
    actions = ("mark_as_read", "mark_as_unread")

    @admin.action(description="Marcar selecionadas como lidas")
    def mark_as_read(self, request, queryset):
        updated = queryset.update(is_read=True)
        self.message_user(request, f"{updated} mensagem(ns) marcada(s) como lida(s).")

    @admin.action(description="Marcar selecionadas como não lidas")
    def mark_as_unread(self, request, queryset):
        updated = queryset.update(is_read=False)
        self.message_user(
            request, f"{updated} mensagem(ns) marcada(s) como não lida(s)."
        )


@admin.register(OrganizationSettings)
class OrganizationSettingsAdmin(admin.ModelAdmin):
    list_display = ("short_name", "name", "cnpj", "email", "updated_at")

    def has_add_permission(self, request):
        return not OrganizationSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False
