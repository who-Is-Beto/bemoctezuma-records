"""Records to offer before paying: related to what's in the cart."""
from django.db.models import Case, Count, Q, Value, When

from ..models import Record
from .copies import group_id


def cart_suggestions(cart, limit=6):
    """In-stock records by the cart's artists, then the ones sharing most genres
    with it. Never something already in the cart, nor another copy of it."""
    in_cart = [item.record for item in cart.cart_items.select_related('record').prefetch_related('record__generes')]
    artists = {record.artist_id for record in in_cart if record.artist_id}
    generes = {genere.id for record in in_cart for genere in record.generes.all()}
    if not artists and not generes:
        return []
    related = (
        Record.objects.filter(stock__gt=0, featured=True)
        .filter(Q(artist__in=artists) | Q(id__in=Record.generes.through.objects.filter(
            genere__in=generes).values('record_id')))
        .annotate(
            same_artist=Case(When(artist__in=artists, then=Value(1)), default=Value(0)),
            shared=Count('generes', filter=Q(generes__in=generes)),
        )
        .select_related('artist', 'category').prefetch_related('generes')
        .order_by('-same_artist', '-shared', '-id')
    )
    seen, picks = {group_id(record) for record in in_cart}, []
    for record in related[:limit * 5]:
        if group_id(record) in seen:
            continue
        seen.add(group_id(record))
        picks.append(record)
        if len(picks) == limit:
            break
    return picks
