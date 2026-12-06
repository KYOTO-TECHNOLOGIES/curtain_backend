from pathlib import Path
from django.conf import settings
from django.db import connection
from django.http import JsonResponse
from django.views.decorators.http import require_safe


@require_safe
def health(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute('SELECT 1')
            cursor.fetchone()
    except Exception:
        return JsonResponse({'status': 'unavailable'}, status=503)
    revision_file = Path(settings.BASE_DIR) / '.deployed-revision'
    revision = revision_file.read_text().strip() if revision_file.exists() else ''
    return JsonResponse({'status': 'ok', 'revision': revision})
