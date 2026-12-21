// TODO: All claims and figures must be verified and approved by legal/compliance before launch.

export const COMPLIANCE_CONFIG = {
  // Company & Regulatory Disclosures
  company: {
    legalName: 'Goalign Digital Assets LLC [TO BE COMPLETED BY LEGAL]',
    registrationStatus: 'Registration / Licensing Status: [TO BE COMPLETED BY LEGAL]',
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
      tooltip: 'Move balances instantly between your Spot, Futures, and Earn sub-accounts with zero fees.'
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

  // Platform Announcements / News Feed (Replacing simulated fake live trades)
  platformAnnouncements: [
    {
      id: 'ann-1',
      title: 'Platform Risk Disclosures & Yield Transparency Update',
      category: 'Compliance',
      timestamp: '2026-10-21 08:30 UTC',
      summary: 'Enhanced product risk sheets and fee schedules deployed across all earn strategies.',
      source: 'Goalign Compliance Desk'
    },
    {
      id: 'ann-2',
      title: 'Mainnet Custody Infrastructure Audit Completed',
      category: 'Security',
      timestamp: '2026-10-20 14:15 UTC',
      summary: 'Multi-party computation (MPC) key-management and cold storage audit passed with zero critical findings.',
      source: 'Security Engineering'
    },
    {
      id: 'ann-3',
      title: 'Scheduled System Maintenance Window',
      category: 'Operations',
      timestamp: '2026-10-19 11:00 UTC',
      summary: 'Completed database failover drills and network latency optimizations across US-East nodes.',
      source: 'Infrastructure Team'
    },
    {
      id: 'ann-4',
      title: 'Updated Anti-Money Laundering (AML) Guidelines',
      category: 'Regulatory',
      timestamp: '2026-10-18 09:00 UTC',
      summary: 'Annual AML/CFT policy refresh aligned with latest FATF Travel Rule requirements.',
      source: 'Legal Department'
    }
  ],

  // Yield Strategies Config (Audit-ready, clearly marked placeholder ranges with full risk breakdowns)
  yieldStrategies: [
    {
      id: 1,
      title: 'USDT Short-Duration Yield Strategy (1-Day)',
      days: 1,
      apyRange: '1.8% - 3.2% est.',
      min: 10,
      max: 200,
      availableCapacity: '$250,000 USDT',
      description: 'Short-duration automated order routing strategy that seeks to capture micro-spreads across spot digital asset liquidity venues.',
      howYieldIsGenerated: 'Yield is generated through high-speed order matching, maker rebate capture, and short-term liquidity provision. Returns fluctuate with market volume and spread widths.',
      keyRisks: {
        market: 'Sudden liquidity dry-ups or exchange circuit breakers may widen spreads, temporarily lowering accrued yield.',
        counterparty: 'Capital is allocated across vetted trading venues; failure of any venue poses credit risk.',
        smartContract: 'Custody smart contracts and API settlement layers could experience code bugs or network partitions.',
        liquidity: 'Funds are locked for 1 calendar day. Early exit is subject to a 1.5% administrative fee.',
        platform: 'Technical interruptions in our internal order routing engine may temporarily pause strategy execution.'
      },
      fees: 'Management Fee: 0.15% annualized | Early Exit Fee: 1.50% | Performance Fee: 0%',
      earlyWithdrawalTerms: 'Permitted upon 24-hour notice. Forfeits all accrued yield for the cycle and incurs a 1.50% administrative penalty.',
      termsLink: '/terms'
    },
    {
      id: 2,
      title: 'USDT Managed Liquidity Strategy (2-Day)',
      days: 2,
      apyRange: '2.2% - 4.0% est.',
      min: 100,
      max: 1000,
      availableCapacity: '$500,000 USDT',
      description: 'Two-day liquidity deployment providing non-directional inventory to automated market-making pools on major centralized and decentralized venues.',
      howYieldIsGenerated: 'Generated via liquidity provider transaction fees and venue maker incentives. Returns are calculated daily on a variable basis.',
      keyRisks: {
        market: 'Asymmetric trading volume spikes can reduce fee income or cause temporary impermanent loss on paired pools.',
        counterparty: 'Venue insolvency or withdrawal halts at external liquidity pools.',
        smartContract: 'Automated market making smart contract vulnerabilities.',
        liquidity: 'Fixed 2-day lock period before scheduled return of principal.',
        platform: 'Infrastructure outages or bridging latency between trading ledgers.'
      },
      fees: 'Management Fee: 0.20% annualized | Early Exit Fee: 1.50% | Performance Fee: 0%',
      earlyWithdrawalTerms: 'Redemption before 48 hours requires manual verification, forfeiting unaccrued earnings with a 1.50% fee.',
      termsLink: '/terms'
    },
    {
      id: 3,
      title: 'USDT Cross-Exchange Arbitrage Strategy (30-Day)',
      days: 30,
      apyRange: '3.5% - 6.2% est.',
      min: 500,
      max: 5000,
      availableCapacity: '$1,200,000 USDT',
      description: 'Systematic delta-neutral arbitrage between spot and quarterly futures contracts across global exchanges.',
      howYieldIsGenerated: 'Yield is harvested from the positive basis rate between spot prices and derivative contracts, combined with cross-venue pricing discrepancies.',
      keyRisks: {
        market: 'Basis spread compression or inversion (backwardation) can reduce or eliminate expected yield.',
        counterparty: 'Exchange margin custody risk and derivative counterparty clearing failures.',
        smartContract: 'Protocol execution layer vulnerabilities.',
        liquidity: '30-day committed capital. Rebalancing occurs on a weekly basis.',
        platform: 'API outages during high-volatility events impacting hedge leg execution.'
      },
      fees: 'Management Fee: 0.25% annualized | Early Exit Fee: 2.00% | Performance Fee: 0%',
      earlyWithdrawalTerms: 'Early exit allowed at 15-day milestone with 2.00% administrative cost and forfeiture of interest for the remainder.',
      termsLink: '/terms'
    },
    {
      id: 4,
      title: 'USDT High-Frequency Core Strategy (90-Day)',
      days: 90,
      apyRange: '4.5% - 7.8% est.',
      min: 1000,
      max: 10000,
      availableCapacity: '$2,500,000 USDT',
      description: 'Institutional-grade quantitative model deploying algorithmic statistical arbitrage across spot order books.',
      howYieldIsGenerated: 'Yield is derived from statistical mean-reversion trading algorithms with millisecond order placement and delta-neutral hedging.',
      keyRisks: {
        market: 'Extreme regime shifts and market decoupling rendering statistical models temporarily ineffective.',
        counterparty: 'Multi-broker clearing firm credit risk and custody partition risk.',
        smartContract: 'Not applicable to proprietary off-chain algorithmic execution.',
        liquidity: '90-day lock required for algorithmic capital efficiency.',
        platform: 'Colocation connectivity failures or network fiber degradation.'
      },
      fees: 'Management Fee: 0.30% annualized | Early Exit Fee: 2.50% | Performance Fee: 0%',
      earlyWithdrawalTerms: 'Early redemption subject to 7-day unwind window and a 2.50% early termination fee.',
      termsLink: '/terms'
    },
    {
      id: 5,
      title: 'USDT Institutional Alpha Allocation (180-Day)',
      days: 180,
      apyRange: '5.5% - 9.2% est.',
      min: 5000,
      max: 25000,
      availableCapacity: '$5,000,000 USDT',
      description: 'Multi-strategy allocation combining basis trading, liquidity provision, and low-volatility structured yield instruments.',
      howYieldIsGenerated: 'Blended yield from diversified institutional strategies designed to smooth returns across changing market market cycles.',
      keyRisks: {
        market: 'Prolonged market contraction or negative real interest rates impacting yield opportunities.',
        counterparty: 'Institutional OTC counterparties and prime broker clearing facilities.',
        smartContract: 'Secondary smart contract bridging risks.',
        liquidity: '180-day lock-up. Quarterly rebalancing and reporting.',
        platform: 'Cross-system reconciliation delays.'
      },
      fees: 'Management Fee: 0.35% annualized | Early Exit Fee: 3.00% | Performance Fee: 0%',
      earlyWithdrawalTerms: 'Early exit permitted only under documented financial hardship with 3.00% liquidation fee.',
      termsLink: '/terms'
    },
    {
      id: 6,
      title: 'USDT Premier Strategic Yield (360-Day)',
      days: 360,
      apyRange: '6.8% - 11.5% est.',
      min: 10000,
      max: 100000,
      availableCapacity: '$10,000,000 USDT',
      description: 'Long-term committed capital strategy maximizing returns through priority liquidity agreements and VIP institutional market-maker rebates.',
      howYieldIsGenerated: 'Earns top-tier exchange volume incentives, institutional borrowing fees, and fixed-term prime lending margins.',
      keyRisks: {
        market: 'Macroeconomic shifts, regulatory modifications, or systemic crypto-credit contraction.',
        counterparty: 'Comprehensive exposure to vetted institutional prime brokers and qualified custodians.',
        smartContract: 'Cold-storage and multi-sig vault protocol failure risks.',
        liquidity: '360-day capital lock-in. Strictest liquidity constraints.',
        platform: 'Long-term operational risk and regulatory compliance changes.'
      },
      fees: 'Management Fee: 0.40% annualized | Early Exit Fee: 3.50% | Performance Fee: 0%',
      earlyWithdrawalTerms: 'Early redemption requires 14-day notice, loss of accrued interest, and 3.50% exit fee.',
      termsLink: '/terms'
    }
  ],

  // Pledge Products (Audit-ready variable estimates)
  pledgeProducts: [
    {
      asset: 'USDT',
      apyRange: '3.0% - 5.5% est.',
      min: 10,
      icon: '₮',
      color: 'text-emerald-400',
      description: 'Stablecoin liquid staking vault providing steady variable yields from collateralized DeFi lending protocols.'
    },
    {
      asset: 'BTC',
      apyRange: '1.2% - 2.8% est.',
      min: 0.001,
      icon: '₿',
      color: 'text-amber-400',
      description: 'Native Bitcoin yield through institutional over-collateralized borrowing and covered call strategies.'
    },
    {
      asset: 'ETH',
      apyRange: '2.5% - 4.2% est.',
      min: 0.01,
      icon: 'Ξ',
      color: 'text-cyan-400',
      description: 'Ethereum consensus layer validation rewards combined with execution-layer MEV priority fees.'
    }
  ]
};

export default COMPLIANCE_CONFIG;
