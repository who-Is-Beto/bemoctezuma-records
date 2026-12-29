"""Record search view (tokenized, accent- and punctuation-insensitive)."""
from rest_framework.decorators import api_view

from .catalog import _owned_records, paginated_records
from .common import error_response
from ..services import catalog_records


@api_view(['GET'])
def record_search(request):
    query = request.query_params.get('query')
    if not query:
        return error_response("query parameter is required", status_code=400, code="query_required")

    owned = _owned_records(request)
    records = catalog_records(request.query_params.dict()) if owned is None else owned

    # Same paginated envelope as /records/ (count/next/previous/results).
    # "No matches" is a valid, empty page — not an error.
    return paginated_records(request, records)
