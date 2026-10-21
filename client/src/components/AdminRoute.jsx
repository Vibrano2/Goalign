import React, { useEffect, useState } from 'react';
import { Navigate, useLocation, Link } from 'react-router-dom';
import useAuthStore from '../store/useAuthStore';
import { ShieldAlert, ShieldCheck, ArrowLeft, Home, RefreshCw } from 'lucide-react';
import { API_BASE_URL } from '../utils/api';

const AdminRoute = ({ children }) => {
  const { user, profile, loading, profileLoading, fetchProfile } = useAuthStore();
  const location = useLocation();
  const [directVerifyLoading, setDirectVerifyLoading] = useState(false);
  const [isDirectAdmin, setIsDirectAdmin] = useState(null);

  // Secondary verification safeguard directly against backend if profile is not yet hydrated
  useEffect(() => {
    let isMounted = true;

    const verifyAdminStatus = async () => {
      if (!user) {
        setIsDirectAdmin(false);
        return;
      }

      // If profile already confirms admin, trust it immediately
      if (profile?.is_admin) {
        setIsDirectAdmin(true);
        return;
      }

      setDirectVerifyLoading(true);
      try {
        const res = await fetch(`${API_BASE_URL}/api/admin/users`, {
          headers: { 'x-user-uid': user.uid }
        });
        if (isMounted) {
          if (res.ok) {
            setIsDirectAdmin(true);
          } else {
            setIsDirectAdmin(false);
          }
        }
      } catch (err) {
        if (isMounted) {
          setIsDirectAdmin(profile?.is_admin || false);
        }
      } finally {
        if (isMounted) {
          setDirectVerifyLoading(false);
        }
      }
    };

    if (user && isDirectAdmin === null) {
      verifyAdminStatus();
    }
  }, [user, profile, isDirectAdmin]);

  // Loading state
  if (loading || (profileLoading && !profile) || directVerifyLoading) {
    return (
      <div className="min-h-screen bg-[#070B19] flex flex-col items-center justify-center text-white px-4">
        <div className="relative flex items-center justify-center mb-6">
          <div className="w-20 h-20 border-4 border-blue-500/20 border-t-[#00B4D8] rounded-full animate-spin"></div>
          <ShieldCheck className="w-8 h-8 text-[#00B4D8] absolute" />
        </div>
        <h2 className="text-xl font-bold tracking-tight text-white mb-2">Verifying Admin Authorization</h2>
        <p className="text-gray-400 text-sm max-w-sm text-center">
          Checking cryptographic privileges and enterprise backoffice permissions...
        </p>
      </div>
    );
  }

  // Not logged in -> redirect to login
  if (!user) {
    return <Navigate to="/login" state={{ from: location }} replace />;
  }

  // Check if admin is verified
  const hasAdminAccess = profile?.is_admin || isDirectAdmin === true;

  if (!hasAdminAccess) {
    return (
      <div className="min-h-screen bg-[#070B19] text-white flex items-center justify-center p-4">
        <div className="max-w-md w-full bg-[#0D152D] border border-red-500/30 rounded-2xl p-8 shadow-2xl text-center relative overflow-hidden backdrop-blur-xl">
          {/* Subtle glow effect */}
          <div className="absolute -top-24 -left-24 w-48 h-48 bg-red-500/10 rounded-full blur-3xl pointer-events-none" />
          <div className="absolute -bottom-24 -right-24 w-48 h-48 bg-blue-500/10 rounded-full blur-3xl pointer-events-none" />

          <div className="w-16 h-16 rounded-2xl bg-red-500/10 border border-red-500/20 flex items-center justify-center mx-auto mb-6 text-red-400 shadow-inner">
            <ShieldAlert className="w-8 h-8" />
          </div>

          <span className="inline-block px-3 py-1 bg-red-500/10 border border-red-500/30 text-red-400 text-xs font-bold uppercase tracking-widest rounded-full mb-3">
            403 - Restricted Area
          </span>

          <h1 className="text-2xl font-black tracking-tight text-white mb-2">
            Access Denied
          </h1>

          <p className="text-gray-400 text-sm leading-relaxed mb-6">
            Your account (<span className="text-gray-200 font-mono font-medium">{user.email}</span>) does not have staff or administrator privileges to view this portal.
          </p>

          <div className="flex flex-col sm:flex-row gap-3">
            <button
              onClick={() => {
                setIsDirectAdmin(null);
                fetchProfile(user);
              }}
              className="flex-1 px-4 py-2.5 bg-white/5 hover:bg-white/10 border border-white/10 rounded-xl text-sm font-semibold text-gray-300 hover:text-white transition flex items-center justify-center space-x-2"
            >
              <RefreshCw className="w-4 h-4" />
              <span>Retry</span>
            </button>
            <Link
              to="/trade"
              className="flex-1 px-4 py-2.5 bg-gradient-to-r from-[#00B4D8] to-[#0077B6] hover:brightness-110 rounded-xl text-sm font-bold text-white transition shadow-lg shadow-blue-500/20 flex items-center justify-center space-x-2"
            >
              <ArrowLeft className="w-4 h-4" />
              <span>Return to Trade</span>
            </Link>
          </div>
        </div>
      </div>
    );
  }

  return children;
};

export default AdminRoute;
