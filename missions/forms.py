from django import forms
from django.core.files.uploadedfile import UploadedFile
from django.utils.translation import gettext_lazy as _

from amae.images import sanitize_uploaded_image

from .models import FieldUpdate, Investor, Missionary


class MissionaryProfileForm(forms.ModelForm):
    class Meta:
        model = Missionary
        fields = ["name", "description", "city", "state", "photo", "is_public"]
        widgets = {
            "name": forms.TextInput(attrs={"class": "input-devotional"}),
            "description": forms.Textarea(
                attrs={"class": "input-devotional", "rows": 4}
            ),
            "city": forms.TextInput(attrs={"class": "input-devotional"}),
            "state": forms.Select(attrs={"class": "input-devotional"}),
        }

    def clean_photo(self):
        photo = self.cleaned_data.get("photo")
        if isinstance(photo, UploadedFile):
            return sanitize_uploaded_image(photo)
        return photo


class InvestorProfileForm(forms.ModelForm):
    class Meta:
        model = Investor
        fields = [
            "name",
            "city",
            "state",
            "contact_email",
            "contact_phone",
            "display_full_name",
        ]
        widgets = {
            "name": forms.TextInput(attrs={"class": "input-devotional"}),
            "city": forms.TextInput(attrs={"class": "input-devotional"}),
            "state": forms.Select(attrs={"class": "input-devotional"}),
            "contact_email": forms.EmailInput(attrs={"class": "input-devotional"}),
            "contact_phone": forms.TextInput(attrs={"class": "input-devotional"}),
        }


class FieldUpdateForm(forms.ModelForm):
    class Meta:
        model = FieldUpdate
        fields = [
            "title",
            "mission_field",
            "content",
            "prayer_requests",
            "photo",
            "is_public",
        ]
        widgets = {
            "title": forms.TextInput(
                attrs={
                    "class": "input-devotional",
                    "placeholder": _("e.g. Monthly update from the field"),
                }
            ),
            "mission_field": forms.Select(attrs={"class": "input-devotional"}),
            "content": forms.Textarea(
                attrs={
                    "class": "input-devotional",
                    "rows": 4,
                    "placeholder": _("Share news, testimonies and progress..."),
                }
            ),
            "prayer_requests": forms.Textarea(
                attrs={
                    "class": "input-devotional",
                    "rows": 2,
                    "placeholder": _("Optional prayer requests..."),
                }
            ),
        }

    def __init__(self, *args, missionary=None, **kwargs):
        super().__init__(*args, **kwargs)
        if missionary is not None:
            self.fields["mission_field"].queryset = missionary.mission_fields.all()
        self.fields["mission_field"].required = False

    def clean_photo(self):
        photo = self.cleaned_data.get("photo")
        if isinstance(photo, UploadedFile):
            return sanitize_uploaded_image(photo)
        return photo
