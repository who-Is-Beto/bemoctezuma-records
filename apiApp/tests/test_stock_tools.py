"""Admin stock tools (owner filter, delete an owner's records, Sin vender),
time to sell, Pedidos in Ventas, catalog facets/ordering, and Encargar availability."""
from datetime import timedelta
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.utils import timezone
from rest_framework.test import APIClient

from apiApp.models import (
    Artist, Category, Genere, Order, OrderItem, Owner, Record, RecordOwner, Sale, SaleItem,
)
from apiApp.services import fulfill_checkout

pytestmark = pytest.mark.django_db


def make_record(title, *owners, stock=1, days=0, **extra):
    record = Record.objects.create(
        title=title, price=Decimal('200'), stock=stock, listed_at=timezone.now() - timedelta(days=days), **extra)
    for owner, quantity in owners:
        RecordOwner.objects.create(record=record, owner=owner, quantity=quantity)
    return record


@pytest.fixture
def ana():
    return Owner.objects.create(name='Ana', email='ana@example.com')


@pytest.fixture
def beto():
    return Owner.objects.create(name='Beto', email='beto@example.com')


@pytest.fixture
def admin():
    client = APIClient()
    client.force_authenticate(get_user_model().objects.create_user(
        username='boss', email='boss@example.com', password='x', role='ADMIN'))
    return client


def staff(*codenames):
    user = get_user_model().objects.create_user(username='staff', email='staff@example.com', password='x')
    group = Group.objects.create(name='Staff')
    group.permissions.set(Permission.objects.filter(codename__in=('access_admin_panel', *codenames)))
    user.groups.add(group)
    client = APIClient()
    client.force_authenticate(user)
    return client


def titles(response):
    return [row['title'] for row in response.json()['results']]


# ── Punto de venta: owner filter ─────────────────────────────────────────

def test_owner_filter_is_for_admins_only(admin, ana, beto):
    make_record('De Ana', (ana, 1))
    make_record('De Ana oculto', (ana, 1), featured=False)
    make_record('De Beto', (beto, 1))
    assert titles(admin.get('/records/', {'owner': ana.id})) == ['De Ana oculto', 'De Ana']
    assert titles(admin.get('/search/', {'query': 'oculto', 'owner': ana.id})) == ['De Ana oculto']
    assert titles(admin.get('/search/', {'query': 'beto', 'owner': ana.id})) == []
    # Anyone else gets the normal catalog: whose a record is never leaks.
    assert titles(APIClient().get('/records/', {'owner': ana.id})) == ['De Beto', 'De Ana']


# ── Delete every record of an owner ──────────────────────────────────────

def test_delete_owner_records_keeps_shared_ones_and_history(admin, ana, beto):
    mine = make_record('Solo Ana', (ana, 2), stock=2)
    copy = make_record('Solo Ana VG', (beto, 1), variant_of=mine)
    shared = make_record('De los dos', (ana, 2), (beto, 1), stock=3)
    order = Order.objects.create(stripe_checkout_session_id='s1', amount=200, currency='mxn', user_email='a@b.co',
                                 shipped_to='store', status='paid')
    OrderItem.objects.create(order=order, record=mine, owner=ana, quantity=1, price=200)

    url = f'/owners/{ana.id}/records/'
    assert admin.get(url).json() == {'deleted': 1, 'shared': 1, 'units': 4}
    assert Record.objects.count() == 3  # the preview changes nothing
    assert admin.delete(url).json() == {'deleted': 1, 'shared': 1, 'units': 4}

    assert not Record.objects.filter(pk=mine.pk).exists()
    copy.refresh_from_db()
    shared.refresh_from_db()
    assert copy.variant_of is None
    assert shared.stock == 1
    assert list(shared.owner_stock.values_list('owner__name', 'quantity')) == [('Beto', 1)]
    assert Owner.objects.filter(pk=ana.pk).exists()
    item = order.order_items.get()
    assert (item.record, item.title) == (None, 'Solo Ana')


def test_delete_owner_records_has_its_own_permission(ana):
    make_record('De Ana', (ana, 1))
    client = staff('tab_manage_records', 'delete_record', 'change_record')
    assert client.delete(f'/owners/{ana.id}/records/').status_code == 403
    Group.objects.get().permissions.add(Permission.objects.get(codename='delete_owner_records'))
    client.handler._force_user = get_user_model().objects.get(username='staff')  # drops the cached permissions
    assert client.delete(f'/owners/{ana.id}/records/').status_code == 200
    assert not Record.objects.exists()


