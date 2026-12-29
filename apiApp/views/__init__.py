"""Views package — keeps ``from apiApp import views`` and ``views.xxx`` working.

The old monolithic views.py was split by domain. URL patterns in urls.py
reference ``views.<function>``; every view function is re-exported here so
that module keeps working unchanged. This is a pure reorganization —
behavior is unchanged.
"""

from .common import (
    _build_token_response,
    _build_verification_link,
    _optimized_cart,
    _require_admin,
    _require_email_verified,
    error_response,
)
from .auth import (
    confirm_password_reset,
    get_me,
    get_user_details,
    login_user,
    register_user,
    request_password_reset,
    resend_verification_email,
    verify_email,
)
from .admin import (
    admin_delete_record,
    admin_delete_user,
    admin_list_orders,
    admin_list_users,
    admin_role_detail,
    admin_roles,
    admin_roles_catalog,
    admin_update_order,
    admin_update_record,
    admin_update_user,
)
from .catalog import (
    artist_create,
    artist_delete,
    artist_list,
    artist_search,
    artist_usage,
    category_create,
    category_delete,
    category_update,
    genere_create,
    genere_delete,
    genere_list,
    genere_update,
    get_category_detail,
    get_category_list,
    record_create,
    record_by_barcode,
    record_detail,
    record_facets,
    record_photo_upload,
    record_matches,
    record_list,
    record_featured,
)
from .cart import (
    add_to_cart,
    delete_cart,
    get_all_cart_items,
    get_all_carts,
    get_cart,
    get_cart_suggestions,
    remove_all_cart_items,
    remove_cart_item,
    update_cart_quantity,
)
from .record_requests import (
    record_request,
    record_request_available,
    record_request_discogs_formats,
    record_request_discogs_search,
)
from .wishlist import (
    admin_wishlists,
    wishlist_add,
    wishlist_detail,
    wishlist_ids,
    wishlist_remove,
)
from .reviews import (
    add_review,
    delete_review,
    get_all_reviews,
    get_record_reviews,
    update_review,
)
from .search import record_search
from .shipping import (
    shipping_locations,
    shipping_quote,
)
from .checkout import (
    checkout_success,
    complete_checkout_session,
    create_stripe_checkout_session,
    stripe_webhook,
)
from .orders import get_user_orders
from .bazares import (
    admin_delete_bazar,
    admin_list_bazares,
    admin_update_bazar,
    bazar_create,
    bazar_list,
)
from .discogs import (
    discogs_release_detail,
    discogs_search,
)
from .config import maintenance_config
from .sales import (
    owner_create,
    owner_list,
    owner_records,
    sale_create,
    sales_list,
    sales_metrics_view,
    stale_record_discount,
    stale_record_list,
    sales_export,
)
from .presales_admin import (
    admin_presale_add_option,
    admin_presale_add_payment,
    admin_presale_arrived,
    admin_presale_cancel,
    admin_presale_create_order,
    admin_presale_deliver,
    admin_presale_detail,
    admin_presale_expire,
    admin_presale_extend,
    admin_presale_option,
    admin_presale_option_arrived,
    admin_presale_order,
    admin_presale_order_by_code,
    admin_presale_orders,
    admin_presale_publish,
    admin_presale_reopen,
    admin_presale_requote,
    admin_presale_ship,
    admin_presale_received,
    admin_presale_shipments,
    admin_presale_to_pickup,
    admin_presale_void_payment,
    admin_presales,
    admin_presales_publish_many,
)
from .presales import (
    presale_checkout_complete,
    presale_detail,
    presale_list,
    presale_my_orders,
    presale_order_qr,
    presale_reserve,
    presale_settle,
    presale_shipping_estimate,
    presale_subscribe,
    presale_subscribe_confirm,
    presale_unsubscribe,
    presale_subscription,
)

__all__ = [
    # common helpers (kept for any module importing them from apiApp.views)
    '_build_token_response',
    '_build_verification_link',
    '_optimized_cart',
    '_require_admin',
    '_require_email_verified',
    'error_response',
    # auth
    'confirm_password_reset',
    'get_me',
    'get_user_details',
    'login_user',
    'register_user',
    'request_password_reset',
    'resend_verification_email',
    'verify_email',
    # admin
    'admin_delete_record',
    'admin_delete_user',
    'admin_list_orders',
    'admin_list_users',
    'admin_update_order',
    'admin_update_record',
    'admin_update_user',
    # catalog
    'artist_create',
    'artist_delete',
    'artist_list',
    'artist_search',
    'artist_usage',
    'category_create',
    'category_delete',
    'category_update',
    'genere_create',
    'genere_delete',
    'genere_list',
    'genere_update',
    'get_category_detail',
    'get_category_list',
    'record_create',
    'record_detail',
    'record_matches',
    'record_list',
    'record_featured',
    # cart
    'add_to_cart',
    'delete_cart',
    'get_all_cart_items',
    'get_all_carts',
    'get_cart',
    'remove_all_cart_items',
    'remove_cart_item',
    'update_cart_quantity',
    # record requests
    'record_request',
    'record_request_discogs_formats',
    'record_request_discogs_search',
    # wishlist
    'wishlist_add',
    'wishlist_detail',
    'wishlist_ids',
    'wishlist_remove',
    # reviews
    'add_review',
    'delete_review',
    'get_all_reviews',
    'get_record_reviews',
    'update_review',
    # search
    'record_search',
    # shipping
    'shipping_locations',
    'shipping_quote',
    # checkout
    'checkout_success',
    'complete_checkout_session',
    'create_stripe_checkout_session',
    'stripe_webhook',
    # orders
    'get_user_orders',
    # bazares
    'admin_delete_bazar',
    'admin_list_bazares',
    'admin_update_bazar',
    'bazar_create',
    'bazar_list',
    # discogs
    'discogs_release_detail',
    'discogs_search',
    # config
    'maintenance_config',
    # sales
    'owner_create',
    'owner_list',
    'owner_records',
    'record_facets',
    'record_by_barcode',
    'record_photo_upload',
    'get_cart_suggestions',
    'admin_wishlists',
    'record_request_available',
    'stale_record_discount',
    'stale_record_list',
    'sale_create',
    'sales_list',
    'sales_metrics_view',
    'sales_export',
    # presales
    'presale_checkout_complete',
    'presale_detail',
    'presale_my_orders',
    'presale_order_qr',
    'presale_reserve',
    'presale_settle',
    'presale_list',
    'presale_shipping_estimate',
    'presale_subscribe',
    'presale_subscribe_confirm',
    'presale_unsubscribe',
    'presale_subscription',
    # presales admin
    'admin_presale_add_option',
    'admin_presale_add_payment',
    'admin_presale_arrived',
    'admin_presale_cancel',
    'admin_presale_create_order',
    'admin_presale_deliver',
    'admin_presale_detail',
    'admin_presale_expire',
    'admin_presale_extend',
    'admin_presale_option',
    'admin_presale_option_arrived',
    'admin_presale_order',
    'admin_presale_order_by_code',
    'admin_presale_orders',
    'admin_presale_publish',
    'admin_presale_reopen',
    'admin_presale_requote',
    'admin_presale_ship',
    'admin_presale_received',
    'admin_presale_void_payment',
    'admin_presales',
]
