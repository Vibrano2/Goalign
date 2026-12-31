import React from 'react';
import { Link } from 'react-router-dom';

const Footer = () => {
  return (
    <footer className="bg-[#070B19] text-white pt-14 pb-24 md:pb-12 mt-auto border-t border-slate-800/80 relative z-10 w-full max-w-full overflow-x-clip">
      <div className="mx-auto w-full max-w-7xl px-4 min-w-0">
        <div className="grid grid-cols-1 md:grid-cols-4 gap-8 mb-12">
          <div>
            <Link to="/" className="inline-block mb-6">
              <img src="/logo.svg?v=20261227" alt="Goalign" className="h-10 opacity-90 hover:opacity-100 transition" />
            </Link>
            <p className="text-sm text-white/60 mb-4 leading-relaxed pr-4">
              View digital asset markets and manage your account. Crypto is volatile and you can lose money. Some features may be gated or unavailable.
            </p>
            <p className="text-sm text-white/60 leading-relaxed pr-4">
              Operating entity details are to be published before launch.
            </p>
          </div>
          <div>
            <h4 className="font-semibold text-lg mb-6 text-white">Platform</h4>
            <ul className="space-y-4 text-sm text-white/60">
              <li><Link to="/trade" className="hover:text-accent transition">Spot Trading</Link></li>
              <li><Link to="/futures" className="hover:text-accent transition">Futures</Link></li>
              <li><Link to="/invest" className="hover:text-accent transition">Earn & Staking</Link></li>
              <li><Link to="/vip" className="hover:text-accent transition">VIP Program</Link></li>
            </ul>
          </div>
          <div>
            <h4 className="font-semibold text-lg mb-6 text-white">Support</h4>
            <ul className="space-y-4 text-sm text-white/60">
              <li><Link to="/help" className="hover:text-accent transition">Help Center</Link></li>
              <li><Link to="/help" className="hover:text-accent transition">Trading fees (see Help)</Link></li>
              <li><Link to="/coming-soon" className="hover:text-accent transition">API documentation (not yet available)</Link></li>
              <li><Link to="/coming-soon" className="hover:text-accent transition">Careers (no roles listed)</Link></li>
              <li><a href="mailto:support@goaling.us" className="hover:text-accent transition">Email support@goaling.us</a></li>
            </ul>
          </div>
          <div>
            <h4 className="font-semibold text-lg mb-6 text-white">Legal</h4>
            <ul className="space-y-4 text-sm text-white/60">
              <li><Link to="/terms" className="hover:text-accent transition">Terms of Service</Link></li>
              <li><Link to="/privacy" className="hover:text-accent transition">Privacy Policy</Link></li>
              <li><Link to="/aml" className="hover:text-accent transition">AML Policy (draft)</Link></li>
              <li><Link to="/risk" className="hover:text-accent transition">Risk Disclosure</Link></li>
              <li><Link to="/cookies" className="hover:text-accent transition">Cookie Policy</Link></li>
              <li><Link to="/refund" className="hover:text-accent transition">Refund Policy</Link></li>
              <li><Link to="/account-deletion" className="hover:text-accent transition">Account Deletion</Link></li>
            </ul>
          </div>
        </div>
        <div className="border-t border-white/10 pt-8 flex flex-col md:flex-row justify-between items-center gap-3 text-sm text-white/50">
          <p>&copy; {new Date().getFullYear()} Goalign. All rights reserved.</p>
          <p>Service status is not published here. If something is not working, email <a href="mailto:support@goaling.us" className="underline hover:text-accent">support@goaling.us</a>.</p>
        </div>
      </div>
    </footer>
  );
};
export default Footer;
