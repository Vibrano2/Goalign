import os
import csv
import json
from datetime import timedelta, datetime, date
from decimal import Decimal

from django.contrib import admin
from django.urls import path
from django.utils import timezone
from django.shortcuts import render, redirect, get_object_or_404
from django.http import JsonResponse, HttpResponse, HttpResponseForbidden, HttpResponseRedirect, HttpResponseNotAllowed
from django.contrib import messages
from django.db.models import Sum, Count, F, Q
from django.db import transaction
from django.views.decorators.http import require_POST
from django.utils.http import url_has_allowed_host_and_scheme

from apps.authentication.models import (
    AccountSecurity, GoalignAccount, GoalignProfile, VipActivation,
)
from apps.authentication.verification import (
    TOTP_ENROLMENT_MESSAGE, check_totp, get_security,
)
from apps.payments.manual_deposits import (
    approve_manual_deposit, reject_manual_deposit,
)
from apps.payments.models import ManualDeposit
from apps.trading.models import Order, Trade, Position, KYCApplication, P2PAd, P2POrder
from apps.wallets.models import WithdrawalRequest, Balance
from apps.ledger.models import LedgerTransaction, LedgerEntry
from apps.audit.models import AuditLog
from apps.audit.services import (
    kyc_action_name, record_admin_action, withdrawal_action_name,
)
from apps.ledger.services import (
    InsufficientFunds, consume_locked_funds, post_ledger_transaction,
    unlock_funds,
)
from apps.wallets.services import complete_withdrawal, reject_withdrawal
from apps.audit.export import sanitize_csv_cell



class _SanitizingCsvWriter:
    """csv.writer wrapper that neutralizes formula injection in
    every cell (user-controlled emails, addresses, metadata)."""

    def __init__(self, fileobj):
        self._writer = csv.writer(fileobj)

    def writerow(self, row):
        return self._writer.writerow(
            [sanitize_csv_cell(cell) for cell in row])


