import React from 'react';
import { BrowserRouter as Router, Routes, Route } from 'react-router-dom';
import Navigation from './components/Navigation';
import BottomNav from './components/BottomNav';
import Footer from './components/Footer';
import Home from './info/Home';
import Trade from './trading/Trade';
import Futures from './trading/Futures';
import Invest from './earn/Invest';

import VIP from './account/VIP';
import Wallet from './wallet/Wallet';
import Earn from './earn/Earn';
import Profile from './account/Profile';
import Login from './auth/Login';
import Register from './auth/Register';
import ForgotPassword from './auth/ForgotPassword';
import VerifyEmail from './auth/VerifyEmail';
import useAuthStore from './store/useAuthStore';
import { Navigate } from 'react-router-dom';
import Admin from './admin/Admin';
import KYC from './account/KYC';
import Yields from './earn/Yields';
import Options from './trading/Options';
import CustomPlugin from './trading/CustomPlugin';
import P2P from './trading/P2P';
import CopyTrading from './trading/CopyTrading';
import ProtectedRoute from './components/ProtectedRoute';
import ComingSoon from './info/ComingSoon';
import About from './info/About';
import TermsOfService from './legal/TermsOfService';
import PrivacyPolicy from './legal/PrivacyPolicy';
import HelpCenter from './info/HelpCenter';
import ScrollToTop from './components/ScrollToTop';

function isAdminSubdomain() {
  if (typeof window === 'undefined') return false;
  const host = window.location.hostname.toLowerCase();
  const configured = (import.meta.env.VITE_ADMIN_HOST || '').toLowerCase().trim();
  if (configured && host === configured) return true;
  return host === 'admin.goaling.us' || host.startsWith('admin.');
}

function HomeGate() {
  const { user, loading } = useAuthStore();
  if (!loading && user && !user.email_verified) {
    return <Navigate to="/verify-email" replace />;
  }
  return <Home />;
}

function App() {
  if (isAdminSubdomain()) {
    return (
      <Router>
        <ScrollToTop />
        <div className="app-container min-h-screen bg-[#070B19] flex flex-col">
          <main className="flex-1 min-w-0 w-full max-w-full">
            <Routes>
              <Route path="/login" element={<Login />} />
              <Route path="/forgot-password" element={<ForgotPassword />} />
              <Route path="/verify-email" element={<VerifyEmail />} />
              <Route path="/" element={<ProtectedRoute requireAdmin><Admin /></ProtectedRoute>} />
              <Route path="*" element={<ProtectedRoute requireAdmin><Admin /></ProtectedRoute>} />
            </Routes>
          </main>
        </div>
      </Router>
    );
  }

  return (
    <Router>
      <ScrollToTop />
        <div className="app-container min-h-screen bg-background flex flex-col pb-16 md:pb-0 w-full max-w-full min-w-0 overflow-x-clip">
          <Navigation />
          <main className="flex-1">
            <Routes>
              <Route path="/" element={<HomeGate />} />
              
              {/* Protected Routes */}
              <Route path="/trade" element={<ProtectedRoute><Trade /></ProtectedRoute>} />
              <Route path="/futures" element={<ProtectedRoute><Futures /></ProtectedRoute>} />
              <Route path="/invest" element={<ProtectedRoute><Invest /></ProtectedRoute>} />

              <Route path="/vip" element={<ProtectedRoute><VIP /></ProtectedRoute>} />
              <Route path="/wallet" element={<ProtectedRoute><Wallet /></ProtectedRoute>} />
              <Route path="/earn" element={<ProtectedRoute><Earn /></ProtectedRoute>} />
              <Route path="/profile" element={<ProtectedRoute><Profile /></ProtectedRoute>} />
              <Route path="/kyc" element={<ProtectedRoute><KYC /></ProtectedRoute>} />
              <Route path="/yields" element={<ProtectedRoute><Yields /></ProtectedRoute>} />
              <Route path="/options" element={<ProtectedRoute><Options /></ProtectedRoute>} />
              <Route path="/plugin" element={<ProtectedRoute><CustomPlugin /></ProtectedRoute>} />
              <Route path="/p2p" element={<ProtectedRoute><P2P /></ProtectedRoute>} />
              <Route path="/copy-trading" element={<ProtectedRoute><CopyTrading /></ProtectedRoute>} />
              
              {/* Public Auth Routes */}
              <Route path="/login" element={<Login />} />
              <Route path="/register" element={<Register />} />
              <Route path="/verify-email" element={<VerifyEmail />} />
              <Route path="/forgot-password" element={<ForgotPassword />} />
              
              {/* Static Pages */}
              <Route path="/about" element={<About />} />
              <Route path="/terms" element={<TermsOfService />} />
              <Route path="/privacy" element={<PrivacyPolicy />} />
              <Route path="/help" element={<HelpCenter />} />
              
              {/* Catch-all for coming soon pages */}
              <Route path="/coming-soon" element={<ComingSoon />} />
              <Route path="*" element={<ComingSoon />} />
            </Routes>
          </main>
          <Footer />
          <BottomNav />
        </div>
    </Router>
  );
}

export default App;
