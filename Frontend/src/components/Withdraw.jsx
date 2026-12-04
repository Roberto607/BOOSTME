import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { useAuth } from '../contexts/AuthContext';
import { profileService } from '../services/profileService';
import { X, Wallet } from 'lucide-react';

const Withdraw = () => {
  const { user, setUser, isAuthenticated, loading } = useAuth();
  const navigate = useNavigate();
  const [boostAmount, setBoostAmount] = useState('');
  const [walletAddress, setWalletAddress] = useState('');
  const [network, setNetwork] = useState('polygon');
  const [error, setError] = useState(null);
  const [success, setSuccess] = useState(null);
  const [isProcessing, setIsProcessing] = useState(false);

  useEffect(() => {
    if (!loading && !isAuthenticated) {
      navigate('/login');
    }
  }, [loading, isAuthenticated, navigate]);

  const earnedBoost = Number(user?.earned_boost || 0);
  const currentWeekWithdrawn = Number(user?.current_week_withdrawn || 0);
  const weeklyLimit = Number(user?.weekly_limit || user?.user_plan?.weekly_withdrawal_limit || 0);
  const walletBalance = Number(user?.balance || 0);
  const availableBoost = Math.max(0, earnedBoost);
  const remainingToLimit = Math.max(0, weeklyLimit - currentWeekWithdrawn);
  const maxWithdrawAllowed = Math.min(availableBoost, remainingToLimit);
  const canWithdraw = availableBoost > 540 && maxWithdrawAllowed >= 100;

  // Validar dirección según red seleccionada
  const isValidWallet = (() => {
    const v = walletAddress.trim();
    if (!v) return false;
    if (network === 'polygon' || network === 'bsc' || network === 'ethereum') {
      return v.startsWith('0x') && v.length === 42 && /^0x[a-fA-F0-9]{40}$/.test(v);
    }
    if (network === 'tron') {
      return v.startsWith('T') && v.length === 34;
    }
    if (network === 'omni' || network === 'bitcoin') {
      return v.startsWith('1') || v.startsWith('3') || v.toLowerCase().startsWith('bc1');
    }
    return false;
  })();

  const handleSubmit = async (event) => {
    event.preventDefault();
    setError(null);
    setSuccess(null);

    if (!walletAddress) {
      setError('Por favor ingresa una dirección de wallet.');
      return;
    }

    if (!isValidWallet) {
      setError('Dirección de wallet inválida. Debe ser un formato Ethereum válido (0x...)');
      return;
    }

    const amount = Number(boostAmount);
    if (!amount || amount <= 0) {
      setError('Ingresa un monto válido mayor a 0 Rise.');
      return;
    }

    if (amount < 100) {
      setError('El monto mínimo de retiro es 100 Rise (0.25 USDT).');
      return;
    }

    if (amount > availableBoost) {
      setError('Solo puedes retirar Rise ganado por tareas.');
      return;
    }

    if (amount > remainingToLimit) {
      setError('Superas el límite semanal de retiro.');
      return;
    }

    setIsProcessing(true);
    try {
      const result = await profileService.withdrawBoost(amount, walletAddress, network);
      setSuccess(`✅ Retiro procesado. Recibirás ${result.received_usdt} USDT en tu wallet. TX: ${result.tx_hash?.slice(0, 10)}...`);
      setBoostAmount('');
      setWalletAddress('');

      const updatedUser = {
        ...user,
        earned_boost: Math.max(0, earnedBoost - amount),
        boost_balance: Math.max(0, (user?.boost_balance || 0) - amount),
        balance: walletBalance + Number(result.received_usdt || 0),
        current_week_withdrawn: currentWeekWithdrawn + amount
      };
      setUser(updatedUser);
    } catch (err) {
      setError(err.message || 'Error procesando el retiro.');
    } finally {
      setIsProcessing(false);
    }
  };

  return (
    <div className="withdraw-page min-h-screen py-8 text-slate-900">
      <div className="mx-auto w-full max-w-3xl px-4 sm:px-6">
        <div className="withdraw-heading mb-6 rounded-[2rem] px-6 py-5 sm:px-10">
          <div className="flex items-start justify-between gap-4">
            <div>
              <h1 className="text-2xl font-bold md:text-3xl">Retiro de Rise</h1>
              <p className="mt-2 text-sm text-slate-500">100 Rise = 0.25 USDT</p>
            </div>
            <button
            className="withdraw-close rounded-full p-3 transition"
              onClick={() => navigate('/dashboard')}
              aria-label="Volver al dashboard"
            >
              <X size={24} />
            </button>
          </div>
        </div>

        <div className="withdraw-card rounded-[2rem] p-6">
          <div className="flex items-center justify-between gap-4 border-b border-slate-200 pb-5">
            <div>
              <p className="text-sm text-slate-500">Saldo en Wallet</p>
              <p className="mt-2 text-3xl font-bold text-slate-950">{walletBalance.toFixed(2)} USDT</p>
            </div>
            <div className="withdraw-wallet-icon flex h-14 w-14 items-center justify-center rounded-3xl">
              <Wallet className="h-8 w-8" />
            </div>
          </div>

          <div className="grid gap-4 py-6 sm:grid-cols-3">
            <div className="withdraw-stat rounded-3xl p-4">
              <p className="text-sm text-slate-500">Rise Ganado</p>
              <p className="mt-2 text-xl font-semibold text-slate-950">{availableBoost}</p>
            </div>
            <div className="withdraw-stat rounded-3xl p-4">
              <p className="text-sm text-slate-500">Retirado esta semana</p>
              <p className="mt-2 text-xl font-semibold text-slate-950">{currentWeekWithdrawn} / {weeklyLimit} Rise</p>
            </div>
            <div className="withdraw-stat rounded-3xl p-4">
              <p className="text-sm text-slate-500">Límite restante</p>
              <p className="mt-2 text-xl font-semibold text-slate-950">{remainingToLimit} Rise</p>
            </div>
          </div>

          <p className="rounded-3xl bg-sky-50 p-4 text-sm text-sky-800">
            Requisitos: más de 540 Rise ganados y 10 referidos nuevos desde el último retiro. No hace falta verificar el correo.
          </p>

          {!canWithdraw && (
            <div className="withdraw-warning rounded-3xl p-4">
              <p className="text-sm">
                Para retirar necesitas más de 540 Rise ganados, 10 referidos nuevos desde tu último retiro y no haber alcanzado el límite semanal. No se requiere verificar el correo.
              </p>
            </div>
          )}

          <form className="mt-6 space-y-4" onSubmit={handleSubmit}>
            <label className="block text-sm font-semibold text-slate-700">
              Dirección de Wallet
              <select
                value={network}
                onChange={(e) => setNetwork(e.target.value)}
                className="withdraw-input mt-2 mb-2 w-full rounded-3xl border px-4 py-2 text-sm outline-none"
              >
                <option value="polygon">Polygon (USDT)</option>
                <option value="bsc">BSC (USDT BEP-20)</option>
                <option value="tron">TRON (USDT TRC-20)</option>
                <option value="omni">Bitcoin/Omni</option>
              </select>
              <input
                type="text"
                value={walletAddress}
                onChange={(e) => {
                  setError(null);
                  setWalletAddress(e.target.value);
                }}
                placeholder={network === 'tron' ? 'T...' : network === 'omni' ? '1... or bc1...' : '0x...'}
                disabled={isProcessing}
                className="withdraw-input mt-2 w-full rounded-3xl border px-4 py-3 text-sm outline-none transition"
              />
              {walletAddress && !isValidWallet && (
                <p className="mt-1 text-xs text-rose-600">Dirección inválida para la red seleccionada.</p>
              )}
              {isValidWallet && (
                <p className="mt-1 text-xs text-emerald-600">✓ Dirección válida</p>
              )}
            </label>

            <label className="block text-sm font-semibold text-slate-700">
              Rise a retirar
              <input
                type="number"
                min="100"
                step="1"
                max={maxWithdrawAllowed}
                value={boostAmount}
                onChange={(e) => {
                  setError(null);
                  setBoostAmount(e.target.value);
                }}
                onBlur={(e) => {
                  const v = Number(e.target.value) || 0;
                  if (v > maxWithdrawAllowed) {
                    setError(`El máximo disponible para retirar ahora es ${maxWithdrawAllowed} Rise.`);
                    setBoostAmount(String(maxWithdrawAllowed));
                  }
                }}
                placeholder="Ej. 100"
                disabled={isProcessing}
                className="withdraw-input mt-2 w-full rounded-3xl border px-4 py-3 text-sm outline-none transition"
              />
            </label>

            <div className="space-y-1 text-sm text-slate-500">
              <p>Disponible: {availableBoost} Rise ({(Number(boostAmount) / 400 || 0).toFixed(4)} USDT)</p>
              <p>Máximo retirable ahora: {maxWithdrawAllowed} Rise</p>
            </div>

            {error && (<p className="withdraw-warning rounded-3xl px-4 py-3 text-sm">{error}</p>)}
            {success && (<p className="rounded-3xl bg-emerald-50 px-4 py-3 text-sm text-emerald-700 ring-1 ring-emerald-200">{success}</p>)}

            <button
              type="submit"
              disabled={!canWithdraw || isProcessing || !boostAmount || !walletAddress || Number(boostAmount) < 100 || Number(boostAmount) > maxWithdrawAllowed || !isValidWallet}
              className="withdraw-submit w-full rounded-full px-6 py-3 text-sm font-semibold text-white transition disabled:cursor-not-allowed disabled:opacity-50"
            >
              {isProcessing ? 'Procesando...' : 'Confirmar retiro'}
            </button>
          </form>
        </div>
      </div>
    </div>
  );
};

export default Withdraw;
