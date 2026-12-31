from django import forms
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.models import User
from django.utils.html import format_html
from django.urls import reverse
from .models import (
    AccountSecurity, GoalignProfile, GoalignAccount, MemberProfile,
    ReferralReward, VipActivation,
)
from django.db import transaction
from apps.audit.export import export_as_csv_action
from apps.audit.services import ADMIN_VIP_CHANGE, kyc_action_name, record_admin_action
from .verification import (
    TOTP_ENROLMENT_MESSAGE, check_totp, get_security,
)


class ReadOnlyAdmin(admin.ModelAdmin):
    """View, search, filter and export only."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class GoalignAccountAdminForm(forms.ModelForm):
    # A reason is required whenever VIP level, KYC status or the
    # admin flag changes; it is written into the audit metadata.
    totp_code = forms.CharField(
        required=False,
        label='Authenticator code (required for VIP, KYC or admin change)',
        help_text='Admin two-factor authentication is mandatory '
                  'for these changes; there is no bypass.',
        widget=forms.TextInput(attrs={
            'inputmode': 'numeric', 'autocomplete': 'one-time-code',
            'maxlength': '6'}),
    )
    change_reason = forms.CharField(
        required=False,
        label='Reason for VIP, KYC or admin change',
        help_text='Required if you change VIP level, KYC status '
                  'or the admin flag. Saved in the audit log.',
        widget=forms.Textarea(attrs={'rows': 2}),
    )

    class Meta:
        model = GoalignAccount
        fields = '__all__'
        # The password hash is never rendered or editable in admin.
        exclude = ('password_hash',)

    def clean(self):
        cleaned = super().clean()
        if self.instance and self.instance.pk:
            old = GoalignAccount.objects.filter(
                id=self.instance.pk).first()
            if old is not None and (
                    old.vip_level != cleaned.get('vip_level')
                    or old.kyc_status != cleaned.get('kyc_status')
                    or old.is_admin != cleaned.get('is_admin')):
                if not (cleaned.get('change_reason') or '').strip():
                    self.add_error(
                        'change_reason',
                        'Enter a reason for this VIP, KYC or '
                        'admin change.')
                self._check_admin_totp(cleaned)
        return cleaned

    def _check_admin_totp(self, cleaned):
        # Mandatory TOTP for VIP/KYC/admin-flag edits, same rule as
        # every other admin money action. The acting admin is
        # resolved exactly like the superadmin queues: profile
        # link first, then email (gadwaytech -> admin account).
        request = getattr(self, '_request', None)
        admin_account = None
        if request is not None and request.user.is_authenticated:
            profile = (GoalignProfile.objects.select_related('account')
                       .filter(user=request.user).first())
            if profile and profile.account_id:
                admin_account = profile.account
            elif request.user.email:
                admin_account = GoalignAccount.objects.filter(
                    email__iexact=request.user.email).first()
        if admin_account is None:
            self.add_error(
                'totp_code',
                'Your admin account could not be resolved, so '
                'this change is blocked.')
            return
        sec = get_security(admin_account)
        if not (sec and sec.totp_enabled):
            self.add_error('totp_code', TOTP_ENROLMENT_MESSAGE)
            return
        code = (cleaned.get('totp_code') or '').strip()
        if not code:
            self.add_error(
                'totp_code',
                'Enter the 6-digit code from your authenticator '
                'app to make this change.')
            return
        with transaction.atomic():
            locked = (AccountSecurity.objects.select_for_update()
                      .get(account=admin_account))
            ok = check_totp(locked, code)
        if not ok:
            self.add_error('totp_code', 'Invalid authenticator code.')

class GoalignProfileInline(admin.StackedInline):
    model = GoalignProfile
    can_delete = False
    verbose_name_plural = 'Goaling Profile'

class CustomUserAdmin(BaseUserAdmin):
    inlines = [GoalignProfileInline]

admin.site.unregister(User)
admin.site.register(User, CustomUserAdmin)

@admin.register(GoalignProfile)
class GoalignProfileAdmin(admin.ModelAdmin):
    list_display = ('user', 'account')
    search_fields = ('user__username', 'user__email', 'account__email')
    readonly_fields = ('account',)

@admin.register(GoalignAccount)
class GoalignAccountAdmin(admin.ModelAdmin):
    form = GoalignAccountAdminForm
    list_display = ('id_formatted', 'email_cell', 'display_name', 'vip_badge', 'role_badge', 'kyc_status_badge', 'quick_actions', 'created_at')
    list_filter = ('vip_level', 'is_admin', 'kyc_status', 'created_at')
    search_fields = ('email', 'display_name', 'legacy_uid', 'web3_eth_address')
    readonly_fields = ('legacy_uid', 'web3_eth_address', 'created_at', 'updated_at')
    # Password hash excluded entirely; email is the login identity
    # and is read-only on existing accounts (see get_readonly_fields).
    exclude = ('password_hash',)

    def get_readonly_fields(self, request, obj=None):
        readonly = list(super().get_readonly_fields(request, obj))
        if obj is not None and 'email' not in readonly:
            readonly.append('email')
        return readonly
    # Explicit fields: password_hash must never leave in an export.
    actions = [export_as_csv_action(
        "Export Selected Accounts to CSV",
        fields=['id', 'email', 'display_name', 'vip_level',
                'is_admin', 'kyc_status', 'created_at',
                'updated_at'],
        filename_prefix="goaling_accounts")]

    def id_formatted(self, obj):
        return format_html('<span style="font-family: \'JetBrains Mono\', monospace; font-weight: 700; color: #0077B6;">#{}</span>', obj.id)
    id_formatted.short_description = "ID"

    def email_cell(self, obj):
        return format_html('<span style="font-weight: 600; color: var(--text-main);">{}</span>', obj.email)
    email_cell.short_description = "Email"

    def vip_badge(self, obj):
        return format_html('<span style="background: rgba(245, 158, 11, 0.15); color: #D97706; font-weight: 800; padding: 2px 8px; border-radius: 4px; font-size: 11px;">VIP {}</span>', obj.vip_level)
    vip_badge.short_description = "VIP Tier"

    def role_badge(self, obj):
        if obj.is_admin:
            return format_html('<span style="background: var(--badge-bg); color: var(--badge-text); font-weight: 800; padding: 2px 7px; border-radius: 4px; font-size: 11px;">ADMIN</span>')
        return format_html('<span style="background: rgba(0, 119, 182, 0.1); color: #0077B6; font-weight: 600; padding: 2px 6px; border-radius: 4px; font-size: 11px;">TRADER</span>')
    role_badge.short_description = "Role"

    def kyc_status_badge(self, obj):
        colors = {
            'verified': '#10B981',
            'pending': '#F59E0B',
            'rejected': '#EF4444',
            'unverified': '#64748B'
        }
        color = colors.get(obj.kyc_status, '#64748B')
        return format_html('<span style="background-color: {}; color: white; padding: 2px 8px; border-radius: 9999px; font-size: 11px; font-weight: 700; text-transform: uppercase;">{}</span>', color, obj.kyc_status)
    kyc_status_badge.short_description = "KYC Status"

    def quick_actions(self, obj):
        if obj.kyc_status == 'pending':
            url = reverse('admin:kyc_queue')
            return format_html('<a href="{}" style="background: #0077B6; color: white; padding: 2px 8px; border-radius: 4px; font-size: 11px; text-decoration: none; font-weight: 600;">Review KYC</a>', url)
        return "-"
    quick_actions.short_description = "Review Action"


    def get_form(self, request, obj=None, **kwargs):
        form_class = super().get_form(request, obj, **kwargs)

        class RequestBoundForm(form_class):
            def __init__(self, *args, **inner_kwargs):
                super().__init__(*args, **inner_kwargs)
                self._request = request

        return RequestBoundForm

    def save_model(self, request, obj, form, change):
        # Audit VIP/KYC/admin-flag edits made through the change form,
        # same actions as the React admin API.
        old = None
        reason = ''
        if form is not None and hasattr(form, 'cleaned_data'):
            reason = (form.cleaned_data.get('change_reason')
                      or '').strip()
        if change:
            old = GoalignAccount.objects.filter(id=obj.id).first()
        with transaction.atomic():
            super().save_model(request, obj, form, change)
            if old is None:
                return
            if old.vip_level != obj.vip_level:
                record_admin_action(
                    request, ADMIN_VIP_CHANGE, 'GoalignAccount', str(obj.id),
                    target_account=obj,
                    metadata={
                        'source': 'django_admin_change_form',
                        'reason': reason,
                        'before': {'vip_level': old.vip_level},
                        'after': {'vip_level': obj.vip_level},
                    },
                )
            if old.kyc_status != obj.kyc_status:
                record_admin_action(
                    request, kyc_action_name(obj.kyc_status),
                    'GoalignAccount', str(obj.id), target_account=obj,
                    metadata={
                        'source': 'django_admin_change_form',
                        'reason': reason,
                        'before': {'kyc_status': old.kyc_status},
                        'after': {'kyc_status': obj.kyc_status},
                    },
                )
            if old.is_admin != obj.is_admin:
                record_admin_action(
                    request,
                    'ADMIN_GRANTED' if obj.is_admin else 'ADMIN_REVOKED',
                    'GoalignAccount', str(obj.id), target_account=obj,
                    metadata={
                        'source': 'django_admin_change_form',
                        'reason': reason,
                        'before': {'is_admin': old.is_admin},
                        'after': {'is_admin': obj.is_admin},
                    },
                )


@admin.register(MemberProfile)
class MemberProfileAdmin(ReadOnlyAdmin):
    # Referral and paid-VIP state only. The safe password hash and
    # lockout internals are excluded and never rendered.
    list_display = (
        'account_email', 'referral_code', 'referred_by_email',
        'vip_source', 'vip_expires_at', 'created_at',
    )
    list_filter = ('vip_source', 'created_at')
    search_fields = (
        'account__email', 'referral_code', 'referred_by__email')
    readonly_fields = (
        'id', 'account', 'referral_code', 'referred_by',
        'vip_source', 'vip_expires_at', 'created_at', 'updated_at',
    )
    exclude = (
        'safe_password_hash', 'safe_failed_attempts',
        'safe_locked_until',
    )
    actions = [export_as_csv_action(
        'Export Selected Member Profiles to CSV',
        fields=['id', 'account', 'referral_code', 'referred_by',
                'vip_source', 'vip_expires_at', 'created_at'],
        filename_prefix='goaling_member_profiles')]

    def account_email(self, obj):
        return obj.account.email if obj.account_id else '-'
    account_email.short_description = 'Account'

    def referred_by_email(self, obj):
        return obj.referred_by.email if obj.referred_by_id else '-'
    referred_by_email.short_description = 'Referred by'


@admin.register(VipActivation)
class VipActivationAdmin(ReadOnlyAdmin):
    list_display = (
        'activated_at', 'account_email', 'level', 'price_usdt',
        'validity_days', 'expires_at', 'status',
    )
    list_filter = ('status', 'level', 'activated_at')
    search_fields = ('account__email', 'ledger_reference')
    # Idempotency key is an internal retry guard, not shown.
    readonly_fields = (
        'id', 'account', 'level', 'price_usdt',
        'daily_transfer_limit', 'monthly_transfer_limit',
        'validity_days', 'status', 'ledger_reference',
        'activated_at', 'expires_at',
    )
    exclude = ('idempotency_key',)
    actions = [export_as_csv_action(
        'Export Selected VIP Activations to CSV',
        fields=['id', 'account', 'level', 'price_usdt',
                'validity_days', 'status', 'activated_at',
                'expires_at'],
        filename_prefix='goaling_vip_activations')]

    def account_email(self, obj):
        return obj.account.email if obj.account_id else '-'
    account_email.short_description = 'Account'


@admin.register(ReferralReward)
class ReferralRewardAdmin(ReadOnlyAdmin):
    # Money record: view/export only. Reversal runs through the
    # reverse_referral_reward management command on package refund.
    list_display = (
        'created_at', 'referrer_email', 'referred_email',
        'amount_usdt', 'status',
    )
    list_filter = ('status', 'created_at')
    search_fields = (
        'referrer__email', 'referred__email', 'ledger_reference')
    readonly_fields = (
        'id', 'activation', 'referrer', 'referred', 'amount_usdt',
        'status', 'ledger_reference', 'reversal_reference',
        'reversal_reason', 'created_at', 'reversed_at',
    )
    actions = [export_as_csv_action(
        'Export Selected Referral Rewards to CSV',
        fields=['id', 'referrer', 'referred', 'amount_usdt',
                'status', 'created_at', 'reversed_at'],
        filename_prefix='goaling_referral_rewards')]

    def referrer_email(self, obj):
        return obj.referrer.email if obj.referrer_id else '-'
    referrer_email.short_description = 'Referrer'

    def referred_email(self, obj):
        return obj.referred.email if obj.referred_id else '-'
    referred_email.short_description = 'Referred'


@admin.register(AccountSecurity)
class AccountSecurityAdmin(ReadOnlyAdmin):
    # Verification flags only. OTP hashes, TOTP secrets, attempt
    # counters and lockout state are excluded and never rendered.
    list_display = (
        'account_email', 'email_verified', 'email_verified_at',
        'totp_enabled', 'totp_enabled_at', 'updated_at',
    )
    list_filter = ('email_verified', 'totp_enabled')
    search_fields = ('account__email',)
    readonly_fields = (
        'id', 'account', 'email_verified', 'email_verified_at',
        'totp_enabled', 'totp_enabled_at', 'updated_at',
    )
    exclude = (
        'email_verify_otp_hash', 'email_verify_otp_expires_at',
        'email_verify_otp_attempts', 'email_verify_otp_last_sent_at',
        'password_reset_otp_hash', 'password_reset_otp_expires_at',
        'password_reset_otp_attempts',
        'password_reset_otp_last_sent_at',
        'totp_secret', 'totp_pending_secret',
        'totp_failed_attempts', 'totp_locked_until',
    )

    def account_email(self, obj):
        return obj.account.email if obj.account_id else '-'
    account_email.short_description = 'Account'