class GoalingSuperAdminSite(admin.AdminSite):
    site_header = "Goaling Super Admin"
    site_title = "Goaling Super Admin"
    index_title = "Super Admin Dashboard"
    index_template = "admin/index.html"


    def _is_goaling_admin(self, request):
        """Sensitive back-office actions require an explicit Goaling
        admin grant (ADMIN/SUPERADMIN group or account is_admin), not
        merely Django staff access."""
        user = request.user
        if not user.is_authenticated:
            return False
        if user.groups.filter(name__in=['ADMIN', 'SUPERADMIN']).exists():
            return True
        profile = (
            GoalignProfile.objects.select_related('account')
            .filter(user=user)
            .first()
        )
        if profile and profile.account_id:
            return bool(profile.account.is_admin)
        if user.email:
            return GoalignAccount.objects.filter(
                email=user.email, is_admin=True
            ).exists()
        return False

    def _forbid_non_goaling_admin(self, request):
        # Staff (is_staff) alone must not see KYC/withdrawal/P2P/
        # compliance/analytics data (audit M7); same grant as the
        # action APIs: ADMIN/SUPERADMIN group or account is_admin.
        if not self._is_goaling_admin(request):
            return HttpResponseForbidden('Goaling admin access required.')
        return None

    def _safe_next(self, request, default):
        """Validate the post-action ``next`` redirect target.

        Only same-host URLs are honoured; anything else (absolute
        off-site, protocol-relative, javascript:) falls back to the
        queue default instead of becoming an open redirect.
        """
        next_url = request.POST.get('next') or default
        if url_has_allowed_host_and_scheme(
                next_url, allowed_hosts={request.get_host()},
                require_https=request.is_secure()):
            return next_url
        return default

    def _step_up_error(self, request, action_label):
        """Mandatory TOTP step-up for Django-admin money actions.

        Returns an error message, or None to proceed. Fails closed
        when the admin's Goaling account cannot be resolved, blocks
        an admin who has not enrolled an authenticator outright
        (no password-only money actions, no bypass), and requires
        a fresh valid code from an enrolled admin.
        """
        admin_account = self._admin_account_for(request)
        if admin_account is None:
            return (
                'Your admin account could not be resolved, so this '
                'action is blocked. Sign in with the Goaling admin '
                'account and try again.')
        sec = get_security(admin_account)
        if not (sec and sec.totp_enabled):
            return TOTP_ENROLMENT_MESSAGE
        if sec and sec.totp_enabled:
            code = (request.POST.get('totp_code') or '').strip()
            if not code:
                return (
                    'Enter the 6-digit code from your authenticator '
                    f'app to {action_label}.')
            with transaction.atomic():
                locked = (AccountSecurity.objects
                          .select_for_update()
                          .get(account=admin_account))
                ok = check_totp(locked, code)
            if not ok:
                return 'Invalid authenticator code.'
        return None

    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path('kyc-queue/', self.admin_view(self.kyc_queue_view), name='kyc_queue'),
            path('withdrawals-queue/', self.admin_view(self.withdrawals_queue_view), name='withdrawals_queue'),
            path('deposits-queue/', self.admin_view(self.deposits_queue_view), name='deposits_queue'),
            path('p2p-disputes/', self.admin_view(self.p2p_disputes_view), name='p2p_disputes'),
            path('compliance-reports/', self.admin_view(self.compliance_reports_view), name='compliance_reports'),
            path('compliance-reports/download/<str:report_type>/', self.admin_view(self.compliance_download_view), name='compliance_download'),
            path('investigate/<str:reference_id>/', self.admin_view(self.audit_investigate_view), name='audit_investigate'),
            path('api/kyc-action/', self.admin_view(self.kyc_action_api), name='api_kyc_action'),
            path('api/withdrawal-action/', self.admin_view(self.withdrawal_action_api), name='api_withdrawal_action'),
            path('api/deposit-action/', self.admin_view(self.deposit_action_api), name='api_deposit_action'),
            path('api/p2p-dispute-action/', self.admin_view(self.p2p_dispute_action_api), name='api_p2p_dispute_action'),
            path('api/user-status-action/', self.admin_view(self.user_status_action_api), name='api_user_status_action'),
            path('api/heartbeat/', self.admin_view(self.heartbeat_api), name='api_heartbeat'),
            path('api/analytics-data/', self.admin_view(self.analytics_data_api), name='api_analytics_data'),
        ]
        return custom_urls + urls

    def get_app_list(self, request, app_label=None):
        app_list = super().get_app_list(request, app_label=app_label)
        if app_label:
            return app_list

        category_mapping = {
            'AuditLog': 'AUDIT',
            'GoalignAccount': 'AUTHENTICATION',
            'GoalignProfile': 'AUTHENTICATION',
            'User': 'AUTHENTICATION',
            'Group': 'AUTHENTICATION',
            'IdempotencyKey': 'LEDGER',
            'LedgerEntry': 'LEDGER',
            'LedgerTransaction': 'LEDGER',
            'CopyAllocation': 'TRADING & MARKETS',
            'KYCApplication': 'TRADING & MARKETS',
            'OptionPosition': 'TRADING & MARKETS',
            'Order': 'TRADING & MARKETS',
            'P2PAd': 'TRADING & MARKETS',
            'P2POrder': 'TRADING & MARKETS',
            'Position': 'TRADING & MARKETS',
            'Stake': 'TRADING & MARKETS',
            'Trade': 'TRADING & MARKETS',
            'Balance': 'WALLETS',
            'WithdrawalRequest': 'WALLETS',
            'ManualDeposit': 'WALLETS',
            'DepositAddressConfig': 'WALLETS',
            'UserDepositAddress': 'WALLETS',
            'DepositAddressPool': 'WALLETS',
            'MemberProfile': 'AUTHENTICATION',
            'VipActivation': 'AUTHENTICATION',
            'AccountSecurity': 'AUTHENTICATION',
        }

        grouped = {
            'AUDIT': {'name': 'Audit and Compliance', 'app_label': 'audit', 'app_url': '', 'has_module_perms': True, 'models': [], 'icon': 'shield-alert'},
            'AUTHENTICATION': {'name': 'Accounts and Access', 'app_label': 'authentication', 'app_url': '', 'has_module_perms': True, 'models': [], 'icon': 'users'},
            'LEDGER': {'name': 'Ledger', 'app_label': 'ledger', 'app_url': '', 'has_module_perms': True, 'models': [], 'icon': 'book-open'},
            'TRADING & MARKETS': {'name': 'Trading and Markets', 'app_label': 'trading', 'app_url': '', 'has_module_perms': True, 'models': [], 'icon': 'trending-up'},
            'WALLETS': {'name': 'Wallets and Money', 'app_label': 'wallets', 'app_url': '', 'has_module_perms': True, 'models': [], 'icon': 'wallet'},
        }

        display_names = {
            'GoalignAccount': 'Goaling Accounts',
            'GoalignProfile': 'Goaling Profiles',
            'AccountSecurity': 'Account Security',
            'MemberProfile': 'Member Profiles',
            'VipActivation': 'VIP Activations',
            'KYCApplication': 'KYC Applications',
            'P2PAd': 'P2P Ads',
            'P2POrder': 'P2P Orders',
            'ManualDeposit': 'Deposits',
            'DepositAddressConfig': 'Deposit Addresses',
            'UserDepositAddress': 'User Deposit Addresses',
            'DepositAddressPool': 'Address Pool',
            'WithdrawalRequest': 'Withdrawal Requests',
            'AuditLog': 'Audit Logs',
            'LedgerEntry': 'Ledger Entries',
            'LedgerTransaction': 'Ledger Transactions',
            'IdempotencyKey': 'Idempotency Keys',
        }
        for app in app_list:
            for model in app.get('models', []):
                obj_name = model.get('object_name')
                if obj_name in display_names:
                    model['name'] = display_names[obj_name]
                target_cat = category_mapping.get(obj_name, 'TRADING & MARKETS')
                if target_cat in grouped:
                    # Avoid duplicates
                    if not any(m.get('object_name') == obj_name for m in grouped[target_cat]['models']):
                        grouped[target_cat]['models'].append(model)

        for cat in grouped.values():
            cat['models'].sort(key=lambda x: x['name'])

        return [cat for cat in grouped.values() if cat['models']]

    def each_context(self, request):
        context = super().each_context(request)
        # Dashboard metrics are financial data: Goaling admins only.
        # Plain staff sessions get an empty metrics dict on every
        # admin page (audit: staff-only dashboard gate).
        if not self._is_goaling_admin(request):
            context['metrics'] = {}
            return context
        try:
            context['metrics'] = self.get_dashboard_metrics()
        except Exception:
            context['metrics'] = {}
        return context

    def get_dashboard_metrics(self):
        now = timezone.now()
        days_30 = now - timedelta(days=30)
        days_1 = now - timedelta(days=1)

        # 1. Registered Users
        total_users = GoalignAccount.objects.count()
        users_30d = GoalignAccount.objects.filter(created_at__gte=days_30).count()

        # 2. Active Traders (Users who placed an order or opened a position in last 30d)
        # Real count only. No fallback: zero traders shows as 0.
        active_traders = Order.objects.filter(created_at__gte=days_30).values('user_id').distinct().count()

        # 3. Total Trading Volume
        vol_agg = Trade.objects.aggregate(v=Sum(F('amount') * F('price')))['v']
        total_volume = Decimal(str(vol_agg)) if vol_agg is not None else Decimal('0.00')

        vol_24h_agg = Trade.objects.filter(created_at__gte=days_1).aggregate(v=Sum(F('amount') * F('price')))['v']
        vol_24h = Decimal(str(vol_24h_agg)) if vol_24h_agg is not None else Decimal('0.00')

        # 4. Deposits vs Withdrawals, split by asset. Amounts in
        # different coins are never summed into one dollar figure.
        def _by_asset(qs, amount_field):
            rows = (qs.values('asset')
                    .annotate(total=Sum(amount_field))
                    .order_by('asset'))
            return [
                {'asset': row['asset'],
                 'amount': f"{(row['total'] or Decimal('0')):,.2f}"}
                for row in rows
            ]

        deposits_by_asset = _by_asset(
            ManualDeposit.objects.filter(
                status='approved', credited=True),
            'verified_amount')
        withdrawals_by_asset = _by_asset(
            WithdrawalRequest.objects.filter(status='completed'),
            'amount')
        pending_deposits_qs = ManualDeposit.objects.filter(
            status='pending')
        pending_deposits_count = pending_deposits_qs.count()
        pending_deposits_by_asset = _by_asset(
            pending_deposits_qs, 'amount')

        # 5. Pending Withdrawal Requests
        pending_wds_qs = WithdrawalRequest.objects.filter(status='pending')
        pending_wds_count = pending_wds_qs.count()
        pending_wds_by_asset = _by_asset(pending_wds_qs, 'amount')

        # 6. Pending KYC Applications
        pending_kyc_count = GoalignAccount.objects.filter(kyc_status='pending').count()
        total_kyc_submissions = KYCApplication.objects.count()

        # 7. Platform Revenue: trade fees plus paid VIP packages.
        # Every activation was debited in full, including ones
        # later superseded or expired, so all of them count.
        rev_agg = Trade.objects.aggregate(fees=Sum('fee'))['fees']
        trade_fees = Decimal(str(rev_agg)) if rev_agg is not None else Decimal('0.00')
        vip_agg = VipActivation.objects.aggregate(
            total=Sum('price_usdt'))['total']
        vip_revenue = Decimal(str(vip_agg)) if vip_agg is not None else Decimal('0.00')
        platform_revenue = trade_fees + vip_revenue

        # 8. Open Orders and Active Positions
        open_orders = Order.objects.filter(status='open').count()
        active_positions = Position.objects.filter(status='open').count()

        # 9. P2P Disputes Queue
        disputed_p2p_count = P2POrder.objects.filter(status='disputed').count()

        return {
            'total_users': total_users,
            'users_30d': users_30d,
            'active_traders': active_traders,
            'total_volume': f"{total_volume:,.2f}",
            'vol_24h': f"{vol_24h:,.2f}",
            'deposits_by_asset': deposits_by_asset,
            'withdrawals_by_asset': withdrawals_by_asset,
            'pending_deposits_count': pending_deposits_count,
            'pending_deposits_by_asset': pending_deposits_by_asset,
            'pending_wds_count': pending_wds_count,
            'pending_wds_by_asset': pending_wds_by_asset,
            'pending_kyc_count': pending_kyc_count,
            'total_kyc_submissions': total_kyc_submissions,
            'disputed_p2p_count': disputed_p2p_count,
            'platform_revenue': f"{platform_revenue:,.2f}",
            'trade_fees': f"{trade_fees:,.2f}",
            'vip_revenue': f"{vip_revenue:,.2f}",
            'open_orders': open_orders,
            'active_positions': active_positions,
            'total_risk_exposure': open_orders + active_positions,
        }

    def get_analytics_charts_data(self, range_key='7d'):
        now = timezone.now()
        labels = []
        volume_data = []
        revenue_data = []
        user_growth_data = []
        deposit_data = []
        withdrawal_data = []

        all_accounts = list(GoalignAccount.objects.order_by('created_at').values('created_at'))

        buckets = []
        range_key = (range_key or '7d').lower()

        if range_key == '24h':
            # 6 buckets of 4 hours
            for i in range(5, -1, -1):
                b_start = now - timedelta(hours=(i + 1) * 4)
                b_end = now - timedelta(hours=i * 4)
                b_label = b_end.strftime('%I:%M %p')
                buckets.append((b_start, b_end, b_label))
        elif range_key == '30d':
            # 10 buckets of 3 days
            for i in range(9, -1, -1):
                b_start = (now - timedelta(days=(i + 1) * 3)).replace(hour=0, minute=0, second=0, microsecond=0)
                b_end = (now - timedelta(days=i * 3)).replace(hour=0, minute=0, second=0, microsecond=0)
                b_label = b_start.strftime('%b %d')
                buckets.append((b_start, b_end, b_label))
        elif range_key == 'ytd':
            # Monthly buckets for current year
            current_year = now.year
            current_month = now.month
            for m in range(1, current_month + 1):
                b_start = timezone.make_aware(datetime(current_year, m, 1, 0, 0, 0))
                if m == 12:
                    b_end = timezone.make_aware(datetime(current_year + 1, 1, 1, 0, 0, 0))
                else:
                    b_end = timezone.make_aware(datetime(current_year, m + 1, 1, 0, 0, 0))
                b_label = b_start.strftime('%b')
                buckets.append((b_start, b_end, b_label))
        else:
            # Default: 7 days
            range_key = '7d'
            for i in range(6, -1, -1):
                b_start = (now - timedelta(days=i)).replace(hour=0, minute=0, second=0, microsecond=0)
                b_end = b_start + timedelta(days=1)
                b_label = b_start.strftime('%b %d')
                buckets.append((b_start, b_end, b_label))

        for b_start, b_end, b_label in buckets:
            labels.append(b_label)

            # Daily / Bucket Volume
            v = Trade.objects.filter(created_at__gte=b_start, created_at__lt=b_end).aggregate(
                vol=Sum(F('amount') * F('price'))
            )['vol'] or Decimal('0.00')
            volume_data.append(float(v))

            # Daily / Bucket Revenue
            r = Trade.objects.filter(created_at__gte=b_start, created_at__lt=b_end).aggregate(
                fee=Sum('fee')
            )['fee'] or Decimal('0.00')
            vip_r = VipActivation.objects.filter(
                activated_at__gte=b_start,
                activated_at__lt=b_end).aggregate(
                total=Sum('price_usdt'))['total'] or Decimal('0.00')
            revenue_data.append(float(r + vip_r))

            # Daily / Bucket Deposits
            d = LedgerEntry.objects.filter(
                account_type='system_deposits', direction='debit',
                created_at__gte=b_start, created_at__lt=b_end
            ).aggregate(s=Sum('amount'))['s'] or Decimal('0.00')
            deposit_data.append(float(d))

            # Daily / Bucket Withdrawals
            w = WithdrawalRequest.objects.filter(
                status='completed',
                created_at__gte=b_start, created_at__lt=b_end
            ).aggregate(s=Sum('amount'))['s'] or Decimal('0.00')
            withdrawal_data.append(float(w))

            # Cumulative Users
            u_count = sum(1 for a in all_accounts if a['created_at'] and a['created_at'] <= b_end)
            user_growth_data.append(u_count)

        # KYC distribution
        kyc_verified = GoalignAccount.objects.filter(kyc_status='verified').count()
        kyc_pending = GoalignAccount.objects.filter(kyc_status='pending').count()
        kyc_unverified = GoalignAccount.objects.filter(Q(kyc_status='unverified') | Q(kyc_status='rejected')).count()

        return {
            'range': range_key,
            'labels': labels,
            'volume_data': volume_data,
            'revenue_data': revenue_data,
            'user_growth_data': user_growth_data,
            'deposit_data': deposit_data,
            'withdrawal_data': withdrawal_data,
            'kyc_distribution': {
                'verified': kyc_verified,
                'pending': kyc_pending,
                'unverified': kyc_unverified
            }
        }

    def index(self, request, extra_context=None):
        denied = self._forbid_non_goaling_admin(request)
        if denied:
            return denied
        extra_context = extra_context or {}
        
        # 1. Financial & Operational KPIs
        metrics = self.get_dashboard_metrics()
        extra_context['metrics'] = metrics

        # 2. Charts Data (JSON serialized for Chart.js)
        charts_data = self.get_analytics_charts_data()
        extra_context['charts_data_json'] = json.dumps(charts_data)

        # 3. Operational Queues for Quick Actions
        extra_context['pending_kyc_list'] = KYCApplication.objects.select_related('user').filter(
            user__kyc_status='pending'
        ).order_by('-created_at')[:8]

        extra_context['pending_withdrawals_list'] = WithdrawalRequest.objects.filter(
            status='pending'
        ).order_by('-created_at')[:8]

        extra_context['pending_deposits_list'] = ManualDeposit.objects.select_related('account').filter(
            status='pending'
        ).order_by('-created_at')[:8]

        # 4. Recent Audit & Activity Stream
        extra_context['recent_audit_logs'] = AuditLog.objects.select_related('actor').order_by('-timestamp')[:8]
        extra_context['recent_ledger_txs'] = LedgerTransaction.objects.order_by('-created_at')[:8]

        # 5. Pending Notifications Summary
        def _asset_summary(rows):
            return ', '.join(
                f"{row['amount']} {row['asset']}" for row in rows)

        pending_alerts = []
        if metrics.get('pending_deposits_count', 0) > 0:
            pending_alerts.append({
                'level': 'warning',
                'title': f"{metrics['pending_deposits_count']} Pending Deposit{'s' if metrics['pending_deposits_count'] > 1 else ''}",
                'desc': f"Claimed {_asset_summary(metrics['pending_deposits_by_asset'])} awaiting validation.",
                'link': '/admin/deposits-queue/'
            })
        if metrics['pending_wds_count'] > 0:
            pending_alerts.append({
                'level': 'warning',
                'title': f"{metrics['pending_wds_count']} Pending Withdrawal{'s' if metrics['pending_wds_count'] > 1 else ''}",
                'desc': f"Total {_asset_summary(metrics['pending_wds_by_asset'])} requires review.",
                'link': '/admin/withdrawals-queue/'
            })
        if metrics['pending_kyc_count'] > 0:
            pending_alerts.append({
                'level': 'info',
                'title': f"{metrics['pending_kyc_count']} Pending KYC Application{'s' if metrics['pending_kyc_count'] > 1 else ''}",
                'desc': "Identity documents awaiting review.",
                'link': '/admin/kyc-queue/'
            })
        if metrics.get('disputed_p2p_count', 0) > 0:
            pending_alerts.append({
                'level': 'danger',
                'title': f"{metrics['disputed_p2p_count']} P2P Dispute{'s' if metrics['disputed_p2p_count'] > 1 else ''}",
                'desc': "Peer-to-peer orders flagged for review.",
                'link': '/admin/p2p-disputes/?status=disputed'
            })
        extra_context['operational_alerts'] = pending_alerts

        return super().index(request, extra_context=extra_context)

    # --------------------------------------------------------------------------
    # Custom Queue Views
    # --------------------------------------------------------------------------
    def kyc_queue_view(self, request):
        denied = self._forbid_non_goaling_admin(request)
        if denied:
            return denied
        applications = KYCApplication.objects.select_related('user').order_by('-created_at')
        status_filter = request.GET.get('status', 'pending')
        if status_filter != 'all':
            applications = applications.filter(user__kyc_status=status_filter)

        context = {
            **self.each_context(request),
            'title': 'KYC Review Queue',
            'applications': applications,
            'status_filter': status_filter,
            'pending_count': GoalignAccount.objects.filter(kyc_status='pending').count(),
            'verified_count': GoalignAccount.objects.filter(kyc_status='verified').count(),
            'rejected_count': GoalignAccount.objects.filter(kyc_status='rejected').count(),
        }
        return render(request, 'admin/kyc_queue.html', context)

    def withdrawals_queue_view(self, request):
        denied = self._forbid_non_goaling_admin(request)
        if denied:
            return denied
        status_filter = request.GET.get('status', 'pending')
        withdrawals = WithdrawalRequest.objects.order_by('-created_at')
        if status_filter != 'all':
            withdrawals = withdrawals.filter(status=status_filter)

        context = {
            **self.each_context(request),
            'title': 'Withdrawals Queue',
            'withdrawals': withdrawals,
            'status_filter': status_filter,
            'pending_count': WithdrawalRequest.objects.filter(status='pending').count(),
            'completed_count': WithdrawalRequest.objects.filter(status='completed').count(),
            'rejected_count': WithdrawalRequest.objects.filter(status='rejected').count(),
        }
        return render(request, 'admin/withdrawals_queue.html', context)


    def deposits_queue_view(self, request):
        denied = self._forbid_non_goaling_admin(request)
        if denied:
            return denied
        status_filter = request.GET.get('status', 'pending')
        deposits = ManualDeposit.objects.select_related(
            'account').order_by('-created_at')
        if status_filter != 'all':
            deposits = deposits.filter(status=status_filter)
        from apps.payments.verification import explorer_status
        context = {
            **self.each_context(request),
            'explorer_status': explorer_status(),
            'title': 'Deposits Queue',
            'deposits': deposits[:200],
            'status_filter': status_filter,
            'pending_count': ManualDeposit.objects.filter(
                status='pending').count(),
            'approved_count': ManualDeposit.objects.filter(
                status='approved').count(),
            'rejected_count': ManualDeposit.objects.filter(
                status='rejected').count(),
        }
        return render(request, 'admin/deposits_queue.html', context)

    def _admin_account_for(self, request):
        """Goaling account behind the superadmin session, if any.

        The gadwaytech superadmin has no profile link; it resolves
        through its email to the admin account so self-approval
        checks compare the right account id.
        """
        profile = (
            GoalignProfile.objects.select_related('account')
            .filter(user=request.user).first())
        if profile and profile.account_id:
            return profile.account
        if request.user.email:
            return GoalignAccount.objects.filter(
                email__iexact=request.user.email).first()
        return None

    def deposit_action_api(self, request):
        if not self._is_goaling_admin(request):
            return HttpResponseForbidden(
                'Goaling admin access required.')
        if request.method != 'POST':
            return HttpResponseNotAllowed(['POST'])
        action = request.POST.get('action')
        deposit_id = request.POST.get('deposit_id')
        note = request.POST.get('reason', '')
        next_url = self._safe_next(request, '/admin/deposits-queue/')
        admin_account = self._admin_account_for(request)

        # Same step-up as the React admin API for both outcomes:
        # approving credits real balance and rejecting burns the
        # claim, so a TOTP code is required when the admin account
        # has 2FA enabled, and an unresolved admin identity fails
        # closed.
        if action in ('approve', 'reject'):
            step_up_error = self._step_up_error(
                request, f'{action} a deposit')
            if step_up_error:
                messages.error(request, step_up_error)
                return redirect(next_url)

        # Exact same audited services as the React admin API:
        # self-approval blocked, supplied txid verified on-chain
        # at 3 confirmations, no-txid maker-checker (two admins).
        if action == 'approve':
            dep, err, _status = approve_manual_deposit(
                deposit_id, admin_account, note=note,
                request=request,
                verified_amount=request.POST.get('verified_amount'),
                tx_reference=request.POST.get('tx_reference'))
            if err:
                messages.error(request, err)
            elif dep.verification_status == 'awaiting_second_approval':
                messages.success(
                    request,
                    'First approval recorded. Nothing has '
                    'credited: a second, different admin must '
                    'approve the same amount.')
            elif dep.credited:
                messages.success(
                    request,
                    f"Deposit approved and credited: "
                    f"{dep.verified_amount} {dep.asset} to "
                    f"{dep.account.email}.")
            else:
                messages.success(
                    request,
                    'Transaction verified. It will credit '
                    'automatically at 3 confirmations.')
        elif action == 'reject':
            if not note.strip():
                messages.error(
                    request, 'Enter a reason to reject a deposit.')
                return redirect(next_url)
            dep, err, _status = reject_manual_deposit(
                deposit_id, admin_account, note=note,
                request=request)
            if err:
                messages.error(request, err)
            else:
                messages.warning(
                    request,
                    f"Deposit rejected: {dep.amount} {dep.asset} "
                    f"from {dep.account.email}.")
        else:
            messages.error(request, 'Invalid action.')
        return redirect(next_url)

    def p2p_disputes_view(self, request):
        denied = self._forbid_non_goaling_admin(request)
        if denied:
            return denied
        status_filter = request.GET.get('status', 'disputed' if P2POrder.objects.filter(status='disputed').exists() else 'all')
        orders = P2POrder.objects.select_related('buyer', 'seller', 'ad').order_by('-created_at')
        if status_filter != 'all':
            orders = orders.filter(status=status_filter)

        context = {
            **self.each_context(request),
            'title': 'P2P Disputes',
            'orders': orders,
            'status_filter': status_filter,
            'disputed_count': P2POrder.objects.filter(status='disputed').count(),
            'pending_count': P2POrder.objects.filter(status='pending').count(),
            'paid_count': P2POrder.objects.filter(status='paid').count(),
            'completed_count': P2POrder.objects.filter(status='completed').count(),
            'canceled_count': P2POrder.objects.filter(status='canceled').count(),
            'all_count': P2POrder.objects.count(),
        }
        return render(request, 'admin/p2p_disputes.html', context)

    def compliance_reports_view(self, request):
        denied = self._forbid_non_goaling_admin(request)
        if denied:
            return denied
        now = timezone.now()
        days_30 = now - timedelta(days=30)

        context = {
            **self.each_context(request),
            'title': 'Compliance and Reports',
            'ledger_count': LedgerEntry.objects.count(),
            'ledger_30d': LedgerEntry.objects.filter(created_at__gte=days_30).count(),
            'audit_count': AuditLog.objects.count(),
            'audit_30d': AuditLog.objects.filter(timestamp__gte=days_30).count(),
            'trades_count': Trade.objects.count(),
            'trades_30d': Trade.objects.filter(created_at__gte=days_30).count(),
            'balances_count': Balance.objects.count(),
            'withdrawals_count': WithdrawalRequest.objects.count(),
            'p2p_count': P2POrder.objects.count(),
            'default_start_date': (now - timedelta(days=30)).strftime('%Y-%m-%d'),
            'default_end_date': now.strftime('%Y-%m-%d'),
        }
        return render(request, 'admin/compliance_reports.html', context)

    def compliance_download_view(self, request, report_type):
        if not self._is_goaling_admin(request):
            return HttpResponseForbidden('Goaling admin access required.')
        start_date_str = request.GET.get('start_date')
        end_date_str = request.GET.get('end_date')

        start_dt = None
        end_dt = None
        if start_date_str:
            try:
                start_dt = timezone.make_aware(datetime.strptime(start_date_str, '%Y-%m-%d'))
            except Exception:
                pass
        if end_date_str:
            try:
                end_dt = timezone.make_aware(datetime.strptime(end_date_str, '%Y-%m-%d')).replace(hour=23, minute=59, second=59)
            except Exception:
                pass

        timestamp = timezone.now().strftime('%Y%m%d_%H%M%S')
        response = HttpResponse(content_type='text/csv; charset=utf-8')

        if report_type == 'ledger':
            response['Content-Disposition'] = f'attachment; filename="goalign_ledger_journal_{timestamp}.csv"'
            writer = _SanitizingCsvWriter(response)
            writer.writerow(['ENTRY_ID', 'TX_ID', 'TRANSACTION_TYPE', 'REFERENCE_ID', 'TX_STATUS', 'USER_EMAIL', 'ACCOUNT_TYPE', 'ASSET', 'DIRECTION', 'AMOUNT', 'CREATED_AT'])
            qs = LedgerEntry.objects.select_related('ledger_transaction', 'user').order_by('-created_at')
            if start_dt:
                qs = qs.filter(created_at__gte=start_dt)
            if end_dt:
                qs = qs.filter(created_at__lte=end_dt)
            for e in qs:
                tx = e.ledger_transaction
                user_email = e.user.email if e.user and hasattr(e.user, 'email') else (e.user.username if e.user else 'SYSTEM')
                writer.writerow([
                    e.id,
                    tx.id if tx else '',
                    tx.transaction_type if tx else '',
                    tx.reference_id if tx else '',
                    tx.status if tx else '',
                    user_email,
                    e.account_type,
                    e.asset,
                    e.direction.upper(),
                    f"{e.amount:.8f}",
                    e.created_at.strftime('%Y-%m-%d %H:%M:%S UTC') if e.created_at else ''
                ])

        elif report_type == 'audit':
            response['Content-Disposition'] = f'attachment; filename="goalign_regulatory_audit_trail_{timestamp}.csv"'
            writer = _SanitizingCsvWriter(response)
            writer.writerow(['AUDIT_ID', 'TIMESTAMP', 'ACTOR_EMAIL', 'ACTION', 'TARGET_TYPE', 'TARGET_IDENTIFIER', 'REQUEST_ID', 'METADATA'])
            qs = AuditLog.objects.select_related('actor').order_by('-timestamp')
            if start_dt:
                qs = qs.filter(timestamp__gte=start_dt)
            if end_dt:
                qs = qs.filter(timestamp__lte=end_dt)
            for a in qs:
                actor_email = a.actor.email if a.actor and hasattr(a.actor, 'email') else (a.actor.username if a.actor else 'SYSTEM')
                meta_json = json.dumps(a.metadata, ensure_ascii=False) if a.metadata else ''
                writer.writerow([
                    a.id,
                    a.timestamp.strftime('%Y-%m-%d %H:%M:%S UTC') if a.timestamp else '',
                    actor_email,
                    a.action,
                    a.target_type,
                    a.target_identifier,
                    a.request_id or '',
                    meta_json
                ])

        elif report_type == 'trades':
            response['Content-Disposition'] = f'attachment; filename="goalign_trades_reconciliation_{timestamp}.csv"'
            writer = _SanitizingCsvWriter(response)
            writer.writerow(['TRADE_ID', 'ORDER_ID', 'USER_EMAIL', 'SYMBOL', 'SIDE', 'PRICE', 'AMOUNT', 'FEE', 'CREATED_AT'])
            qs = Trade.objects.select_related('user', 'order').order_by('-created_at')
            if start_dt:
                qs = qs.filter(created_at__gte=start_dt)
            if end_dt:
                qs = qs.filter(created_at__lte=end_dt)
            for t in qs:
                user_email = t.user.email if t.user else ''
                writer.writerow([
                    t.id,
                    t.order_id or '',
                    user_email,
                    t.symbol,
                    t.side.upper(),
                    f"{t.price:.8f}",
                    f"{t.amount:.8f}",
                    f"{t.fee:.8f}",
                    t.created_at.strftime('%Y-%m-%d %H:%M:%S UTC') if t.created_at else ''
                ])

        elif report_type == 'balances':
            response['Content-Disposition'] = f'attachment; filename="goalign_balances_snapshot_{timestamp}.csv"'
            writer = _SanitizingCsvWriter(response)
            writer.writerow(['BALANCE_ID', 'USER_EMAIL', 'ASSET', 'ACCOUNT_TYPE', 'TOTAL', 'AVAILABLE', 'LOCKED', 'UPDATED_AT'])
            qs = Balance.objects.select_related('user').order_by('asset', 'account_type')
            for b in qs:
                user_email = b.user.email if b.user and hasattr(b.user, 'email') else (b.user.username if b.user else '')
                writer.writerow([
                    b.id,
                    user_email,
                    b.asset,
                    b.account_type,
                    f"{b.total:.8f}",
                    f"{b.available:.8f}",
                    f"{b.locked:.8f}",
                    b.updated_at.strftime('%Y-%m-%d %H:%M:%S UTC') if b.updated_at else ''
                ])

        elif report_type == 'withdrawals':
            response['Content-Disposition'] = f'attachment; filename="goalign_withdrawals_reconciliation_{timestamp}.csv"'
            writer = _SanitizingCsvWriter(response)
            writer.writerow(['WITHDRAWAL_UUID', 'USER_EMAIL', 'ASSET', 'AMOUNT', 'NETWORK', 'ADDRESS', 'STATUS', 'PROVIDER_TXID', 'CREATED_AT', 'UPDATED_AT'])
            qs = WithdrawalRequest.objects.select_related('user').order_by('-created_at')
            if start_dt:
                qs = qs.filter(created_at__gte=start_dt)
            if end_dt:
                qs = qs.filter(created_at__lte=end_dt)
            for w in qs:
                user_email = w.user.email if w.user and hasattr(w.user, 'email') else (w.user.username if w.user else '')
                writer.writerow([
                    str(w.withdrawal_uuid),
                    user_email,
                    w.asset,
                    f"{w.amount:.8f}",
                    w.network,
                    w.address,
                    w.status.upper(),
                    w.provider_txid or '',
                    w.created_at.strftime('%Y-%m-%d %H:%M:%S UTC') if w.created_at else '',
                    w.updated_at.strftime('%Y-%m-%d %H:%M:%S UTC') if w.updated_at else ''
                ])

        elif report_type == 'p2p':
            response['Content-Disposition'] = f'attachment; filename="goalign_p2p_orders_{timestamp}.csv"'
            writer = _SanitizingCsvWriter(response)
            writer.writerow(['ORDER_ID', 'BUYER_EMAIL', 'SELLER_EMAIL', 'ASSET', 'CRYPTO_AMOUNT', 'FIAT', 'FIAT_AMOUNT', 'PRICE', 'PAYMENT_METHOD', 'STATUS', 'CREATED_AT', 'UPDATED_AT'])
            qs = P2POrder.objects.select_related('buyer', 'seller').order_by('-created_at')
            if start_dt:
                qs = qs.filter(created_at__gte=start_dt)
            if end_dt:
                qs = qs.filter(created_at__lte=end_dt)
            for p in qs:
                buyer_email = p.buyer.email if p.buyer else ''
                seller_email = p.seller.email if p.seller else ''
                writer.writerow([
                    p.id,
                    buyer_email,
                    seller_email,
                    p.asset,
                    f"{p.crypto_amount:.8f}",
                    p.fiat,
                    f"{p.fiat_amount:.8f}",
                    f"{p.price:.8f}",
                    p.payment_method,
                    p.status.upper(),
                    p.created_at.strftime('%Y-%m-%d %H:%M:%S UTC') if p.created_at else '',
                    p.updated_at.strftime('%Y-%m-%d %H:%M:%S UTC') if p.updated_at else ''
                ])
        else:
            messages.error(request, f"Unknown report type: {report_type}")
            return redirect('/admin/compliance-reports/')

        return response

    def audit_investigate_view(self, request, reference_id):
        denied = self._forbid_non_goaling_admin(request)
        if denied:
            return denied
        # Retrieve ledger transaction and its entries
        ledger_tx = LedgerTransaction.objects.filter(reference_id=reference_id).first()
        if not ledger_tx:
            try:
                ledger_tx = LedgerTransaction.objects.get(id=reference_id)
            except Exception:
                ledger_tx = None

        entries = []
        if ledger_tx:
            entries = LedgerEntry.objects.filter(ledger_transaction=ledger_tx).order_by('created_at')

        # Related audit logs
        logs = AuditLog.objects.filter(
            Q(target_identifier=reference_id) | Q(metadata__icontains=reference_id)
        ).order_by('-timestamp')

        context = {
            **self.each_context(request),
            'title': f'Transaction Investigation: {reference_id}',
            'reference_id': reference_id,
            'ledger_tx': ledger_tx,
            'entries': entries,
            'logs': logs,
        }
        return render(request, 'admin/transaction_investigate.html', context)

    # --------------------------------------------------------------------------
    # Operational Action APIs (CSRF & Staff-Protected)
    # --------------------------------------------------------------------------
    def kyc_action_api(self, request):
        if not self._is_goaling_admin(request):
            return HttpResponseForbidden('Goaling admin access required.')
        if request.method != 'POST':
            return HttpResponseNotAllowed(['POST'])
        app_id = request.POST.get('application_id')
        action = request.POST.get('action') # 'approve' | 'reject'
        reason = request.POST.get('reason', '')
        if action in ('approve', 'reject'):
            step_up_error = self._step_up_error(
                request, f'{action} a KYC application')
            if step_up_error:
                messages.error(request, step_up_error)
                return redirect(self._safe_next(
                    request, '/admin/kyc-queue/'))

        app = get_object_or_404(KYCApplication, id=app_id)
        account = app.user

        new_status = {'approve': 'verified', 'reject': 'rejected'}.get(action)
        if new_status:
            previous_status = account.kyc_status
            with transaction.atomic():
                account.kyc_status = new_status
                account.save(update_fields=['kyc_status', 'updated_at'])
                record_admin_action(
                    request, kyc_action_name(new_status), 'GoalignAccount',
                    str(account.id), target_account=account,
                    metadata={
                        'source': 'django_admin',
                        'application_id': app.id,
                        'before': {'kyc_status': previous_status},
                        'after': {'kyc_status': new_status},
                        'reason': reason,
                    },
                )
            if action == 'approve':
                messages.success(request, f"KYC Application for {account.email} approved successfully.")
            else:
                messages.warning(request, f"KYC Application for {account.email} rejected. Reason: {reason or 'Incomplete documentation'}")

        next_url = self._safe_next(request, '/admin/kyc-queue/')
        return redirect(next_url)

    def withdrawal_action_api(self, request):
        if not self._is_goaling_admin(request):
            return HttpResponseForbidden('Goaling admin access required.')
        if request.method != 'POST':
            return HttpResponseNotAllowed(['POST'])
        wd_uuid = request.POST.get('withdrawal_uuid')
        action = request.POST.get('action') # 'approve' | 'reject'
        reason = request.POST.get('reason', '')
        next_url = self._safe_next(request, '/admin/withdrawals-queue/')
        if action in ('approve', 'reject'):
            step_up_error = self._step_up_error(
                request, f'{action} a withdrawal')
            if step_up_error:
                messages.error(request, step_up_error)
                return redirect(next_url)

        # Single row-locked path shared with the React admin API
        # (apps.wallets.services): status is re-checked under the
        # lock, the refund ledger reference is identical, and the
        # provider txid must be well-formed and unused (audit H7).
        if action == 'approve':
            provider_tx = (
                request.POST.get('provider_txid')
                or request.POST.get('providerTxid') or '')
            wd, err, _status = complete_withdrawal(
                wd_uuid, provider_tx, request, source='django_admin')
            if err:
                messages.error(request, err)
            else:
                messages.success(
                    request,
                    f"Withdrawal {wd.amount} {wd.asset} approved. "
                    f"TxID: {wd.provider_txid}")
        elif action == 'reject':
            wd, err, _status = reject_withdrawal(
                wd_uuid, request, source='django_admin', reason=reason)
            if err:
                messages.error(request, err)
            else:
                messages.warning(
                    request,
                    f"Withdrawal {wd.amount} {wd.asset} rejected. "
                    f"Funds refunded to user spot wallet.")
        else:
            messages.error(request, 'Invalid action.')
        return redirect(next_url)

    def user_status_action_api(self, request):
        if not self._is_goaling_admin(request):
            return HttpResponseForbidden('Goaling admin access required.')
        if request.method != 'POST':
            return HttpResponseNotAllowed(['POST'])
        user_id = request.POST.get('user_id')
        action = request.POST.get('action') # 'suspend' | 'activate'
        account = get_object_or_404(GoalignAccount, id=user_id)

        # Also find or sync Django User if exists
        from django.contrib.auth.models import User
        profile = GoalignProfile.objects.select_related('user').filter(account=account).first()
        auth_user = profile.user if profile else User.objects.filter(email=account.email).first()

        if action == 'suspend':
            if auth_user:
                auth_user.is_active = False
                auth_user.save(update_fields=['is_active'])
            record_admin_action(
                request, 'USER_SUSPENDED', 'GoalignAccount',
                str(account.id), target_account=account,
                metadata={'source': 'django_admin'},
            )
            messages.error(request, f"User account {account.email} has been suspended.")
        elif action == 'activate':
            if auth_user:
                auth_user.is_active = True
                auth_user.save(update_fields=['is_active'])
            record_admin_action(
                request, 'USER_ACTIVATED', 'GoalignAccount',
                str(account.id), target_account=account,
                metadata={'source': 'django_admin'},
            )
            messages.success(request, f"User account {account.email} has been activated.")

        return redirect(self._safe_next(
            request, '/admin/authentication/goalignaccount/'))

    def p2p_dispute_action_api(self, request):
        if not self._is_goaling_admin(request):
            return HttpResponseForbidden('Goaling admin access required.')
        if request.method != 'POST':
            return HttpResponseNotAllowed(['POST'])
        order_id = request.POST.get('order_id')
        action = request.POST.get('action')  # 'release_to_buyer' | 'refund_to_seller'
        reason = request.POST.get('reason', '').strip()
        next_url = self._safe_next(request, '/admin/p2p-disputes/')

        if action not in ('release_to_buyer', 'refund_to_seller'):
            messages.error(request, 'Invalid action.')
            return redirect(next_url)

        step_up_error = self._step_up_error(
            request, 'resolve a P2P dispute')
        if step_up_error:
            messages.error(request, step_up_error)
            return redirect(next_url)

        # Release/refund actually moves the escrow locked at order
        # creation (audit M2); legacy orders without escrow are
        # refused instead of flipping status with a false audit
        # claim that escrow moved.
        try:
            with transaction.atomic():
                # No select_related here: buyer/seller are nullable,
                # and FOR UPDATE cannot apply to an outer join.
                order = (
                    P2POrder.objects.select_for_update()
                    .filter(id=order_id).first())
                if order is not None:
                    order.buyer = GoalignAccount.objects.filter(
                        id=order.buyer_id).first()
                    order.seller = GoalignAccount.objects.filter(
                        id=order.seller_id).first()
                if order is None:
                    messages.error(request, f"Order #{order_id} not found.")
                    return redirect(next_url)
                if order.status not in ['disputed', 'paid', 'pending']:
                    messages.error(
                        request,
                        f"Order #{order_id} is already '{order.status}'. "
                        f"Cannot perform arbitration.")
                    return redirect(next_url)
                if not order.escrow_locked:
                    messages.error(
                        request,
                        f"Order #{order_id} has no escrow locked "
                        f"(created before escrow existed); release/"
                        f"refund cannot move funds for it. Resolve "
                        f"manually and record the outcome.")
                    return redirect(next_url)
                if order.buyer is None or order.seller is None:
                    messages.error(
                        request,
                        f"Order #{order_id} is missing a buyer or seller.")
                    return redirect(next_url)

                if action == 'release_to_buyer':
                    consume_locked_funds(
                        order.seller, order.asset, order.crypto_amount,
                        account_type='spot')
                    post_ledger_transaction(
                        reference_id=f'P2P_RELEASE_{order.id}',
                        transaction_type='P2P_ESCROW_RELEASE',
                        description=f'P2P escrow released to buyer for order #{order.id}',
                        entries=[
                            {'user': order.buyer, 'account_type': 'spot', 'asset': order.asset, 'direction': 'credit', 'amount': order.crypto_amount},
                            {'user': None, 'account_type': 'system_p2p_escrow', 'asset': order.asset, 'direction': 'debit', 'amount': order.crypto_amount},
                        ],
                    )
                    order.status = 'completed'
                    order.escrow_locked = False
                    order.save(update_fields=['status', 'escrow_locked', 'updated_at'])
                    record_admin_action(
                        request, 'P2P_DISPUTE_RELEASED_TO_BUYER', 'P2POrder',
                        str(order.id),
                        target_account=order.buyer,
                        metadata={
                            'source': 'django_admin',
                            'action': 'release_to_buyer',
                            'order_id': order.id,
                            'asset': order.asset,
                            'crypto_amount': str(order.crypto_amount),
                            'buyer_id': order.buyer.id,
                            'seller_id': order.seller.id,
                            'reason': reason or 'Admin arbitration release to buyer',
                        },
                    )
                    messages.success(
                        request,
                        f"Dispute resolved: Order #{order.id} escrow "
                        f"released to Buyer ({order.buyer.email}). "
                        f"Reason: {reason or 'Arbitration complete'}")
                else:
                    unlock_funds(
                        order.seller, order.asset, order.crypto_amount,
                        account_type='spot')
                    if order.ad_id:
                        ad = (
                            P2PAd.objects.select_for_update()
                            .filter(id=order.ad_id).first())
                        if ad is not None and ad.status == 'active':
                            ad.available_amount += order.crypto_amount
                            ad.save(update_fields=['available_amount', 'updated_at'])
                    order.status = 'canceled'
                    order.escrow_locked = False
                    order.save(update_fields=['status', 'escrow_locked', 'updated_at'])
                    record_admin_action(
                        request, 'P2P_DISPUTE_REFUNDED_TO_SELLER', 'P2POrder',
                        str(order.id),
                        target_account=order.seller,
                        metadata={
                            'source': 'django_admin',
                            'action': 'refund_to_seller',
                            'order_id': order.id,
                            'asset': order.asset,
                            'crypto_amount': str(order.crypto_amount),
                            'buyer_id': order.buyer.id,
                            'seller_id': order.seller.id,
                            'reason': reason or 'Admin arbitration refund to seller',
                        },
                    )
                    messages.warning(
                        request,
                        f"Dispute resolved: Order #{order.id} escrow "
                        f"refunded to Seller ({order.seller.email}). "
                        f"Reason: {reason or 'Arbitration refund'}")
        except InsufficientFunds:
            messages.error(
                request,
                f"Order #{order_id} escrow balance is inconsistent; "
                f"no funds were moved.")
        return redirect(next_url)

    def heartbeat_api(self, request):
        denied = self._forbid_non_goaling_admin(request)
        if denied:
            return denied
        metrics = self.get_dashboard_metrics()
        
        recent_wds = list(WithdrawalRequest.objects.filter(status='pending').order_by('-created_at').values('withdrawal_uuid', 'amount', 'asset', 'created_at')[:3])
        recent_deps = list(ManualDeposit.objects.filter(status='pending').order_by('-created_at').values('id', 'amount', 'asset', 'created_at')[:3])
        recent_disputes = list(P2POrder.objects.filter(status='disputed').order_by('-updated_at').values('id', 'crypto_amount', 'asset', 'updated_at')[:3])
        recent_kyc = list(GoalignAccount.objects.filter(kyc_status='pending').order_by('-updated_at').values('id', 'email', 'updated_at')[:3])

        return JsonResponse({
            'status': 'ok',
            'timestamp': timezone.now().isoformat(),
            'metrics': metrics,
            'alerts': {
                'pending_wds': [
                    {'id': str(w['withdrawal_uuid']), 'amount': f"{w['amount']} {w['asset']}", 'created_at': w['created_at'].isoformat() if w['created_at'] else ''}
                    for w in recent_wds
                ],
                'pending_deposits': [
                    {'id': str(d['id']), 'amount': f"{d['amount']} {d['asset']}", 'created_at': d['created_at'].isoformat() if d['created_at'] else ''}
                    for d in recent_deps
                ],
                'disputed_p2p': [
                    {'id': d['id'], 'amount': f"{d['crypto_amount']} {d['asset']}", 'updated_at': d['updated_at'].isoformat() if d['updated_at'] else ''}
                    for d in recent_disputes
                ],
                'pending_kyc': [
                    {'id': k['id'], 'email': k['email'], 'updated_at': k['updated_at'].isoformat() if k['updated_at'] else ''}
                    for k in recent_kyc
                ],
            }
        })

    def analytics_data_api(self, request):
        denied = self._forbid_non_goaling_admin(request)
        if denied:
            return denied
        range_key = request.GET.get('range', '7d')
        charts_data = self.get_analytics_charts_data(range_key=range_key)
        return JsonResponse({
            'status': 'ok',
            'range': range_key,
            'data': charts_data
        })


# Instantiate global custom admin site with standard 'admin' namespace
super_admin_site = GoalingSuperAdminSite(name='admin')
