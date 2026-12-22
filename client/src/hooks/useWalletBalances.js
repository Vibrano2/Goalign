import { useCallback, useEffect, useMemo, useState } from 'react';
import { API_BASE_URL } from '../utils/api';
import { fetchMarketData } from '../services/marketService';
import { buildPriceMap, valueBalances } from '../utils/balances';

/**
 * The one balance data source for Wallet, Profile and Home:
 * raw rows from GET /api/wallet/balances/<id> valued with live
 * CoinGecko prices via utils/balances.valueBalances.
 *
 * `valuation` is null until balances load; `priceError` is set when
 * live prices could not be fetched (totals then exclude unpriced
 * coins and `valuation.complete` is false -- never invented prices).
 */
export default function useWalletBalances(user) {
  const [balances, setBalances] = useState(null);
  const [priceMap, setPriceMap] = useState({});
  const [priceError, setPriceError] = useState(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState(null);

  const userId = user?.dbId || user?.uid || null;

  const reload = useCallback(async () => {
    if (!userId) {
      setBalances(null);
      setIsLoading(false);
      return;
    }
    setIsLoading(true);
    const [balResult, marketResult] = await Promise.allSettled([
      fetch(`${API_BASE_URL}/api/wallet/balances/${userId}`).then(
        async (res) => {
          const data = await res.json().catch(() => ({}));
          if (!res.ok || !Array.isArray(data.balances)) {
            throw new Error(data.error || 'Could not load balances');
          }
          return data.balances;
        }
      ),
      fetchMarketData(),
    ]);

    if (balResult.status === 'fulfilled') {
      setBalances(balResult.value);
      setError(null);
    } else {
      setBalances(null);
      setError(balResult.reason?.message || 'Could not load balances');
    }

    if (
      marketResult.status === 'fulfilled' &&
      marketResult.value.coins?.length
    ) {
      setPriceMap(buildPriceMap(marketResult.value.coins));
      setPriceError(null);
    } else {
      setPriceMap({});
      setPriceError('Live prices unavailable');
    }
    setIsLoading(false);
  }, [userId]);

  useEffect(() => {
    // Fetch-on-mount/user-change: setState happens after the awaited
    // network calls inside reload(), not synchronously in the effect.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    reload();
  }, [reload]);

  const valuation = useMemo(
    () => (balances ? valueBalances(balances, priceMap) : null),
    [balances, priceMap]
  );

  return {
    balances,
    priceMap,
    valuation,
    isLoading,
    error,
    priceError,
    reload,
  };
}
