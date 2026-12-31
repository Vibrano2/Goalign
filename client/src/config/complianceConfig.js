// TODO: All claims and figures must be verified and approved by legal/compliance before launch.

export const COMPLIANCE_CONFIG = {
  // Company & Regulatory Disclosures
  company: {
    legalName: 'Entity details to be published before launch',
    registrationStatus: 'Regulatory status to be published before launch',
    jurisdictionNotice: 'Products and services are available only in permitted jurisdictions. Not available to residents where prohibited by local laws or sanction lists.',
    nonInvestmentAdvice: 'This content is provided for informational purposes only and does not constitute investment, financial, legal, or tax advice. You should consult your own financial or legal advisors before making any digital asset transactions.',
    riskBannerHome: 'Digital asset trading involves substantial risk, including loss of principal. Not FDIC or SIPC insured.',
    riskBannerEarn: 'Digital asset products involve substantial risk, including loss of principal. Returns are variable and not guaranteed. Not FDIC or SIPC insured.',
    trailingPerformanceDisclaimer: 'Based on trailing 30-day performance. Past performance does not indicate future results.',
    capitalAtRiskNotice: 'Capital at Risk: Yes. You may lose some or all of your deposit.',
    footerTagline: 'Providing digital asset trading infrastructure with transparent market access and disclosed risk parameters.'
  },

  // Home Hero Copy
  hero: {
    title: 'Buy, trade, and hold digital assets',
    subtitle: 'Buy, sell, and hold digital assets. Prices and yields vary and are not guaranteed.',
    primaryCta: { label: 'Explore Markets', path: '/markets' },
    secondaryCta: { label: 'View Earn Products', path: '/earn' }
  },

  // Quick Actions Config (with 1-line tooltips and compliant targets)
  quickActions: [
    {
      id: 'deposit',
      label: 'Deposit',
      path: '/wallet',
      tooltip: 'Deposit digital assets into your custodial wallet balance to fund your account.'
    },
    {
      id: 'withdraw',
      label: 'Withdraw',
      path: '/wallet',
      tooltip: 'Withdraw digital assets to external blockchain addresses subject to network confirmations.'
    },
    {
      id: 'transfer',
      label: 'Transfer',
      path: '/wallet',
      tooltip: 'Move balances between your Spot, Futures, and Earn sub-accounts. Any fee is shown before you confirm.'
    },
    {
      id: 'vip',
      label: 'VIP Plans',
      path: '/vip',
      tooltip: 'Tiered trading fee discounts based on 30-day volume brackets. No return guarantees.'
    }
  ],

  // Market Table Config & Fallbacks
  marketTable: {
    dataSourceCaption: 'Data source: CoinGecko API. Prices are indicative and may be delayed.',
    staleThresholdMs: 120000, // 2 minutes
    verifiedRetailCoins: [
      'bitcoin', 'ethereum', 'solana', 'ripple', 'cardano', 
      'avalanche-2', 'dogecoin', 'chainlink', 'polkadot', 'near'
    ]
  },

  // No platform announcements: do not publish audit/compliance
  // claims here unless they are real and legal-approved (audit M9).
  platformAnnouncements: []
};

export default COMPLIANCE_CONFIG;
