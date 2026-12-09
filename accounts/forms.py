import re

from django import forms
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import UploadedFile

from .models import Profile

MAX_PHOTO_BYTES = 10 * 1024 * 1024  # 10 MB
ALLOWED_PHOTO_EXT = (".jpg", ".jpeg", ".png")


class PhotoValidationMixin:
    """Validasi foto di sisi server (ukuran dan format)."""

    def clean_photo(self):
        photo = self.cleaned_data.get("photo")
        if isinstance(photo, UploadedFile):  # hanya validasi file yang baru diunggah
            if photo.size > MAX_PHOTO_BYTES:
                raise ValidationError("Ukuran foto maksimal 10 MB.")
            if not photo.name.lower().endswith(ALLOWED_PHOTO_EXT):
                raise ValidationError("Format foto harus JPG, JPEG, atau PNG.")
        return photo


class BaseProfileForm(PhotoValidationMixin, forms.ModelForm):
    """Field yang dipakai bersama oleh onboarding dan edit profil."""

    phone = forms.CharField(
        max_length=20,
        error_messages={"required": "Nomor WhatsApp wajib diisi."},
        widget=forms.TextInput(attrs={
            "placeholder": "08XXXXXXXXXX",
            "inputmode": "tel",
            "autocomplete": "tel",
        }),
    )

    class Meta:
        model = Profile
        fields = ["photo", "phone", "location", "bio"]
        widgets = {
            "photo": forms.FileInput(attrs={
                "accept": ".jpg,.jpeg,.png,image/jpeg,image/png",
                "class": "sr-only",
            }),
            "location": forms.TextInput(attrs={"placeholder": "mis. Kutek, Perpusat, Kantin Fasilkom"}),
            "bio": forms.Textarea(attrs={
                "rows": 4,
                "maxlength": 300,
                "placeholder": "Ceritakan sedikit tentang kamu",
            }),
        }

    def clean_phone(self):
        raw = re.sub(r"[\s\-]", "", self.cleaned_data["phone"])
        if not re.fullmatch(r"\+?\d{9,15}", raw):
            raise ValidationError("Nomor WhatsApp tidak valid. Contoh: 08123456789.")
        return raw


class OnboardingForm(BaseProfileForm):

    accept_privacy = forms.BooleanField(
        error_messages={"required": "Kamu harus menyetujui Kebijakan Privasi & Ketentuan Pinjemin."},
    )

    class Meta(BaseProfileForm.Meta):
        fields = ["photo", "phone", "location", "bio", "mode"]


class ExplicitBooleanCheckbox(forms.CheckboxInput):
    def __init__(self, attrs=None):
        super().__init__(attrs, check_test=lambda value: value is True or value == "true")

    def format_value(self, value):
        return "true"

    def value_from_datadict(self, data, files, name):
        value = data.get(name)
        return value.lower() if isinstance(value, str) else value


class ProfileEditForm(BaseProfileForm):

    remove_photo = forms.BooleanField(required=False)
    show_photo_in_public_catalog = forms.TypedChoiceField(
        choices=(("true", "Ya"), ("false", "Tidak")),
        coerce=lambda value: value == "true",
        empty_value=None,
        required=False,
        widget=ExplicitBooleanCheckbox(attrs={"aria-describedby": "catalog-privacy-hint"}),
    )

    class Meta(BaseProfileForm.Meta):
        fields = ["photo", "phone", "location", "bio", "show_photo_in_public_catalog"]

    def clean_show_photo_in_public_catalog(self):
        value = self.cleaned_data["show_photo_in_public_catalog"]
        return self.instance.show_photo_in_public_catalog if value is None else value

    def save(self, commit=True):
        profile = super().save(commit=False)
        uploaded_new = isinstance(self.cleaned_data.get("photo"), UploadedFile)
        if self.cleaned_data.get("remove_photo") and not uploaded_new and profile.photo:
            profile.photo.delete(save=False)
            profile.photo = None
        if commit:
            profile.save()
        return profile

ProfileForm = ProfileEditForm