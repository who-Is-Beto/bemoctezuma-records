"""Services package — keeps ``from apiApp.services import ...`` working.

Business logic grouped by domain: emailing (order emails), shipping
(Envíos Perros), checkout (Stripe order fulfillment), search (tokenized
queries), discogs (release data shaping) and sales (owner emails for the
sales registered in Punto de venta). This is a pure reorganization —
behavior is unchanged.
"""

from .emailing import (
    _order_email_context,
    send_order_created_email,
    send_order_notification_email,
    send_order_shipped_email,
)
from .shipping import (
    CD_UNIT_WEIGHT_GRAMS,
    DEFAULT_UNIT_WEIGHT_GRAMS,
    MIN_PACKAGE_WEIGHT_KG,
    PACKAGE_TARE_GRAMS,
    PREFERRED_COURIER,
    SEVEN_INCH_UNIT_WEIGHT_GRAMS,
    ShippingQuoteError,
    _normalize_quote,
    build_package_from_cart,
    get_shipping_quotes,
    get_zip_locations,
    normalize_zip_code,
    record_unit_weight_grams,
    select_cheapest_quote,
)
from .checkout import (
    _resolve_cart_code_from_session,
    fulfill_checkout,
)
from .search import (
    _normalized_search_term,
    _query_tokens,
    _record_token_q,
    _slug_contains,
    apply_record_filters,
    available_facets,
    catalog_records,
    find_record_matches,
    most_similar_artist,
    search_artists,
    search_records,
)
from .discogs import (
    discogs_album_formats,
    discogs_album_search,
    DiscogsServiceError,
    discogs_release_detail,
    discogs_search,
)
from .config import (
    get_maintenance_state,
    set_maintenance_state,
)
from .barcodes import find_by_barcode, normalize_barcode
from .suggestions import cart_suggestions
from .uploads import InvalidImage, save_record_photo
from .inventory import (
    STALE_DAYS, delete_owner_records, discount_records, owner_records_summary, stale_records, take_stock,
)
from .copies import CONDITION_RANK, collapse_copies, copies_by_group, group_id, promote_first_copy
from .thumbnails import THUMB_WIDTHS, make_cover_thumbs, refresh_cover_thumbs, thumbs_are_stale
from .sales import SALES_CSV_HEADER, commission_rate_for, inventory_metrics, previous_period, notify_sale_owners, online_history, presale_history, sales_csv_rows, sales_metrics, split_commission

__all__ = [
    # emailing
    '_order_email_context',
    'send_order_created_email',
    'send_order_notification_email',
    'send_order_shipped_email',
    # shipping
    'CD_UNIT_WEIGHT_GRAMS',
    'DEFAULT_UNIT_WEIGHT_GRAMS',
    'MIN_PACKAGE_WEIGHT_KG',
    'PACKAGE_TARE_GRAMS',
    'PREFERRED_COURIER',
    'SEVEN_INCH_UNIT_WEIGHT_GRAMS',
    'ShippingQuoteError',
    '_normalize_quote',
    'build_package_from_cart',
    'get_shipping_quotes',
    'get_zip_locations',
    'normalize_zip_code',
    'record_unit_weight_grams',
    'select_cheapest_quote',
    # checkout
    '_resolve_cart_code_from_session',
    'fulfill_checkout',
    # search
    '_normalized_search_term',
    '_query_tokens',
    '_record_token_q',
    '_slug_contains',
    'apply_record_filters',
    'available_facets',
    'catalog_records',
    'find_record_matches',
    'most_similar_artist',
    'search_artists',
    'search_records',
    # discogs
    'DiscogsServiceError',
    'discogs_album_formats',
    'discogs_album_search',
    'discogs_release_detail',
    'discogs_search',
    # config
    'get_maintenance_state',
    'set_maintenance_state',
    # barcodes, cart suggestions, uploads
    'find_by_barcode',
    'normalize_barcode',
    'cart_suggestions',
    'InvalidImage',
    'save_record_photo',
    # inventory
    'STALE_DAYS',
    'delete_owner_records',
    'discount_records',
    'owner_records_summary',
    'stale_records',
    'take_stock',
    # copies
    'CONDITION_RANK',
    'collapse_copies',
    'copies_by_group',
    'group_id',
    'promote_first_copy',
    # thumbnails
    'THUMB_WIDTHS',
    'make_cover_thumbs',
    'refresh_cover_thumbs',
    'thumbs_are_stale',
    # sales
    'SALES_CSV_HEADER',
    'commission_rate_for',
    'sales_csv_rows',
    'notify_sale_owners',
    'sales_metrics',
    'inventory_metrics',
    'online_history',
    'presale_history',
    'previous_period',
    'split_commission',
]