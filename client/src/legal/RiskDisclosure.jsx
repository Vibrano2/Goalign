import React from 'react';
import { ShieldAlert, AlertTriangle, FileText, CheckCircle2 } from 'lucide-react';
import COMPLIANCE_CONFIG from '../config/complianceConfig';

const RiskDisclosure = () => {
  return (
    <div className="bg-background min-h-screen pb-20">
      {/* Header */}
      <div className="bg-primary text-white pt-20 pb-16 px-4">
        <div className="container mx-auto max-w-4xl text-center">
          <div className="inline-flex items-center gap-2 bg-amber-500/20 text-amber-300 px-3 py-1 rounded-full text-xs font-semibold uppercase tracking-wider mb-4 border border-amber-500/30">
            <ShieldAlert size={14} />
            <span>Important Risk Disclosure</span>
          </div>
          <h1 className="text-3xl md:text-5xl font-extrabold mb-4">Risk Disclosure Statement</h1>
          <p className="text-blue-100 text-sm max-w-2xl mx-auto">
            Please read this comprehensive risk disclosure before trading digital assets or participating in Goalign yield and pledge products.
          </p>
        </div>
      </div>

      <div className="container mx-auto max-w-4xl px-4 -mt-8 relative z-10">
        <div className="bg-white rounded-2xl shadow-xl p-8 md:p-12 border border-blue-50 text-secondary leading-relaxed space-y-8">
          
          {/* Important Callout */}
          <div className="bg-amber-50 border-l-4 border-amber-500 p-5 rounded-r-xl">
            <h3 className="text-base font-bold text-amber-900 mb-1 flex items-center gap-2">
              <AlertTriangle size={18} className="text-amber-600" />
              General Warning on Loss of Principal
            </h3>
            <p className="text-xs text-amber-800 leading-relaxed">
              Digital asset trading and yield-generating strategies involve a high degree of financial risk, including the possible loss of your entire principal. Digital assets are not legal tender, are not backed by any government, and are not protected by FDIC, SIPC, or any other deposit insurance scheme.
            </p>
          </div>

          <div>
            <h2 className="text-xl font-bold text-primary mb-3">1. Market Volatility & Price Fluctuations</h2>
            <p className="text-sm text-gray-700">
              The prices of digital assets fluctuate substantially within short periods. Extreme price volatility can result in rapid and substantial losses. Past performance, trailing returns, and historical volatility metrics do not indicate or guarantee future results.
            </p>
          </div>

          <div>
            <h2 className="text-xl font-bold text-primary mb-3">2. Yield Strategies & Earn Products</h2>
            <p className="text-sm text-gray-700 mb-3">
              Yields advertised on the Goalign platform (including Yield Strategies and Pledge Vaults) are variable estimates and are not guaranteed. Rates fluctuate continuously based on order book depth, market spreads, protocol staking parameters, and exchange liquidity conditions.
            </p>
            <ul className="list-disc pl-5 space-y-1.5 text-xs text-gray-600">
              <li><strong>No Principal Protection:</strong> Principal deposits in yield strategies are at risk. No strategy on Goalign is guaranteed or insured.</li>
              <li><strong>Lock-Up & Liquidity Limits:</strong> Strategies require committed capital for designated terms. Early redemptions are subject to administrative fees and potential forfeiture of accrued rewards.</li>
              <li><strong>Delta-Neutral Basis Risks:</strong> Market-neutral or basis arbitrage strategies may suffer losses during market decoupling, liquidation cascades, or prolonged exchange downtime.</li>
            </ul>
          </div>

          <div>
            <h2 className="text-xl font-bold text-primary mb-3">3. Smart Contract, Protocol & Custody Risks</h2>
            <p className="text-sm text-gray-700">
              Software protocols, decentralized applications, and consensus mechanisms are susceptible to software vulnerabilities, cyber-attacks, network congestion, and unexpected hard forks. While Goalign implements multi-party computation (MPC) and segregated cold storage architectures, unauthorized breaches or protocol exploits can lead to partial or total asset loss.
            </p>
          </div>

          <div>
            <h2 className="text-xl font-bold text-primary mb-3">4. Counterparty & Venue Risks</h2>
            <p className="text-sm text-gray-700">
              To execute automated strategies and provide market liquidity, Goalign interacts with vetted third-party centralized exchanges, market makers, and liquidity venues. The insolvency, operational freeze, or regulatory seizure of any partner venue poses direct counterparty risk to underlying allocations.
            </p>
          </div>

          <div>
            <h2 className="text-xl font-bold text-primary mb-3">5. Regulatory & Jurisdictional Restrictions</h2>
            <p className="text-sm text-gray-700">
              Digital asset regulatory frameworks continue to evolve globally. Legal or regulatory actions may restrict or eliminate the availability of certain digital asset services in specific jurisdictions. Users are solely responsible for ensuring that their use of Goalign complies with local laws, tax reporting duties, and regulatory mandates.
            </p>
          </div>

          <div>
            <h2 className="text-xl font-bold text-primary mb-3">6. No Investment, Tax, or Legal Advice</h2>
            <p className="text-sm text-gray-700">
              All materials, documentation, and market figures published on Goalign are for informational purposes only. Goalign does not provide financial planning, tax counsel, or investment advice. You should independently assess your risk tolerance and consult certified advisors before engaging in digital asset activities.
            </p>
          </div>

          {/* Legal sign-off footer */}
          <div className="pt-6 border-t border-gray-100 text-xs text-gray-500 space-y-2">
            <p><strong>Entity:</strong> {COMPLIANCE_CONFIG.company.legalName}</p>
            <p><strong>Regulatory Status:</strong> {COMPLIANCE_CONFIG.company.registrationStatus}</p>
            <p>Last Revised: October 2026. Approved for publication subject to final compliance audit.</p>
          </div>

        </div>
      </div>
    </div>
  );
};

export default RiskDisclosure;
