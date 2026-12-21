"""VIP subscriptions billed through Ivorypay recurring crypto billing.

Flow: subscribe -> lazily create/reuse the Ivorypay plan for the level
-> create subscription -> user approves a token allowance on Ivorypay's
hosted page -> invoice.create webhook per charge attempt. That event
is NOT proof of payment: VIP is granted only after the authenticated
verify read for the invoice reference returns SUCCESS. Grants are
deduplicated by "<reference>:<attemptNumber>" under row lock, so
redeliveries never extend the period twice.

Cancellation / payment failure keep VIP until current_period_end; the
expire_vip_subscriptions management command downgrades afterwards.
Admin-granted VIP (no subscription record) is never touched.
"""
import calendar
import logging
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from apps.authentication.models import GoalignAccount

from .client import IvorypayClient, IvorypayError, IvorypayUnavailable
from .models import VipPlan, VipSubscription
from .services import _decimal, _json_safe

logger = logging.getLogger(__name__)

_INTERVAL_MONTHS = {
    'MONTHLY': 1, 'QUARTERLY': 3, 'BIANNUALLY': 6, 'YEARLY': 12}
_INTERVAL_DELTAS = {
    'HOURLY': timedelta(hours=1),
    'DAILY': timedelta(days=1),
    'WEEKLY': timedelta(days=7),
}
_PROVIDER_STATUS_MAP = {
    'PENDING_APPROVAL': 'pending_approval',
    'ACTIVE': 'active',
    'RE_APPROVAL': 're_approval',
    'NOT_APPROVED': 'not_approved',
    'CANCELLED': 'cancelled',
    'EXPIRED': 'expired',
}


def vip_plan_config():
    """Configured levels: {level: {amount Decimal, interval, currency}}."""
    currency = getattr(settings, 'IVORYPAY_VIP_CURRENCY', 'USD')
    config = {}
    for raw_level, raw in (getattr(
            settings, 'IVORYPAY_VIP_PLANS', {}) or {}).items():
        try:
            level = int(raw_level)
        except (TypeError, ValueError):
            continue
        amount = _decimal((raw or {}).get('amount'))
        interval = str((raw or {}).get('interval') or 'MONTHLY').upper()
        if amount is None or amount <= 0:
            continue
        if interval not in _INTERVAL_MONTHS and interval not in _INTERVAL_DELTAS:
            continue
        config[level] = {
            'amount': amount, 'interval': interval, 'currency': currency}
    return config


def available_vip_plans():
    return [
        {'level': level, 'amount': str(cfg['amount']),
         'currency': cfg['currency'], 'interval': cfg['interval']}
        for level, cfg in sorted(vip_plan_config().items())
    ]


def subscription_payload(subscription):
    if subscription is None:
        return None
    return {
        'id': str(subscription.id),
        'level': subscription.level,
        'status': subscription.status,
        'plan_code': subscription.plan_code,
        'sub_code': subscription.sub_code,
        'current_period_end': (
            subscription.current_period_end.isoformat()
            if subscription.current_period_end else None),
        'failure_reason': subscription.failure_reason,
        'created_at': (
            subscription.created_at.isoformat()
            if subscription.created_at else None),
    }


def current_subscription(account):
    """Latest subscription that still matters for display/blocking."""
    return (VipSubscription.objects
            .filter(account=account,
                    environment=settings.IVORYPAY_ENVIRONMENT)
            .exclude(status__in=('expired', 'not_approved'))
            .order_by('-created_at')
            .first())


def _active_ish_subscription(account):
    return (VipSubscription.objects
            .filter(account=account,
                    environment=settings.IVORYPAY_ENVIRONMENT,
                    status__in=VipSubscription.ACTIVE_ISH_STATUSES)
            .order_by('-created_at')
            .first())


