import React, { useState } from 'react';
import { Search, BookOpen, ShieldCheck, CreditCard, User, ChevronDown, ChevronUp } from 'lucide-react';
import { Link } from 'react-router-dom';

const HelpCenter = () => {
  const [openFaq, setOpenFaq] = useState(null);
  const [query, setQuery] = useState('');
  
  const faqs = [
    {
      question: "How long does KYC verification take?",
      answer: "Verification is reviewed manually and timing varies. We do not promise a completion time. Make sure your documents are clear and readable, and check your verification status in the app."
    },
    {
      question: "What are the fees for trading?",
      answer: "Fees depend on the product and your VIP level, and are shown in the product before you confirm. Trading is not zero-fee: check the fee shown on the trade screen and the VIP page for your level before trading."
    },
    {
      question: "How do I withdraw my funds to a bank account?",
      answer: "Fiat withdrawal availability depends on your region and account and may not be available. Where crypto withdrawal is enabled for an asset, you can withdraw to your own wallet from the Wallet page. Availability is shown there."
    },
    {
      question: "Is my cryptocurrency safe on Goalign?",
      answer: "No platform can guarantee safety. Crypto prices are volatile, accounts can be targeted by attackers, and balances held on a platform carry platform risk. Use a strong unique password, enable two-factor authentication where available, and only keep funds you can afford to lose. See the Risk Disclosure."
    },
    {
      question: "Are Earn, Invest and Copy Trading guaranteed?",
      answer: "No. Rates shown for earn, invest or copy products are illustrative or variable unless the product screen confirms otherwise at the time you act. Returns are not guaranteed, products may be gated or unavailable, and you can lose principal. See the Risk Disclosure."
    },
    {
      question: "How do I delete my account?",
      answer: "Account deletion is handled by support for now. Email support@goaling.us from your account email and ask for deletion. See the Account Deletion page for what to include."
    }
  ];
  const visibleFaqs = faqs.filter((faq) => {
    const q = query.trim().toLowerCase();
    return !q || faq.question.toLowerCase().includes(q) || faq.answer.toLowerCase().includes(q);
  });

  return (
    <div className="bg-background min-h-screen pb-20">
      {/* Hero Search Section */}
      <div className="bg-primary text-white pt-24 pb-20 px-4 relative overflow-hidden">
        <div className="absolute top-0 right-0 w-96 h-96 bg-accent rounded-full blur-[120px] opacity-20 -mr-20 -mt-20 z-0 pointer-events-none"></div>
        <div className="container mx-auto max-w-4xl relative z-10 text-center">
          <h1 className="text-4xl md:text-5xl font-bold mb-6">How can we help you?</h1>
          
          <div className="max-w-2xl mx-auto relative mt-8 shadow-2xl">
            <label htmlFor="help-search" className="sr-only">Search frequently asked questions</label>
            <input
              id="help-search"
              type="search"
              value={query}
              onChange={(e) => { setQuery(e.target.value); setOpenFaq(null); }}
              placeholder="Search frequently asked questions..."
              className="w-full px-6 py-5 rounded-2xl text-gray-800 text-lg focus:outline-none focus:ring-4 focus:ring-secondary/50 pr-16"
            />
            <span aria-hidden="true" className="absolute right-3 top-3 w-12 h-12 bg-primary rounded-xl flex items-center justify-center text-white">
              <Search size={24} />
            </span>
          </div>
        </div>
      </div>

      <div className="container mx-auto max-w-5xl px-4 -mt-10 relative z-20">
        {/* Categories */}
        <div className="grid grid-cols-1 md:grid-cols-4 gap-4 mb-12">
          {[
            { icon: <User size={24} />, title: "Account & Setup", desc: "Registration, Login, KYC", route: "/profile" },
            { icon: <CreditCard size={24} />, title: "Deposits & Withdrawals", desc: "Funding, Fiat, Crypto", route: "/wallet" },
            { icon: <BookOpen size={24} />, title: "Trading & Markets", desc: "Spot, Futures, Margin", route: "/trade" },
            { icon: <ShieldCheck size={24} />, title: "Security & Privacy", desc: "Verification, privacy, deletion", route: "/privacy" }
          ].map((cat, idx) => (
            <Link to={cat.route} key={idx} className="block bg-white p-6 rounded-2xl shadow-lg border border-blue-50 hover:-translate-y-1 transition cursor-pointer group">
              <div className="w-12 h-12 bg-blue-50 text-secondary rounded-full flex items-center justify-center mb-4 group-hover:bg-secondary group-hover:text-white transition">
                {cat.icon}
              </div>
              <h3 className="font-bold text-primary text-lg mb-1">{cat.title}</h3>
              <p className="text-secondary text-sm">{cat.desc}</p>
            </Link>
          ))}
        </div>

        {/* FAQ Section */}
        <div className="bg-white rounded-2xl shadow-xl p-8 md:p-12 border border-blue-50 mb-8">
          <h2 className="text-3xl font-bold text-primary mb-8 text-center">Frequently Asked Questions</h2>
          <div className="space-y-4 max-w-3xl mx-auto">
            {visibleFaqs.map((faq, idx) => (
              <div key={idx} className="border border-gray-100 rounded-xl overflow-hidden">
                <button
                  type="button"
                  aria-expanded={openFaq === idx}
                  aria-controls={`faq-panel-${idx}`}
                  onClick={() => setOpenFaq(openFaq === idx ? null : idx)}
                  className="w-full px-6 py-5 flex justify-between items-center bg-gray-50 hover:bg-blue-50 transition text-left"
                >
                  <span className="font-bold text-primary">{faq.question}</span>
                  {openFaq === idx ? <ChevronUp className="text-secondary" /> : <ChevronDown className="text-secondary" />}
                </button>
                {openFaq === idx && (
                  <div id={`faq-panel-${idx}`} className="px-6 py-5 bg-white text-secondary leading-relaxed border-t border-gray-100">
                    {faq.answer}
                  </div>
                )}
              </div>
            ))}
            {visibleFaqs.length === 0 && (
              <p className="text-center text-secondary py-6">No answers match your search. Try different words, or email support@goaling.us.</p>
            )}
          </div>
        </div>
        
        {/* Contact Support CTA */}
        <div className="bg-blue-50 rounded-2xl p-8 text-center border border-blue-100">
          <h3 className="text-2xl font-bold text-primary mb-3">Still need help?</h3>
          <p className="text-secondary mb-6 max-w-lg mx-auto">Email support and we will reply as soon as we can. Support hours are not guaranteed.</p>
          <a href="mailto:support@goaling.us" className="inline-block bg-secondary text-white px-8 py-3 rounded-lg font-bold hover:bg-opacity-90 transition shadow-[0_0_20px_rgba(0,180,216,0.3)]">
            Email support@goaling.us
          </a>
        </div>

      </div>
    </div>
  );
};

export default HelpCenter;
