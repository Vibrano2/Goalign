from django.urls import path

from .views import (
    AdminApproveManualDepositView,
    AdminDepositAddressActiveView,
    AdminDepositAddressConfigView,
    AdminManualDepositListView,
    AdminRejectManualDepositView,
    ManualDepositListCreateView,
)

# Mounted at /api/ in config.urls (before trading urls).
urlpatterns = [
    path('wallet/deposit/manual', ManualDepositListCreateView.as_view(),
         name='manual_deposit_list_create'),
    path('wallet/deposit/manual/', ManualDepositListCreateView.as_view(),
         name='manual_deposit_list_create_slash'),
    path('admin/deposits/manual', AdminManualDepositListView.as_view(),
         name='admin_manual_deposits'),
    path('admin/deposits/manual/', AdminManualDepositListView.as_view(),
         name='admin_manual_deposits_slash'),
    path('admin/deposits/manual/<uuid:deposit_id>/approve',
         AdminApproveManualDepositView.as_view(),
         name='admin_manual_deposit_approve'),
    path('admin/deposits/manual/<uuid:deposit_id>/approve/',
         AdminApproveManualDepositView.as_view(),
         name='admin_manual_deposit_approve_slash'),
    path('admin/deposits/manual/<uuid:deposit_id>/reject',
         AdminRejectManualDepositView.as_view(),
         name='admin_manual_deposit_reject'),
    path('admin/deposits/manual/<uuid:deposit_id>/reject/',
         AdminRejectManualDepositView.as_view(),
         name='admin_manual_deposit_reject_slash'),
    path('admin/deposit-addresses', AdminDepositAddressConfigView.as_view(),
         name='admin_deposit_addresses'),
    path('admin/deposit-addresses/', AdminDepositAddressConfigView.as_view(),
         name='admin_deposit_addresses_slash'),
    path('admin/deposit-addresses/<int:config_id>/<str:action>',
         AdminDepositAddressActiveView.as_view(),
         name='admin_deposit_address_active'),
    path('admin/deposit-addresses/<int:config_id>/<str:action>/',
         AdminDepositAddressActiveView.as_view(),
         name='admin_deposit_address_active_slash'),
]
