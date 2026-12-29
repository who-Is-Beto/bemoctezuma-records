"""Owners (who a record belongs to) and the sales registered in Punto de venta."""
import csv
import logging
from decimal import Decimal

from django.db import transaction
from django.db.models import Prefetch
from django.http import HttpResponse
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .common import _require_admin, error_response
from ..models import Owner, Record, Sale, SaleItem
from ..serilizers import (
    OwnerSerializer,
    SaleCreateSerializer,
    SaleSerializer,
    SalesFilterSerializer,
    StaleDiscountSerializer,
    StaleRecordSerializer,
)
from ..services import (
    SALES_CSV_HEADER, commission_rate_for, previous_period, notify_sale_owners, online_history,
    presale_history, sales_csv_rows, sales_metrics, split_commission, take_stock,
    STALE_DAYS, delete_owner_records, discount_records, inventory_metrics, owner_records_summary, stale_records,
)

logger = logging.getLogger(__name__)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def owner_list(request):
    """All owners by name, for the record form and the Ventas filter.
    Anyone with Administración access."""
    admin_err = _require_admin(request, 'apiApp.access_admin_panel')
    if admin_err:
        return admin_err
    return Response(OwnerSerializer(Owner.objects.order_by('name'), many=True).data)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def owner_create(request):
    """Create an owner ({name, email}) from the record form."""
    # The picker lives in the record form, so creating OR editing records grants it.
    admin_err = _require_admin(request, 'apiApp.add_record') and _require_admin(request, 'apiApp.change_record')
    if admin_err:
        return admin_err
    serializer = OwnerSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    serializer.save()
    return Response(serializer.data, status=201)


@api_view(['GET', 'DELETE'])
@permission_classes([IsAuthenticated])
def owner_records(request, owner_id):
    """GET: what deleting all of an owner's records would do. DELETE: do it.
    Records shared with other owners only lose this owner's units; the owner and
    past sales stay. Admin, or a role with delete_owner_records."""
    admin_err = _require_admin(request, 'apiApp.delete_owner_records')
    if admin_err:
        return admin_err
    owner = Owner.objects.filter(pk=owner_id).first()
    if owner is None:
        return error_response("Dueño no encontrado", status_code=404, code="owner_not_found")
    if request.method == 'GET':
        return Response(owner_records_summary(owner))
    summary = delete_owner_records(owner)
    logger.warning("User %s deleted all records of owner %s: %s", request.user.pk, owner.pk, summary)
    return Response(summary)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def stale_record_list(request):
    """Punto de venta → Sin vender: in-stock records for sale for ?days= (default 90)
    or more, oldest first. Admin, or a role that can edit records."""
    admin_err = _require_admin(request, 'apiApp.change_record')
    if admin_err:
        return admin_err
    days = request.query_params.get('days', '')
    days = min(int(days), 3650) if days.isdecimal() else STALE_DAYS
    # ponytail: unpaginated, "select all" works on the whole list. Paginate past a few thousand.
    records = stale_records(days).select_related('artist', 'category').prefetch_related('owner_stock__owner')
    return Response({'days': days, 'results': StaleRecordSerializer(records, many=True).data})


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def stale_record_discount(request):
    """Set {percent} (0-90) as the discount of {ids}. Admin, or a role that can edit records."""
    admin_err = _require_admin(request, 'apiApp.change_record')
    if admin_err:
        return admin_err
    serializer = StaleDiscountSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    return Response({'updated': discount_records(**serializer.validated_data)})


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def sale_create(request):
    """Register a sale from Punto de venta:
    {"items": [{record, quantity, price?, owner?}], "payment_method", "commission_rate"?,
    "channel"? (store/bazar/other, default store), "channel_note"?}.

    ``owner`` says whose units are sold; required when several owners have the
    record in stock (one owner, or store stock, needs none).

    Card pays ``commission_rate`` % (default 4.06) of the whole ticket; cash and
    transfer pay none. Each line keeps its proportional share of the commission.
    All-or-nothing: if any record lacks stock nothing is saved. After commit,
    each owner gets one email with only their records; records without owner
    and failed emails never undo the sale, they come back in ``warnings``.
    Admin, or a role that can edit and sell records (change_record).
    """
    admin_err = _require_admin(request, 'apiApp.change_record')
    if admin_err:
        return admin_err

    serializer = SaleCreateSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    lines = [
        (line['record'], line['quantity'], line.get('price', line['record'].effective_price), line['owner'])
        for line in data['items']
    ]
    rate = commission_rate_for(data['payment_method'], data.get('commission_rate'))
    subtotals = [price * quantity for _, quantity, price, _ in lines]
    commission, shares = split_commission(subtotals, rate)

    with transaction.atomic():
        sale = Sale.objects.create(
            payment_method=data['payment_method'],
            channel=data['channel'],
            channel_note=data['channel_note'].strip(),
            commission_rate=rate,
            commission_amount=commission,
            final_sale_price=sum(subtotals, Decimal('0.00')) - commission,
        )
        for (record, quantity, price, owner), share in zip(lines, shares):
            # Same guard as fulfill_checkout: row-locked and never below zero,
            # taken from the chosen owner's units.
            if not take_stock(record.pk, quantity, owner_id=owner.pk if owner else None):
                available = (
                    record.owner_stock.filter(owner=owner).values_list('quantity', flat=True).first() or 0
                    if owner else Record.objects.get(pk=record.pk).stock
                )
                transaction.set_rollback(True)
                return error_response(
                    f'No hay suficiente stock de "{record.title}"'
                    f'{f" de {owner.name}" if owner else ""} (disponible: {available})',
                    status_code=400,
                    code="insufficient_stock",
                )
            Record.objects.filter(pk=record.pk).update(final_sale_price=price)
            SaleItem.objects.create(
                sale=sale, record=record, owner=owner, quantity=quantity, price=price,
                cost_price=record.cost_price,
                commission_amount=share, title=record.title,
                artist=record.artist.name if record.artist else '',
                cover_image_url=record.cover_image_url, listed_at=record.listed_at,
            )

    warnings = notify_sale_owners(sale)
    return Response({
        'sale_id': sale.id,
        'sale': SaleSerializer(_sales_with_items().get(pk=sale.pk)).data,
        'warnings': warnings,
    }, status=201)


