import React, { useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import useAuthStore from '../store/useAuthStore';
import { signOut } from 'firebase/auth';
import { auth } from '../firebase';
import { ShieldCheck, ChevronDown, Menu, X, Crown, User, LogOut } from 'lucide-react';

export default function Navigation() {
  const location = useLocation();
  const navigate = useNavigate();
  const { user, profile } = useAuthStore();
  const isAuthenticated = !!user;
  const [isMobileMenuOpen, setIsMobileMenuOpen] = useState(false);
  const [isLabsOpen, setIsLabsOpen] = useState(false);

  const isAdmin = profile?.is_admin || user?.email === 'admin@goalign.com';

  const isActive = (path) => location.pathname === path 
    ? 'text-[#00B4D8] font-bold border-b-2 border-[#00B4D8]' 
    : 'text-slate-300 hover:text-white transition-colors';

  const handleLogout = async () => {
    try {
      await signOut(auth);
      navigate('/');
    } catch (error) {
      console.error('Logout error:', error);
    }
  };

  return (
    <nav className="bg-[#070B19] border-b border-slate-800 text-white sticky top-0 z-50 shadow-xl backdrop-blur-md">
      <div className="max-w-7xl mx-auto px-4">
        <div className="flex items-center justify-between h-16">
          
          {/* Logo & Main Nav Links */}
          <div className="flex items-center space-x-4 lg:space-x-7">
            <Link to="/" className="flex items-center shrink-0">
              <img src="/logo.svg" alt="Goalign" className="h-9 lg:h-10" />
            </Link>
            
            <div className="hidden lg:flex items-center space-x-3 xl:space-x-5 text-xs xl:text-sm font-semibold whitespace-nowrap">
              <Link to="/" className={`pb-1 ${isActive('/')}`}>Markets</Link>
              <Link to="/trade" className={`pb-1 ${isActive('/trade')}`}>Spot</Link>
              <Link to="/futures" className={`pb-1 ${isActive('/futures')}`}>Futures</Link>
              <Link to="/options" className={`pb-1 ${isActive('/options')}`}>Options</Link>
              <Link to="/p2p" className={`pb-1 ${isActive('/p2p')}`}>P2P</Link>
              <Link to="/copytrade" className={`pb-1 ${isActive('/copytrade')}`}>Copy Trade</Link>
              <Link to="/earn" className={`pb-1 ${isActive('/earn')}`}>Earn</Link>

              {/* Labs Dropdown */}
              <div className="relative group py-1">
                <button 
                  onClick={() => setIsLabsOpen(!isLabsOpen)}
                  className="flex items-center gap-1 text-slate-300 hover:text-white transition-colors pb-1"
                >
                  <span>Labs</span>
                  <ChevronDown className="w-3.5 h-3.5 transition group-hover:rotate-180" />
                </button>
                <div className="absolute left-0 mt-2 w-44 bg-[#0D152D] border border-slate-800 rounded-xl shadow-2xl opacity-0 invisible group-hover:opacity-100 group-hover:visible transition-all duration-200 overflow-hidden z-50">
                  <Link to="/invest" className="block px-4 py-2.5 text-xs text-slate-300 hover:text-white hover:bg-[#131E3D] transition">
                    Quantify & Pledge
                  </Link>
                  <Link to="/yields" className="block px-4 py-2.5 text-xs text-slate-300 hover:text-white hover:bg-[#131E3D] transition">
                    DeFi Yield Curve
                  </Link>
                  <Link to="/plugin" className="block px-4 py-2.5 text-xs text-slate-300 hover:text-white hover:bg-[#131E3D] transition">
                    Custom Scripting
                  </Link>
                </div>
              </div>

              <Link to="/wallet" className={`pb-1 ${isActive('/wallet')}`}>Wallet</Link>
            </div>
          </div>

          {/* Right Header: Admin / Profile / Auth Actions */}
          <div className="flex items-center space-x-3">
            
            {/* Admin Console Quick Button */}
            {isAdmin && (
              <Link 
                to="/admin" 
                className="hidden md:flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-black bg-gradient-to-r from-amber-500/20 to-orange-500/20 text-amber-400 border border-amber-500/30 hover:border-amber-400 transition shadow-sm"
              >
                <ShieldCheck className="w-3.5 h-3.5" />
                <span>Admin Console</span>
              </Link>
            )}

            {isAuthenticated ? (
              <div className="flex items-center space-x-3">
                <Link 
                  to="/profile" 
                  className="flex items-center gap-2.5 px-2.5 py-1.5 rounded-xl hover:bg-[#0D152D] border border-transparent hover:border-slate-800 transition text-xs font-bold"
                >
                  <div className="w-8 h-8 rounded-full bg-gradient-to-tr from-[#131E3D] to-slate-700 border border-slate-600 flex items-center justify-center text-[#00B4D8] font-black text-sm">
                    {user?.displayName ? user.displayName.charAt(0).toUpperCase() : user?.email?.charAt(0).toUpperCase()}
                  </div>
                  <div className="hidden xl:block text-left">
                    <div className="text-white text-xs font-bold truncate max-w-[120px]">
                      {user?.displayName || user?.email?.split('@')[0]}
                    </div>
                    <div className="text-[10px] text-amber-400 font-mono">
                      VIP {profile?.vip_level ?? 0}
                    </div>
                  </div>
                </Link>

                <button 
                  onClick={handleLogout} 
                  className="hidden md:flex items-center gap-1 text-slate-400 hover:text-red-400 text-xs font-semibold px-2 py-1 transition"
                  title="Sign Out"
                >
                  <LogOut className="w-3.5 h-3.5" />
                </button>
              </div>
            ) : (
              <div className="flex items-center space-x-2">
                <Link 
                  to="/login" 
                  className="text-slate-300 hover:text-white text-xs font-bold px-3 py-1.5 transition"
                >
                  Log In
                </Link>
                <Link 
                  to="/register" 
                  className="bg-[#00B4D8] hover:bg-[#00B4D8]/90 text-slate-950 px-4 py-1.5 rounded-xl text-xs font-black transition shadow-lg shadow-[#00B4D8]/20"
                >
                  Sign Up
                </Link>
              </div>
            )}

            {/* Mobile menu toggle */}
            <div className="lg:hidden flex items-center ml-1">
              <button 
                onClick={() => setIsMobileMenuOpen(!isMobileMenuOpen)} 
                className="text-slate-300 hover:text-white p-1.5 rounded-lg focus:outline-none"
              >
                {isMobileMenuOpen ? <X className="w-6 h-6" /> : <Menu className="w-6 h-6" />}
              </button>
            </div>
          </div>
        </div>
      </div>

      {/* Mobile Drawer Menu */}
      {isMobileMenuOpen && (
        <div className="lg:hidden bg-[#0D152D] border-t border-slate-800 px-4 pt-3 pb-6 space-y-2">
          <Link to="/" onClick={() => setIsMobileMenuOpen(false)} className="block py-2 text-sm font-semibold text-slate-200">Markets</Link>
          <Link to="/trade" onClick={() => setIsMobileMenuOpen(false)} className="block py-2 text-sm font-semibold text-slate-200">Spot Trading</Link>
          <Link to="/futures" onClick={() => setIsMobileMenuOpen(false)} className="block py-2 text-sm font-semibold text-slate-200">Derivatives Futures</Link>
          <Link to="/options" onClick={() => setIsMobileMenuOpen(false)} className="block py-2 text-sm font-semibold text-slate-200">Options Terminal</Link>
          <Link to="/p2p" onClick={() => setIsMobileMenuOpen(false)} className="block py-2 text-sm font-semibold text-slate-200">P2P Escrow Market</Link>
          <Link to="/copytrade" onClick={() => setIsMobileMenuOpen(false)} className="block py-2 text-sm font-semibold text-slate-200">Copy Trading</Link>
          <Link to="/earn" onClick={() => setIsMobileMenuOpen(false)} className="block py-2 text-sm font-semibold text-slate-200">Staking & Earn</Link>
          <Link to="/invest" onClick={() => setIsMobileMenuOpen(false)} className="block py-2 text-sm font-semibold text-slate-200">Quantify & Pledge</Link>
          <Link to="/wallet" onClick={() => setIsMobileMenuOpen(false)} className="block py-2 text-sm font-semibold text-slate-200">Wallet Liquidity</Link>

          {isAdmin && (
            <Link to="/admin" onClick={() => setIsMobileMenuOpen(false)} className="block py-2 text-sm font-black text-amber-400">
              Backoffice Admin Console
            </Link>
          )}

          <div className="pt-4 border-t border-slate-800">
            {isAuthenticated ? (
              <div className="space-y-2">
                <Link to="/profile" onClick={() => setIsMobileMenuOpen(false)} className="block py-2 text-sm font-bold text-[#00B4D8]">My Profile & Security</Link>
                <Link to="/vip" onClick={() => setIsMobileMenuOpen(false)} className="block py-2 text-sm font-bold text-amber-400">VIP Club & Limits</Link>
                <button 
                  onClick={() => { handleLogout(); setIsMobileMenuOpen(false); }} 
                  className="w-full text-left py-2 text-sm font-bold text-red-400"
                >
                  Sign Out
                </button>
              </div>
            ) : (
              <div className="grid grid-cols-2 gap-2 pt-2">
                <Link to="/login" onClick={() => setIsMobileMenuOpen(false)} className="text-center py-2 text-xs font-bold bg-[#131E3D] rounded-lg text-white">Log In</Link>
                <Link to="/register" onClick={() => setIsMobileMenuOpen(false)} className="text-center py-2 text-xs font-bold bg-[#00B4D8] text-slate-950 rounded-lg">Sign Up</Link>
              </div>
            )}
          </div>
        </div>
      )}
    </nav>
  );
}