# ── Sin vender ───────────────────────────────────────────────────────────

def test_stale_list_and_discount(admin):
    old = make_record('Viejo', days=120)
    older = make_record('Más viejo', days=200)
    make_record('Agotado', days=300, stock=0)
    make_record('Reciente', days=40)
    rows = admin.get('/records/stale/').json()['results']
    assert [(r['title'], r['days']) for r in rows] == [('Más viejo', 200), ('Viejo', 120)]
    assert len(admin.get('/records/stale/', {'days': 30}).json()['results']) == 3

    response = admin.post('/records/stale/discount/', {'ids': [old.id], 'percent': 25}, format='json')
    assert response.json() == {'updated': 1}
    old.refresh_from_db()
    older.refresh_from_db()
    assert (old.discount_porcentage, old.sell_price) == (25, Decimal('150.00'))
    assert older.discount_porcentage == 0
    assert admin.post('/records/stale/discount/', {'ids': [old.id], 'percent': 100}, format='json').status_code == 400
    assert staff('tab_manage_records').get('/records/stale/').status_code == 403


def test_restocking_a_sold_out_record_restarts_its_clock(admin):
    sold_out = make_record('Agotado', stock=0, days=200)
    in_stock = make_record('Con stock', stock=1, days=200)
    for record in (sold_out, in_stock):
        assert admin.patch(f'/records/{record.id}/update/', {'stock': 3}, format='json').status_code == 200
        record.refresh_from_db()
    assert (timezone.now() - sold_out.listed_at).days == 0
    assert (timezone.now() - in_stock.listed_at).days == 200


def test_listing_date_stays_private():
    record = make_record('Disco')
    assert 'listed_at' not in APIClient().get(f'/records/{record.slug}/').json()


# ── Ventas ───────────────────────────────────────────────────────────────

def test_time_to_sell_and_inventory(admin):
    lp = Category.objects.create(name='LP')
    fast, slow = make_record('Rápido', days=2, category=lp), make_record('Lento', days=100, category=lp, stock=2)
    response = admin.post('/sales/create/', {
        'items': [{'record': fast.id, 'quantity': 1}, {'record': slow.id, 'quantity': 1}], 'payment_method': 'cash',
    }, format='json')
    assert response.status_code == 201
    sale = Sale.objects.create(payment_method='cash')
    SaleItem.objects.create(sale=sale, title='Sin fecha', quantity=1, price=100)

    data = admin.get('/sales/metrics/').json()
    speed = data['time_to_sell']
    assert (speed['units'], speed['unknown_units'], speed['average_days'], speed['median_days']) == (2, 1, 51, 51)
    assert {b['label']: b['units'] for b in speed['buckets']} == {'0-7': 1, '8-30': 0, '31-90': 0, '90+': 1}
    assert speed['fastest'][0] == {'title': 'Rápido', 'artist': '', 'days': 2}
    assert speed['slowest'][0]['title'] == 'Lento'
    assert data['formats'][0] == {'name': 'LP', 'units': 2, 'gross': '400.00', 'average_days': 51}
    assert data['inventory'] == {
        'in_stock': {'records': 1, 'units': 1, 'value': '200.00'},
        'stale': {'records': 1, 'units': 1, 'value': '200.00'},
        'stale_days': 90,
    }


def test_registro_lists_every_order_but_only_counts_sales(admin, ana):
    record = make_record('Pedido', (ana, 5), stock=5)
    for status in ('paid', 'canceled'):
        order = Order.objects.create(stripe_checkout_session_id=status, amount=300, shipping_cost=100, currency='mxn',
                                     user_email='c@example.com', shipped_to='home', status=status)
        OrderItem.objects.create(order=order, record=record, owner=ana, quantity=1, price=200)
    data = admin.get('/sales/').json()
    assert [(o['status'], o['counted']) for o in data['orders']] == [('canceled', False), ('paid', True)]
    assert data['totals']['subtotal'] == '200.00'
    metrics = admin.get('/sales/metrics/').json()['summary']
    assert (data['totals']['net'], data['totals']['profit']) == (metrics['net'], metrics['profit'])
    assert admin.get('/sales/', {'owner': ana.id}).json()['totals']['subtotal'] == '200.00'
    assert admin.get('/sales/', {'owner': ana.id + 1}).json()['orders'] == []


