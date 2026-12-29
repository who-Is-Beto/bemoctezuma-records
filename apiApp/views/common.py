"""Shared helpers used across the views package.

These were top-level functions in the old monolithic views.py and are reused
by several domain modules, so they live here to avoid circular imports.
"""

import logging
from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.db.models import Q
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from rest_framework.response import Response
from rest_framework_simplejwt.tokens import RefreshToken

from ..admin_panel import ACCESS
from ..models import Cart

logger = logging.getLogger(__name__)


def _build_token_response(user):
    refresh = RefreshToken.for_user(user)
    return {"refresh": str(refresh), "access": str(refresh.access_token)}


def _build_verification_link(user):
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    return f"{settings.FRONTEND_URL.rstrip('/')}/verificar-correo?uid={uid}&token={token}"


def error_response(message, status_code=400, code="error", details=None):
    payload = {"error": {"code": code, "message": message}}
    if details is not None:
        payload["error"]["details"] = details
    return Response(payload, status=status_code)


def _carts_of(user):
    """The carts ``user`` may read or change: their own, plus the ownerless ones
    from before carts had an owner (claimed on the next add). Views that
    take a cart code or an item id must look it up here."""
    return Cart.objects.filter(Q(user_id=user.pk) | Q(user__isnull=True))


def _optimized_cart(cart):
    """Return a Cart queryset pre-fetched for CartSerializer serialization.

    Avoids N+1 queries: each CartItem -> Record -> Artist/Category/Genere is
    fetched in bulk.  Accepts a Cart instance or Cart queryset.
    """
    if isinstance(cart, Cart):
        return Cart.objects.filter(pk=cart.pk).prefetch_related(
            'cart_items__record__artist',
            'cart_items__record__category',
            'cart_items__record__generes',
        ).get(pk=cart.pk)
    return cart.prefetch_related(
        'cart_items__record__artist',
        'cart_items__record__category',
        'cart_items__record__generes',
    )


def _require_email_verified(request):
    """Block authenticated-but-unverified users from purchasing flows.

    Only fires when REQUIRE_EMAIL_VERIFICATION is enabled. Returns an error
    Response when the user must verify their email first, otherwise None.
    """
    if (
        settings.REQUIRE_EMAIL_VERIFICATION
        and request.user.is_authenticated
        and not request.user.email_verified
    ):
        return error_response(
            "Verifica tu correo para continuar. Revisa tu bandeja de entrada o pide un nuevo enlace desde tu perfil.",
            status_code=403,
            code="email_not_verified",
        )
    return None


def _require_admin(request, perm=None):
    """Return an error Response unless the user may perform this admin action, else None.

    ADMINs may do everything. When ``perm`` is given (e.g. ``"apiApp.change_order"``),
    users whose custom role grants Administración access *and* that permission are
    allowed too (see ``apiApp/admin_panel.py``). Calls without ``perm`` stay ADMIN-only.
    """
    user = request.user
    if user.role != "ADMIN" and not (
        perm and user.has_perm(f"apiApp.{ACCESS}") and user.has_perm(perm)
    ):
        return error_response(
            "No tienes permiso para realizar esta acción.",
            status_code=403,
            code="forbidden",
        )
    return None
