import mimetypes

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import Storage
from django.utils.deconstruct import deconstructible


@deconstructible
class DatabaseMediaStorage(Storage):
    """Django Storage backend yang menyimpan file upload di tabel UploadedMedia (PostgreSQL)."""

    @staticmethod
    def _normalize(name):
        return str(name).replace('\\', '/').lstrip('/')

    def _open(self, name, mode='rb'):
        from .models import UploadedMedia

        normalized = self._normalize(name)
        try:
            record = UploadedMedia.objects.get(name=normalized)
        except UploadedMedia.DoesNotExist as exc:
            raise FileNotFoundError(normalized) from exc
        return ContentFile(bytes(record.data), name=record.name)

    def _save(self, name, content):
        from .models import UploadedMedia

        normalized = self._normalize(name)
        if hasattr(content, 'seek'):
            try:
                content.seek(0)
            except (OSError, ValueError):
                pass
        raw = content.read()
        if isinstance(raw, str):
            raw = raw.encode('utf-8')
        content_type = (
            getattr(content, 'content_type', None)
            or mimetypes.guess_type(normalized)[0]
            or 'application/octet-stream'
        )
        UploadedMedia.objects.update_or_create(
            name=normalized,
            defaults={
                'content_type': content_type[:100],
                'data': raw,
                'size': len(raw),
            },
        )
        return normalized

    def delete(self, name):
        from .models import UploadedMedia

        UploadedMedia.objects.filter(name=self._normalize(name)).delete()

    def exists(self, name):
        from .models import UploadedMedia

        return UploadedMedia.objects.filter(name=self._normalize(name)).exists()

    def size(self, name):
        from .models import UploadedMedia

        normalized = self._normalize(name)
        try:
            return UploadedMedia.objects.values_list('size', flat=True).get(name=normalized)
        except UploadedMedia.DoesNotExist as exc:
            raise FileNotFoundError(normalized) from exc

    def url(self, name):
        base = settings.MEDIA_URL.rstrip('/')
        return f"{base}/{self._normalize(name)}"