def test_fulfilling_the_same_session_twice_makes_one_order(monkeypatch):
    monkeypatch.setattr('stripe.checkout.Session.list_line_items', lambda *a, **k: (_ for _ in ()).throw(Exception()))
    session = {'id': 'cs_1', 'amount_total': 1000, 'currency': 'mxn', 'customer_email': 'c@example.com', 'metadata': {}}
    fulfill_checkout(session)
    fulfill_checkout(session)
    assert Order.objects.count() == 1


# ── Catalog ──────────────────────────────────────────────────────────────

def test_order_by_title_ignores_case():
    for title in ('banda', 'Zoé', 'Abbey Road'):
        make_record(title)
    client = APIClient()
    assert titles(client.get('/records/', {'ordering': 'title_asc'})) == ['Abbey Road', 'banda', 'Zoé']
    assert titles(client.get('/records/', {'ordering': 'title_desc'})) == ['Zoé', 'banda', 'Abbey Road']


def test_facets_only_offer_options_with_results():
    lp, cd, tape = (Category.objects.create(name=name) for name in ('LP', 'CD', 'Casete'))
    rock, jazz = Genere.objects.create(name='Rock'), Genere.objects.create(name='Jazz')
    make_record('Uno', category=lp, condition='NM').generes.add(rock)
    make_record('Dos', category=cd, condition='VG').generes.add(jazz)
    make_record('Agotado', category=tape, condition='P', stock=0)
    client = APIClient()

    data = client.get('/records/facets/', {'available': 'true'}).json()
    assert data['categories'] == ['cd', 'lp']
    assert sorted(data['conditions']) == ['NM', 'VG']
    # A filter narrows the others, not itself.
    data = client.get('/records/facets/', {'available': 'true', 'category': 'lp'}).json()
    assert data['categories'] == ['cd', 'lp']
    assert data['generes'] == ['rock']
    assert data['conditions'] == ['NM']
    assert client.get('/records/facets/', {'query': 'dos'}).json()['conditions'] == ['VG']


def test_encargar_finds_records_for_sale():
    zoe, other = Artist.objects.create(name='Zoé'), Artist.objects.create(name='Otra')
    make_record('Rocanlover', artist=zoe)
    make_record('Rocanlover', artist=other)
    make_record('Memo Rex', artist=zoe, stock=0)
    client = APIClient()
    found = client.get('/record-requests/available/', {'artist': 'Zoe (2)', 'title': 'rocanlover'}).json()
    assert [r['artist']['name'] for r in found] == ['Zoé']
    assert client.get('/record-requests/available/', {'artist': 'Zoé', 'title': 'Memo Rex'}).json() == []
    assert client.get('/record-requests/available/', {'artist': 'Zoé'}).json() == []


def test_backfill_dates_records_from_the_oldest_proof():
    from importlib import import_module

    from django.apps import apps
    from django.contrib.admin.models import LogEntry
    from django.contrib.contenttypes.models import ContentType

    def ago(days):
        return timezone.now() - timedelta(days=days)

    ana = Owner.objects.create(name='Ana', email='ana@example.com')
    logged = make_record('En el historial', artist=Artist.objects.create(name='Zoé'))
    undated = make_record('Sin fecha')
    owned = make_record('Con dueño', (ana, 1))
    last = make_record('Sin nada después')
    boss = get_user_model().objects.create_user(username='b', email='b@example.com', password='x')
    entry = LogEntry.objects.create(user=boss, content_type=ContentType.objects.get_for_model(Record),
                                    object_id=str(logged.pk), action_flag=1)
    LogEntry.objects.filter(pk=entry.pk).update(action_time=ago(200))
    RecordOwner.objects.update(created_at=ago(50))

    order = Order.objects.create(stripe_checkout_session_id='s', amount=1, currency='mxn', user_email='a@b.co')
    items = [OrderItem.objects.create(order=order, record=r, quantity=1, price=1) for r in (logged, undated)]
    Order.objects.update(created_at=ago(120))
    OrderItem.objects.update(title='', artist='', listed_at=None)

    import_module('apiApp.migrations.0063_record_listed_at_and_order_snapshots').backfill(apps, None)
    for row in (logged, undated, owned, last, *items):
        row.refresh_from_db()
    # Exact; already sold 120 days ago; its owner's date; nothing to go by.
    assert [(timezone.now() - r.listed_at).days for r in (logged, undated, owned, last)] == [200, 120, 50, 0]
    assert (items[0].title, items[0].artist, items[0].listed_at) == ('En el historial', 'Zoé', logged.listed_at)
    # Only its own sale proves it existed: how long it took to sell stays unknown.
    assert (items[1].title, items[1].listed_at) == ('Sin fecha', None)
