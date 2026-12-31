import React from 'react';
import { Link, useNavigate } from 'react-router-dom';

const ComingSoon = () => {
  const navigate = useNavigate();
  const goBack = () => {
    if (window.history.length > 1) navigate(-1);
    else navigate('/');
  };
  return (
    <div className="flex flex-col items-center justify-center min-h-[60vh] text-center px-4">
      <div className="w-24 h-24 bg-blue-50 rounded-full flex items-center justify-center text-secondary mb-6">
        <svg viewBox="0 0 24 24" width="48" height="48" stroke="currentColor" strokeWidth="2" fill="none" strokeLinecap="round" strokeLinejoin="round"><circle cx="12" cy="12" r="10"></circle><polyline points="12 6 12 12 16 14"></polyline></svg>
      </div>
      <h1 className="text-4xl font-bold text-primary mb-4">Not available yet</h1>
      <p className="text-secondary max-w-md mx-auto mb-8">
        This page is not available yet. Nothing here can be used or bought right now.
      </p>
      <div className="flex flex-wrap justify-center gap-3">
        <button onClick={goBack} className="bg-primary text-white px-6 py-3 rounded-lg font-bold hover:bg-opacity-90 transition">Go Back</button>
        <Link to="/" className="border border-secondary text-secondary px-6 py-3 rounded-lg font-bold hover:bg-blue-50 transition">Home</Link>
      </div>
    </div>
  );
};
export default ComingSoon;