def _sales_with_items():
    return Sale.objects.prefetch_related(
        Prefetch('items', queryset=SaleItem.objects.select_related('owner').order_by('id'))
    )


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def sales_list(request):
    """Ventas history: tickets newest first, each with all its items, plus totals.

    Optional filters: ?date_from= / ?date_to= (YYYY-MM-DD, inclusive, store
    time) and ?owner=<id> (tickets with at least one of that owner's records;
    ``totals`` then count only that owner's lines). Admin, or a role with the
    Ventas tab.
    """
    admin_err = _require_admin(request, 'apiApp.tab_sales')
    if admin_err:
        return admin_err

    filters = SalesFilterSerializer(data=request.query_params)
    filters.is_valid(raise_exception=True)
    date_from = filters.validated_data.get('date_from')
    date_to = filters.validated_data.get('date_to')
    owner = filters.validated_data.get('owner')

    items = SaleItem.objects.all()
    # __date converts to TIME_ZONE (store time), so a 7 pm sale stays on its day.
    if date_from:
        items = items.filter(sale__created_at__date__gte=date_from)
    if date_to:
        items = items.filter(sale__created_at__date__lte=date_to)
    if owner:
        items = items.filter(owner_id=owner)
    sales = _sales_with_items().filter(pk__in=items.values('sale_id')).order_by('-created_at', '-id')

    # ponytail: unpaginated like /orders/all/; the date filter bounds it. Paginate if it gets slow.
    subtotal = sum((item.price * item.quantity for item in items), Decimal('0.00'))
    commission = sum((item.commission_amount for item in items), Decimal('0.00'))
    cost = sum((item.cost_price * item.quantity for item in items), Decimal('0.00'))
    # Paid presales and online orders count as sales too, like in the metrics.
    presales = presale_history(date_from, date_to, owner)
    orders = online_history(date_from, date_to, owner)
    others = presales + [order for order in orders if order['counted']]
    subtotal += sum((Decimal(row['subtotal']) for row in others), Decimal('0.00'))
    commission += sum((Decimal(row['commission']) for row in others), Decimal('0.00'))
    cost += sum((Decimal(row['cost']) for row in others), Decimal('0.00'))
    return Response({
        'results': SaleSerializer(sales, many=True).data,
        'presales': presales,
        # Every Pedido, for reference (canceled and pending ones aren't in the totals).
        'orders': orders,
        'totals': {
            'subtotal': str(subtotal),
            'commission': str(commission),
            'net': str(subtotal - commission),
            # Profit = net - cost saved at sale time; lines with cost 0 had none recorded.
            'cost': str(cost),
            'profit': str(subtotal - commission - cost),
            'units_without_cost': sum(item.quantity for item in items if not item.cost_price)
            + sum(row['units_without_cost'] for row in others),
        },
    })


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def sales_metrics_view(request):
    """Ventas → Métricas: point of sale + online orders, ?date_from=&date_to=
    (YYYY-MM-DD, inclusive, store time). Admin, or a role with the Ventas tab."""
    admin_err = _require_admin(request, 'apiApp.tab_sales')
    if admin_err:
        return admin_err

    filters = SalesFilterSerializer(data=request.query_params)
    filters.is_valid(raise_exception=True)
    date_from, date_to = filters.validated_data.get('date_from'), filters.validated_data.get('date_to')
    metrics = sales_metrics(date_from, date_to)
    # The same-length period just before, for the "vs. periodo anterior" deltas.
    metrics['previous'] = (
        sales_metrics(*previous_period(date_from, date_to))['summary'] if date_from and date_to else None
    )
    metrics['inventory'] = inventory_metrics()
    return Response(metrics)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def sales_export(request):
    """Ventas → Exportar CSV: every sold line (point of sale + online), same
    filters as /sales/ (?date_from=&date_to=&owner=). Admin, or a role with
    the Ventas tab."""
    admin_err = _require_admin(request, 'apiApp.tab_sales')
    if admin_err:
        return admin_err

    filters = SalesFilterSerializer(data=request.query_params)
    filters.is_valid(raise_exception=True)
    data = filters.validated_data
    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = 'attachment; filename="ventas.csv"'
    # BOM: Excel otherwise opens UTF-8 as Latin-1 and mangles the accents.
    response.write('\ufeff')
    writer = csv.writer(response)
    writer.writerow(SALES_CSV_HEADER)
    writer.writerows(sales_csv_rows(data.get('date_from'), data.get('date_to'), data.get('owner')))
    return response
