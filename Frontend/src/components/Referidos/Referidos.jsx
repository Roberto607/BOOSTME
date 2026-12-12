import React, { useState, useEffect, useCallback } from 'react';
import { Users, Coins, TrendingUp, Copy } from 'lucide-react';
import { REFERRALS_API_BASE_URL } from "../../Base";
import { useAuth } from '../../contexts/AuthContext';

const Referidos = () => {
  const [referralData, setReferralData] = useState({
    referralCode: '',
    referralCount: 0,
    totalReferralEarnings: 0,
    pendingEarnings: 0,
    canWithdraw: false,
    referralLink: '',
    commissionRate: 0,
    minReferrals: 0,
    minWithdrawalAmount: 0,
    planName: 'Free',
  });

  const [earnings, setEarnings] = useState([]);
  const [withdrawals, setWithdrawals] = useState([]);
  const [activeTab, setActiveTab] = useState('overview');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [copyMessage, setCopyMessage] = useState('');
  const { accessToken } = useAuth();

  /* =======================
     HELPERS
  ======================== */

  const getMinReferrals = () => {
    return Math.max(referralData.minReferrals - referralData.referralCount, 0);
  };

  /* =======================
     API
  ======================== */

  const buildAuthHeaders = useCallback(() => {
    const headers = {};
    if (accessToken) {
      headers.Authorization = `Bearer ${accessToken}`;
    }
    return headers;
  }, [accessToken]);

  const loadReferralData = useCallback(async () => {
    try {
      const res = await fetch(`${REFERRALS_API_BASE_URL}/system/stats/`, {
        credentials: 'include',
        headers: buildAuthHeaders(),
      });

      if (!res.ok) {
        const text = await res.text();
        throw new Error(text || 'No se pudo cargar la información de referidos');
      }

      const data = await res.json();

      setReferralData({
        referralCode: data.referral_code || '',
        referralCount: data.total_referrals ?? 0,
        totalReferralEarnings: data.total_earnings ?? 0,
        pendingEarnings: data.pending_earnings ?? 0,
        canWithdraw: Boolean(data.can_withdraw),
        referralLink: data.referral_code
          ? `${window.location.origin}/register?ref=${data.referral_code}`
          : '',
        commissionRate: data.commission_rate ?? 0,
        minReferrals: data.min_referrals ?? 0,
        minWithdrawalAmount: data.min_withdrawal_amount ?? 0,
        planName: data.plan_name || 'Free',
      });
    } catch (err) {
      setError(err.message || 'Error cargando los referidos');
    } finally {
      setLoading(false);
    }
  }, [buildAuthHeaders]);

  const loadEarnings = useCallback(async () => {
    try {
      const res = await fetch(`${REFERRALS_API_BASE_URL}/earnings/`, {
        credentials: 'include',
        headers: buildAuthHeaders(),
      });
      if (!res.ok) {
        throw new Error('No se pudo cargar el historial de ganancias');
      }
      const data = await res.json();
      setEarnings(data.results || data);
    } catch (err) {
      setError(err.message || 'Error cargando ganancias');
    }
  }, [buildAuthHeaders]);

  const loadWithdrawals = useCallback(async () => {
    try {
      const res = await fetch(`${REFERRALS_API_BASE_URL}/withdrawals/`, {
        credentials: 'include',
        headers: buildAuthHeaders(),
      });
      if (!res.ok) {
        throw new Error('No se pudo cargar el historial de retiros');
      }
      const data = await res.json();
      setWithdrawals(data.results || data);
    } catch (err) {
      setError(err.message || 'Error cargando retiros');
    }
  }, [buildAuthHeaders]);

  useEffect(() => { loadReferralData(); }, [loadReferralData]);
  useEffect(() => {
    if (activeTab === 'earnings') loadEarnings();
    if (activeTab === 'withdrawals') loadWithdrawals();
  }, [activeTab, loadEarnings, loadWithdrawals]);

  const handleCopyReferralLink = async () => {
    if (!referralData.referralLink) return;

    try {
      await navigator.clipboard.writeText(referralData.referralLink);
      setCopyMessage('Enlace copiado');
    } catch {
      const fallbackInput = document.createElement('textarea');
      fallbackInput.value = referralData.referralLink;
      fallbackInput.style.position = 'fixed';
      fallbackInput.style.opacity = '0';
      document.body.appendChild(fallbackInput);
      fallbackInput.select();
      document.execCommand('copy');
      if (fallbackInput.parentNode) {
        fallbackInput.parentNode.removeChild(fallbackInput);
      }
      setCopyMessage('Enlace copiado');
    }

    setTimeout(() => setCopyMessage(''), 2000);
  };

  /* =======================
     STATES
  ======================== */

  if (loading) return <div className="flex justify-center items-center h-screen">Cargando...</div>;
  if (error) return <div className="flex justify-center items-center h-screen text-red-600">{error}</div>;

  return (
    <div className="min-h-screen bg-gray-50 px-3 sm:px-6 lg:px-10 py-4">

      {/* HEADER */}
      <div className="text-center mb-6">
        <h1 className="text-2xl sm:text-3xl font-bold text-gray-800">
          Sistema de Referidos
        </h1>
        <p className="text-sm sm:text-base text-gray-600">
          Gana Rise cuando tus referidos completan tareas
        </p>
      </div>

      {/* STATS */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4 mb-6">
        <StatCard icon={Users} label="Referidos" value={referralData.referralCount} />
        <StatCard icon={Coins} label="Ganancias" value={`${Number(referralData.totalReferralEarnings).toFixed(2)} Rise`} />
        <StatCard icon={TrendingUp} label="Pendiente" value={`${Number(referralData.pendingEarnings).toFixed(2)} Rise`} />
      </div>

      {/* LINK */}
      <div className="bg-white rounded-xl shadow p-4 mb-6">
        <h3 className="text-sm font-semibold text-gray-700 mb-2">
          Tu enlace de referido
        </h3>
        <div className="flex flex-col sm:flex-row gap-2">
          <input
            readOnly
            value={referralData.referralLink}
            className="w-full p-2 sm:p-3 border rounded-lg text-sm"
          />
          <button
            type="button"
            onClick={handleCopyReferralLink}
            className="bg-blue-600 hover:bg-blue-700 text-white px-4 py-2 rounded-lg flex items-center justify-center gap-1"
          >
            <Copy size={16} /> Copiar
          </button>
        </div>
        {copyMessage && (
          <p className="text-xs text-emerald-600 mt-2">{copyMessage}</p>
        )}
      </div>

      {/* NEXT WITHDRAW */}
      <div className="bg-white rounded-xl shadow p-4 mb-6">
        <h4 className="text-xs uppercase text-gray-500">Próximo retiro</h4>
        <p className="text-lg sm:text-xl font-bold text-gray-800">
          {referralData.canWithdraw
            ? 'Disponible ahora'
            : getMinReferrals() > 0
              ? `Necesitas ${getMinReferrals()} referidos más`
              : `Necesitas ${Number(referralData.minWithdrawalAmount).toFixed(2)} Rise para retirar`}
        </p>
      </div>

      {/* TABS */}
      <div className="flex gap-2 mb-4 overflow-x-auto">
        {['overview', 'earnings', 'withdrawals'].map(tab => (
          <button
            key={tab}
            onClick={() => setActiveTab(tab)}
            className={`min-w-[110px] px-4 py-2 rounded-lg text-sm font-semibold
              ${activeTab === tab
                ? 'bg-blue-600 text-white'
                : 'bg-white text-gray-600 border'}`}
          >
            {tab === 'overview' ? 'Resumen' : tab === 'earnings' ? 'Ganancias' : 'Retiros'}
          </button>
        ))}
      </div>

      {/* CONTENT */}
      <div className="bg-white rounded-xl shadow p-3 sm:p-4 max-h-[60vh] overflow-y-auto">
        {activeTab === 'overview' && (
          <ul className="text-sm text-gray-600 space-y-2">
            <li>Plan actual: <strong>{referralData.planName}</strong></li>
            <li>
              Comisión: <strong>{Number(referralData.commissionRate * 100).toFixed(0)}%</strong> de las recompensas Rise que generen tus referidos al completar tareas.
            </li>
            <li>
              Tu plan requiere <strong>{referralData.minReferrals}</strong> referidos para cumplir el requisito de retiro.
            </li>
            <li>Las ganancias por referidos se acreditan en Rise, la moneda interna de RiseMe.</li>
          </ul>
        )}

        {activeTab === 'earnings' &&
          earnings.map(e => (
            <Row
              key={e.id}
              left={`${e.referred_user_username} · ${new Date(e.created_at).toLocaleDateString()}`}
              right={`+${Number(e.amount).toFixed(2)} Rise`}
            />
          ))}

        {activeTab === 'withdrawals' &&
          withdrawals.map(w => (
            <Row
              key={w.id}
              left={`${new Date(w.created_at).toLocaleDateString()}`}
              right={`${Number(w.amount).toFixed(2)} Rise · ${w.status}`}
            />
          ))}
      </div>
    </div>
  );
};

/* =======================
   COMPONENTS
======================= */

const StatCard = ({ icon, label, value }) => (
    <div className="bg-white rounded-xl shadow p-4 flex items-center gap-3">
      {React.createElement(icon, { className: 'text-blue-600 w-6 h-6 sm:w-7 sm:h-7' })}
      <div>
        <p className="text-xs sm:text-sm text-gray-500">{label}</p>
        <p className="text-lg sm:text-xl font-bold text-gray-800">{value}</p>
      </div>
    </div>
);

const Row = ({ left, right }) => (
  <div className="flex flex-col sm:flex-row sm:justify-between gap-1 py-2 border-b text-sm">
    <span className="text-gray-600">{left}</span>
    <span className="font-semibold text-gray-800">{right}</span>
  </div>
);

export default Referidos;
