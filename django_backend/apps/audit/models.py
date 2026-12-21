from django.db import models
from django.contrib.auth.models import User


class AuditLog(models.Model):
    """Append-only record of an administrative action.

    ``actor`` is the Django auth user; ``actor_account_id`` /
    ``target_account_id`` are GoalignAccount ids kept as plain integers
    (that table is unmanaged/SQL-created, so no database FK). Details
    that vary by action (before/after, amount/asset, txid, reason) live
    in ``metadata``; secrets and KYC document contents must never be
    stored here (see apps.audit.services.record_admin_action).
    """

    actor = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='audit_logs')
    actor_account_id = models.BigIntegerField(null=True, blank=True, db_index=True)
    action = models.CharField(max_length=128, db_index=True)
    target_type = models.CharField(max_length=128)
    target_identifier = models.CharField(max_length=255)
    target_account_id = models.BigIntegerField(null=True, blank=True, db_index=True)
    timestamp = models.DateTimeField(auto_now_add=True, db_index=True)
    request_id = models.CharField(max_length=64, null=True, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=512, blank=True, default='')
    metadata = models.JSONField(default=dict)

    class Meta:
        db_table = 'audit_logs'
        ordering = ['-timestamp', '-id']
        indexes = [
            models.Index(fields=['action', '-timestamp'], name='audit_action_ts_idx'),
            models.Index(fields=['target_account_id', '-timestamp'], name='audit_target_ts_idx'),
        ]

    def save(self, *args, **kwargs):
        # Append-only: existing rows cannot be edited through the ORM
        # instance API (the admin is read-only and there is no
        # update/delete endpoint either).
        if not self._state.adding:
            raise ValueError('Audit log entries are append-only and cannot be modified.')
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError('Audit log entries are append-only and cannot be deleted.')

    def __str__(self):
        return f"{self.actor} performed {self.action} on {self.target_type} ({self.target_identifier}) at {self.timestamp}"
