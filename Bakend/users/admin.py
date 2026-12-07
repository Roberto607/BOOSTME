# accounts/admin.py
from mimetypes import guess_type

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.http import FileResponse, Http404
from django.urls import path, reverse
from django.utils.html import format_html
from .models import AdminNotification, PlanPaymentInvoice, User

@admin.register(User)
class UserAdmin(BaseUserAdmin):
    # campos que se mostrarán en la lista
    list_display = ('username', 'email', 'first_name', 'is_staff', 'is_active', 'is_email_verified', 'is_wallet_verified', 'paid_plan_access_exempt', 'wallet_address', 'balance', 'level')
    list_filter = ('is_staff', 'is_active', 'is_email_verified', 'is_wallet_verified', 'paid_plan_access_exempt', 'level')
    search_fields = ('email', 'username', 'first_name', 'last_name', 'wallet_address')
    ordering = ('-date_joined',)

    # Campos que solo se leen (no editable)
    readonly_fields = ('join_date', 'date_joined', 'last_login', 'boost_balance', 'purchased_boost', 'earned_boost')

    # organización de los campos en el formulario del admin
    fieldsets = (
        (None, {'fields': ('email', 'username', 'password')}),
        ('Información personal', {'fields': ('first_name', 'last_name', 'bio', 'photo')}),
        ('Ubicación', {'fields': ('country', 'city', 'phone')}),
        ('Wallet', {'fields': ('wallet_address', 'wallet_nonce', 'wallet_nonce_created_at', 'is_wallet_verified')}),
        ('Información financiera', {'fields': ('balance', 'boost_balance', 'purchased_boost', 'earned_boost', 'current_week_withdrawn', 'weekly_limit', 'has_financial_activation')}),
        ('Plan y nivel', {'fields': ('level', 'plan_name', 'plan_expiry_date', 'paid_plan_access_exempt')}),
        ('Verificación', {'fields': ('is_email_verified', 'join_date')}),
        ('Permisos', {'fields': ('is_active', 'is_staff', 'is_superuser', 'groups', 'user_permissions')}),
        ('Fechas importantes', {'fields': ('last_login', 'date_joined')}),
    )

    add_fieldsets = (
        (None, {
            'classes': ('wide',),
            'fields': ('email', 'username', 'password1', 'password2', 'is_staff', 'is_active')}
        ),
    )

    filter_horizontal = ('groups', 'user_permissions',)


@admin.register(AdminNotification)
class AdminNotificationAdmin(admin.ModelAdmin):
    list_display = ('title', 'event_type', 'user', 'created_at', 'is_read')
    list_filter = ('event_type', 'is_read', 'created_at')
    search_fields = ('title', 'message', 'user__username', 'user__email')
    readonly_fields = ('event_type', 'title', 'message', 'user', 'created_at', 'dedupe_key')
    ordering = ('-created_at',)
    actions = ('mark_as_read', 'mark_as_unread')

    @admin.action(description='Marcar notificaciones seleccionadas como leídas')
    def mark_as_read(self, request, queryset):
        queryset.update(is_read=True)

    @admin.action(description='Marcar notificaciones seleccionadas como no leídas')
    def mark_as_unread(self, request, queryset):
        queryset.update(is_read=False)

    def has_add_permission(self, request):
        return False


@admin.register(PlanPaymentInvoice)
class PlanPaymentInvoiceAdmin(admin.ModelAdmin):
    list_display = (
        'user',
        'plan_name',
        'usdt_amount',
        'status',
        'tx_hash',
        'receipt_link',
        'created_at',
    )
    list_filter = ('status', 'plan_name', 'created_at')
    search_fields = ('user__username', 'user__email', 'payer_address', 'tx_hash')
    readonly_fields = (
        'user',
        'plan_name',
        'usdt_amount',
        'payer_address',
        'recipient_address',
        'start_block',
        'last_scanned_block',
        'submitted_tx_hash',
        'tx_hash',
        'status',
        'created_at',
        'confirmed_at',
        'receipt_link',
    )
    ordering = ('-created_at',)

    def get_urls(self):
        custom_urls = [
            path(
                '<uuid:object_id>/receipt/',
                self.admin_site.admin_view(self.view_receipt),
                name='users_planpaymentinvoice_receipt',
            ),
        ]
        return custom_urls + super().get_urls()

    def receipt_link(self, obj):
        if not obj.payment_screenshot:
            return 'Sin captura'
        return format_html(
            '<a href="{}" target="_blank" rel="noopener">Ver captura</a>',
            reverse('admin:users_planpaymentinvoice_receipt', args=[obj.pk]),
        )
    receipt_link.short_description = 'Comprobante'

    def view_receipt(self, request, object_id):
        invoice = self.get_object(request, object_id)
        if (
            not invoice
            or not self.has_view_permission(request, invoice)
            or not invoice.payment_screenshot
        ):
            raise Http404

        return FileResponse(
            invoice.payment_screenshot.open('rb'),
            content_type=guess_type(invoice.payment_screenshot.name)[0] or 'application/octet-stream',
        )

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
