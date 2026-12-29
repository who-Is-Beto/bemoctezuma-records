"""Catalog views: records, artists, genres, categories."""
from django.db import transaction
from django.db.models import Count
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .common import _require_admin, error_response
from ..models import Artist, Category, Genere, Record, WishlistItem
from ..pagination import StandardResultsSetPagination
from ..serilizers import (
    ArtistSerializer,
    CategoryCountSerializer,
    CategorySerializer,
    GenereCountSerializer,
    GenereSerializer,
    RecordAdminSerializer,
    RecordCreateSerializer,
    RecordDetailSerializer,
    RecordListSerializer,
)
from ..services import (
    apply_record_filters, available_facets, catalog_records, collapse_copies, copies_by_group, find_record_matches,
    InvalidImage, find_by_barcode, most_similar_artist, normalize_barcode, save_record_photo, search_artists, search_records,
)


@api_view(['GET'])
def record_list(request):
    """The catalog: filters, ordering and joins in services.search.catalog_records."""
    owned = _owned_records(request)
    return paginated_records(request, catalog_records(request.query_params.dict()) if owned is None else owned)


def _owned_records(request):
    """Punto de venta's ?owner=<id> filter (every record of that owner, listed or
    not), or None. Whose a record is stays private: only admins get it."""
    owner = request.query_params.get('owner', '')
    if not (owner.isdigit() and request.user.is_authenticated and not _require_admin(request, 'apiApp.tab_manage_records')):
        return None
    params = request.query_params
    records = search_records(params['query']) if params.get('query') else Record.objects.all()
    return apply_record_filters(records.filter(owner_stock__owner=owner), params)


@api_view(['GET'])
def record_facets(request):
    """The filter options with results, for the same params as /records/ (and ?query=)."""
    return Response(available_facets(request.query_params.dict()))


@api_view(['GET'])
def record_featured(_):
    """A random in-stock record with a cover: the home hero's sleeve, a new
    one each visit. 404 when there's none (the hero shows its placeholder)."""
    # ponytail: ORDER BY random() scans the in-stock rows; fine for a few
    # thousand records. Pick a random offset over a count if it ever isn't.
    record = (
        Record.objects.filter(featured=True, stock__gt=0)
        .exclude(cover_image_url__isnull=True).exclude(cover_image_url='')
        .select_related('artist', 'category').prefetch_related('generes')
        .order_by('?').first()
    )
    if record is None:
        return error_response("No hay discos disponibles", status_code=404, code="no_featured_record")
    return Response(RecordListSerializer(record).data)


def paginated_records(request, records):
    """The /records/ and /search/ page: one card per release, its copies in
    other conditions nested (?all_copies=true lists every copy: Punto de venta)."""
    if (request.query_params.get('all_copies') or '').lower() not in ('true', '1', 'yes'):
        records = collapse_copies(records)
    paginator = StandardResultsSetPagination()
    page = paginator.paginate_queryset(records, request)
    favorites = dict(WishlistItem.objects.filter(record__in=[record.id for record in page]).values_list('record').annotate(
        people=Count('wishlist__user', distinct=True)).order_by())
    serializer = RecordListSerializer(page, many=True, context={'copies': copies_by_group(page), 'favorites': favorites})
    return paginator.get_paginated_response(serializer.data)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def record_create(request):
    """Create a new record. Admin only."""
    admin_err = _require_admin(request, 'apiApp.add_record')
    if admin_err:
        return admin_err
    serializer = RecordCreateSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    record = serializer.save()
    # Return the full detail (admin view: private fields included)
    return Response(RecordAdminSerializer(record).data, status=201)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def record_by_barcode(request):
    """A scanned ?code=: {records, suggestions} (see services.barcodes). Admin, or
    a role that sells (change_record)."""
    admin_err = _require_admin(request, 'apiApp.change_record')
    if admin_err:
        return admin_err
    code = normalize_barcode(request.query_params.get('code'))
    if not code:
        return error_response("Ese código no es de un producto. Intenta de nuevo.", status_code=400, code="invalid_barcode")
    records, suggestions = find_by_barcode(code)
    return Response({
        'code': code,
        'records': RecordAdminSerializer(records, many=True).data,
        'suggestions': RecordAdminSerializer(suggestions, many=True).data,
    })


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def record_photo_upload(request):
    """Store one photo (multipart ``image``) for the record form: {url}. Admin, or
    a role that adds or edits records."""
    admin_err = _require_admin(request, 'apiApp.add_record') and _require_admin(request, 'apiApp.change_record')
    if admin_err:
        return admin_err
    upload = request.FILES.get('image')
    if upload is None:
        return error_response("Falta la foto.", status_code=400, code="image_required")
    try:
        url = save_record_photo(upload)
    except InvalidImage as exc:
        return error_response(str(exc), status_code=400, code="invalid_image")
    # Local storage answers a path; records need a full URL.
    return Response({'url': request.build_absolute_uri(url)}, status=201)