def _get_or_create_plan(level, cfg, client):
    """Reuse the stored Ivorypay plan; create (or replace) if needed.

    A changed configured price/currency/interval creates a NEW Ivorypay
    plan for new subscribers; existing subscribers keep theirs.
    """
    plan = VipPlan.objects.filter(
        level=level, environment=settings.IVORYPAY_ENVIRONMENT).first()
    if plan and plan.amount == cfg['amount'] \
            and plan.currency == cfg['currency'] \
            and plan.interval == cfg['interval']:
        return plan
    data = client.create_subscription_plan({
        'planName': f'Goalign VIP {level}',
        'description': f'Goalign VIP level {level} subscription',
        'amountType': 'FIAT',
        'currency': cfg['currency'],
        'amount': cfg['amount'],
        'interval': cfg['interval'],
    }) or {}
    plan_code = data.get('planCode') or data.get('plan_code')
    if not plan_code:
        raise IvorypayError(
            'Ivorypay did not return a plan code for the VIP plan.')
    if plan is None:
        plan = VipPlan(level=level,
                       environment=settings.IVORYPAY_ENVIRONMENT)
    plan.plan_code = str(plan_code)
    plan.amount = cfg['amount']
    plan.currency = cfg['currency']
    plan.interval = cfg['interval']
    plan.save()
    return plan


def _split_name(account):
    parts = str(account.display_name or '').strip().split()
    if not parts:
        return 'Goalign', 'User'
    return parts[0], ' '.join(parts[1:]) or 'User'


def subscribe(account, level, client=None):
    """Start (or resume) a VIP subscription.

    Returns (subscription, approval_url, error_message, http_status).
    """
    cfg = vip_plan_config().get(level)
    if cfg is None:
        return None, None, 'Invalid VIP level.', 400
    client = client or IvorypayClient()

    existing = _active_ish_subscription(account)
    if existing is not None:
        if existing.status == 'pending_approval' \
                and existing.level == level:
            # Resume: Ivorypay returns the same approvalUrl for a
            # pending checkout with the same email+plan.
            pass
        elif existing.level >= level:
            return existing, None, (
                f'You already have an active VIP {existing.level} '
                'subscription. Cancel it first if you want to change '
                'level.'), 409
        else:
            return existing, None, (
                f'You already have a VIP {existing.level} subscription. '
                'Cancel it first, then subscribe to the new level.'), 409

    try:
        plan = _get_or_create_plan(level, cfg, client)
        first_name, last_name = _split_name(account)
        data = client.create_subscription({
            'email': account.email,
            'planCode': plan.plan_code,
            'firstName': first_name,
            'lastName': last_name,
        }) or {}
    except IvorypayError as exc:
        if exc.error_code == 'COLLECTION_CURRENCY_NOT_ENABLED':
            return None, None, (
                f"VIP subscriptions in {cfg['currency']} are not "
                'enabled on the Ivorypay account yet.'), 502
        logger.warning('VIP subscribe failed for account %s: %s',
                       account.id, exc)
        return None, None, (
            'Could not start the VIP subscription right now. '
            'Please try again later.'), 502

    approval_url = data.get('approvalUrl') or data.get('approval_url')
    if not approval_url:
        return None, None, (
            'Ivorypay did not return an approval URL.'), 502

    if existing is not None:
        subscription = existing
        subscription.plan_code = plan.plan_code
        subscription.approval_url = str(approval_url)
        subscription.save(update_fields=[
            'plan_code', 'approval_url', 'updated_at'])
    else:
        subscription = VipSubscription.objects.create(
            account=account, level=level, plan_code=plan.plan_code,
            status='pending_approval', approval_url=str(approval_url),
            environment=settings.IVORYPAY_ENVIRONMENT)
    return subscription, str(approval_url), None, 201


def cancel_subscription(account, client=None):
    """Cancel at Ivorypay; VIP stays until current_period_end.

    Returns (subscription, error_message, http_status).
    """
    subscription = _active_ish_subscription(account)
    if subscription is None:
        return None, 'No active VIP subscription to cancel.', 404
    client = client or IvorypayClient()
    if subscription.sub_code:
        try:
            client.cancel_subscription(subscription.sub_code)
        except IvorypayError as exc:
            logger.warning('VIP cancel failed for account %s: %s',
                           account.id, exc)
            return subscription, (
                'Could not cancel the subscription right now. '
                'Please try again later.'), 502
    # No sub_code yet = approval never completed at Ivorypay; there is
    # nothing billing to cancel provider-side, so cancel locally.
    subscription.status = 'cancelled'
    subscription.save(update_fields=['status', 'updated_at'])
    return subscription, None, 200


