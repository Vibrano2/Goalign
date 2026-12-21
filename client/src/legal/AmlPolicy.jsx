import React from 'react';
import { ShieldCheck, FileCheck, AlertCircle } from 'lucide-react';
import COMPLIANCE_CONFIG from '../config/complianceConfig';

const AmlPolicy = () => {
  return (
    <div className="bg-background min-h-screen pb-20">
      <div className="bg-primary text-white pt-20 pb-16 px-4">
        <div className="container mx-auto max-w-4xl text-center">
          <div className="inline-flex items-center gap-2 bg-blue-500/20 text-cyan-300 px-3 py-1 rounded-full text-xs font-semibold uppercase tracking-wider mb-4 border border-blue-500/30">
            <ShieldCheck size={14} />
            <span>Compliance Program</span>
          </div>
          <h1 className="text-3xl md:text-5xl font-extrabold mb-4">Anti-Money Laundering (AML) & CFT Policy</h1>
          <p className="text-blue-100 text-sm max-w-2xl mx-auto">
            Our comprehensive framework to detect and prevent financial crime, money laundering, and terrorist financing.
          </p>
        </div>
      </div>

      <div className="container mx-auto max-w-4xl px-4 -mt-8 relative z-10">
        <div className="bg-white rounded-2xl shadow-xl p-8 md:p-12 border border-blue-50 text-secondary leading-relaxed space-y-8">
          
          <div>
            <h2 className="text-xl font-bold text-primary mb-3">1. Policy Objective & Scope</h2>
            <p className="text-sm text-gray-700">
              {COMPLIANCE_CONFIG.company.legalName} is committed to maintaining robust standards of Anti-Money Laundering (AML) and Counter-Financing of Terrorism (CFT). This policy applies to all users, accounts, transactions, and services offered on the Goalign platform.
            </p>
          </div>

          <div>
            <h2 className="text-xl font-bold text-primary mb-3">2. Customer Due Diligence (CDD) & KYC</h2>
            <p className="text-sm text-gray-700 mb-3">
              To prevent fraudulent account origination and illicit financial flows, Goalign enforces a multi-tier Know Your Customer (KYC) program:
            </p>
            <ul className="list-disc pl-5 space-y-1.5 text-xs text-gray-600">
              <li><strong>Tier 1 Verification:</strong> Basic identity details and email verification.</li>
              <li><strong>Tier 2 Verification:</strong> Government-issued photo identification (passport, national ID, driver's license) and biometric liveness screening.</li>
              <li><strong>Enhanced Due Diligence (EDD):</strong> Proof of residential address, source of wealth declarations, and beneficial ownership verification for high-volume traders and corporate accounts.</li>
            </ul>
          </div>

          <div>
            <h2 className="text-xl font-bold text-primary mb-3">3. Sanctions & PEP Screening</h2>
            <p className="text-sm text-gray-700">
              All registered users and incoming/outgoing digital asset transactions are screened against global sanction watchlists, including the United States Office of Foreign Assets Control (OFAC), the United Nations Security Council, the European Union, and FATF high-risk jurisdictions. Goalign prohibits access from embargoed regions and sanctioned individuals.
            </p>
          </div>

          <div>
            <h2 className="text-xl font-bold text-primary mb-3">4. Transaction Monitoring & Suspicious Activity Reporting (SAR)</h2>
            <p className="text-sm text-gray-700">
              We employ automated blockchain analytics and behavioral transaction monitoring to identify irregular trading patterns, structuring, darknet entity exposures, and high-risk mixer interactions. When suspicious activity is detected, Goalign reserves the right to freeze funds and file Suspicious Activity Reports (SARs) with relevant financial intelligence units.
            </p>
          </div>

          <div>
            <h2 className="text-xl font-bold text-primary mb-3">5. Travel Rule Compliance</h2>
            <p className="text-sm text-gray-700">
              In accordance with FATF Recommendation 16 (the Travel Rule), Goalign obtains, verifies, and transmits required originator and beneficiary information on qualifying virtual asset transfers to peer institutions.
            </p>
          </div>

          <div className="pt-6 border-t border-gray-100 text-xs text-gray-500 space-y-2">
            <p><strong>Entity:</strong> {COMPLIANCE_CONFIG.company.legalName}</p>
            <p><strong>Compliance Officer Contact:</strong> compliance@goalign.com</p>
            <p>Last Revised: October 2026.</p>
          </div>

        </div>
      </div>
    </div>
  );
};

export default AmlPolicy;
