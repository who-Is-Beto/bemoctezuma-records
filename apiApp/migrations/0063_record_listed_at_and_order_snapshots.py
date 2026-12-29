from bisect import bisect_left

import django.utils.timezone
from django.db import migrations, models


def _oldest_first(evidence):
    """{record id: date} out of [(record id, a date it already existed)].

    Ids follow the order records were added, so a record is at least as old as
    any later one: each gets the oldest date seen from its own id on.
    """
    dates = {}
    for record_id, date in evidence:
        if date and record_id and (record_id not in dates or date < dates[record_id]):
            dates[record_id] = date
    oldest = None
    for record_id in sorted(dates, reverse=True):
        oldest = min(oldest or dates[record_id], dates[record_id])
        dates[record_id] = oldest
    return dates


def _date_for(record_id, dates, ids):
    """The date of the first dated record from ``record_id`` on (``ids`` = sorted keys), or None."""
    index = bisect_left(ids, record_id)
    return dates[ids[index]] if index < len(ids) else None


def backfill(apps, schema_editor):
    """What can be known about the past:

    - order lines get their record's title and artist (as they are today);
    - records never saved when they were added. The admin log has the exact date
      of the ones created there; the rest get the oldest proof that they already
      existed (never older than they really are). With no proof: today;
    - past sales get that date too, but not when the only proof is a sale: that
      would read as "sold the day it was added".
    """
    Record = apps.get_model('apiApp', 'Record')
    OrderItem = apps.get_model('apiApp', 'OrderItem')
    SaleItem = apps.get_model('apiApp', 'SaleItem')

    for item in OrderItem.objects.filter(record__isnull=False).select_related('record__artist'):
        item.title = item.record.title
        item.artist = item.record.artist.name if item.record.artist else ''
        item.save(update_fields=['title', 'artist'])

    created = apps.get_model('admin', 'LogEntry').objects.filter(
        action_flag=1, content_type__app_label='apiApp', content_type__model='record')
    proof = [(int(pk), date) for pk, date in created.values_list('object_id', 'action_time') if (pk or '').isdigit()]
    proof += apps.get_model('apiApp', 'RecordOwner').objects.values_list('record_id', 'created_at')
    proof += apps.get_model('apiApp', 'WishlistItem').objects.values_list('record_id', 'added_at')
    sales = list(SaleItem.objects.values_list('record_id', 'sale__created_at'))
    sales += OrderItem.objects.values_list('record_id', 'order__created_at')

    added, seen = _oldest_first(proof), _oldest_first(proof + sales)
    added_ids, seen_ids = sorted(added), sorted(seen)
    for record_id in Record.objects.values_list('id', flat=True):
        since = _date_for(record_id, seen, seen_ids)
        if since:
            Record.objects.filter(pk=record_id).update(listed_at=since)
        since = _date_for(record_id, added, added_ids)
        if since:
            SaleItem.objects.filter(record_id=record_id, sale__created_at__gte=since).update(listed_at=since)
            OrderItem.objects.filter(record_id=record_id, order__created_at__gte=since).update(listed_at=since)


class Migration(migrations.Migration):

    dependencies = [
        ('apiApp', '0062_order_ships_with'),
        ('admin', '0003_logentry_add_action_flag_choices'),
        ('contenttypes', '0002_remove_content_type_name'),
    ]

    operations = [
        migrations.AlterModelOptions(
            name='record',
            options={'permissions': [('delete_owner_records', 'Eliminar todos los discos de un dueño')]},
        ),
        migrations.AddField(
            model_name='orderitem',
            name='artist',
            field=models.CharField(blank=True, default='', max_length=255),
        ),
        migrations.AddField(
            model_name='orderitem',
            name='listed_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='orderitem',
            name='title',
            field=models.CharField(blank=True, default='', max_length=255),
        ),
        migrations.AddField(
            model_name='record',
            name='listed_at',
            field=models.DateTimeField(default=django.utils.timezone.now),
        ),
        migrations.AddField(
            model_name='saleitem',
            name='listed_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.RunPython(backfill, migrations.RunPython.noop),
    ]