def reapproval_url(account, client=None):
    """Return (approval_url, error_message, http_status)."""
    subscription = _active_ish_subscription(account)
    if subscription is None or subscription.status != 're_approval' \
            or not subscription.sub_code:
        return None, 'No subscription is awaiting re-approval.', 409
    client = client or IvorypayClient()
    try:
        data = client.get_subscription_reapproval_url(
            subscription.sub_code) or {}
    except IvorypayError as exc:
        logger.warning('VIP re-approval lookup failed for account %s: %s',
                       account.id, exc)
        return None, (
            'Could not get the re-approval link right now.'), 502
    approval_url = data.get('approvalUrl') or data.get('approval_url')
    if not approval_url:
        return None, 'Ivorypay did not return an approval URL.', 502
    subscription.approval_url = str(approval_url)
    subscription.save(update_fields=['approval_url', 'updated_at'])
    return str(approval_url), None, 200


# ----------------------------------------------------------------------
# Webhooks (invoice.create / invoice.payment_failed)
# ----------------------------------------------------------------------

def _find_subscription(data):
    sub = data.get('subscription') or {}
    provider_id = sub.get('id')
    if provider_id:
        found = VipSubscription.objects.filter(
            provider_subscription_id=str(provider_id)).first()
        if found:
            return found
    sub_code = sub.get('subCode') or sub.get('sub_code')
    if sub_code:
        found = VipSubscription.objects.filter(sub_code=str(sub_code)).first()
        if found:
            return found
    plan_code = (data.get('plan') or {}).get('planCode')
    email = (data.get('customer') or {}).get('email')
    if plan_code and email:
        account = GoalignAccount.objects.filter(
            email__iexact=str(email)).first()
        if account:
            return (VipSubscription.objects
                    .filter(account=account, plan_code=str(plan_code),
                            environment=settings.IVORYPAY_ENVIRONMENT)
                    .exclude(status__in=('expired', 'not_approved'))
                    .order_by('-created_at')
                    .first())
    return None


def _remember_provider_ids(subscription, data):
    sub = data.get('subscription') or {}
    changed = []
    if sub.get('id') and not subscription.provider_subscription_id:
        subscription.provider_subscription_id = str(sub['id'])
        changed.append('provider_subscription_id')
    sub_code = sub.get('subCode') or sub.get('sub_code')
    if sub_code and not subscription.sub_code:
        subscription.sub_code = str(sub_code)
        changed.append('sub_code')
    subscription.provider_payload = _json_safe(data)
    changed.append('provider_payload')
    return changed


def _add_interval(moment, interval):
    if interval in _INTERVAL_DELTAS:
        return moment + _INTERVAL_DELTAS[interval]
    months = _INTERVAL_MONTHS.get(interval, 1)
    month_index = moment.month - 1 + months
    year = moment.year + month_index // 12
    month = month_index % 12 + 1
    day = min(moment.day, calendar.monthrange(year, month)[1])
    return moment.replace(year=year, month=month, day=day)


def _period_end(subscription, data, verify_data):
    for source in (data.get('subscription') or {}, verify_data or {}, data):
        raw = source.get('nextChargeDate') or source.get('next_charge_date')
        if raw:
            parsed = parse_datetime(str(raw))
            if parsed is not None:
                if timezone.is_naive(parsed):
                    parsed = timezone.make_aware(parsed)
                return parsed
    cfg = vip_plan_config().get(subscription.level) or {}
    interval = cfg.get('interval', 'MONTHLY')
    now = timezone.now()
    base = subscription.current_period_end
    if base is None or base < now:
        base = now
    return _add_interval(base, interval)


