import React, { useState, useEffect, useRef } from 'react';
import useAuthStore from '../store/useAuthStore';
import { createChart, BaselineSeries } from 'lightweight-charts';
import { API_BASE_URL } from '../utils/api';
import { 
  TrendingUp, TrendingDown, ShieldCheck, Zap, Activity,
  Info, CheckCircle2, AlertTriangle, X, RefreshCw, ChevronDown
} from 'lucide-react';

export default function Options() {
  const { user } = useAuthStore();
  const [chain, setChain] = useState([]);
  const [markPrice, setMarkPrice] = useState(0);
  const [symbol, setSymbol] = useState('BTCUSDT');
  const [expiryTab, setExpiryTab] = useState('7D');
  const [isLoading, setIsLoading] = useState(true);
  
  const [selectedOption, setSelectedOption] = useState(null); // { strike, type: 'call'|'put', side: 'buy', premium: num, delta, iv }
  const [size, setSize] = useState('1');
  const [isOrdering, setIsOrdering] = useState(false);
  const [positions, setPositions] = useState([]);
  const [isClosingId, setIsClosingId] = useState(null);
  const [toast, setToast] = useState(null);

  const chartContainerRef = useRef(null);
  const chartRef = useRef(null);
  const seriesRef = useRef(null);

  const showToast = (message, type = 'success') => {
    setToast({ message, type });
    setTimeout(() => setToast(null), 4000);
  };

  const fetchChain = async () => {
    try {
      setIsLoading(true);
      const res = await fetch(`${API_BASE_URL}/api/options/chain/${symbol}`);
      const data = await res.json();
      setChain(data.chain || []);
      setMarkPrice(data.markPrice || 0);

      // Default select the ATM call if none selected
      if (!selectedOption && data.chain && data.chain.length > 0) {
        const atm = data.chain[Math.floor(data.chain.length / 2)];
        if (atm) {
          setSelectedOption({
            strike: atm.strike,
            type: 'call',
            side: 'buy',
            premium: atm.call.ask,
            delta: atm.call.delta,
            iv: atm.call.iv
          });
        }
      }
    } catch (err) {
      console.error('Failed to fetch options chain:', err);
      showToast('Failed to load options chain', 'error');
    } finally {
      setIsLoading(false);
    }
  };

  const fetchPositions = async () => {
    if (!user) return;
    try {
      const res = await fetch(`${API_BASE_URL}/api/options/positions/${user.uid}`);
      const data = await res.json();
      if (data.positions) setPositions(data.positions);
    } catch (err) {
      console.error('Failed to fetch positions:', err);
    }
  };

  useEffect(() => {
    fetchChain();
    fetchPositions();
  }, [symbol, user]);

  // Chart initialization with lightweight-charts dark theme
  useEffect(() => {
    if (!chartContainerRef.current) return;

    if (chartRef.current) {
      chartRef.current.remove();
      chartRef.current = null;
    }

    const chart = createChart(chartContainerRef.current, {
      layout: {
        background: { type: 'solid', color: '#0D152D' },
        textColor: '#94A3B8',
        fontSize: 11,
      },
      grid: {
        vertLines: { color: 'rgba(30, 41, 59, 0.4)' },
        horzLines: { color: 'rgba(30, 41, 59, 0.4)' },
      },
      rightPriceScale: {
        scaleMargins: { top: 0.15, bottom: 0.15 },
        borderVisible: false,
      },
      timeScale: {
        timeVisible: true,
        secondsVisible: false,
        borderVisible: false,
        tickMarkFormatter: (price) => `$${Number(price).toLocaleString()}`,
      },
      crosshair: {
        mode: 1,
      },
      width: chartContainerRef.current.clientWidth,
      height: 280,
    });

    chartRef.current = chart;

    const series = chart.addSeries(BaselineSeries, {
      baseValue: { type: 'price', price: 0 },
      topFillColor1: 'rgba(16, 185, 129, 0.28)',
      topFillColor2: 'rgba(16, 185, 129, 0.04)',
      topLineColor: '#10B981',
      bottomFillColor1: 'rgba(239, 68, 68, 0.04)',
      bottomFillColor2: 'rgba(239, 68, 68, 0.28)',
      bottomLineColor: '#EF4444',
      lineWidth: 2,
      crosshairMarkerVisible: true,
    });
    seriesRef.current = series;

    const handleResize = () => {
      if (chartRef.current && chartContainerRef.current) {
        chartRef.current.applyOptions({ width: chartContainerRef.current.clientWidth });
      }
    };
    window.addEventListener('resize', handleResize);

    return () => {
      window.removeEventListener('resize', handleResize);
      if (chartRef.current) {
        chartRef.current.remove();
        chartRef.current = null;
      }
    };
  }, []);

  // Update chart dataset when selected option or size changes
  useEffect(() => {
    if (!seriesRef.current || !chartRef.current || !selectedOption) return;

    const { strike, type, premium } = selectedOption;
    const contractSize = Math.max(0.01, parseFloat(size) || 1);
    const maxLoss = premium * contractSize;

    const spreadRange = symbol === 'BTCUSDT' ? 12000 : 1200;
    const step = symbol === 'BTCUSDT' ? 250 : 25;
    const startPrice = Math.max(10, Math.floor((strike - spreadRange) / step) * step);
    const endPrice = Math.ceil((strike + spreadRange) / step) * step;

    const points = [];
    for (let p = startPrice; p <= endPrice; p += step) {
      let profit = 0;
      if (type === 'call') {
        profit = (Math.max(0, p - strike) * contractSize) - maxLoss;
      } else {
        profit = (Math.max(0, strike - p) * contractSize) - maxLoss;
      }
      points.push({ time: p, value: Math.round(profit * 100) / 100 });
    }

    seriesRef.current.setData(points);
    chartRef.current.timeScale().fitContent();
  }, [selectedOption, size, symbol]);

  const handleBuy = async () => {
    if (!user) {
      showToast('Please connect your account to trade options', 'error');
      return;
    }
    if (!selectedOption || !size || parseFloat(size) <= 0) {
      showToast('Please enter a valid contract size', 'error');
      return;
    }

    try {
      setIsOrdering(true);
      const res = await fetch(`${API_BASE_URL}/api/options/trade`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Authorization': `Bearer ${user.accessToken}`
        },
        body: JSON.stringify({
          user_id: user.uid,
          symbol,
          type: selectedOption.type,
          strike_price: selectedOption.strike,
          size: parseFloat(size)
        })
      });

      const data = await res.json();
      if (!res.ok) throw new Error(data.error || 'Failed to execute order');

      showToast(`Position opened: ${size} ${selectedOption.type.toUpperCase()} @ $${selectedOption.strike.toLocaleString()}`);
      fetchPositions();
    } catch (err) {
      showToast(err.message, 'error');
    } finally {
      setIsOrdering(false);
    }
  };

  const handleClosePosition = async (posId) => {
    if (!user) return;
    try {
      setIsClosingId(posId);
      const res = await fetch(`${API_BASE_URL}/api/options/positions/${user.uid}?position_id=${posId}`, {
        method: 'DELETE',
        headers: {
          'Content-Type': 'application/json',
          'Authorization': `Bearer ${user.accessToken}`
        }
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || 'Failed to close position');

      showToast(`Position settled! Payout: $${parseFloat(data.payoff || 0).toFixed(2)} USDT`);
      fetchPositions();
    } catch (err) {
      showToast(err.message, 'error');
    } finally {
      setIsClosingId(null);
    }
  };

  // Calculations for order metrics
  const contractCount = Math.max(0.01, parseFloat(size) || 1);
  const totalCost = selectedOption ? (selectedOption.premium * contractCount) : 0;
  const breakEven = selectedOption 
    ? (selectedOption.type === 'call' ? selectedOption.strike + selectedOption.premium : selectedOption.strike - selectedOption.premium)
    : 0;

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

      <div className="max-w-7xl mx-auto space-y-6">
        
        {/* Top Header Bar */}
        <div className="bg-[#0D152D] rounded-2xl p-5 border border-slate-800/80 shadow-xl flex flex-col md:flex-row justify-between items-start md:items-center gap-4">
          <div className="flex items-center gap-4">
            <div className="w-12 h-12 rounded-xl bg-gradient-to-tr from-[#00B4D8]/20 to-blue-500/20 border border-[#00B4D8]/30 flex items-center justify-center">
              <Zap className="w-6 h-6 text-[#00B4D8]" />
            </div>
            <div>
              <div className="flex items-center gap-3">
                <h1 className="text-2xl font-black tracking-tight text-white">Options Terminal</h1>
                <span className="px-2.5 py-0.5 rounded-full text-xs font-bold bg-[#00B4D8]/20 text-[#00B4D8] border border-[#00B4D8]/30">
                  European Style
                </span>
              </div>
              <p className="text-xs text-slate-400 mt-0.5">Real-time Options Chain, Black-Scholes Greeks, and PnL Payoff Modeling</p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-3 w-full md:w-auto">
            {/* Symbol selector */}
            <div className="relative bg-[#131E3D] px-3 py-2 rounded-xl border border-slate-700/60 flex items-center gap-2">
              <span className="text-xs font-semibold text-slate-400">Underlying:</span>
              <select 
                value={symbol}
                onChange={(e) => setSymbol(e.target.value)}
                className="bg-transparent text-white font-bold text-sm focus:outline-none cursor-pointer pr-4"
              >
                <option value="BTCUSDT" className="bg-[#0D152D] text-white">BTC/USDT</option>
                <option value="ETHUSDT" className="bg-[#0D152D] text-white">ETH/USDT</option>
                <option value="SOLUSDT" className="bg-[#0D152D] text-white">SOL/USDT</option>
              </select>
            </div>

            {/* Mark price badge */}
            <div className="bg-[#131E3D] px-4 py-2 rounded-xl border border-slate-700/60">
              <div className="text-[10px] uppercase font-bold text-slate-400">Mark Price</div>
              <div className="text-base font-black text-emerald-400">${markPrice.toLocaleString()}</div>
            </div>

            {/* Refresh button */}
            <button 
              onClick={() => { fetchChain(); fetchPositions(); }}
              className="p-2.5 rounded-xl bg-[#131E3D] hover:bg-slate-700/50 border border-slate-700/60 text-slate-300 hover:text-white transition"
              title="Refresh Quotes"
            >
              <RefreshCw className={`w-4 h-4 ${isLoading ? 'animate-spin text-[#00B4D8]' : ''}`} />
            </button>
          </div>
        </div>

        {/* Expiry Bar */}
        <div className="flex items-center justify-between bg-[#0D152D] px-5 py-3 rounded-xl border border-slate-800">
          <div className="flex items-center gap-2">
            <span className="text-xs font-bold text-slate-400 uppercase tracking-wider">Expiration:</span>
            {['7D', '14D', '30D'].map((tab) => (
              <button
                key={tab}
                onClick={() => setExpiryTab(tab)}
                className={`px-3 py-1 text-xs font-bold rounded-lg transition ${
                  expiryTab === tab 
                    ? 'bg-[#00B4D8] text-slate-950 shadow-md shadow-[#00B4D8]/20' 
                    : 'bg-[#131E3D] text-slate-400 hover:text-white hover:bg-slate-700/40'
                }`}
              >
                {tab === '7D' ? '7 Days (Weekly)' : tab === '14D' ? '14 Days (Bi-Weekly)' : '30 Days (Monthly)'}
              </button>
            ))}
          </div>

          <div className="text-xs text-slate-400 hidden sm:flex items-center gap-2">
            <span className="inline-block w-2 h-2 rounded-full bg-emerald-400 animate-pulse"></span>
            <span>Settlement: Cash USDT</span>
          </div>
        </div>

        {/* Main Grid: Options Chain Table + Sidebar */}
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
          
          {/* Options Chain (Left 7 Cols) */}
          <div className="lg:col-span-7 bg-[#0D152D] rounded-2xl border border-slate-800 overflow-hidden flex flex-col shadow-xl">
            <div className="px-5 py-4 border-b border-slate-800 flex justify-between items-center">
              <div>
                <h3 className="font-bold text-base text-white flex items-center gap-2">
                  <Activity className="w-4 h-4 text-[#00B4D8]" />
                  Options Matrix & Greeks
                </h3>
                <p className="text-xs text-slate-400 mt-0.5">Click any Ask price to select Call or Put contract</p>
              </div>
              <div className="flex items-center gap-2 text-xs">
                <span className="flex items-center gap-1 text-emerald-400 font-semibold">
                  <span className="w-2 h-2 rounded-full bg-emerald-400"></span> Calls
                </span>
                <span className="text-slate-600">|</span>
                <span className="flex items-center gap-1 text-red-400 font-semibold">
                  <span className="w-2 h-2 rounded-full bg-red-400"></span> Puts
                </span>
              </div>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-center text-xs">
                <thead>
                  <tr className="bg-[#131E3D] border-b border-slate-800 text-slate-400 font-bold uppercase tracking-wider">
                    <th colSpan="3" className="py-2.5 px-2 text-emerald-400 bg-emerald-500/10 border-r border-slate-800">Calls</th>
                    <th className="py-2.5 px-4 text-white bg-slate-800/60">Strike ($)</th>
                    <th colSpan="3" className="py-2.5 px-2 text-red-400 bg-red-500/10 border-l border-slate-800">Puts</th>
                  </tr>
                  <tr className="border-b border-slate-800 text-[11px] text-slate-400">
                    <th className="py-2 px-2">Delta</th>
                    <th className="py-2 px-2">IV</th>
                    <th className="py-2 px-3 border-r border-slate-800 text-emerald-400">Ask</th>
                    <th className="py-2 px-4 bg-slate-800/40 text-slate-300 font-semibold">Strike</th>
                    <th className="py-2 px-3 border-l border-slate-800 text-red-400">Ask</th>
                    <th className="py-2 px-2">IV</th>
                    <th className="py-2 px-2">Delta</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/50">
                  {isLoading ? (
                    <tr>
                      <td colSpan="7" className="py-12 text-slate-500">
                        <RefreshCw className="w-6 h-6 animate-spin mx-auto mb-2 text-[#00B4D8]" />
                        Loading real-time options chain quotes...
                      </td>
                    </tr>
                  ) : chain.map((row) => {
                    const isATM = Math.abs(row.strike - markPrice) <= (symbol === 'BTCUSDT' ? 500 : 50);
                    const isSelectedCall = selectedOption?.strike === row.strike && selectedOption?.type === 'call';
                    const isSelectedPut = selectedOption?.strike === row.strike && selectedOption?.type === 'put';

                    return (
                      <tr 
                        key={row.strike} 
                        className={`hover:bg-slate-800/40 transition-colors ${
                          isATM ? 'bg-amber-500/5' : ''
                        }`}
                      >
                        {/* CALL GREEKS & ASK */}
                        <td className="py-2.5 px-2 font-mono text-slate-400">{row.call.delta}</td>
                        <td className="py-2.5 px-2 font-mono text-slate-400">{row.call.iv}</td>
                        <td 
                          onClick={() => setSelectedOption({
                            strike: row.strike,
                            type: 'call',
                            side: 'buy',
                            premium: row.call.ask,
                            delta: row.call.delta,
                            iv: row.call.iv
                          })}
                          className={`py-2.5 px-3 border-r border-slate-800 font-mono font-bold cursor-pointer transition ${
                            isSelectedCall 
                              ? 'bg-emerald-500/30 text-emerald-300 ring-1 ring-inset ring-emerald-500' 
                              : 'text-emerald-400 hover:bg-emerald-500/10'
                          }`}
                        >
                          ${row.call.ask.toFixed(2)}
                        </td>

                        {/* STRIKE PRICE */}
                        <td className="py-2.5 px-4 font-black text-white bg-slate-800/30 font-mono">
                          ${row.strike.toLocaleString()}
                          {isATM && (
                            <span className="ml-1.5 text-[9px] font-bold px-1.5 py-0.2 rounded bg-amber-500/20 text-amber-400 border border-amber-500/30">
                              ATM
                            </span>
                          )}
                        </td>

                        {/* PUT ASK & GREEKS */}
                        <td 
                          onClick={() => setSelectedOption({
                            strike: row.strike,
                            type: 'put',
                            side: 'buy',
                            premium: row.put.ask,
                            delta: row.put.delta,
                            iv: row.put.iv
                          })}
                          className={`py-2.5 px-3 border-l border-slate-800 font-mono font-bold cursor-pointer transition ${
                            isSelectedPut 
                              ? 'bg-red-500/30 text-red-300 ring-1 ring-inset ring-red-500' 
                              : 'text-red-400 hover:bg-red-500/10'
                          }`}
                        >
                          ${row.put.ask.toFixed(2)}
                        </td>
                        <td className="py-2.5 px-2 font-mono text-slate-400">{row.put.iv}</td>
                        <td className="py-2.5 px-2 font-mono text-slate-400">{row.put.delta}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>

          {/* Sidebar: Order Entry + Payoff Chart (Right 5 Cols) */}
          <div className="lg:col-span-5 space-y-6">
            
            {/* Order Entry Box */}
            <div className="bg-[#0D152D] rounded-2xl border border-slate-800 p-5 shadow-xl">
              <div className="flex justify-between items-center mb-4">
                <h3 className="font-bold text-base text-white">Contract Order Entry</h3>
                {selectedOption && (
                  <span className={`px-2.5 py-0.5 rounded-full text-xs font-black uppercase ${
                    selectedOption.type === 'call' 
                      ? 'bg-emerald-500/20 text-emerald-400 border border-emerald-500/30' 
                      : 'bg-red-500/20 text-red-400 border border-red-500/30'
                  }`}>
                    BUY {selectedOption.type}
                  </span>
                )}
              </div>

              {selectedOption ? (
                <div className="space-y-4">
                  {/* Selected Contract Info */}
                  <div className="bg-[#131E3D] p-3.5 rounded-xl border border-slate-700/60 flex justify-between items-center">
                    <div>
                      <div className="text-xs text-slate-400">Contract</div>
                      <div className="font-bold text-white text-sm">
                        {symbol} ${selectedOption.strike.toLocaleString()} {selectedOption.type.toUpperCase()}
                      </div>
                    </div>
                    <div className="text-right">
                      <div className="text-xs text-slate-400">Ask Premium</div>
                      <div className="font-mono font-bold text-emerald-400 text-sm">
                        ${selectedOption.premium.toFixed(2)} USDT
                      </div>
                    </div>
                  </div>

                  {/* Size Input & Presets */}
                  <div>
                    <div className="flex justify-between items-center mb-1.5">
                      <label className="text-xs font-semibold text-slate-400">Number of Contracts</label>
                      <span className="text-[11px] text-slate-500">1 Contract = 1 {symbol.replace('USDT', '')}</span>
                    </div>
                    <input 
                      type="number"
                      step="0.1"
                      min="0.1"
                      value={size}
                      onChange={(e) => setSize(e.target.value)}
                      className="w-full bg-[#131E3D] border border-slate-700 rounded-xl px-4 py-2.5 text-white font-mono font-bold focus:outline-none focus:border-[#00B4D8]"
                    />
                    <div className="grid grid-cols-4 gap-2 mt-2">
                      {['0.1', '0.5', '1.0', '5.0'].map((preset) => (
                        <button
                          key={preset}
                          type="button"
                          onClick={() => setSize(preset)}
                          className={`py-1 text-xs font-bold rounded-lg border transition ${
                            size === preset 
                              ? 'bg-[#00B4D8]/20 text-[#00B4D8] border-[#00B4D8]/50' 
                              : 'bg-[#131E3D] text-slate-400 border-slate-700/60 hover:text-white'
                          }`}
                        >
                          {preset}
                        </button>
                      ))}
                    </div>
                  </div>

                  {/* Metrics readout */}
                  <div className="bg-[#131E3D]/60 rounded-xl p-3 border border-slate-800 space-y-2 text-xs">
                    <div className="flex justify-between text-slate-400">
                      <span>Total Premium Cost:</span>
                      <span className="font-bold text-white font-mono">${totalCost.toFixed(2)} USDT</span>
                    </div>
                    <div className="flex justify-between text-slate-400">
                      <span>Breakeven Price:</span>
                      <span className="font-bold text-[#00B4D8] font-mono">${breakEven.toLocaleString()}</span>
                    </div>
                    <div className="flex justify-between text-slate-400">
                      <span>Maximum Risk:</span>
                      <span className="font-bold text-red-400 font-mono">${totalCost.toFixed(2)} USDT (Capped)</span>
                    </div>
                    <div className="flex justify-between text-slate-400">
                      <span>Delta / IV:</span>
                      <span className="font-mono text-slate-300 font-semibold">{selectedOption.delta} / {selectedOption.iv}</span>
                    </div>
                  </div>

                  {/* Buy Button */}
                  <button
                    onClick={handleBuy}
                    disabled={isOrdering}
                    className={`w-full py-3.5 rounded-xl font-bold text-sm tracking-wide transition shadow-lg flex items-center justify-center gap-2 ${
                      selectedOption.type === 'call'
                        ? 'bg-gradient-to-r from-emerald-500 to-teal-500 hover:from-emerald-400 hover:to-teal-400 text-slate-950 shadow-emerald-500/20'
                        : 'bg-gradient-to-r from-red-500 to-rose-500 hover:from-red-400 hover:to-rose-400 text-white shadow-red-500/20'
                    }`}
                  >
                    {isOrdering ? (
                      <>
                        <RefreshCw className="w-4 h-4 animate-spin" />
                        Executing On Ledger...
                      </>
                    ) : (
                      <>
                        <ShieldCheck className="w-4 h-4" />
                        Buy {size} {selectedOption.type.toUpperCase()} (${totalCost.toFixed(2)} USDT)
                      </>
                    )}
                  </button>
                </div>
              ) : (
                <div className="text-center py-10 text-slate-500 text-sm">
                  Select an Ask quote from the options chain to configure your trade.
                </div>
              )}
            </div>

            {/* Theoretical Payoff Curve */}
            <div className="bg-[#0D152D] rounded-2xl border border-slate-800 p-5 shadow-xl">
              <div className="flex justify-between items-center mb-3">
                <h3 className="font-bold text-base text-white">Theoretical Payoff at Expiry</h3>
                <span className="text-[11px] text-slate-400">PnL vs Underlying Spot</span>
              </div>
              <div ref={chartContainerRef} className="w-full h-[280px] rounded-lg overflow-hidden" />
              <div className="mt-3 flex justify-between items-center text-[11px] text-slate-400 px-1">
                <span>Green: In-The-Money Profit</span>
                <span>Red: Premium Risk</span>
              </div>
            </div>

          </div>

        </div>

        {/* User Open Positions Section */}
        {user && (
          <div className="bg-[#0D152D] rounded-2xl border border-slate-800 overflow-hidden shadow-xl">
            <div className="px-6 py-4 border-b border-slate-800 flex justify-between items-center">
              <div>
                <h3 className="font-bold text-base text-white flex items-center gap-2">
                  <ShieldCheck className="w-4 h-4 text-emerald-400" />
                  My Active Option Positions ({positions.length})
                </h3>
                <p className="text-xs text-slate-400 mt-0.5">Positions are cash-settled in USDT automatically upon expiry or can be closed early</p>
              </div>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="bg-[#131E3D] border-b border-slate-800 text-slate-400 font-bold uppercase tracking-wider">
                    <th className="py-3 px-6">Contract</th>
                    <th className="py-3 px-4">Type</th>
                    <th className="py-3 px-4">Strike</th>
                    <th className="py-3 px-4">Size</th>
                    <th className="py-3 px-4">Premium Paid</th>
                    <th className="py-3 px-4">Expiry Date</th>
                    <th className="py-3 px-6 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/60">
                  {positions.length === 0 ? (
                    <tr>
                      <td colSpan="7" className="py-10 text-center text-slate-500">
                        No active option contracts found. Select a strike above to buy an option.
                      </td>
                    </tr>
                  ) : positions.map((pos) => {
                    const strike = parseFloat(pos.strike_price);
                    const isCall = pos.type === 'call';
                    const intrinsic = isCall ? Math.max(0, markPrice - strike) : Math.max(0, strike - markPrice);
                    const estimatedPayoff = intrinsic * parseFloat(pos.size);
                    const pnl = estimatedPayoff - parseFloat(pos.premium_paid);

                    return (
                      <tr key={pos.id} className="hover:bg-slate-800/30 transition">
                        <td className="py-3.5 px-6 font-bold text-white font-mono">{pos.symbol}</td>
                        <td className="py-3.5 px-4">
                          <span className={`px-2 py-0.5 rounded text-[10px] font-black uppercase ${
                            isCall ? 'bg-emerald-500/20 text-emerald-400' : 'bg-red-500/20 text-red-400'
                          }`}>
                            {pos.type}
                          </span>
                        </td>
                        <td className="py-3.5 px-4 font-mono font-semibold text-slate-200">
                          ${strike.toLocaleString()}
                        </td>
                        <td className="py-3.5 px-4 font-mono text-slate-300">{pos.size}</td>
                        <td className="py-3.5 px-4 font-mono text-slate-300">${parseFloat(pos.premium_paid).toFixed(2)} USDT</td>
                        <td className="py-3.5 px-4 text-slate-400">
                          {pos.expiry_date ? new Date(pos.expiry_date).toLocaleDateString() : '7 Days'}
                        </td>
                        <td className="py-3.5 px-6 text-right">
                          <button
                            onClick={() => handleClosePosition(pos.id)}
                            disabled={isClosingId === pos.id}
                            className="px-3 py-1.5 rounded-lg text-xs font-bold bg-slate-800 hover:bg-slate-700 text-slate-200 hover:text-white border border-slate-700 transition"
                          >
                            {isClosingId === pos.id ? 'Settling...' : 'Close & Settle'}
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        )}

      </div>
    </div>
  );
}
