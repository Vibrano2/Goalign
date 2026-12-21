from django.contrib import admin
from .models import AuditLog
from .export import export_as_csv_action

@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    # Append-only: view/export only, no add/change/delete.
    list_display = ('timestamp', 'actor', 'actor_account_id', 'action', 'target_type', 'target_identifier', 'target_account_id', 'ip_address')
    list_filter = ('action', 'target_type', 'timestamp')
    search_fields = ('actor__username', 'actor__email', 'action', 'target_identifier', 'request_id')
    readonly_fields = (
        'id', 'timestamp', 'actor', 'actor_account_id', 'action',
        'target_type', 'target_identifier', 'target_account_id',
        'metadata', 'request_id', 'ip_address', 'user_agent',
    )
    actions = [export_as_csv_action("Export Selected Audit Logs to CSV", filename_prefix="goalign_audit_logs")]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
