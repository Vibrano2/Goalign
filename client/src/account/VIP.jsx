import { useState, useEffect } from 'react';
import useAuthStore from '../store/useAuthStore';
import { Crown, CheckCircle } from 'lucide-react';
import { API_BASE_URL } from '../utils/api';

// VIP levels are 0-5 and are granted by the platform admin; there is
// no self-service purchase or subscription (audit M1). Taker fee
// rates mirror VIP_TAKER_FEES in the backend (apps/trading/views.py).
const LEVELS = [
  { level: 0, takerFee: '0.10%' },
  { level: 1, takerFee: '0.09%' },
  { level: 2, takerFee: '0.08%' },
  { level: 3, takerFee: '0.06%' },
  { level: 4, takerFee: '0.04%' },
  { level: 5, takerFee: '0.02%' },
];

const VIP = () => {
  const { user } = useAuthStore();
  const [vipStatus, setVipStatus] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    if (!user) return;
    (async () => {
      try {
        const response = await fetch(
          `${API_BASE_URL}/api/vip/status/${user.dbId || user.uid}`);
        if (!response.ok) throw new Error('Could not load VIP status.');
        setVipStatus(await response.json());
      } catch (err) {
        setError(err.message);
      } finally {
        setLoading(false);
      }
    })();
  }, [user]);

  if (loading) {
    return (
      <div className="min-h-screen bg-[#f5f6fa] flex items-center justify-center">
        Loading VIP...
      </div>
    );
  }

  const currentLevel = vipStatus?.vip_level ?? user?.vipLevel ?? 0;

  return (
    <div className="min-h-screen bg-[#f5f6fa] pb-24 font-sans">
      <div className="bg-[#2185ff] pt-8 pb-16 px-4 rounded-b-3xl text-white">
        <div className="flex items-center space-x-4">
          <div className="w-14 h-14 bg-white/20 rounded-full flex items-center justify-center font-bold text-2xl border-2 border-white/40">
            {user?.displayName ? user.displayName.charAt(0).toUpperCase() : 'U'}
          </div>
          <div>
            <div className="flex items-center space-x-2">
              <span className="font-bold text-lg">{user?.displayName || 'User'}</span>
              <span className="bg-orange-500 text-xs px-2 py-0.5 rounded-full font-bold flex items-center space-x-1">
                <Crown className="w-3 h-3" />
                <span>VIP {currentLevel}</span>
              </span>
            </div>
            {vipStatus?.taker_fee_rate && (
              <div className="text-xs text-white/80 mt-1">
                Your taker fee rate: {(parseFloat(vipStatus.taker_fee_rate) * 100).toFixed(2)}%
              </div>
            )}
          </div>
        </div>
      </div>

      <div className="px-4 -mt-10 relative z-10">
        <div className="bg-white rounded-xl shadow-md p-4 mb-6">
          <p className="text-sm text-gray-700">
            VIP level is set by the platform based on your account
            standing. There is currently no self-service VIP purchase
            or subscription; if you believe your level should change,
            contact support.
          </p>
          {error && <p className="text-xs text-red-500 mt-2">{error}</p>}
        </div>

        <div className="flex items-center space-x-1 mb-4">
          <div className="w-1 h-4 bg-[#2185ff] rounded-full"></div>
          <h3 className="font-bold text-gray-700 text-sm">VIP levels &amp; taker fees</h3>
        </div>

        <div className="space-y-3">
          {LEVELS.map((pkg) => (
            <div
              key={pkg.level}
              className={`bg-white rounded-2xl p-4 shadow-sm border-2 ${
                currentLevel === pkg.level
                  ? 'border-[#2185ff]'
                  : 'border-transparent'
              }`}
            >
              <div className="flex justify-between items-center">
                <div className="flex items-center space-x-3">
                  <Crown className="w-8 h-8 text-gray-400" />
                  <div>
                    <div className="font-black italic tracking-tighter text-gray-800">
                      V{pkg.level}
                    </div>
                    <div className="text-[11px] text-gray-600">
                      Taker fee: {pkg.takerFee}
                    </div>
                  </div>
                </div>
                {currentLevel === pkg.level && (
                  <span className="flex items-center space-x-1 text-[#2185ff] text-xs font-bold">
                    <CheckCircle className="w-4 h-4" />
                    <span>Current level</span>
                  </span>
                )}
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
};

export default VIP;
