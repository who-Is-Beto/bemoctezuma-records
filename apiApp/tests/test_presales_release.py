"""Leaving Stripe without paying: the copies come back and nothing counts as bought."""
import json
from unittest import mock

import pytest

from apiApp.models import PreSaleOrder
from apiApp.services import presales as svc

from .presale_factories import make_option, make_order

pytestmark = pytest.mark.django_db


@pytest.fixture
def client(api_client, user):
    user.email_verified = True
    user.save()
    api_client.force_authenticate(user)
    return api_client


def reserve(client, option, quantity=1, session='cs_1'):
    with mock.patch('stripe.checkout.Session.create', return_value={'id': session, 'url': 'https://stripe/x'}) as create, \
            mock.patch('stripe.checkout.Session.expire') as expire:
        res = client.post('/presales/reserve/', {
            'items': [{'option_id': option.id, 'quantity': quantity}], 'amount': str(200 * quantity),
            'delivery': 'pickup', 'accept_terms': True}, format='json')
    return res, create, expire


def shown(client, option):
    data = client.get(f'/presales/{option.presale.slug}/').json()['options'][0]
    return data['copies_left'], data['bought']


def test_going_back_gives_the_copies_back(client):
    option = make_option(copies=3, max_per_buyer=2)
    _, create, _ = reserve(client, option, 2)
    assert create.call_args.kwargs['cancel_url'].endswith('?pago=cancelado')
    # Held while paying, but it never counts as something they have.
    assert shown(client, option) == (1, 0)
    with mock.patch('stripe.checkout.Session.expire') as expire:
        assert client.post('/presales/release/').json() == {'released': 1}
        assert client.post('/presales/release/').json() == {'released': 0}
    expire.assert_called_once_with('cs_1')
    assert shown(client, option) == (3, 0)
    assert PreSaleOrder.objects.get().status == 'cancelado'
    assert reserve(client, option, 2)[0].status_code == 200


def test_a_page_that_cant_be_closed_keeps_its_copies(client):
    """Paid a second ago, or Stripe down: releasing could sell the same copy twice."""
    option = make_option(copies=1)
    reserve(client, option)
    with mock.patch('stripe.checkout.Session.expire', side_effect=Exception('This Session is complete')):
        assert client.post('/presales/release/').json() == {'released': 0}
    order = PreSaleOrder.objects.get()
    assert order.status == 'pending_payment' and svc.copies_left(option) == 0


def test_release_only_touches_unpaid_reservations_of_that_buyer(client, user, django_user_model):
    option = make_option()
    paid = make_order(option, user=user)
    other = make_order(option, user=django_user_model.objects.create_user('otra', 'otra@example.com', 'x'),
                       source='online', status='pending_payment', checkout_session_id='cs_other')
    with mock.patch('stripe.checkout.Session.expire') as expire:
        assert client.post('/presales/release/').json() == {'released': 0}
    expire.assert_not_called()
    paid.refresh_from_db()
    other.refresh_from_db()
    assert (paid.status, other.status) == ('apartado', 'pending_payment')


def test_trying_again_replaces_the_payment_left_open(client):
    option = make_option(copies=1, max_per_buyer=1)
    reserve(client, option)
    res, _, expire = reserve(client, option, session='cs_2')
    assert res.status_code == 200
    expire.assert_called_once_with('cs_1')
    assert sorted(PreSaleOrder.objects.values_list('status', flat=True)) == ['cancelado', 'pending_payment']


def test_stripe_expired_event_releases_it(client):
    option = make_option(copies=1)
    reserve(client, option)
    order = PreSaleOrder.objects.get()
    session = {'id': 'cs_1', 'metadata': {'kind': 'presale', 'order_id': str(order.id), 'purpose': 'reserve'}}
    event = {'id': 'evt', 'type': 'checkout.session.expired', 'data': {'object': session}}
    with mock.patch('stripe.Webhook.construct_event', return_value=event), \
            mock.patch('apiApp.views.checkout.settings.STRIPE_WEBHOOK_SECRET', 'whsec', create=True):
        res = client.post('/stripe-webhook/', data=json.dumps({}), content_type='application/json', HTTP_STRIPE_SIGNATURE='s')
    assert res.status_code == 200 and svc.copies_left(option) == 1


def test_release_needs_login(api_client):
    assert api_client.post('/presales/release/').status_code == 401
