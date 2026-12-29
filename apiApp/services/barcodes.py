"""Barcodes (EAN/UPC): what a scan in Punto de venta or the record form finds."""
from django.db.models import Q

from ..models import Record
from .copies import group_id
from .discogs import DiscogsServiceError, discogs_search, normalize_barcode
from .search import find_record_matches


def find_by_barcode(code):
    """(records, suggestions) for a scanned code.

    ``records`` have that barcode, with their copies in other conditions. When
    none does, ``suggestions`` are the records whose title and artist match what
    Discogs has under the code: most of the catalog predates barcodes, so the
    admin confirms the match once and the record keeps the code.
    """
    code = normalize_barcode(code)
    if not code:
        return [], []
    groups = {group_id(record) for record in Record.objects.filter(barcode=code)}
    if groups:
        records = Record.objects.filter(Q(id__in=groups) | Q(variant_of__in=groups)).select_related(
            'artist', 'category').prefetch_related('generes', 'owner_stock__owner').order_by('-stock', 'id')
        return list(records), []
    try:
        releases = discogs_search(barcode=code, per_page=5)['results']
    except DiscogsServiceError:
        return [], []
    found = {}
    for release in releases:
        for record in find_record_matches(release['title'], release['artist']):
            found.setdefault(record.id, record)
    return [], list(found.values())[:5]
