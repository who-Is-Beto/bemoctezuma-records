"""Barcodes, own photos, wishlists for the store, artist order and cart suggestions."""
import io
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image
from rest_framework.test import APIClient

from apiApp.models import Artist, Cart, CartItem, Genere, Record, Wishlist, WishlistItem
from apiApp.services import DiscogsServiceError, normalize_barcode

pytestmark = pytest.mark.django_db
User = get_user_model()


def make_record(title, artist=None, generes=(), **extra):
    if isinstance(artist, str):
        artist = Artist.objects.get_or_create(name=artist)[0]
    record = Record.objects.create(**{'title': title, 'artist': artist, 'price': Decimal('200'), 'stock': 1, **extra})
    record.generes.set(generes)
    return record


def client_for(username, **extra):
    client = APIClient()
    client.user = User.objects.create_user(username=username, email=f'{username}@example.com', password='x', **extra)
    client.force_authenticate(client.user)
    return client


@pytest.fixture
def admin():
    return client_for('boss', role='ADMIN')


@pytest.fixture
def discogs(monkeypatch):
    """Discogs answers with the releases of this list."""
    releases = []
    monkeypatch.setattr('apiApp.services.barcodes.discogs_search', lambda **kwargs: {'results': releases})
    return releases


# ── Order by artist ──────────────────────────────────────────────────────

def test_order_by_artist_leaves_products_without_one_last():
    make_record('Uno', 'zoé')
    make_record('Tornamesa')
    make_record('Dos', 'Caifanes')
    for ordering, expected in (('artist_asc', ['Dos', 'Uno', 'Tornamesa']), ('artist_desc', ['Uno', 'Dos', 'Tornamesa'])):
        rows = APIClient().get('/records/', {'ordering': ordering}).json()['results']
        assert [r['title'] for r in rows] == expected


# ── Barcodes ─────────────────────────────────────────────────────────────

def test_normalize_barcode():
    assert normalize_barcode('0724352190720') == normalize_barcode('7 24352-19072 0') == '724352190720'
    assert normalize_barcode('7509985327890') == '7509985327890'
    assert normalize_barcode('123') == normalize_barcode('https://x.co') == normalize_barcode(None) == ''


def test_scan_finds_the_record_and_its_copies(admin, discogs):
    first = make_record('Kid A', 'Radiohead', barcode='724352190720', stock=0)
    make_record('Kid A', 'Radiohead', condition='VG', variant_of=first, stock=2)
    make_record('Otro', 'Radiohead')
    data = admin.get('/records/by-barcode/', {'code': '0724352190720'}).json()
    assert [(r['title'], r['stock']) for r in data['records']] == [('Kid A', 2), ('Kid A', 0)]
    assert data['suggestions'] == []


def test_unknown_scan_suggests_through_discogs_and_keeps_the_code(admin, discogs):
    record = make_record('Kid A', 'Radiohead')
    discogs.append({'title': 'Kid A', 'artist': 'Radiohead'})
    data = admin.get('/records/by-barcode/', {'code': '724352190720'}).json()
    assert data['records'] == [] and [r['id'] for r in data['suggestions']] == [record.id]
    assert admin.patch(f'/records/{record.id}/update/', {'barcode': '724352190720'}, format='json').status_code == 200
    assert [r['id'] for r in admin.get('/records/by-barcode/', {'code': '724352190720'}).json()['records']] == [record.id]


def test_scan_errors_and_permissions(admin, monkeypatch):
    def down(**kwargs):
        raise DiscogsServiceError()
    monkeypatch.setattr('apiApp.services.barcodes.discogs_search', down)
    assert admin.get('/records/by-barcode/', {'code': '724352190720'}).json()['suggestions'] == []
    assert admin.get('/records/by-barcode/', {'code': 'hola'}).status_code == 400
    assert client_for('ana').get('/records/by-barcode/', {'code': '724352190720'}).status_code == 403
    record = make_record('Kid A')
    assert admin.patch(f'/records/{record.id}/update/', {'barcode': '12'}, format='json').status_code == 400
    assert 'barcode' not in APIClient().get(f'/records/{record.slug}/').json()


def test_discogs_results_carry_only_real_barcodes(admin, monkeypatch):
    class Answer:
        raise_for_status = staticmethod(lambda: None)
        json = staticmethod(lambda: {'results': [
            {'title': 'Zoé - Rocanlover', 'country': 'Mexico', 'label': ['EMI', 'EMI México'], 'catno': 'CD-01', 'barcode': ['MATRIX 12345678', '12345678', '7 501234 567893']},
            {'title': 'Zoé - Rocanlover', 'barcode': ['SACM']},
        ]})
    monkeypatch.setattr('apiApp.services.discogs.requests.get', lambda *a, **k: Answer)
    rows = admin.get('/discogs/search/', {'q': 'zoe rocanlover'}).json()['results']
    assert [(r['barcode'], r['country'], r['label'], r['catno']) for r in rows] == [
        ('7501234567893', 'Mexico', 'EMI', 'CD-01'), ('', '', '', '')]


