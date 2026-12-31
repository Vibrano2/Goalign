import React from 'react';
import { ShieldCheck } from 'lucide-react';
import { ENTITY_NOTICE } from './LegalLayout';

const AmlPolicy = () => {
  return (
    <div className="bg-background min-h-screen pb-20">
      <div className="bg-primary text-white pt-20 pb-16 px-4">
        <div className="container mx-auto max-w-4xl text-center">
          <div className="inline-flex items-center gap-2 bg-blue-500/20 text-cyan-300 px-3 py-1 rounded-full text-xs font-semibold uppercase tracking-wider mb-4 border border-blue-500/30">
            <ShieldCheck size={14} />
            <span>Draft policy</span>
          </div>
          <h1 className="text-3xl md:text-5xl font-extrabold mb-4">Anti-Money Laundering (AML) & CFT Policy</h1>
          <p className="text-blue-100 text-sm max-w-2xl mx-auto">
            Draft summary of the checks Goalign aims to apply. It is not a claim that a regulated AML programme is in place.
          </p>
        </div>
      </div>

      <div className="container mx-auto max-w-4xl px-4 -mt-8 relative z-10">
        <div className="bg-white rounded-2xl shadow-xl p-8 md:p-12 border border-blue-50 text-secondary leading-relaxed space-y-8">
          <div className="bg-amber-50 border-l-4 border-amber-500 p-4 rounded-r-xl text-sm text-amber-900">{ENTITY_NOTICE}</div>
          
          <div>
            <h2 className="text-xl font-bold text-primary mb-3">1. Policy Objective & Scope</h2>
            <p className="text-sm text-gray-700">
              Goalign aims to prevent its platform being used for money laundering or terrorist financing. This draft describes the checks we intend to apply to users, accounts and transactions. The operating entity and its regulatory status are to be published before launch, so this page must not be read as evidence of a regulated AML programme.
            </p>
          </div>

          <div>
            <h2 className="text-xl font-bold text-primary mb-3">2. Customer Due Diligence (CDD) & KYC</h2>
            <p className="text-sm text-gray-700 mb-3">
              To prevent fraudulent account origination and illicit financial flows, Goalign may ask for identity information before some features can be used. What is asked for can change:
            </p>
            <ul className="list-disc pl-5 space-y-1.5 text-xs text-gray-600">
              <li><strong>Tier 1 Verification:</strong> Basic identity details and email verification.</li>
              <li><strong>Document check:</strong> A government-issued photo identification document (passport, national ID, driver's license), where requested.</li>
              <li><strong>Extra checks:</strong> Proof of address or source-of-funds information may be requested for some accounts or transactions.</li>
            </ul>
          </div>

          <div>
            <h2 className="text-xl font-bold text-primary mb-3">3. Sanctions & PEP Screening</h2>
            <p className="text-sm text-gray-700">
              Accounts or transactions may be checked against sanctions and risk lists, and access may be refused or restricted where required or where risk is too high. Availability also depends on local law.
            </p>
          </div>

          <div>
            <h2 className="text-xl font-bold text-primary mb-3">4. Transaction Monitoring & Suspicious Activity Reporting (SAR)</h2>
            <p className="text-sm text-gray-700">
              Transactions may be reviewed for unusual patterns. Where activity looks suspicious, Goalign may restrict an account or transaction and, where required, report it to the relevant authority.
            </p>
          </div>

          <div>
            <h2 className="text-xl font-bold text-primary mb-3">5. Travel Rule Compliance</h2>
            <p className="text-sm text-gray-700">
              Where the law requires originator or beneficiary information for a transfer, Goalign may ask for it before processing the transfer.
            </p>
          </div>

          <div className="pt-6 border-t border-gray-100 text-xs text-gray-500 space-y-2">
            <p><strong>Entity:</strong> Entity details to be published before launch.</p>
            <p><strong>Contact:</strong>{' '}
              <a href="mailto:support@goaling.us" className="font-semibold text-secondary underline">support@goaling.us</a>
            </p>
          </div>

        </div>
      </div>
    </div>
  );
};

export default AmlPolicy;
