from django.urls import path
from .market import MarketKlineView
from .widgets import MarketFxView, MarketWidgetsView
from .paper_options import (
    PaperAccountView, PaperBuyView, PaperCloseView, PaperHistoryView,
    PaperPositionsView, PaperResetView)
from .views import (
    TradeOrderView, TradeOrderCancelView,
    FuturesOpenView, FuturesPositionsView, FuturesCloseView,
    OptionsChainView, OptionsTradeView, OptionsPositionsView,
    P2PSeedView, P2PAdsView, P2POrderView,
    CopyTradingMastersView, CopyTradingAllocationsView, CopyTradingCopyView, CopyTradingStopView,
    EarnSubscribeView, EarnSubscriptionsView, EarnRedeemView,
    InvestQuantifyPlansView, InvestQuantifyBuyView, InvestPledgesView, InvestPledgeView, InvestRedeemView,
    KYCStatusView, KYCRequestView,
    VIPStatusView, VIPUpgradeView, VIPRecordsView, VIPTeamView,
    VIPRewardsView,
    AdminStatsView,
    AdminUsersView,
    AdminKycApplicationView, AdminWithdrawalsView, AdminWithdrawalActionView, AdminFundUserView, AdminUserUpdateView,
    AdminAuditLogView
)

urlpatterns = [
    # Public market data (Bybit kline proxy for chart history)
    path('market/kline', MarketKlineView.as_view(), name='market_kline'),
    path('market/kline/', MarketKlineView.as_view(), name='market_kline_slash'),
    # Public home-page widgets (FX reference rates, Fear & Greed,
    # CoinMarketCap global stats when CMC_API_KEY is configured)
    path('market/fx', MarketFxView.as_view(), name='market_fx'),
    path('market/fx/', MarketFxView.as_view(), name='market_fx_slash'),
    path('market/widgets', MarketWidgetsView.as_view(), name='market_widgets'),
    path('market/widgets/', MarketWidgetsView.as_view(), name='market_widgets_slash'),

    # Spot Trading
    path('trade/order', TradeOrderView.as_view(), name='trade_order'),
    path('trade/order/', TradeOrderView.as_view(), name='trade_order_slash'),
    path('trade/orders/<str:user_id>', TradeOrderView.as_view(), name='trade_orders'),
    path('trade/orders/<str:user_id>/', TradeOrderView.as_view(), name='trade_orders_slash'),
    path('trade/order/<int:order_id>/cancel', TradeOrderCancelView.as_view(), name='trade_order_cancel'),
    path('trade/order/<int:order_id>/cancel/', TradeOrderCancelView.as_view(), name='trade_order_cancel_slash'),

    # Futures
    path('futures/open', FuturesOpenView.as_view(), name='futures_open'),
    path('futures/open/', FuturesOpenView.as_view(), name='futures_open_slash'),
    path('futures/close', FuturesCloseView.as_view(), name='futures_close'),
    path('futures/close/', FuturesCloseView.as_view(), name='futures_close_slash'),
    path('futures/positions/<str:user_id>', FuturesPositionsView.as_view(), name='futures_positions'),
    path('futures/positions/<str:user_id>/', FuturesPositionsView.as_view(), name='futures_positions_slash'),

    # Options
    path('options/chain/<str:symbol>', OptionsChainView.as_view(), name='options_chain'),
    path('options/chain/<str:symbol>/', OptionsChainView.as_view(), name='options_chain_slash'),
    path('options/trade', OptionsTradeView.as_view(), name='options_trade'),
    path('options/trade/', OptionsTradeView.as_view(), name='options_trade_slash'),
    path('options/positions/<str:user_id>', OptionsPositionsView.as_view(), name='options_positions'),
    path('options/positions/<str:user_id>/', OptionsPositionsView.as_view(), name='options_positions_slash'),
    # Paper options: paper USDT only, never real balances
    path('options/paper/account', PaperAccountView.as_view(), name='paper_options_account'),
    path('options/paper/account/', PaperAccountView.as_view(), name='paper_options_account_slash'),
    path('options/paper/reset', PaperResetView.as_view(), name='paper_options_reset'),
    path('options/paper/reset/', PaperResetView.as_view(), name='paper_options_reset_slash'),
    path('options/paper/buy', PaperBuyView.as_view(), name='paper_options_buy'),
    path('options/paper/buy/', PaperBuyView.as_view(), name='paper_options_buy_slash'),
    path('options/paper/close/<int:position_id>', PaperCloseView.as_view(), name='paper_options_close'),
    path('options/paper/close/<int:position_id>/', PaperCloseView.as_view(), name='paper_options_close_slash'),
    path('options/paper/positions', PaperPositionsView.as_view(), name='paper_options_positions'),
    path('options/paper/positions/', PaperPositionsView.as_view(), name='paper_options_positions_slash'),
    path('options/paper/history', PaperHistoryView.as_view(), name='paper_options_history'),
    path('options/paper/history/', PaperHistoryView.as_view(), name='paper_options_history_slash'),

    # P2P
    path('p2p/seed', P2PSeedView.as_view(), name='p2p_seed'),
    path('p2p/seed/', P2PSeedView.as_view(), name='p2p_seed_slash'),
    path('p2p/ads', P2PAdsView.as_view(), name='p2p_ads'),
    path('p2p/ads/', P2PAdsView.as_view(), name='p2p_ads_slash'),
    path('p2p/order', P2POrderView.as_view(), name='p2p_order'),
    path('p2p/order/', P2POrderView.as_view(), name='p2p_order_slash'),
    path('p2p/orders/<str:user_id>', P2POrderView.as_view(), name='p2p_user_orders'),
    path('p2p/orders/<str:user_id>/', P2POrderView.as_view(), name='p2p_user_orders_slash'),

    # Copy Trading
    path('copytrade/masters', CopyTradingMastersView.as_view(), name='copytrade_masters'),
    path('copytrade/masters/', CopyTradingMastersView.as_view(), name='copytrade_masters_slash'),
    path('copytrade/allocations/<str:user_id>', CopyTradingAllocationsView.as_view(), name='copytrade_allocations'),
    path('copytrade/allocations/<str:user_id>/', CopyTradingAllocationsView.as_view(), name='copytrade_allocations_slash'),
    path('copytrade/copy', CopyTradingCopyView.as_view(), name='copytrade_copy'),
    path('copytrade/copy/', CopyTradingCopyView.as_view(), name='copytrade_copy_slash'),
    path('copytrade/stop', CopyTradingStopView.as_view(), name='copytrade_stop'),
    path('copytrade/stop/', CopyTradingStopView.as_view(), name='copytrade_stop_slash'),

    # Earn & Staking
    path('earn/subscribe', EarnSubscribeView.as_view(), name='earn_subscribe'),
    path('earn/subscribe/', EarnSubscribeView.as_view(), name='earn_subscribe_slash'),
    path('earn/subscriptions/<str:user_id>', EarnSubscriptionsView.as_view(), name='earn_subscriptions'),
    path('earn/subscriptions/<str:user_id>/', EarnSubscriptionsView.as_view(), name='earn_subscriptions_slash'),
    path('earn/redeem', EarnRedeemView.as_view(), name='earn_redeem'),
    path('earn/redeem/', EarnRedeemView.as_view(), name='earn_redeem_slash'),

    # Invest / Quantify
    path('invest/quantify-plans', InvestQuantifyPlansView.as_view(), name='invest_quantify_plans'),
    path('invest/quantify-plans/', InvestQuantifyPlansView.as_view(), name='invest_quantify_plans_slash'),
    path('invest/quantify/buy', InvestQuantifyBuyView.as_view(), name='invest_quantify_buy'),
    path('invest/quantify/buy/', InvestQuantifyBuyView.as_view(), name='invest_quantify_buy_slash'),
    path('invest/pledges/<str:user_id>', InvestPledgesView.as_view(), name='invest_pledges'),
    path('invest/pledges/<str:user_id>/', InvestPledgesView.as_view(), name='invest_pledges_slash'),
    path('invest/pledge', InvestPledgeView.as_view(), name='invest_pledge'),
    path('invest/pledge/', InvestPledgeView.as_view(), name='invest_pledge_slash'),
    path('invest/redeem', InvestRedeemView.as_view(), name='invest_redeem'),
    path('invest/redeem/', InvestRedeemView.as_view(), name='invest_redeem_slash'),

    # KYC
    path('kyc/status/<str:user_id>', KYCStatusView.as_view(), name='kyc_status'),
    path('kyc/status/<str:user_id>/', KYCStatusView.as_view(), name='kyc_status_slash'),
    path('kyc/request', KYCRequestView.as_view(), name='kyc_request'),
    path('kyc/request/', KYCRequestView.as_view(), name='kyc_request_slash'),

    # VIP
    path('vip/status/<str:user_id>', VIPStatusView.as_view(), name='vip_status'),
    path('vip/status/<str:user_id>/', VIPStatusView.as_view(), name='vip_status_slash'),
    path('vip/upgrade', VIPUpgradeView.as_view(), name='vip_upgrade'),
    path('vip/upgrade/', VIPUpgradeView.as_view(), name='vip_upgrade_slash'),
    path('vip/records', VIPRecordsView.as_view(), name='vip_records'),
    path('vip/records/', VIPRecordsView.as_view(), name='vip_records_slash'),
    path('vip/team', VIPTeamView.as_view(), name='vip_team'),
    path('vip/team/', VIPTeamView.as_view(), name='vip_team_slash'),
    path('vip/rewards', VIPRewardsView.as_view(), name='vip_rewards'),
    path('vip/rewards/', VIPRewardsView.as_view(), name='vip_rewards_slash'),

    # Admin Backoffice
    path('admin/stats', AdminStatsView.as_view(), name='admin_stats'),
    path('admin/stats/', AdminStatsView.as_view(), name='admin_stats_slash'),
    path('admin/users', AdminUsersView.as_view(), name='admin_users'),
    path('admin/users/', AdminUsersView.as_view(), name='admin_users_slash'),
    path('admin/withdrawals', AdminWithdrawalsView.as_view(), name='admin_withdrawals'),
    path('admin/withdrawals/', AdminWithdrawalsView.as_view(), name='admin_withdrawals_slash'),
    path('admin/withdrawals/<str:uuid>/<str:action>', AdminWithdrawalActionView.as_view(), name='admin_withdrawal_action'),
    path('admin/withdrawals/<str:uuid>/<str:action>/', AdminWithdrawalActionView.as_view(), name='admin_withdrawal_action_slash'),
    path('admin/user/<str:userId>/fund', AdminFundUserView.as_view(), name='admin_fund_user'),
    path('admin/user/<str:userId>/fund/', AdminFundUserView.as_view(), name='admin_fund_user_slash'),
    path('admin/user/<str:userId>/kyc-application', AdminKycApplicationView.as_view(), name='admin_kyc_application'),
    path('admin/user/<str:userId>/kyc-application/', AdminKycApplicationView.as_view(), name='admin_kyc_application_slash'),
    path('admin/user/<str:userId>/<str:field>', AdminUserUpdateView.as_view(), name='admin_user_update'),
    path('admin/user/<str:userId>/<str:field>/', AdminUserUpdateView.as_view(), name='admin_user_update_slash'),
    path('admin/audit-log', AdminAuditLogView.as_view(), name='admin_audit_log'),
    path('admin/audit-log/', AdminAuditLogView.as_view(), name='admin_audit_log_slash'),
]
