from django import forms

from .models import ContactMessage


class ContactForm(forms.ModelForm):
    website = forms.CharField(required=False, widget=forms.HiddenInput())

    class Meta:
        model = ContactMessage
        fields = ["name", "email", "subject", "message"]

    def is_spam(self):
        return bool(self.cleaned_data.get("website", "").strip())
