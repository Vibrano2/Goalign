import React from 'react';
import { Shield, Lock, Activity } from 'lucide-react';

const About = () => {
  return (
    <div className="bg-background min-h-screen pb-20">
      {/* Hero Section */}
      <div className="bg-primary text-white pt-24 pb-16 px-4 relative overflow-hidden">
        <div className="absolute top-0 right-0 w-96 h-96 bg-blue-500 rounded-full blur-[100px] opacity-20 -mr-20 -mt-20 z-0 pointer-events-none"></div>
        <div className="container mx-auto max-w-4xl relative z-10 text-center">
          <h1 className="text-4xl md:text-5xl font-bold mb-6">About Goalign</h1>
          <p className="text-xl text-blue-100 max-w-2xl mx-auto leading-relaxed">
            Goalign lets you view digital asset markets and manage a crypto account. Some features may be gated or unavailable, and crypto prices are volatile: you can lose money.
          </p>
        </div>
      </div>

      {/* Content Section */}
      <div className="container mx-auto max-w-4xl px-4 -mt-8 relative z-20">
        <div className="bg-white rounded-2xl shadow-xl p-8 md:p-12 border border-blue-50">
          
          <div className="grid grid-cols-1 md:grid-cols-3 gap-8 mb-16">
            <div className="text-center">
              <div className="w-16 h-16 bg-blue-50 text-secondary rounded-full flex items-center justify-center mx-auto mb-4">
                <Shield size={32} />
              </div>
              <h3 className="font-bold text-primary text-lg mb-2">Account security</h3>
              <p className="text-secondary text-sm">Use a strong, unique password and enable two-factor authentication where available. No platform can remove all risk.</p>
            </div>
            <div className="text-center">
              <div className="w-16 h-16 bg-blue-50 text-secondary rounded-full flex items-center justify-center mx-auto mb-4">
                <Activity size={32} />
              </div>
              <h3 className="font-bold text-primary text-lg mb-2">Markets in one place</h3>
              <p className="text-secondary text-sm">See market prices and account balances in one dashboard. Prices shown may be delayed or unavailable.</p>
            </div>
            <div className="text-center">
              <div className="w-16 h-16 bg-blue-50 text-secondary rounded-full flex items-center justify-center mx-auto mb-4">
                <Lock size={32} />
              </div>
              <h3 className="font-bold text-primary text-lg mb-2">Honest status</h3>
              <p className="text-secondary text-sm">Our operating entity and regulatory details are still to be published before launch. Do not rely on Goalign as a regulated service until they are.</p>
            </div>
          </div>

          <div className="prose prose-blue max-w-none text-secondary">
            <h2 className="text-2xl font-bold text-primary mb-4">Our Story</h2>
            <p className="mb-6 leading-relaxed">
              Goalign is being built as a straightforward way to follow digital asset markets and manage an account. We are still completing the legal and operational details required before a full launch, including publishing the operating entity.
            </p>
            <p className="mb-6 leading-relaxed">
              Features such as trading, earn products and copy trading may be limited, gated or unavailable depending on your account and location. Fees, where they apply, are shown in the product before you confirm. Nothing on Goalign is a promise of profit.
            </p>
            
            <h2 className="text-2xl font-bold text-primary mb-4 mt-8">Our Core Values</h2>
            <ul className="space-y-4">
              <li className="flex items-start">
                <span className="text-secondary mr-3 mt-1 font-bold">1.</span>
                <span><strong>User First:</strong> Every product decision we make starts with how it benefits our users.</span>
              </li>
              <li className="flex items-start">
                <span className="text-secondary mr-3 mt-1 font-bold">2.</span>
                <span><strong>Transparency:</strong> We aim to publish our entity, fees and product limits clearly, and to label anything unavailable as unavailable.</span>
              </li>
              <li className="flex items-start">
                <span className="text-secondary mr-3 mt-1 font-bold">3.</span>
                <span><strong>Care with money:</strong> Clear risk warnings come before growth claims. If a rate or feature is not confirmed, we say so.</span>
              </li>
            </ul>
          </div>
          
        </div>
      </div>
    </div>
  );
};

export default About;
