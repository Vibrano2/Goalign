import React, { useState, useEffect, useMemo } from 'react';
import { 
  ChevronDown, 
  Filter, 
  BadgeCheck, 
  X, 
  ArrowRightLeft, 
  Clock, 
  ShieldCheck, 
  AlertTriangle, 
  MessageSquare, 
  Send, 
  CheckCircle2, 
  XCircle, 
  DollarSign, 
  FileText,
  Lock,
  ArrowRight
} from 'lucide-react';
import useAuthStore from '../store/useAuthStore';
import { motion, AnimatePresence } from 'framer-motion';
import { API_BASE_URL } from '../utils/api';

const P2P = () => {
  const { user } = useAuthStore();
  const [view, setView] = useState('market'); // 'market', 'orders', 'post'
  
  // Market State
  const [side, setSide] = useState('buy'); // 'buy' means user wants to buy (so they see 'sell' ads)
  const [asset, setAsset] = useState('USDT');
  const [fiat, setFiat] = useState('USD');
  const [selectedAd, setSelectedAd] = useState(null);
  const [amount, setAmount] = useState('');
  const [ads, setAds] = useState([]);
  const [loading, setLoading] = useState(true);

  // Dropdown States
  const [showAssetDropdown, setShowAssetDropdown] = useState(false);
  const [showFiatDropdown, setShowFiatDropdown] = useState(false);

  const assetsList = ['USDT', 'BTC', 'ETH', 'SOL'];
  const fiatList = ['USD', 'EUR', 'NGN', 'GBP'];

  // Orders State
  const [myOrders, setMyOrders] = useState([]);
  const [selectedOrder, setSelectedOrder] = useState(null);
  const [orderActionLoading, setOrderActionLoading] = useState(false);

  // Dispute Modal State
  const [disputeModal, setDisputeModal] = useState({ open: false, order: null, reason: 'Payment not received within window' });

  // Chat State inside Order
  const [chatMessages, setChatMessages] = useState([
    { sender: 'system', text: 'Escrow locked. Please do not release crypto until payment is fully confirmed in your bank account.', time: 'Just now' }
  ]);
  const [chatInput, setChatInput] = useState('');

  // Toast feedback state
  const [toast, setToast] = useState(null);
  const showToast = (message, type = 'success') => {
    setToast({ message, type });
    setTimeout(() => setToast(null), 4000);
  };

  // Post Ad State
  const [postType, setPostType] = useState('sell');
  const [postPrice, setPostPrice] = useState('');
  const [postTotal, setPostTotal] = useState('');
  const [postMin, setPostMin] = useState('');
  const [postMax, setPostMax] = useState('');
  const [postMethod, setPostMethod] = useState('Bank Transfer');

  // Seed DB on mount
  useEffect(() => {
    fetch(`${API_BASE_URL}/api/p2p/seed`, { method: 'POST' }).catch(() => {});
  }, []);

  // Fetch ads from API
  useEffect(() => {
    if (view === 'market') {
      const fetchAds = async () => {
        setLoading(true);
        try {
          const queryType = side === 'buy' ? 'sell' : 'buy';
          const res = await fetch(`${API_BASE_URL}/api/p2p/ads?type=${queryType}&asset=${asset}&fiat=${fiat}`);
          if (res.ok) {
            const data = await res.json();
            setAds(data.ads || []);
          }
        } catch (err) {
          console.error("Failed to fetch P2P ads", err);
        } finally {
          setLoading(false);
        }
      };
      fetchAds();
    }
  }, [side, asset, fiat, view]);

  // Fetch Orders
  const fetchOrders = async () => {
    if (!user) return;
    try {
      const res = await fetch(`${API_BASE_URL}/api/p2p/orders/${user.uid || user.dbId}`);
      if (res.ok) {
        const data = await res.json();
        setMyOrders(data.orders || []);
      }
    } catch (err) {
      console.error("Failed to fetch orders", err);
    }
  };

  useEffect(() => {
    if (view === 'orders' && user) {
      fetchOrders();
    }
  }, [view, user]);

  const handleAction = (ad) => {
    setSelectedAd(ad);
    setAmount('');
  };

  const submitOrder = async () => {
    if (!amount || isNaN(amount) || parseFloat(amount) <= 0) return;
    if (!user) {
      showToast("Please login first", 'error');
      return;
    }

    try {
      const res = await fetch(`${API_BASE_URL}/api/p2p/order`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          userId: user.uid || user.dbId,
          ad_id: selectedAd.id,
          crypto_amount: parseFloat(amount),
          payment_method: selectedAd.methods ? selectedAd.methods[0] : 'Bank Transfer'
        })
      });

      const data = await res.json();
      if (res.ok) {
        showToast(`P2P Escrow order #${data.orderId} created!`, 'success');
        setSelectedAd(null);
        setView('orders');
        fetchOrders();
      } else {
        showToast(`Error placing order: ${data.error}`, 'error');
      }
    } catch (err) {
      showToast("Network error. Please try again.", 'error');
    }
  };

  const handleOrderAction = async (orderId, action, extra = {}) => {
    if (!user) return;
    setOrderActionLoading(true);
    try {
      const res = await fetch(`${API_BASE_URL}/api/p2p/order`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          userId: user.uid || user.dbId,
          orderId,
          action,
          ...extra
        })
      });
      const data = await res.json();
      if (res.ok) {
        showToast(data.message || `Action ${action} executed successfully!`, 'success');
        if (action === 'dispute') {
          setDisputeModal({ open: false, order: null, reason: '' });
        }
        fetchOrders();
        if (selectedOrder && selectedOrder.id === orderId) {
          setSelectedOrder(prev => ({ ...prev, status: data.status || prev.status }));
        }
      } else {
        showToast(data.error || 'Failed to update order', 'error');
      }
    } catch (err) {
      showToast('Network error updating order', 'error');
    }
    setOrderActionLoading(false);
  };

  const handlePostAd = async () => {
    if (!user) return showToast('Please login first', 'error');
    if (!postPrice || !postTotal || !postMin || !postMax || !postMethod) {
      return showToast('Please fill in all fields', 'error');
    }
    
    try {
      const res = await fetch(`${API_BASE_URL}/api/p2p/ads`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          userId: user.uid || user.dbId,
          type: postType,
          asset,
          fiat,
          price: parseFloat(postPrice),
          available: parseFloat(postTotal),
          min: parseFloat(postMin),
          max: parseFloat(postMax),
          methods: [postMethod]
        })
      });
      if (res.ok) {
        showToast('P2P Ad published to marketplace!', 'success');
        setPostPrice('');
        setPostTotal('');
        setPostMin('');
        setPostMax('');
        setView('market');
      } else {
        const data = await res.json();
        showToast('Error posting ad: ' + data.error, 'error');
      }
    } catch (err) {
      showToast('Network error while posting ad', 'error');
    }
  };

  const sendChatMessage = (text) => {
    if (!text.trim()) return;
    setChatMessages(prev => [
      ...prev,
      { sender: 'me', text: text.trim(), time: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) }
    ]);
    setChatInput('');
  };

  // Animation variants
  const containerVariants = {
    hidden: { opacity: 0 },
    show: {
      opacity: 1,
      transition: { staggerChildren: 0.05 }
    }
  };

  const itemVariants = {
    hidden: { opacity: 0, y: 15 },
    show: { opacity: 1, y: 0, transition: { type: 'spring', stiffness: 300, damping: 24 } }
  };

  return (
    <div className="min-h-screen bg-[#070B19] pb-24 font-sans text-white">
      {/* Toast Notification */}
      {toast && (
        <div className={`fixed top-6 right-6 z-50 flex items-center space-x-3 px-5 py-3 rounded-xl shadow-2xl backdrop-blur-xl border ${
          toast.type === 'success' 
            ? 'bg-emerald-950/90 border-emerald-500 text-emerald-200' 
            : 'bg-red-950/90 border-red-500 text-red-200'
        } transition-all transform animate-bounce`}>
          {toast.type === 'success' ? <CheckCircle2 className="w-5 h-5 text-emerald-400" /> : <XCircle className="w-5 h-5 text-red-400" />}
          <span className="text-sm font-semibold">{toast.message}</span>
        </div>
      )}

      {/* Header Banner */}
      <div className="bg-gradient-to-b from-[#0D152D] to-[#070B19] border-b border-white/10 pt-8 pb-12 px-4 sm:px-6">
        <div className="container mx-auto max-w-6xl">
          <div className="flex flex-col sm:flex-row justify-between sm:items-center gap-4 mb-6">
            <div>
              <div className="flex items-center space-x-2 text-xs font-bold text-[#00B4D8] uppercase tracking-wider mb-1">
                <ShieldCheck className="w-4 h-4" />
                <span>Zero-Fee Escrow Protected</span>
              </div>
              <h1 className="text-3xl font-black text-white tracking-tight">Peer-to-Peer Trading Hub</h1>
              <p className="text-gray-400 text-sm mt-1">Buy and sell crypto directly with verified traders using local bank transfers and e-wallets.</p>
            </div>

            {/* Navigation Tabs */}
            <div className="flex bg-[#070B19] border border-white/10 p-1.5 rounded-xl self-start sm:self-auto">
              <button 
                onClick={() => setView('market')} 
                className={`px-4 py-2 rounded-lg text-xs font-bold transition ${view === 'market' ? 'bg-[#00B4D8] text-[#03045E] shadow-sm' : 'text-gray-400 hover:text-white'}`}
              >
                Marketplace
              </button>
              <button 
                onClick={() => setView('orders')} 
                className={`px-4 py-2 rounded-lg text-xs font-bold transition flex items-center space-x-1.5 ${view === 'orders' ? 'bg-[#00B4D8] text-[#03045E] shadow-sm' : 'text-gray-400 hover:text-white'}`}
              >
                <span>My Orders</span>
                {myOrders.filter(o => o.status === 'pending' || o.status === 'paid').length > 0 && (
                  <span className="px-1.5 py-0.2 rounded-full text-[10px] bg-amber-400 text-[#03045E] font-black">
                    {myOrders.filter(o => o.status === 'pending' || o.status === 'paid').length}
                  </span>
                )}
              </button>
              <button 
                onClick={() => setView('post')} 
                className={`px-4 py-2 rounded-lg text-xs font-bold transition ${view === 'post' ? 'bg-[#00B4D8] text-[#03045E] shadow-sm' : 'text-gray-400 hover:text-white'}`}
              >
                Post an Ad
              </button>
            </div>
          </div>
        </div>
      </div>

      <div className="container mx-auto max-w-6xl px-4 sm:px-6 -mt-4">
        {view === 'market' && (
          <div className="space-y-4">
            {/* Filter and Currency Bar */}
            <div className="bg-[#0D152D] rounded-2xl p-4 border border-white/5 flex flex-wrap items-center justify-between gap-4 shadow-xl">
              <div className="flex bg-[#070B19] p-1 rounded-xl border border-white/10">
                <button
                  onClick={() => setSide('buy')}
                  className={`px-5 py-2 rounded-lg text-xs font-bold transition ${side === 'buy' ? 'bg-[#00B4D8] text-[#03045E] shadow' : 'text-gray-400 hover:text-white'}`}
                >
                  Buy Crypto
                </button>
                <button
                  onClick={() => setSide('sell')}
                  className={`px-5 py-2 rounded-lg text-xs font-bold transition ${side === 'sell' ? 'bg-rose-500 text-white shadow' : 'text-gray-400 hover:text-white'}`}
                >
                  Sell Crypto
                </button>
              </div>

              {/* Asset & Fiat Pickers */}
              <div className="flex items-center space-x-3">
                <div className="flex items-center space-x-2">
                  <span className="text-xs text-gray-400 uppercase font-bold">Asset:</span>
                  <select
                    value={asset}
                    onChange={e => setAsset(e.target.value)}
                    className="bg-[#070B19] border border-white/10 rounded-xl px-3 py-1.5 text-xs font-bold text-white focus:outline-none focus:border-[#00B4D8]"
                  >
                    {assetsList.map(a => (
                      <option key={a} value={a}>{a}</option>
                    ))}
                  </select>
                </div>

                <div className="flex items-center space-x-2">
                  <span className="text-xs text-gray-400 uppercase font-bold">Fiat:</span>
                  <select
                    value={fiat}
                    onChange={e => setFiat(e.target.value)}
                    className="bg-[#070B19] border border-white/10 rounded-xl px-3 py-1.5 text-xs font-bold text-white focus:outline-none focus:border-[#00B4D8]"
                  >
                    {fiatList.map(f => (
                      <option key={f} value={f}>{f}</option>
                    ))}
                  </select>
                </div>
              </div>
            </div>

            {/* Ads List */}
            {loading ? (
              <div className="bg-[#0D152D] rounded-2xl p-12 text-center text-gray-400 border border-white/5">
                <div className="w-8 h-8 border-3 border-[#00B4D8] border-t-transparent rounded-full animate-spin mx-auto mb-3" />
                <span>Streaming verified P2P liquidity...</span>
              </div>
            ) : ads.length === 0 ? (
              <div className="bg-[#0D152D] rounded-2xl p-12 text-center text-gray-400 border border-white/5">
                No active {side.toUpperCase()} offers found for {asset}/{fiat}. Be the first to post an ad!
              </div>
            ) : (
              <div className="space-y-3">
                {ads.map((ad) => (
                  <div key={ad.id} className="bg-[#0D152D] rounded-2xl p-5 border border-white/5 hover:border-white/10 transition shadow-lg">
                    <div className="flex flex-col sm:flex-row justify-between sm:items-center gap-4">
                      {/* Merchant Details */}
                      <div className="space-y-1">
                        <div className="flex items-center space-x-2">
                          <div className="w-7 h-7 rounded-full bg-[#00B4D8]/20 text-[#00B4D8] font-bold text-xs flex items-center justify-center">
                            {ad.merchant ? ad.merchant.charAt(0).toUpperCase() : 'M'}
                          </div>
                          <span className="font-bold text-white text-sm">{ad.merchant}</span>
                          <span className="text-[10px] text-emerald-400 bg-emerald-500/10 px-2 py-0.5 rounded-full font-bold">
                            {ad.ordersCount || 88} orders | {ad.completionRate || '99.5%'}
                          </span>
                        </div>
                        <div className="text-xs text-gray-400 flex items-center space-x-4 pt-1">
                          <span>Available: <strong className="text-white font-mono">{ad.available} {ad.asset}</strong></span>
                          <span>Limits: <strong className="text-white font-mono">{ad.min} - {ad.max} {ad.fiat}</strong></span>
                        </div>
                      </div>

                      {/* Pricing and Action */}
                      <div className="flex items-center justify-between sm:justify-end space-x-6 pt-2 sm:pt-0 border-t sm:border-t-0 border-white/5">
                        <div className="text-right">
                          <div className="text-xl font-black text-white font-mono">{ad.price.toFixed(2)} <span className="text-xs text-gray-400">{ad.fiat}</span></div>
                          <div className="flex flex-wrap gap-1 justify-end mt-0.5">
                            {(ad.methods || ['Bank Transfer']).map((m, idx) => (
                              <span key={idx} className="text-[10px] font-semibold bg-white/5 text-gray-300 px-2 py-0.5 rounded border border-white/5">
                                {m}
                              </span>
                            ))}
                          </div>
                        </div>

                        <button
                          onClick={() => handleAction(ad)}
                          className={`px-5 py-2.5 rounded-xl font-bold text-xs shadow-md transition ${
                            side === 'buy'
                              ? 'bg-[#00B4D8] hover:bg-[#0096c7] text-[#03045E]'
                              : 'bg-rose-600 hover:bg-rose-500 text-white'
                          }`}
                        >
                          {side === 'buy' ? `Buy ${ad.asset}` : `Sell ${ad.asset}`}
                        </button>
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {view === 'orders' && (
          <div className="space-y-4">
            <div className="flex justify-between items-center mb-2">
              <h2 className="text-lg font-bold text-white">Your P2P Escrow Orders ({myOrders.length})</h2>
              <button onClick={fetchOrders} className="text-xs text-[#00B4D8] font-bold hover:underline flex items-center space-x-1">
                <span>Refresh Orders</span>
              </button>
            </div>

            {myOrders.length === 0 ? (
              <div className="bg-[#0D152D] rounded-2xl p-12 text-center text-gray-400 border border-white/5">
                You have no active or historical P2P orders.
              </div>
            ) : (
              <div className="grid grid-cols-1 gap-3">
                {myOrders.map(order => (
                  <div key={order.id} className="bg-[#0D152D] rounded-2xl p-5 border border-white/5 hover:border-white/10 transition shadow-lg">
                    <div className="flex flex-col sm:flex-row justify-between sm:items-center gap-4">
                      <div>
                        <div className="flex items-center space-x-2 mb-1.5">
                          <span className={`px-2 py-0.5 rounded text-xs font-black uppercase ${order.role === 'buyer' ? 'bg-[#00B4D8]/20 text-[#00B4D8] border border-[#00B4D8]/30' : 'bg-rose-500/20 text-rose-300 border border-rose-500/30'}`}>
                            {order.role === 'buyer' ? 'Buying' : 'Selling'} {order.asset}
                          </span>
                          <span className="text-xs text-gray-400">Order #{order.id}</span>
                          <span className="text-xs text-gray-400">• {new Date(order.created_at || Date.now()).toLocaleDateString()}</span>
                        </div>
                        <div className="flex items-baseline space-x-3">
                          <span className="text-xl font-black text-white font-mono">{order.crypto_amount} {order.asset}</span>
                          <span className="text-sm font-semibold text-gray-400">for {order.fiat_amount} {order.fiat}</span>
                        </div>
                        <div className="text-xs text-gray-400 mt-1">
                          Counterparty: <strong className="text-white">{order.counterparty || 'Trader'}</strong> ({order.payment_method})
                        </div>
                      </div>

                      <div className="flex items-center justify-between sm:justify-end space-x-3">
                        <span className={`px-3 py-1 rounded-full text-xs font-bold uppercase tracking-wider ${
                          order.status === 'completed' ? 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/30' :
                          order.status === 'paid' ? 'bg-blue-500/20 text-blue-300 border border-blue-500/30' :
                          order.status === 'disputed' ? 'bg-rose-500/20 text-rose-300 border border-rose-500/30' :
                          'bg-amber-500/20 text-amber-300 border border-amber-500/30 animate-pulse'
                        }`}>
                          {order.status}
                        </span>

                        <button
                          onClick={() => setSelectedOrder(order)}
                          className="px-4 py-2 bg-white/10 hover:bg-white/15 text-white rounded-xl text-xs font-bold transition flex items-center space-x-1"
                        >
                          <span>Manage Order</span>
                          <ArrowRight className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {view === 'post' && (
          <div className="bg-[#0D152D] rounded-2xl p-6 sm:p-8 border border-white/5 max-w-xl mx-auto shadow-2xl">
            <h2 className="text-xl font-bold text-white mb-1">Create P2P Advertisement</h2>
            <p className="text-xs text-gray-400 mb-6">List your trade on the public liquidity book with custom pricing and limits.</p>

            <div className="flex space-x-2 bg-[#070B19] p-1.5 rounded-xl mb-6 border border-white/10">
              <button
                onClick={() => setPostType('sell')}
                className={`flex-1 py-2.5 rounded-lg text-xs font-bold transition ${postType === 'sell' ? 'bg-rose-600 text-white shadow' : 'text-gray-400 hover:text-white'}`}
              >
                I Want to Sell (Maker Sell)
              </button>
              <button
                onClick={() => setPostType('buy')}
                className={`flex-1 py-2.5 rounded-lg text-xs font-bold transition ${postType === 'buy' ? 'bg-[#00B4D8] text-[#03045E] shadow' : 'text-gray-400 hover:text-white'}`}
              >
                I Want to Buy (Maker Buy)
              </button>
            </div>

            <div className="space-y-4">
              <div>
                <label className="block text-xs font-semibold uppercase text-gray-400 mb-1">Fixed Unit Price ({fiat})</label>
                <input
                  type="number"
                  step="any"
                  placeholder="e.g. 1.00"
                  value={postPrice}
                  onChange={e => setPostPrice(e.target.value)}
                  className="w-full bg-[#070B19] border border-white/10 rounded-xl px-4 py-3 text-sm text-white font-mono focus:outline-none focus:border-[#00B4D8]"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold uppercase text-gray-400 mb-1">Total Available Quantity ({asset})</label>
                <input
                  type="number"
                  step="any"
                  placeholder="e.g. 1000"
                  value={postTotal}
                  onChange={e => setPostTotal(e.target.value)}
                  className="w-full bg-[#070B19] border border-white/10 rounded-xl px-4 py-3 text-sm text-white font-mono focus:outline-none focus:border-[#00B4D8]"
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-semibold uppercase text-gray-400 mb-1">Min Fiat Limit ({fiat})</label>
                  <input
                    type="number"
                    placeholder="10"
                    value={postMin}
                    onChange={e => setPostMin(e.target.value)}
                    className="w-full bg-[#070B19] border border-white/10 rounded-xl px-4 py-3 text-sm text-white font-mono focus:outline-none focus:border-[#00B4D8]"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold uppercase text-gray-400 mb-1">Max Fiat Limit ({fiat})</label>
                  <input
                    type="number"
                    placeholder="1000"
                    value={postMax}
                    onChange={e => setPostMax(e.target.value)}
                    className="w-full bg-[#070B19] border border-white/10 rounded-xl px-4 py-3 text-sm text-white font-mono focus:outline-none focus:border-[#00B4D8]"
                  />
                </div>
              </div>

              <div>
                <label className="block text-xs font-semibold uppercase text-gray-400 mb-1">Accepted Payment Method</label>
                <input
                  type="text"
                  placeholder="e.g. Bank Transfer, Revolut, Zelle"
                  value={postMethod}
                  onChange={e => setPostMethod(e.target.value)}
                  className="w-full bg-[#070B19] border border-white/10 rounded-xl px-4 py-3 text-sm text-white focus:outline-none focus:border-[#00B4D8]"
                />
              </div>

              <button
                onClick={handlePostAd}
                className="w-full mt-2 py-3.5 bg-gradient-to-r from-[#00B4D8] to-[#0077B6] text-white rounded-xl font-bold text-sm hover:brightness-110 transition shadow-lg shadow-blue-500/20"
              >
                Publish P2P Advertisement
              </button>
            </div>
          </div>
        )}
      </div>

      {/* Order Entry Dialog */}
      {selectedAd && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/70 backdrop-blur-sm">
          <div className="bg-[#0D152D] border border-white/10 w-full max-w-md rounded-2xl p-6 shadow-2xl">
            <div className="flex justify-between items-center mb-4">
              <h3 className="text-xl font-bold text-white">
                {side === 'buy' ? 'Buy' : 'Sell'} {selectedAd.asset}
              </h3>
              <button onClick={() => setSelectedAd(null)} className="text-gray-400 hover:text-white">
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="bg-[#070B19] rounded-xl p-4 mb-4 border border-white/5 space-y-1.5 text-xs">
              <div className="flex justify-between text-gray-400">
                <span>Unit Price</span>
                <span className="font-mono text-white font-bold">{selectedAd.price.toFixed(2)} {selectedAd.fiat}</span>
              </div>
              <div className="flex justify-between text-gray-400">
                <span>Trading Limit</span>
                <span className="font-mono text-white">{selectedAd.min} - {selectedAd.max} {selectedAd.fiat}</span>
              </div>
              <div className="flex justify-between text-gray-400">
                <span>Payment Window</span>
                <span className="text-emerald-400 font-bold">15 Minutes Guaranteed Escrow</span>
              </div>
            </div>

            <div className="space-y-4 mb-6">
              <div>
                <label className="block text-xs font-semibold uppercase text-gray-400 mb-1">
                  Crypto Amount to {side === 'buy' ? 'Buy' : 'Sell'} ({selectedAd.asset})
                </label>
                <input
                  type="number"
                  step="any"
                  placeholder="0.00"
                  value={amount}
                  onChange={e => setAmount(e.target.value)}
                  className="w-full bg-[#070B19] border border-white/10 rounded-xl px-4 py-3 text-sm font-mono text-white focus:outline-none focus:border-[#00B4D8]"
                />
              </div>

              {amount && !isNaN(amount) && parseFloat(amount) > 0 && (
                <div className="p-3.5 bg-blue-500/10 border border-blue-500/20 rounded-xl text-xs flex justify-between items-center">
                  <span className="text-blue-200">Total Fiat Equivalent:</span>
                  <span className="text-lg font-black font-mono text-[#00B4D8]">
                    {(parseFloat(amount) * selectedAd.price).toFixed(2)} {selectedAd.fiat}
                  </span>
                </div>
              )}
            </div>

            <div className="flex space-x-3">
              <button
                onClick={() => setSelectedAd(null)}
                className="flex-1 py-3 bg-white/5 hover:bg-white/10 text-gray-300 rounded-xl font-bold text-xs"
              >
                Cancel
              </button>
              <button
                onClick={submitOrder}
                className="flex-1 py-3 bg-[#00B4D8] hover:bg-[#0096c7] text-[#03045E] rounded-xl font-bold text-xs shadow-lg shadow-blue-500/20"
              >
                Confirm & Lock Escrow
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Order Detail & Management Drawer / Modal */}
      {selectedOrder && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/80 backdrop-blur-md overflow-y-auto">
          <div className="bg-[#0D152D] border border-white/10 w-full max-w-2xl rounded-2xl shadow-2xl flex flex-col max-h-[90vh]">
            <div className="p-5 border-b border-white/10 flex justify-between items-center bg-[#0D152D] rounded-t-2xl">
              <div>
                <h3 className="text-lg font-bold text-white flex items-center space-x-2">
                  <span>P2P Trade Receipt #{selectedOrder.id}</span>
                  <span className={`px-2 py-0.5 rounded text-[10px] font-black uppercase ${
                    selectedOrder.status === 'completed' ? 'bg-emerald-500/20 text-emerald-300' :
                    selectedOrder.status === 'paid' ? 'bg-blue-500/20 text-blue-300' :
                    selectedOrder.status === 'disputed' ? 'bg-rose-500/20 text-rose-300' :
                    'bg-amber-500/20 text-amber-300 animate-pulse'
                  }`}>
                    {selectedOrder.status}
                  </span>
                </h3>
                <p className="text-xs text-gray-400 mt-0.5">Counterparty: {selectedOrder.counterparty || 'Trader'}</p>
              </div>
              <button onClick={() => setSelectedOrder(null)} className="text-gray-400 hover:text-white">
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="p-6 overflow-y-auto space-y-6">
              {/* Escrow Status Banner */}
              <div className="bg-[#070B19] p-4 rounded-xl border border-white/5 flex items-center space-x-4">
                <div className="w-10 h-10 rounded-full bg-[#00B4D8]/20 text-[#00B4D8] flex items-center justify-center shrink-0">
                  <Lock className="w-5 h-5" />
                </div>
                <div>
                  <h4 className="font-bold text-sm text-white">Cryptographic Escrow Active</h4>
                  <p className="text-xs text-gray-400 mt-0.5">
                    {selectedOrder.crypto_amount} {selectedOrder.asset} is locked in the platform smart ledger. 
                    {selectedOrder.status === 'pending' && ' Buyer must complete fiat transfer before timer expires.'}
                    {selectedOrder.status === 'paid' && ' Payment marked as sent. Seller must verify account and release funds.'}
                    {selectedOrder.status === 'completed' && ' Funds have been settled into buyer spot ledger.'}
                    {selectedOrder.status === 'disputed' && ' Case is currently assigned to backoffice compliance arbitration.'}
                  </p>
                </div>
              </div>

              {/* Trade Details Summary */}
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs bg-white/[0.02] p-4 rounded-xl border border-white/5">
                <div>
                  <span className="text-gray-400 uppercase font-semibold">Total Fiat</span>
                  <p className="text-base font-bold text-white font-mono mt-0.5">{selectedOrder.fiat_amount} {selectedOrder.fiat}</p>
                </div>
                <div>
                  <span className="text-gray-400 uppercase font-semibold">Crypto Amount</span>
                  <p className="text-base font-bold text-[#00B4D8] font-mono mt-0.5">{selectedOrder.crypto_amount} {selectedOrder.asset}</p>
                </div>
                <div>
                  <span className="text-gray-400 uppercase font-semibold">Unit Price</span>
                  <p className="text-sm font-bold text-white font-mono mt-0.5">{selectedOrder.price} {selectedOrder.fiat}</p>
                </div>
                <div>
                  <span className="text-gray-400 uppercase font-semibold">Method</span>
                  <p className="text-sm font-bold text-white mt-0.5">{selectedOrder.payment_method}</p>
                </div>
              </div>

              {/* Chat Panel */}
              <div>
                <h4 className="text-xs font-bold text-gray-400 uppercase mb-2 flex items-center space-x-1.5">
                  <MessageSquare className="w-3.5 h-3.5 text-[#00B4D8]" />
                  <span>Trade Chat & Verification Log</span>
                </h4>
                <div className="bg-[#070B19] rounded-xl border border-white/5 p-4 h-48 overflow-y-auto space-y-2.5">
                  {chatMessages.map((msg, i) => (
                    <div key={i} className={`flex flex-col ${msg.sender === 'me' ? 'items-end' : 'items-start'}`}>
                      <div className={`max-w-xs px-3.5 py-2 rounded-xl text-xs ${
                        msg.sender === 'me' 
                          ? 'bg-[#00B4D8] text-[#03045E] font-medium' 
                          : msg.sender === 'system'
                          ? 'bg-amber-500/10 border border-amber-500/20 text-amber-200'
                          : 'bg-white/10 text-white'
                      }`}>
                        {msg.text}
                      </div>
                      <span className="text-[10px] text-gray-500 mt-0.5">{msg.time}</span>
                    </div>
                  ))}
                </div>

                {/* Quick Chat Chips */}
                <div className="flex flex-wrap gap-1.5 mt-2">
                  {['Payment initiated', 'Sent via bank transfer', 'Please verify and release', 'Payment proof attached'].map(chip => (
                    <button
                      key={chip}
                      onClick={() => sendChatMessage(chip)}
                      className="px-2.5 py-1 bg-white/5 hover:bg-white/10 text-[10px] text-gray-300 rounded-lg transition border border-white/5"
                    >
                      {chip}
                    </button>
                  ))}
                </div>

                <div className="flex space-x-2 mt-2">
                  <input
                    type="text"
                    placeholder="Type message to counterparty..."
                    value={chatInput}
                    onChange={e => setChatInput(e.target.value)}
                    onKeyDown={e => e.key === 'Enter' && sendChatMessage(chatInput)}
                    className="flex-1 bg-[#070B19] border border-white/10 rounded-xl px-4 py-2 text-xs text-white focus:outline-none focus:border-[#00B4D8]"
                  />
                  <button
                    onClick={() => sendChatMessage(chatInput)}
                    className="p-2 bg-[#00B4D8] text-[#03045E] rounded-xl hover:bg-[#0096c7] transition"
                  >
                    <Send className="w-4 h-4" />
                  </button>
                </div>
              </div>
            </div>

            {/* Actions Bar */}
            <div className="p-5 border-t border-white/10 flex flex-wrap gap-3 bg-[#0D152D] rounded-b-2xl">
              {selectedOrder.status === 'pending' && (
                <>
                  <button
                    onClick={() => handleOrderAction(selectedOrder.id, 'mark_paid')}
                    disabled={orderActionLoading}
                    className="flex-1 py-3 bg-emerald-600 hover:bg-emerald-500 text-white rounded-xl font-bold text-xs shadow-lg shadow-emerald-500/20 transition disabled:opacity-50"
                  >
                    I Have Transferred Fiat
                  </button>
                  <button
                    onClick={() => handleOrderAction(selectedOrder.id, 'cancel')}
                    disabled={orderActionLoading}
                    className="px-4 py-3 bg-white/5 hover:bg-white/10 text-gray-400 rounded-xl font-bold text-xs transition"
                  >
                    Cancel Order
                  </button>
                </>
              )}

              {selectedOrder.status === 'paid' && (
                <>
                  <button
                    onClick={() => handleOrderAction(selectedOrder.id, 'release')}
                    disabled={orderActionLoading}
                    className="flex-1 py-3 bg-emerald-600 hover:bg-emerald-500 text-white rounded-xl font-bold text-xs shadow-lg shadow-emerald-500/20 transition disabled:opacity-50"
                  >
                    Release Escrow to Buyer
                  </button>
                  <button
                    onClick={() => setDisputeModal({ open: true, order: selectedOrder, reason: 'Payment not reflected in bank account' })}
                    disabled={orderActionLoading}
                    className="px-4 py-3 bg-rose-600/20 hover:bg-rose-600/30 text-rose-300 border border-rose-500/30 rounded-xl font-bold text-xs transition"
                  >
                    Raise Dispute / Appeal
                  </button>
                </>
              )}

              {selectedOrder.status === 'disputed' && (
                <div className="w-full text-center text-xs text-amber-300 bg-amber-500/10 p-3 rounded-xl border border-amber-500/20 font-semibold">
                  This transaction has been referred to operations compliance. Evidence logs are undergoing review.
                </div>
              )}

              {selectedOrder.status === 'completed' && (
                <div className="w-full text-center text-xs text-emerald-300 bg-emerald-500/10 p-3 rounded-xl border border-emerald-500/20 font-semibold">
                  ✓ Transaction Completed. Ledger settlement confirmed.
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {/* Dispute Modal */}
      {disputeModal.open && disputeModal.order && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/80 backdrop-blur-md">
          <div className="bg-[#0D152D] border border-white/10 w-full max-w-md rounded-2xl p-6 shadow-2xl">
            <div className="flex justify-between items-center mb-4">
              <h3 className="text-xl font-bold text-white flex items-center space-x-2">
                <AlertTriangle className="w-5 h-5 text-rose-500" />
                <span>Raise Trade Dispute</span>
              </h3>
              <button onClick={() => setDisputeModal({ open: false, order: null, reason: '' })} className="text-gray-400 hover:text-white">
                <X className="w-5 h-5" />
              </button>
            </div>

            <p className="text-xs text-gray-400 mb-4">
              Raising an appeal halts escrow release and queues the case directly into the Backoffice Arbitration console for operator review.
            </p>

            <div className="space-y-4 mb-6">
              <div>
                <label className="block text-xs font-semibold uppercase text-gray-400 mb-1">Reason for Dispute</label>
                <select
                  value={disputeModal.reason}
                  onChange={e => setDisputeModal({ ...disputeModal, reason: e.target.value })}
                  className="w-full bg-[#070B19] border border-white/10 rounded-xl px-4 py-3 text-xs text-white focus:outline-none focus:border-rose-500"
                >
                  <option value="Payment not received in bank account">Payment not received in bank account</option>
                  <option value="Incorrect fiat amount received">Incorrect fiat amount received</option>
                  <option value="Fraudulent or third-party bank sender">Fraudulent or third-party bank sender</option>
                  <option value="Counterparty unresponsive">Counterparty unresponsive</option>
                </select>
              </div>
            </div>

            <div className="flex space-x-3">
              <button
                onClick={() => setDisputeModal({ open: false, order: null, reason: '' })}
                className="flex-1 py-3 bg-white/5 hover:bg-white/10 text-gray-300 rounded-xl font-bold text-xs"
              >
                Cancel
              </button>
              <button
                onClick={() => handleOrderAction(disputeModal.order.id, 'dispute', { reason: disputeModal.reason })}
                className="flex-1 py-3 bg-rose-600 hover:bg-rose-500 text-white rounded-xl font-bold text-xs shadow-lg shadow-rose-500/20"
              >
                Submit Appeal
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

export default P2P;
