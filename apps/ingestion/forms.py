from django import forms

from .files import MAX_SYLLABUS_BYTES, UnsupportedFile, check_upload
from .obs import OBS_HOST, validate_obs_url


class SyllabusUploadForm(forms.Form):
    file = forms.FileField(
        label="Syllabus file",
        help_text="PDF, Word (.docx), or a photo (JPG, PNG, WEBP). Up to 20 MB.",
        widget=forms.ClearableFileInput(attrs={"accept": ".pdf,.docx,.jpg,.jpeg,.png,.webp"}),
    )

    def clean_file(self):
        """Size and real type, checked here for an instant answer. The worker checks again
        (files.prepare_document), because it must never trust data it didn't check itself."""
        f = self.cleaned_data["file"]
        if f.size > MAX_SYLLABUS_BYTES:
            raise forms.ValidationError("This file is larger than 20 MB. Upload only the syllabus pages.")
        try:
            self.media_type = check_upload(f)
        except UnsupportedFile as e:
            raise forms.ValidationError(str(e)) from e
        return f


class ObsImportForm(forms.Form):
    url = forms.URLField(
        label="OBS course page address",
        max_length=500,
        widget=forms.URLInput(attrs={"placeholder": f"https://{OBS_HOST}/oibs/bologna/"}),
    )

    def clean_url(self):
        return validate_obs_url(self.cleaned_data["url"])


from .review import ReviewForm  # noqa: E402,F401  (the code map lists ReviewForm under forms)
