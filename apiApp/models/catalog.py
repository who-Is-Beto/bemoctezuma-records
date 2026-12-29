from decimal import Decimal

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone
from django.utils.text import slugify


class Category(models.Model):
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True, null=True)
    slug = models.SlugField(default="", null=False, unique=True, blank=True)
    image_url = models.URLField(max_length=200, blank=True, null=True)
    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            max_len = self._meta.get_field('slug').max_length
            base_slug = slugify(self.name)[:max_len].rstrip('-')
            unique_slug = base_slug
            counter = 1
            while Category.objects.filter(slug=unique_slug).exists():
                suffix = f"-{counter}"
                unique_slug = f"{base_slug[:max_len - len(suffix)]}{suffix}"
                counter += 1
            self.slug = unique_slug
        super().save(*args, **kwargs)

class Artist(models.Model):
    name = models.CharField(max_length=255)
    slug = models.SlugField(default="", null=False, unique=True, blank=True)

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            max_len = self._meta.get_field('slug').max_length
            base_slug = slugify(self.name)[:max_len].rstrip('-')
            unique_slug = base_slug
            counter = 1
            while Artist.objects.filter(slug=unique_slug).exists():
                suffix = f"-{counter}"
                unique_slug = f"{base_slug[:max_len - len(suffix)]}{suffix}"
                counter += 1
            self.slug = unique_slug
        super().save(*args, **kwargs)

class Genere(models.Model):
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True, null=True)
    slug = models.SlugField(default="", null=False, unique=True, blank=True)

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            max_len = self._meta.get_field('slug').max_length
            base_slug = slugify(self.name)[:max_len].rstrip('-')
            unique_slug = base_slug
            counter = 1
            while Genere.objects.filter(slug=unique_slug).exists():
                suffix = f"-{counter}"
                unique_slug = f"{base_slug[:max_len - len(suffix)]}{suffix}"
                counter += 1
            self.slug = unique_slug
        super().save(*args, **kwargs)

class Owner(models.Model):
    """Who a record belongs to. Gets an email every time one of their records sells."""
    name = models.CharField(max_length=255)
    email = models.EmailField(unique=True)

    def __str__(self):
        return f"{self.name} ({self.email})"

class Record(models.Model):
    CONDITIONS = (
        ('M', 'Mint'),
        ('NM', 'Near Mint'),
        ('NM-', 'Near Mint Minus'),
        ('VG+', 'Very Good Plus'),
        ('VG', 'Very Good'),
        ('G', 'Good'),
        ('F', 'Fair'),
        ('P', 'Poor'),
    )
    title = models.CharField(max_length=255)
    # PROTECT: deleting an artist must go through /artists/<id>/delete/, which
    # reassigns its records first (CASCADE used to delete them silently).
    artist = models.ForeignKey(Artist, on_delete=models.PROTECT, related_name='records', blank=True, null=True)
    description = models.TextField(blank=True, null=True)
    condition = models.CharField(max_length=4, choices=CONDITIONS, default='M')
    # A record can be in several genres; deleting a genre only takes it off its records.
    generes = models.ManyToManyField(Genere, related_name='records', blank=True)
    cover_image_url = models.URLField(max_length=200, blank=True, null=True)
    # Small WebP copies of the cover in our storage: {"src", "320", "640"}
    # (services/thumbnails.py). Only valid while "src" matches cover_image_url.
    cover_thumbs = models.JSONField(default=dict, blank=True)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    cost_price = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    sell_price = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    final_sale_price = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    discount_porcentage = models.PositiveBigIntegerField(default=0, validators=[MinValueValidator(0), MaxValueValidator(100)])
    stock = models.PositiveIntegerField()
    images = models.JSONField(default=list, blank=True)
    slug = models.SlugField(default="", blank=True, null=False)
    release_date = models.PositiveIntegerField(blank=True, null=True, default=2025)
    featured = models.BooleanField(default=True)
    items_inside = models.PositiveIntegerField(default=1)
    # Weight in grams of a single unit (one items_inside set). When null,
    # shipping weight falls back to the category-based default in services.py
    # (LP 300g, 7" 100g, CD 85g).
    weight_grams = models.PositiveIntegerField(blank=True, null=True, validators=[MinValueValidator(0)])
    # The format (LP, 7", CD...). PROTECT: deleting a format must go through
    # /categories/<id>/delete/, which moves its records first (CASCADE deleted them).
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name='records', blank=True, null=True)
    # The same release in another condition: each copy is a full record (own
    # price, stock, owners), grouped under the first one. The catalog shows a
    # group as one card. Groups are one level deep (see services/copies.py).
    variant_of = models.ForeignKey('self', on_delete=models.SET_NULL, related_name='variants', blank=True, null=True)
    # Since when the current stock is for sale: set on creation, restarted when a
    # sold-out record is restocked. Time to sell and "Sin vender" count from here.
    listed_at = models.DateTimeField(default=timezone.now)
    # EAN/UPC digits (services.barcodes.normalize_barcode); blank = none recorded.
    # Not unique: copies of a release in other conditions share it.
    barcode = models.CharField(max_length=14, blank=True, default='', db_index=True)

    class Meta:
        # Wipes an owner's whole inventory, so it's granted apart from delete_record.
        permissions = [('delete_owner_records', 'Eliminar todos los discos de un dueño')]

    def __str__(self):
        return f"{self.title} by {self.artist}"

    @property
    def effective_price(self):
        """Always-computed customer-facing price from price + discount.

        Falls back to the stored ``sell_price`` when price is missing, but
        otherwise recalculates so stale DB values (e.g. ``sell_price=0`` from
        a raw-SQL import) never leak into the cart / checkout.
        """
        price = Decimal(str(self.price)) if self.price is not None else Decimal('0')
        discount = Decimal(str(self.discount_porcentage or 0))
        return (price * (1 - discount / 100)).quantize(Decimal('0.01'))

    def save(self, *args, **kwargs):
        # Auto-calculate sell_price from price and discount_porcentage
        self.sell_price = self.effective_price

        if not self.slug:
            max_len = self._meta.get_field('slug').max_length
            base_slug = slugify(self.title)[:max_len].rstrip('-')
            unique_slug = base_slug
            counter = 1
            while Record.objects.filter(slug=unique_slug).exists():
                suffix = f"-{counter}"
                unique_slug = f"{base_slug[:max_len - len(suffix)]}{suffix}"
                counter += 1
            self.slug = unique_slug
        super().save(*args, **kwargs)


class RecordOwner(models.Model):
    """How many of a record's ``stock`` belong to one owner.

    A record with no rows is store stock. With rows, their quantities add up
    to ``Record.stock`` (services/inventory.py keeps both in step). Online
    sales take from the owner whose row is oldest first.
    """
    record = models.ForeignKey(Record, on_delete=models.CASCADE, related_name='owner_stock')
    # PROTECT: an owner who still has records listed can't vanish.
    owner = models.ForeignKey(Owner, on_delete=models.PROTECT, related_name='record_stock')
    quantity = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['record', 'owner'], name='unique_record_owner')]

    def __str__(self):
        return f"{self.quantity} x {self.record.title} de {self.owner.name}"