# ── Own photos ───────────────────────────────────────────────────────────

def photo(size=(3000, 1000), fmt='JPEG', **save):
    buffer = io.BytesIO()
    Image.new('RGB', size, 'orange').save(buffer, fmt, **save)
    return SimpleUploadedFile('foto.jpg', buffer.getvalue(), content_type='image/jpeg')


def test_photo_is_resized_rotated_and_stripped(admin, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    exif = Image.Exif()
    exif[0x0112] = 6  # taken with the phone on its side
    exif[0x010F] = 'Phone'
    response = admin.post('/records/photos/', {'image': photo(exif=exif)}, format='multipart')
    assert response.status_code == 201
    assert response.json()['url'].startswith('http://testserver/media/records/')
    saved = Image.open(next(tmp_path.glob('records/*.webp')))
    assert saved.format == 'WEBP' and saved.size == (533, 1600) and not dict(saved.getexif())


def test_photo_rejects_other_files_and_customers(admin, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    fake = SimpleUploadedFile('foto.jpg', b'<script>alert(1)</script>', content_type='image/jpeg')
    assert admin.post('/records/photos/', {'image': fake}, format='multipart').status_code == 400
    assert admin.post('/records/photos/', {}, format='multipart').status_code == 400
    assert client_for('ana').post('/records/photos/', {'image': photo()}, format='multipart').status_code == 403
    assert not list(tmp_path.rglob('*.webp'))


# ── Wishlists ────────────────────────────────────────────────────────────

def save(user, *records):
    wishlist = Wishlist.objects.create(user=user)
    for record in records:
        WishlistItem.objects.create(wishlist=wishlist, record=record)


def test_admin_sees_every_wishlist(admin):
    wanted, other = make_record('Querido', stock=0), make_record('Otro')
    ana, beto = client_for('ana'), client_for('beto')
    save(ana.user, wanted, other)
    save(ana.user, wanted)  # a legacy second list doesn't count twice
    save(beto.user, wanted)
    data = admin.get('/wishlist/all/').json()
    assert [(r['title'], r['favorites_count'], r['stock']) for r in data['records']] == [('Querido', 2, 0), ('Otro', 1, 1)]
    assert [(p['email'], len(p['items'])) for p in data['people']] == [('ana@example.com', 2), ('beto@example.com', 1)]
    rows = APIClient().get('/records/').json()['results']
    assert {r['title']: r['favorites_count'] for r in rows} == {'Querido': 2, 'Otro': 1}


def test_wishlists_need_their_permission(admin):
    ana = client_for('ana')
    assert ana.get('/wishlist/all/').status_code == 403
    group = Group.objects.create(name='Compras')
    group.permissions.set(Permission.objects.filter(codename__in=('access_admin_panel', 'tab_wishlists')))
    ana.user.groups.add(group)
    ana.force_authenticate(User.objects.get(pk=ana.user.pk))
    assert ana.get('/wishlist/all/').status_code == 200


# ── Cart suggestions ─────────────────────────────────────────────────────

def test_suggestions_are_related_and_can_be_turned_off():
    rock, jazz = Genere.objects.create(name='Rock'), Genere.objects.create(name='Jazz')
    bought = make_record('Re', 'Café Tacvba', [rock])
    make_record('Re', 'Café Tacvba', [rock], condition='VG', variant_of=bought)
    make_record('Agotado', 'Café Tacvba', [rock], stock=0)
    make_record('Kind of Blue', 'Miles Davis', [jazz])
    make_record('Rocanlover', 'Zoé', [rock])
    make_record('Cuatro Caminos', 'Café Tacvba')
    ana = client_for('ana')
    cart = Cart.objects.create(user=ana.user)
    CartItem.objects.create(cart=cart, record=bought)

    def suggested(client=ana):
        return [r['title'] for r in client.get('/cart/suggestions/', {'cart_code': cart.cart_code}).json()]

    assert suggested() == ['Cuatro Caminos', 'Rocanlover']
    assert suggested(client_for('beto')) == []  # not their cart
    assert ana.patch('/auth/me/', {'cart_suggestions': 'no'}, format='json').status_code == 400
    assert ana.patch('/auth/me/', {'cart_suggestions': False}, format='json').json()['cart_suggestions'] is False
    ana.force_authenticate(User.objects.get(pk=ana.user.pk))
    assert suggested() == []