def process_invoice_event(event_name, data, client=None):
    """Handle invoice.create / invoice.payment_failed. Idempotent.

    Returns the subscription or None (unknown -> log + ignore; the
    webhook endpoint still acknowledges 200).
    """
    subscription = _find_subscription(data)
    if subscription is None:
        logger.warning(
            'Ivorypay %s for unknown VIP subscription (plan=%s)',
            event_name, (data.get('plan') or {}).get('planCode'))
        return None
    reference = str(data.get('reference') or '')
    attempt = data.get('attemptNumber') or 1
    invoice_key = f'{reference}:{attempt}'

    if event_name == 'invoice.payment_failed':
        with transaction.atomic():
            locked = (VipSubscription.objects.select_for_update()
                      .get(pk=subscription.pk))
            changed = _remember_provider_ids(locked, data)
            if locked.status != 'cancelled':
                locked.status = 'payment_failed'
                changed.append('status')
            locked.failure_reason = str(
                data.get('failureReason') or 'Payment failed.')
            locked.last_invoice_reference = reference or None
            changed += ['failure_reason', 'last_invoice_reference',
                        'updated_at']
            locked.save(update_fields=sorted(set(changed)))
            return locked

    # invoice.create: an attempt, not proof of payment. Verify first.
    if not reference:
        logger.warning('Ivorypay invoice.create without reference')
        return subscription
    if invoice_key in (subscription.processed_invoice_keys or []):
        return subscription  # redelivery already granted
    client = client or IvorypayClient()
    try:
        verify_data = client.verify_transaction(reference) or {}
    except IvorypayError as exc:
        # Remember the invoice so a later collection webhook or a
        # redelivery can re-drive the grant, then raise so the webhook
        # event stays unprocessed (redelivery reprocesses it).
        changed = _remember_provider_ids(subscription, data)
        subscription.last_invoice_reference = reference
        subscription.save(update_fields=sorted(set(
            changed + ['last_invoice_reference', 'updated_at'])))
        logger.warning(
            'VIP invoice verify failed for %s: %s', reference, exc)
        raise IvorypayUnavailable(
            f'VIP invoice {reference} could not be verified yet.') from exc
    verify_reference = verify_data.get('reference')
    if verify_reference and str(verify_reference) != reference:
        logger.warning(
            'VIP invoice verify reference mismatch: %s != %s',
            verify_reference, reference)
        return subscription
    if str(verify_data.get('status') or '').upper() != 'SUCCESS':
        # Not paid (yet). Reflect re-approval/not-approved states the
        # provider reports; never grant on an unverified attempt.
        provider_status = _PROVIDER_STATUS_MAP.get(str(
            (data.get('subscription') or {}).get('status') or '').upper())
        changed = _remember_provider_ids(subscription, data)
        subscription.last_invoice_reference = reference
        changed += ['last_invoice_reference', 'updated_at']
        if provider_status in ('re_approval', 'not_approved', 'expired'):
            subscription.status = provider_status
            changed.append('status')
        else:
            logger.info(
                'VIP invoice %s not successful yet (verify status %s)',
                reference, verify_data.get('status'))
        subscription.save(update_fields=sorted(set(changed)))
        return subscription

    with transaction.atomic():
        locked = (VipSubscription.objects.select_for_update()
                  .get(pk=subscription.pk))
        if invoice_key in (locked.processed_invoice_keys or []):
            return locked
        changed = _remember_provider_ids(locked, data)
        locked.status = 'active'
        locked.failure_reason = None
        locked.current_period_end = _period_end(locked, data, verify_data)
        locked.last_invoice_reference = reference
        locked.processed_invoice_keys = list(
            locked.processed_invoice_keys or []) + [invoice_key]
        changed += ['status', 'failure_reason', 'current_period_end',
                    'last_invoice_reference', 'processed_invoice_keys',
                    'updated_at']
        locked.save(update_fields=sorted(set(changed)))
        account = GoalignAccount.objects.select_for_update().get(
            pk=locked.account_id)
        if account.vip_level < locked.level:
            account.vip_level = locked.level
            account.save(update_fields=['vip_level', 'updated_at'])
        return locked


def expire_vip_subscriptions(now=None):
    """Downgrade VIP whose paid period ended without renewal.

    Only subscription-backed VIP is touched: accounts with no
    subscription record (admin-granted) are never downgraded, and an
    account whose VIP was raised above the subscription level by an
    admin keeps it. Returns the number of accounts downgraded.
    """
    now = now or timezone.now()
    downgraded = 0
    candidates = (VipSubscription.objects
                  .filter(status__in=('cancelled', 'payment_failed',
                                      'expired'),
                          current_period_end__isnull=False,
                          current_period_end__lte=now)
                  .order_by('account_id', '-created_at'))
    seen_accounts = set()
    for subscription in candidates:
        if subscription.account_id in seen_accounts:
            continue
        seen_accounts.add(subscription.account_id)
        with transaction.atomic():
            account = (GoalignAccount.objects.select_for_update()
                       .filter(pk=subscription.account_id).first())
            if account is None or account.vip_level <= 0:
                continue
            if account.vip_level > subscription.level:
                continue  # admin raised VIP above the subscription
            still_covered = VipSubscription.objects.filter(
                account=account, status='active',
                current_period_end__gt=now).exists()
            if still_covered:
                continue
            account.vip_level = 0
            account.save(update_fields=['vip_level', 'updated_at'])
            downgraded += 1
            if subscription.status == 'payment_failed':
                VipSubscription.objects.filter(
                    pk=subscription.pk).update(status='expired')
    return downgraded
