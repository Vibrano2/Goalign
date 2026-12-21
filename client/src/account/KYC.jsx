import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import useAuthStore from '../store/useAuthStore';
import { API_BASE_URL } from '../utils/api';
import { 
  ShieldCheck, ShieldAlert, Clock, CheckCircle2, AlertTriangle,
  Upload, FileText, User, MapPin, ArrowRight, X, RefreshCw, Eye
} from 'lucide-react';

export default function KYC() {
  const { user } = useAuthStore();
  const navigate = useNavigate();
  
  const [status, setStatus] = useState('loading');
  const [error, setError] = useState(null);
  const [toast, setToast] = useState(null);
  const [activeStep, setActiveStep] = useState(1);
  
  // Form State
  const [formData, setFormData] = useState({
    fullName: '',
    dateOfBirth: '',
    country: '',
    state: '',
    city: '',
    postcode: '',
    street: '',
    idType: 'Passport',
    idDocument: null,
    fileName: ''
  });
  const [isSubmitting, setIsSubmitting] = useState(false);

  const showToast = (message, type = 'success') => {
    setToast({ message, type });
    setTimeout(() => setToast(null), 4000);
  };

  const fetchStatus = () => {
    if (!user) return;
    fetch(`${API_BASE_URL}/api/kyc/status/${user.uid}`)
      .then(res => res.json())
      .then(data => {
        if (data.status) {
          setStatus(data.status);
        } else {
          setStatus('unverified');
        }
      })
      .catch(err => {
        console.error(err);
        setStatus('error');
        setError('Failed to fetch verification status');
      });
  };

  useEffect(() => {
    fetchStatus();
  }, [user]);

  const handleImageUpload = (e) => {
    const file = e.target.files[0];
    if (file) {
      if (file.size > 5 * 1024 * 1024) {
        showToast('Image file too large. Max 5MB allowed.', 'error');
        return;
      }
      const reader = new FileReader();
      reader.onloadend = () => {
        setFormData(prev => ({
          ...prev,
          idDocument: reader.result,
          fileName: file.name
        }));
        showToast('Document image attached successfully');
      };
      reader.readAsDataURL(file);
    }
  };

  const requestVerification = async () => {
    const fullAddress = [
      formData.country,
      formData.city,
      formData.state,
      formData.postcode,
      formData.street
    ].filter(Boolean).join(', ');

    if (!formData.fullName || !formData.dateOfBirth || !formData.country || !formData.city || !formData.state || !formData.postcode || !formData.street || !formData.idDocument) {
      showToast('Please fill out all required fields and upload an ID document.', 'error');
      return;
    }

    setIsSubmitting(true);
    try {
      const res = await fetch(`${API_BASE_URL}/api/kyc/request`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ 
          user_id: user.uid,
          full_name: formData.fullName,
          date_of_birth: formData.dateOfBirth,
          address: fullAddress,
          id_type: formData.idType,
          id_document: formData.idDocument
        })
      });
      const data = await res.json();
      if (res.ok) {
        setStatus('pending');
        showToast('Verification request submitted successfully!');
      } else {
        showToast(data.error || 'Failed to submit verification request.', 'error');
      }
    } catch (err) {
      showToast('Network error submitting request.', 'error');
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen bg-[#070B19] text-white p-4 md:p-6 pb-24 font-sans">
      {/* Toast Notification */}
      {toast && (
        <div className={`fixed top-5 right-5 z-50 flex items-center gap-3 px-5 py-3 rounded-xl shadow-2xl backdrop-blur-md border ${
          toast.type === 'error' ? 'bg-red-500/20 border-red-500/50 text-red-200' : 'bg-emerald-500/20 border-emerald-500/50 text-emerald-200'
        }`}>
          {toast.type === 'error' ? <AlertTriangle className="w-5 h-5 text-red-400" /> : <CheckCircle2 className="w-5 h-5 text-emerald-400" />}
          <span className="text-sm font-semibold">{toast.message}</span>
          <button onClick={() => setToast(null)} className="ml-2 text-slate-400 hover:text-white">
            <X className="w-4 h-4" />
          </button>
        </div>
      )}

      <div className="max-w-4xl mx-auto space-y-6">
        
        {/* Header Hero */}
        <div className="text-center py-6">
          <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-[#00B4D8]/10 border border-[#00B4D8]/20 text-[#00B4D8] text-xs font-bold mb-3">
            <ShieldCheck className="w-4 h-4" />
            Compliance & Identity Verification
          </div>
          <h1 className="text-3xl font-black text-white tracking-tight">Identity Verification (KYC)</h1>
          <p className="text-sm text-slate-400 mt-2 max-w-xl mx-auto">
            Complete your institutional verification to unlock high-limit withdrawals ($500,000/day), VIP 1 tier privileges, and P2P merchant access.
          </p>
        </div>

        {/* Status Views */}
        {status === 'loading' && (
          <div className="bg-[#0D152D] rounded-2xl border border-slate-800 p-12 text-center shadow-xl">
            <RefreshCw className="w-8 h-8 animate-spin mx-auto text-[#00B4D8] mb-3" />
            <p className="text-sm text-slate-400">Loading your verification profile...</p>
          </div>
        )}

        {status === 'verified' && (
          <div className="bg-[#0D152D] rounded-2xl border border-emerald-500/30 p-8 md:p-12 text-center shadow-2xl relative overflow-hidden">
            <div className="w-20 h-20 bg-emerald-500/20 border border-emerald-500/40 text-emerald-400 rounded-full flex items-center justify-center mx-auto mb-6 shadow-lg shadow-emerald-500/10">
              <CheckCircle2 className="w-10 h-10" />
            </div>
            <h2 className="text-2xl font-black text-white mb-2">Account Fully Verified</h2>
            <p className="text-sm text-slate-400 max-w-md mx-auto mb-8">
              Your identity has been verified under global regulatory compliance standards. All trading, options, and high-limit liquidity features are active.
            </p>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 max-w-lg mx-auto mb-8 text-left">
              <div className="bg-[#131E3D] p-3.5 rounded-xl border border-slate-700/60">
                <div className="text-[10px] uppercase font-bold text-slate-400">Daily Withdrawal</div>
                <div className="text-sm font-black text-emerald-400 font-mono">$500,000 USDT</div>
              </div>
              <div className="bg-[#131E3D] p-3.5 rounded-xl border border-slate-700/60">
                <div className="text-[10px] uppercase font-bold text-slate-400">P2P Escrow</div>
                <div className="text-sm font-black text-white">Zero Fees</div>
              </div>
              <div className="bg-[#131E3D] p-3.5 rounded-xl border border-slate-700/60">
                <div className="text-[10px] uppercase font-bold text-slate-400">Account Tier</div>
                <div className="text-sm font-black text-[#00B4D8]">VIP Level 1</div>
              </div>
            </div>

            <button 
              onClick={() => navigate('/profile')}
              className="bg-[#00B4D8] hover:bg-[#00B4D8]/90 text-slate-950 px-8 py-3.5 rounded-xl font-black text-sm transition shadow-lg shadow-[#00B4D8]/20"
            >
              Return to Profile
            </button>
          </div>
        )}

        {status === 'pending' && (
          <div className="bg-[#0D152D] rounded-2xl border border-amber-500/30 p-8 md:p-12 text-center shadow-2xl">
            <div className="w-20 h-20 bg-amber-500/20 border border-amber-500/40 text-amber-400 rounded-full flex items-center justify-center mx-auto mb-6 animate-pulse">
              <Clock className="w-10 h-10" />
            </div>
            <h2 className="text-2xl font-black text-white mb-2">Verification Processing</h2>
            <p className="text-sm text-slate-400 max-w-md mx-auto mb-6">
              Your application has been received and is currently under institutional security review. Most reviews complete within 15 minutes.
            </p>

            <div className="bg-[#131E3D] max-w-md mx-auto rounded-xl p-4 border border-slate-700 text-xs text-slate-300 space-y-2 mb-8">
              <div className="flex justify-between">
                <span className="text-slate-400">Status:</span>
                <span className="font-bold text-amber-400">In Review</span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-400">Estimated SLA:</span>
                <span className="font-bold text-white">&lt; 15 Minutes</span>
              </div>
            </div>

            <div className="flex justify-center gap-4">
              <button 
                onClick={fetchStatus}
                className="bg-[#131E3D] hover:bg-slate-700/60 text-white px-6 py-3 rounded-xl font-bold text-xs border border-slate-700 transition flex items-center gap-2"
              >
                <RefreshCw className="w-4 h-4" />
                Refresh Status
              </button>
              <button 
                onClick={() => navigate('/profile')}
                className="bg-[#00B4D8] hover:bg-[#00B4D8]/90 text-slate-950 px-6 py-3 rounded-xl font-black text-xs transition"
              >
                Go to Profile
              </button>
            </div>
          </div>
        )}

        {(status === 'unverified' || status === 'rejected') && (
          <div className="space-y-6">
            
            {status === 'rejected' && (
              <div className="bg-red-500/10 border border-red-500/30 p-4 rounded-xl flex items-center gap-3 text-red-300 text-sm">
                <AlertTriangle className="w-5 h-5 text-red-400 shrink-0" />
                <span>Your previous verification was rejected. Please verify that your document is clear and matches your legal name, then resubmit.</span>
              </div>
            )}

            {/* Stepper Tabs */}
            <div className="grid grid-cols-2 gap-3 bg-[#0D152D] p-2 rounded-xl border border-slate-800">
              <button
                onClick={() => setActiveStep(1)}
                className={`py-3 rounded-lg text-xs font-bold transition flex items-center justify-center gap-2 ${
                  activeStep === 1 
                    ? 'bg-[#00B4D8] text-slate-950 shadow-md' 
                    : 'text-slate-400 hover:text-white'
                }`}
              >
                <User className="w-4 h-4" />
                1. Personal Details
              </button>
              <button
                onClick={() => setActiveStep(2)}
                className={`py-3 rounded-lg text-xs font-bold transition flex items-center justify-center gap-2 ${
                  activeStep === 2 
                    ? 'bg-[#00B4D8] text-slate-950 shadow-md' 
                    : 'text-slate-400 hover:text-white'
                }`}
              >
                <FileText className="w-4 h-4" />
                2. Identity Document
              </button>
            </div>

            {/* Step 1: Personal Details */}
            {activeStep === 1 && (
              <div className="bg-[#0D152D] rounded-2xl border border-slate-800 p-6 md:p-8 shadow-xl space-y-5">
                <h3 className="font-black text-lg text-white mb-2">Legal Personal Details</h3>
                
                <div>
                  <label className="text-xs font-bold text-slate-300 mb-1.5 block">Full Legal Name (as shown on ID)</label>
                  <input 
                    type="text" 
                    placeholder="e.g. John Alexander Doe"
                    value={formData.fullName}
                    onChange={e => setFormData({...formData, fullName: e.target.value})}
                    className="w-full bg-[#131E3D] border border-slate-700 rounded-xl px-4 py-3 text-white text-sm focus:outline-none focus:border-[#00B4D8]"
                  />
                </div>

                <div>
                  <label className="text-xs font-bold text-slate-300 mb-1.5 block">Date of Birth</label>
                  <input 
                    type="date" 
                    value={formData.dateOfBirth}
                    onChange={e => setFormData({...formData, dateOfBirth: e.target.value})}
                    className="w-full bg-[#131E3D] border border-slate-700 rounded-xl px-4 py-3 text-white text-sm focus:outline-none focus:border-[#00B4D8]"
                  />
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div>
                    <label className="text-xs font-bold text-slate-300 mb-1.5 block">Country of Citizenship</label>
                    <input 
                      type="text" 
                      placeholder="e.g. United States"
                      value={formData.country}
                      onChange={e => setFormData({...formData, country: e.target.value})}
                      className="w-full bg-[#131E3D] border border-slate-700 rounded-xl px-4 py-3 text-white text-sm focus:outline-none focus:border-[#00B4D8]"
                    />
                  </div>
                  <div>
                    <label className="text-xs font-bold text-slate-300 mb-1.5 block">State / Province</label>
                    <input 
                      type="text" 
                      placeholder="e.g. California"
                      value={formData.state}
                      onChange={e => setFormData({...formData, state: e.target.value})}
                      className="w-full bg-[#131E3D] border border-slate-700 rounded-xl px-4 py-3 text-white text-sm focus:outline-none focus:border-[#00B4D8]"
                    />
                  </div>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div>
                    <label className="text-xs font-bold text-slate-300 mb-1.5 block">City</label>
                    <input 
                      type="text" 
                      placeholder="e.g. San Francisco"
                      value={formData.city}
                      onChange={e => setFormData({...formData, city: e.target.value})}
                      className="w-full bg-[#131E3D] border border-slate-700 rounded-xl px-4 py-3 text-white text-sm focus:outline-none focus:border-[#00B4D8]"
                    />
                  </div>
                  <div>
                    <label className="text-xs font-bold text-slate-300 mb-1.5 block">Postal / ZIP Code</label>
                    <input 
                      type="text" 
                      placeholder="e.g. 94105"
                      value={formData.postcode}
                      onChange={e => setFormData({...formData, postcode: e.target.value})}
                      className="w-full bg-[#131E3D] border border-slate-700 rounded-xl px-4 py-3 text-white text-sm focus:outline-none focus:border-[#00B4D8]"
                    />
                  </div>
                </div>

                <div>
                  <label className="text-xs font-bold text-slate-300 mb-1.5 block">Street Address</label>
                  <input 
                    type="text" 
                    placeholder="e.g. 100 Market St, Suite 400"
                    value={formData.street}
                    onChange={e => setFormData({...formData, street: e.target.value})}
                    className="w-full bg-[#131E3D] border border-slate-700 rounded-xl px-4 py-3 text-white text-sm focus:outline-none focus:border-[#00B4D8]"
                  />
                </div>

                <div className="pt-4 flex justify-end">
                  <button
                    onClick={() => {
                      if (!formData.fullName || !formData.dateOfBirth || !formData.country || !formData.city || !formData.state || !formData.postcode || !formData.street) {
                        showToast('Please complete all personal fields before proceeding', 'error');
                        return;
                      }
                      setActiveStep(2);
                    }}
                    className="bg-[#00B4D8] hover:bg-[#00B4D8]/90 text-slate-950 font-black px-6 py-3 rounded-xl text-xs transition flex items-center gap-2"
                  >
                    Next: Upload Document
                    <ArrowRight className="w-4 h-4" />
                  </button>
                </div>
              </div>
            )}

            {/* Step 2: Document Upload */}
            {activeStep === 2 && (
              <div className="bg-[#0D152D] rounded-2xl border border-slate-800 p-6 md:p-8 shadow-xl space-y-5">
                <h3 className="font-black text-lg text-white mb-2">Government Issued Document</h3>

                <div>
                  <label className="text-xs font-bold text-slate-300 mb-1.5 block">Document Type</label>
                  <select 
                    value={formData.idType}
                    onChange={e => setFormData({...formData, idType: e.target.value})}
                    className="w-full bg-[#131E3D] border border-slate-700 rounded-xl px-4 py-3 text-white text-sm focus:outline-none focus:border-[#00B4D8]"
                  >
                    <option value="Passport">International Passport</option>
                    <option value="Driver's License">Driver's License</option>
                    <option value="National ID Card">National ID Card</option>
                    <option value="Residence Permit">Permanent Residence Permit</option>
                  </select>
                </div>

                {/* Upload Zone */}
                <div>
                  <label className="text-xs font-bold text-slate-300 mb-2 block">Upload Clear Document Photo (Max 5MB)</label>
                  <div className="border-2 border-dashed border-slate-700 rounded-2xl p-6 text-center hover:border-[#00B4D8] transition bg-[#131E3D]/40">
                    <input 
                      type="file" 
                      id="docUpload"
                      accept="image/*"
                      onChange={handleImageUpload}
                      className="hidden"
                    />
                    <label htmlFor="docUpload" className="cursor-pointer block">
                      <div className="w-12 h-12 rounded-full bg-[#00B4D8]/10 text-[#00B4D8] flex items-center justify-center mx-auto mb-3">
                        <Upload className="w-6 h-6" />
                      </div>
                      <span className="text-sm font-bold text-white block mb-1">Click to select photo or drag and drop</span>
                      <span className="text-xs text-slate-400">PNG, JPG, or WEBP up to 5MB</span>
                    </label>

                    {formData.idDocument && (
                      <div className="mt-4 p-3 bg-emerald-500/10 border border-emerald-500/30 rounded-xl flex items-center justify-between">
                        <div className="flex items-center gap-3">
                          <img src={formData.idDocument} alt="ID preview" className="w-10 h-10 object-cover rounded-lg border border-slate-700" />
                          <div className="text-left">
                            <span className="text-xs font-bold text-emerald-400 block">✓ Document Attached</span>
                            <span className="text-[11px] text-slate-400">{formData.fileName || 'document_image.jpg'}</span>
                          </div>
                        </div>
                        <button 
                          onClick={() => setFormData(prev => ({ ...prev, idDocument: null, fileName: '' }))}
                          className="text-slate-400 hover:text-red-400 p-1"
                        >
                          <X className="w-4 h-4" />
                        </button>
                      </div>
                    )}
                  </div>
                </div>

                <div className="pt-4 flex justify-between">
                  <button
                    onClick={() => setActiveStep(1)}
                    className="bg-[#131E3D] hover:bg-slate-700/60 text-slate-300 font-bold px-6 py-3 rounded-xl text-xs transition"
                  >
                    Back to Details
                  </button>
                  <button
                    onClick={requestVerification}
                    disabled={isSubmitting}
                    className="bg-[#00B4D8] hover:bg-[#00B4D8]/90 text-slate-950 font-black px-8 py-3.5 rounded-xl text-xs transition shadow-lg shadow-[#00B4D8]/20 flex items-center gap-2"
                  >
                    {isSubmitting ? (
                      <>
                        <RefreshCw className="w-4 h-4 animate-spin" />
                        Submitting Verification...
                      </>
                    ) : (
                      <>
                        <ShieldCheck className="w-4 h-4" />
                        Submit for Verification
                      </>
                    )}
                  </button>
                </div>
              </div>
            )}

          </div>
        )}

      </div>
    </div>
  );
}
