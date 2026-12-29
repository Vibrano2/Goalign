"""Superadmin (Django admin) registrations for payments models.

Read-only by design: deposit approval/rejection happens in the
deposits queue view (config.admin_site), which calls the same
audited services as the React admin API. Deposit addresses are
view-only here; changing a shared address redirects future
deposits and stays in the React admin flow with its confirm and
step-up checks. No private key material exists in these tables.
"""
from django.contrib import admin
from django.urls import reverse
from django.utils.html import format_html

from apps.audit.export import export_as_csv_action

from .models import (
    DepositAddressConfig, DepositAddressPool, ManualDeposit,
    UserDepositAddress,
)


class ReadOnlyAdmin(admin.ModelAdmin):
    """View, search, filter and export only."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


def _amount(value):
    if value is None:
        return '-'
    return format_html(
        '<span style="font-family: \'JetBrains Mono\', monospace; '
        'font-size: 12px; font-weight: 600;">{:.8f}</span>', value)


@admin.register(ManualDeposit)
class ManualDepositAdmin(ReadOnlyAdmin):
    list_display = (
        'created_at', 'account_email', 'asset', 'network',
        'claimed_amount', 'credited_amount', 'status_badge',
        'verification_status', 'review_action',
    )
    list_filter = (
        'status', 'verification_status', 'asset', 'network',
        'channel', 'credited', 'created_at',
    )
    search_fields = (
        'account__email', 'proof_note', 'tx_reference',
        'destination_address', 'id',
    )
    readonly_fields = (
        'id', 'account', 'asset', 'network', 'amount',
        'verified_amount', 'onchain_amount', 'output_index',
        'output_indexes', 'confirmations', 'verification_status',
        'verification_reason', 'verified_at', 'last_checked_at',
        'tx_reference', 'tx_reference_normalized', 'channel',
        'destination_address', 'destination_tag', 'proof_note',
        'status', 'admin_note', 'reviewed_by', 'reviewed_at',
        'credited', 'created_at', 'updated_at',
    )
    ordering = ('-created_at',)
    actions = [export_as_csv_action(
        'Export Selected Deposits to CSV',
        fields=['id', 'account', 'asset', 'network', 'amount',
                'verified_amount', 'status',
                'verification_status', 'tx_reference',
                'destination_address', 'proof_note', 'credited',
                'reviewed_by', 'reviewed_at', 'created_at'],
        filename_prefix='goaling_deposits')]

    def account_email(self, obj):
        return obj.account.email if obj.account_id else '-'
    account_email.short_description = 'Account'

    def claimed_amount(self, obj):
        return _amount(obj.amount)
    claimed_amount.short_description = 'Claimed amount'

    def credited_amount(self, obj):
        return _amount(obj.verified_amount)
    credited_amount.short_description = 'Credited amount'

    def status_badge(self, obj):
        colors = {
            'approved': '#10B981',
            'pending': '#F59E0B',
            'rejected': '#EF4444',
        }
        color = colors.get(obj.status, '#64748B')
        return format_html(
            '<span style="background: {}; color: white; '
            'padding: 2px 8px; border-radius: 9999px; '
            'font-size: 11px; font-weight: 700;">{}</span>',
            color, obj.status.upper())
    status_badge.short_description = 'Status'

    def review_action(self, obj):
        if obj.status == 'pending':
            url = reverse('admin:deposits_queue')
            return format_html(
                '<a href="{}" style="background: #F59E0B; '
                'color: #0F172A; padding: 2px 8px; '
                'border-radius: 4px; font-weight: 700; '
                'font-size: 11px; text-decoration: none;">'
                'Review in Queue</a>', url)
        return '-'
    review_action.short_description = 'Action'


@admin.register(DepositAddressConfig)
class DepositAddressConfigAdmin(ReadOnlyAdmin):
    list_display = (
        'asset', 'network', 'label', 'address', 'is_active',
        'updated_at',
    )
    list_filter = ('asset', 'network', 'is_active')
    search_fields = ('asset', 'network', 'address', 'label')
    readonly_fields = (
        'id', 'asset', 'network', 'label', 'address', 'note',
        'is_active', 'updated_at',
    )


@admin.register(UserDepositAddress)
class UserDepositAddressAdmin(ReadOnlyAdmin):
    list_display = (
        'account_email', 'asset', 'network', 'address', 'source',
        'is_active', 'created_at',
    )
    list_filter = ('asset', 'network', 'source', 'is_active')
    search_fields = ('account__email', 'address', 'asset', 'network')
    # derivation_index/path are watch-only metadata, not secrets,
    # but there is no operational need to surface them here.
    readonly_fields = (
        'id', 'account', 'asset', 'network', 'address',
        'destination_tag', 'source', 'is_active', 'created_at',
        'updated_at',
    )
    exclude = ('derivation_index', 'derivation_path')

    def account_email(self, obj):
        return obj.account.email if obj.account_id else '-'
    account_email.short_description = 'Account'


@admin.register(DepositAddressPool)
class DepositAddressPoolAdmin(ReadOnlyAdmin):
    list_display = (
        'asset', 'network', 'address', 'assigned_email',
        'is_active', 'created_at',
    )
    list_filter = ('asset', 'network', 'is_active')
    search_fields = (
        'asset', 'network', 'address', 'assigned_account__email')
    readonly_fields = (
        'id', 'asset', 'network', 'address', 'destination_tag',
        'assigned_account', 'is_active', 'created_at', 'updated_at',
    )

    def assigned_email(self, obj):
        if obj.assigned_account_id:
            return obj.assigned_account.email
        return 'Unassigned'
    assigned_email.short_description = 'Assigned account'
