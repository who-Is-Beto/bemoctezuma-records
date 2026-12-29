"""Stock per owner: the one place sales take records out of inventory, plus
bulk actions on it (an owner's records, records too long without selling)."""
from datetime import timedelta

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from ..models import Record, RecordOwner

STALE_DAYS = 90


def take_stock(record_id, quantity, owner_id=None):
    """Take ``quantity`` units of a record out of stock. Call inside ``transaction.atomic()``.

    With ``owner_id`` (Punto de venta) every unit comes from that owner.
    Without it (online orders) units come from the owner added first (FIFO);
    what owners can't cover is store stock (owner ``None``).

    Locks the record row, so two sales of the last copy never both succeed.
    Returns ``[(owner_id, quantity), ...]``, or ``None`` when there isn't
    enough stock (nothing is changed then).
    """
    record = Record.objects.select_for_update().filter(pk=record_id).first()
    if record is None or record.stock < quantity:
        return None
    rows = record.owner_stock.filter(quantity__gt=0).order_by('created_at', 'id')
    if owner_id is not None:
        rows = rows.filter(owner_id=owner_id)
        if sum(row.quantity for row in rows) < quantity:
            return None

    splits, remaining = [], quantity
    for row in rows:
        taken = min(row.quantity, remaining)
        row.quantity -= taken
        row.save(update_fields=['quantity'])
        splits.append((row.owner_id, taken))
        remaining -= taken
        if not remaining:
            break
    if remaining:
        splits.append((None, remaining))

    Record.objects.filter(pk=record_id).update(stock=record.stock - quantity)
    return splits


def owner_records_summary(owner):
    """What ``delete_owner_records`` would do: records deleted, shared ones kept, units removed."""
    rows = owner.record_stock.all()
    shared = RecordOwner.objects.exclude(owner=owner).filter(record__in=rows.values('record')).values('record')
    kept = rows.filter(record__in=shared).count()
    return {
        'deleted': rows.count() - kept,
        'shared': kept,
        'units': rows.aggregate(units=Sum('quantity'))['units'] or 0,
    }


def delete_owner_records(owner):
    """Delete every record of ``owner``. One shared with other owners stays, minus
    this owner's units. The owner and the sales history are kept."""
    with transaction.atomic():
        summary = owner_records_summary(owner)
        records = Record.objects.select_for_update().filter(
            pk__in=owner.record_stock.values('record')).order_by('pk')
        for record in list(records):
            row = record.owner_stock.get(owner=owner)
            if record.owner_stock.exclude(pk=row.pk).exists():
                Record.objects.filter(pk=record.pk).update(stock=max(record.stock - row.quantity, 0))
                row.delete()
            else:
                # One by one: the delete signals keep copies in other conditions grouped.
                record.delete()
    return summary


def stale_records(days=STALE_DAYS):
    """In-stock records for sale for ``days`` or more, oldest first."""
    return Record.objects.filter(stock__gt=0, listed_at__lte=timezone.now() - timedelta(days=days)).order_by(
        'listed_at', 'id')


def discount_records(ids, percent):
    """Set the discount of several records at once; returns how many changed."""
    with transaction.atomic():
        records = list(Record.objects.select_for_update().filter(pk__in=ids))
        for record in records:
            record.discount_porcentage = percent
            record.save(update_fields=['discount_porcentage', 'sell_price'])  # save() recomputes sell_price
    return len(records)
