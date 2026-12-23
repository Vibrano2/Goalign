import { Navigate } from 'react-router-dom';
import useAuthStore from '../store/useAuthStore';

const ProtectedRoute = ({ children, requireAdmin = false }) => {
  const { user, loading } = useAuthStore();

  if (loading) {
    return (
      <div className="min-h-screen bg-background flex items-center justify-center">
        <div className="w-8 h-8 border-4 border-accent border-t-transparent rounded-full animate-spin"></div>
      </div>
    );
  }

  if (!user) {
    return <Navigate to="/login" replace />;
  }

  if (!user.email_verified) {
    return <Navigate to="/verify-email" replace />;
  }

  if (requireAdmin && !user.isAdmin) {
    return (
      <div className="min-h-screen bg-background flex items-center justify-center px-4">
        <div className="bg-white rounded-xl shadow-sm border border-blue-100 p-8 max-w-md text-center">
          <h1 className="text-xl font-extrabold text-primary mb-2">Admin access required</h1>
          <p className="text-sm text-secondary mb-6">
            Your account does not have admin access. If you believe this is a
            mistake, ask a platform admin to grant you the ADMIN role.
          </p>
          <a href="/" className="px-5 py-2.5 rounded-lg font-bold text-sm bg-[#03045E] text-white shadow">
            Back to home
          </a>
        </div>
      </div>
    );
  }

  return children;
};

export default ProtectedRoute;