@api_view(['GET'])
def artist_list(request):
    artists = Artist.objects.all().order_by('name')
    paginator = StandardResultsSetPagination()
    page = paginator.paginate_queryset(artists, request)
    serializer = ArtistSerializer(page, many=True)
    return paginator.get_paginated_response(serializer.data)


@api_view(['GET'])
def artist_search(request):
    """Search artists by name. Used for autocomplete.

    Accent/punctuation-insensitive: 'zoe' finds 'Zoé', 'trex' finds 'T. Rex'.
    """
    q = request.query_params.get('q', '').strip()
    if not q:
        return Response([])
    artists = search_artists(q)
    serializer = ArtistSerializer(artists, many=True)
    return Response(serializer.data)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def artist_create(request):
    """Create a new artist. Returns existing if name matches exactly."""
    name = request.data.get('name', '').strip()
    if not name:
        return error_response("name is required", status_code=400, code="name_required")
    
    # Case-insensitive exact match
    existing = Artist.objects.filter(name__iexact=name).first()
    if existing:
        serializer = ArtistSerializer(existing)
        return Response(serializer.data, status=200)
    
    artist = Artist.objects.create(name=name)
    serializer = ArtistSerializer(artist)
    return Response(serializer.data, status=201)


def _get_artist_or_404(artist_id):
    try:
        return Artist.objects.get(pk=artist_id), None
    except Artist.DoesNotExist:
        return None, error_response("Artista no encontrado", status_code=404, code="artist_not_found")


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def artist_usage(request, artist_id):
    """How many records reference an artist + the most similar other artist
    (reassignment suggestion) before deleting it. Admin / delete_artist."""
    admin_err = _require_admin(request, 'apiApp.delete_artist')
    if admin_err:
        return admin_err
    artist, err = _get_artist_or_404(artist_id)
    if err:
        return err
    count = artist.records.count()
    suggestion = most_similar_artist(artist) if count else None
    return Response({
        'records_count': count,
        'suggestion': ArtistSerializer(suggestion).data if suggestion else None,
    })


@api_view(['DELETE'])
@permission_classes([IsAuthenticated])
def artist_delete(request, artist_id):
    """Delete an artist. Admin / delete_artist.

    When records reference it, the body must say where they go:
    ``{"reassign_to": <artist id>}`` or ``{"new_artist_name": "..."}``
    (returns the existing artist on a case-insensitive name match, like
    /artists/create/). Reassignment + delete run in one transaction, so no
    record is ever left without an artist. Without a target -> 409.
    """
    admin_err = _require_admin(request, 'apiApp.delete_artist')
    if admin_err:
        return admin_err

    reassign_to = request.data.get('reassign_to')
    new_name = (request.data.get('new_artist_name') or '').strip()

    with transaction.atomic():
        try:
            # Lock the row so a concurrent record save can't slip in between
            # the count and the delete.
            artist = Artist.objects.select_for_update().get(pk=artist_id)
        except Artist.DoesNotExist:
            return error_response("Artista no encontrado", status_code=404, code="artist_not_found")

        records = artist.records.all()
        count = records.count()
        target = None
        if count:
            if reassign_to not in (None, ''):
                try:
                    target = Artist.objects.get(pk=int(reassign_to))
                except (Artist.DoesNotExist, TypeError, ValueError):
                    return error_response("Artista destino no encontrado", status_code=400, code="invalid_reassign_target")
            elif new_name:
                target = Artist.objects.filter(name__iexact=new_name).first() or Artist.objects.create(name=new_name)
            else:
                return error_response(
                    f"{count} disco(s) usan este artista; elige a quién reasignarlos.",
                    status_code=409, code="artist_in_use",
                )
            if target.pk == artist.pk:
                return error_response("No puedes reasignar al mismo artista", status_code=400, code="invalid_reassign_target")
            records.update(artist=target)
        artist.delete()

    return Response({
        'deleted': artist_id,
        'reassigned': count,
        'reassigned_to': ArtistSerializer(target).data if target else None,
    })


@api_view(['GET'])
def genere_list(request):
    generes = Genere.objects.annotate(records_count=Count('records')).order_by('name')
    serializer = GenereCountSerializer(generes, many=True)
    return Response(serializer.data)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def genere_create(request):
    """Create a genre ({name, description?}). Admin / add_genere."""
    admin_err = _require_admin(request, 'apiApp.add_genere')
    if admin_err:
        return admin_err
    serializer = GenereSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    serializer.save()
    return Response(serializer.data, status=201)


