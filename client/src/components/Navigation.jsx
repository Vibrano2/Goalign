import { useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import useAuthStore from '../store/useAuthStore';
import { hasStoredToken, resolveAuthHeaderState } from '../utils/authTokens.js';

const Navigation = () => {
  const location = useLocation();
  const navigate = useNavigate();
  const { user, loading, logout } = useAuthStore();
  const isAuthenticated = !!user;
  // While a stored session restores, show a neutral placeholder
  // instead of Log In/Sign Up (that flash reads as a logout).
  const authHeaderState = resolveAuthHeaderState({
    user,
    loading,
    hasStoredToken: hasStoredToken(),
  });
  const [isMobileMenuOpen, setIsMobileMenuOpen] = useState(false);
  const [isLabsOpen, setIsLabsOpen] = useState(false);

  const isActive = (path) =>
    location.pathname === path
      ? 'text-[#00B4D8] bg-[#00B4D8]/15 px-2.5 py-1.5 rounded-lg font-semibold'
      : 'text-slate-200 hover:text-white hover:bg-white/5 px-2.5 py-1.5 rounded-lg transition-colors duration-200';

  const handleLogout = async () => {
    try {
      await logout();
      navigate('/');
    } catch (error) {
      console.error('Logout error:', error);
    }
  };

  return (
    <nav className="bg-primary text-white sticky top-0 z-50 shadow-md w-full max-w-full overflow-x-clip">
      <div className="mx-auto w-full max-w-7xl px-4 min-w-0">
        <div className="flex items-center justify-between h-16">
          <div className="flex items-center space-x-4 lg:space-x-8">
            <Link to="/" className="flex items-center shrink-0">
              <img src="/logo.svg?v=20261227" alt="Goalign" className="h-10 lg:h-12" />
            </Link>
            
            <div className="hidden lg:flex items-center space-x-2 xl:space-x-3 text-[13px] xl:text-sm font-medium whitespace-nowrap">
              <Link to="/" className={isActive('/')}>Markets</Link>
              <Link to="/trade" className={isActive('/trade')}>Trade</Link>
              
              {/* Labs Dropdown */}
              <div className="relative group py-1" onMouseEnter={() => setIsLabsOpen(true)} onMouseLeave={() => setIsLabsOpen(false)}>
                <button type="button" aria-haspopup="true" aria-expanded={isLabsOpen} onClick={() => setIsLabsOpen((v) => !v)} onKeyDown={(e) => { if (e.key === 'Escape') setIsLabsOpen(false); }} className="flex items-center text-slate-200 hover:text-white hover:bg-white/5 px-2.5 py-1.5 rounded-lg transition-colors duration-200">
                  Labs
                  <svg className="ml-1 w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M19 9l-7 7-7-7"></path></svg>
                </button>
                <div className={`absolute left-0 mt-1 w-36 bg-[#001433] border border-blue-900 rounded-md shadow-xl transition-all duration-300 overflow-hidden ${isLabsOpen ? 'opacity-100 visible' : 'opacity-0 invisible'}`}>
                  <Link to="/yields" onClick={() => setIsLabsOpen(false)} className={`block px-4 py-2 text-sm hover:bg-blue-900 hover:bg-opacity-50 ${location.pathname === '/yields' ? 'text-[#00B4D8]' : 'text-white'}`}>Yields</Link>
                  <Link to="/options" onClick={() => setIsLabsOpen(false)} className={`block px-4 py-2 text-sm hover:bg-blue-900 hover:bg-opacity-50 ${location.pathname === '/options' ? 'text-[#00B4D8]' : 'text-white'}`}>Options</Link>
                  <Link to="/plugin" onClick={() => setIsLabsOpen(false)} className={`block px-4 py-2 text-sm hover:bg-blue-900 hover:bg-opacity-50 ${location.pathname === '/plugin' ? 'text-[#00B4D8]' : 'text-white'}`}>Custom Plugin</Link>
                </div>
              </div>

              <Link to="/futures" className={isActive('/futures')}>Derivatives</Link>
              <Link to="/earn" className={isActive('/earn')}>Earn</Link>
              <Link to="/wallet" className={isActive('/wallet')}>Wallet</Link>
            </div>
          </div>

          <div className="flex items-center space-x-4">
            
            <div className="flex items-center space-x-3 ml-2">
              {authHeaderState === 'restoring' ? (
                <div aria-hidden="true" className="flex items-center gap-2">
                  <div className="w-8 h-8 rounded-full bg-white/20 animate-pulse shrink-0" />
                  <div className="hidden lg:block h-4 w-20 rounded bg-white/20 animate-pulse" />
                </div>
              ) : isAuthenticated ? (
                <>
                  <Link to="/profile" className="flex items-center gap-2 text-white hover:text-accent text-sm font-medium whitespace-nowrap">
                    <div className="w-8 h-8 rounded-full bg-secondary flex items-center justify-center text-white font-bold shrink-0">
                      {user?.displayName ? user.displayName.charAt(0).toUpperCase() : user?.email?.charAt(0).toUpperCase()}
                    </div>
                    <span className="hidden lg:block whitespace-nowrap">{user?.displayName || 'My Profile'}</span>
                  </Link>
                  <button onClick={handleLogout} className="hidden md:block text-gray-300 hover:text-white text-sm font-medium ml-4">
                    Logout
                  </button>
                </>
              ) : (
                <>
                  <Link to="/login" className="hidden lg:block text-white hover:text-accent transition-colors duration-300 text-sm font-medium whitespace-nowrap">Log In</Link>
                  <Link to="/register" className="hidden lg:block bg-accent text-primary px-4 py-1.5 rounded-md text-sm font-bold hover:bg-opacity-100 hover:shadow-[0_0_15px_rgba(0,180,216,0.4)] hover:-translate-y-0.5 transition-all duration-300 whitespace-nowrap">
                    Sign Up
                  </Link>
                </>
              )}
            </div>

            {/* Mobile menu button */}
            <div className="lg:hidden flex items-center ml-2">
              <button
                type="button"
                aria-label={isMobileMenuOpen ? 'Close menu' : 'Open menu'}
                aria-expanded={isMobileMenuOpen}
                aria-controls="mobile-menu"
                onClick={() => setIsMobileMenuOpen(!isMobileMenuOpen)}
                className="text-white hover:text-accent focus:outline-none"
              >
                <svg className="h-6 w-6" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                  {isMobileMenuOpen ? (
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
                  ) : (
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M4 6h16M4 12h16M4 18h16" />
                  )}
                </svg>
              </button>
            </div>
          </div>
        </div>
      </div>

      {/* Mobile Menu Dropdown */}
      {isMobileMenuOpen && (
        <div id="mobile-menu" className="lg:hidden bg-primary border-t border-gray-700">
          <div className="px-2 pt-2 pb-3 space-y-1 sm:px-3 flex flex-col">
            {[
              { to: '/', label: 'Markets' },
              { to: '/trade', label: 'Trade' },
              { to: '/futures', label: 'Derivatives' },
              { to: '/options', label: 'Options' },
              { to: '/earn', label: 'Earn' },
              { to: '/yields', label: 'Yields' },
              { to: '/wallet', label: 'Wallet' },
              { to: '/plugin', label: 'Custom Plugin' },
            ].map((item) => (
              <Link
                key={item.to}
                to={item.to}
                aria-current={location.pathname === item.to ? 'page' : undefined}
                className={`px-3 py-2 rounded-md text-base font-medium ${location.pathname === item.to ? 'text-accent bg-white/5' : 'text-white'}`}
                onClick={() => setIsMobileMenuOpen(false)}
              >
                {item.label}
              </Link>
            ))}
            
            <div className="border-t border-gray-700 pt-4 pb-2 mt-4">
              {authHeaderState === 'restoring' ? (
                <div aria-hidden="true" className="px-3 py-2">
                  <div className="h-4 w-24 rounded bg-white/20 animate-pulse" />
                </div>
              ) : isAuthenticated ? (
                <>
                  <Link to="/profile" className="px-3 py-2 rounded-md text-base font-medium text-white hover:text-accent block" onClick={() => setIsMobileMenuOpen(false)}>Profile</Link>
                  <button onClick={() => { handleLogout(); setIsMobileMenuOpen(false); }} className="px-3 py-2 rounded-md text-base font-medium text-gray-300 hover:text-white w-full text-left">
                    Logout
                  </button>
                </>
              ) : (
                <div className="flex flex-col space-y-2 px-3">
                  <Link to="/login" className="text-white hover:text-accent text-base font-medium py-2" onClick={() => setIsMobileMenuOpen(false)}>Log In</Link>
                  <Link to="/register" className="bg-accent text-primary px-4 py-2 rounded-md text-base font-bold hover:bg-opacity-90 transition-colors text-center" onClick={() => setIsMobileMenuOpen(false)}>
                    Sign Up
                  </Link>
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </nav>
  );
};

export default Navigation;