@api_view(['PATCH'])
@permission_classes([IsAuthenticated])
def genere_update(request, genere_id):
    """Rename / describe a genre; the slug (catalog URLs) is kept. Admin / change_genere."""
    admin_err = _require_admin(request, 'apiApp.change_genere')
    if admin_err:
        return admin_err
    genere = Genere.objects.filter(pk=genere_id).first()
    if genere is None:
        return error_response("Género no encontrado", status_code=404, code="genere_not_found")
    serializer = GenereSerializer(genere, data=request.data, partial=True)
    serializer.is_valid(raise_exception=True)
    serializer.save()
    return Response(serializer.data)


@api_view(['DELETE'])
@permission_classes([IsAuthenticated])
def genere_delete(request, genere_id):
    """Delete a genre. Its records stay; they just lose this genre (they may
    keep others). Admin / delete_genere."""
    admin_err = _require_admin(request, 'apiApp.delete_genere')
    if admin_err:
        return admin_err
    genere = Genere.objects.filter(pk=genere_id).first()
    if genere is None:
        return error_response("Género no encontrado", status_code=404, code="genere_not_found")
    count = genere.records.count()
    genere.delete()
    return Response({'deleted': genere_id, 'records_count': count})


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def record_matches(request):
    """Existing records that match ?title= (and ?artist=, a name) of a record
    being added, so the form can offer editing that one instead. Same title and
    artist ignoring case/accents/punctuation. Admin, or add_record."""
    admin_err = _require_admin(request, 'apiApp.add_record')
    if admin_err:
        return admin_err
    matches = find_record_matches(request.query_params.get('title', ''), request.query_params.get('artist', ''))
    return Response(RecordAdminSerializer(matches, many=True).data)


@api_view(['GET'])
def record_detail(_, slug):
    try:
        record = Record.objects.get(slug=slug)
    except Record.DoesNotExist:  
        return error_response("Product not found", status_code=404, code="product_not_found")
    
    serializer = RecordDetailSerializer(record)
    return Response(serializer.data)


@api_view(['GET'])
def get_category_list(_):
    categories = Category.objects.annotate(records_count=Count('records')).order_by('id')
    serializer = CategoryCountSerializer(categories, many=True)
    return Response(serializer.data)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def category_create(request):
    """Create a format ({name, description?, image_url?}). Admin / add_category."""
    admin_err = _require_admin(request, 'apiApp.add_category')
    if admin_err:
        return admin_err
    serializer = CategorySerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    serializer.save()
    return Response(serializer.data, status=201)


@api_view(['PATCH'])
@permission_classes([IsAuthenticated])
def category_update(request, category_id):
    """Rename / describe a format. The slug is kept: catalog URLs and shipping
    weights ('cd' / '7') depend on it. Admin / change_category."""
    admin_err = _require_admin(request, 'apiApp.change_category')
    if admin_err:
        return admin_err
    category = Category.objects.filter(pk=category_id).first()
    if category is None:
        return error_response("Formato no encontrado", status_code=404, code="category_not_found")
    serializer = CategorySerializer(category, data=request.data, partial=True)
    serializer.is_valid(raise_exception=True)
    serializer.save()
    return Response(serializer.data)


@api_view(['DELETE'])
@permission_classes([IsAuthenticated])
def category_delete(request, category_id):
    """Delete a format. Admin / delete_category.

    Records using it must go somewhere: ``{"reassign_to": <format id>}``
    moves them and deletes in one transaction; without it -> 409
    ``category_in_use`` (Record.category is PROTECT, so nothing is lost).
    """
    admin_err = _require_admin(request, 'apiApp.delete_category')
    if admin_err:
        return admin_err
    reassign_to = request.data.get('reassign_to')

    with transaction.atomic():
        # Locked so a record saved meanwhile can't slip in between the count and the delete.
        category = Category.objects.select_for_update().filter(pk=category_id).first()
        if category is None:
            return error_response("Formato no encontrado", status_code=404, code="category_not_found")
        records = category.records.all()
        count = records.count()
        target = None
        if count:
            if reassign_to in (None, ''):
                return error_response(
                    f"{count} disco(s) usan este formato; elige a cuál moverlos.",
                    status_code=409, code="category_in_use",
                )
            try:
                target = Category.objects.get(pk=int(reassign_to))
            except (Category.DoesNotExist, TypeError, ValueError):
                return error_response("Formato destino no encontrado", status_code=400, code="invalid_reassign_target")
            if target.pk == category.pk:
                return error_response("No puedes mover los discos al mismo formato", status_code=400, code="invalid_reassign_target")
            records.update(category=target)
        category.delete()

    return Response({
        'deleted': category_id,
        'reassigned': count,
        'reassigned_to': CategorySerializer(target).data if target else None,
    })


@api_view(['GET'])
def get_category_detail(_, slug):
    try:
        category = Category.objects.get(slug=slug)
    except Category.DoesNotExist:
        return error_response("Category not found", status_code=404, code="category_not_found")
    
    serializer = CategorySerializer(category)
    return Response(serializer.data)