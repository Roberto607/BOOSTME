import React, { useState, useEffect } from "react";
import { useAuth } from "../../contexts/AuthContext";
import { useNavigate } from "react-router-dom";
import { API_BASE_URL, PLANS_API_BASE_URL } from "../../Base";
import { Wallet, Star, Check, ArrowRight, Mail, Loader2, AlertCircle } from "lucide-react";
import Web3 from "web3";

const buildPlansUrl = () => `${PLANS_API_BASE_URL}/plans/`;

const getPlanFeatures = (features) => {
  if (Array.isArray(features)) {
    return features.map((feature) => String(feature).trim()).filter(Boolean);
  }

  if (typeof features !== 'string' || !features.trim()) {
    return [];
  }

  const trimmedFeatures = features.trim();

  try {
    const parsedFeatures = JSON.parse(trimmedFeatures);
    if (Array.isArray(parsedFeatures)) {
      return parsedFeatures.map((feature) => String(feature).trim()).filter(Boolean);
    }
  } catch {
    // Plain-text plan features are stored one per line.
  }

  return trimmedFeatures.split(/\r?\n/).map((feature) => feature.trim()).filter(Boolean);
};

const Plans = () => {
  const { user, loading, isAuthenticated, setUser, setIsAuthenticated } = useAuth();
  const navigate = useNavigate();

  const [selectedPlan, setSelectedPlan] = useState(null);
  const [isLoading, setIsLoading] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [showPlans, setShowPlans] = useState(false);
  const [showVerification, setShowVerification] = useState(false);
  const [walletConnected, setWalletConnected] = useState(false);
  const [web3, setWeb3] = useState(null);
  const [account, setAccount] = useState(null);
  const [plans, setPlans] = useState([]);

  useEffect(() => {
    const loadPlans = async () => {
      try {
        const response = await fetch(buildPlansUrl(), { credentials: 'include' });
        if (response.ok) {
          const data = await response.json();
          const normalized = Array.isArray(data?.results)
            ? data.results
            : Array.isArray(data)
              ? data
              : [];
          setPlans(normalized);
        }
      } catch (error) {
        console.error('No se pudieron cargar los planes:', error);
      }
    };

    loadPlans();
  }, []);

  useEffect(() => {
    if (loading) return;

    setShowVerification(false);
    setShowPlans(true);
  }, [user, loading]);

  /* ========================
     WALLET
  ======================== */
  const connectWallet = async () => {
    try {
      if (!window.trustwallet) {
        setError("Instala Trust Wallet en tu navegador");
        return;
      }
      await window.trustwallet.request({ method: "eth_requestAccounts" });
      const web3Instance = new Web3(window.trustwallet);
      const accounts = await web3Instance.eth.getAccounts();
      setWeb3(web3Instance);
      setAccount(accounts[0]);
      setWalletConnected(true);
      setMessage("Wallet conectada exitosamente");
    } catch {
      setError("Error al conectar la wallet");
    }
  };

  /* ========================
     TRANSFERENCIA
  ======================== */
  const transferUSDT = async (amount) => {
    try {
      const contract = new web3.eth.Contract(
        [
          {
            constant: false,
            inputs: [
              { name: "_to", type: "address" },
              { name: "_value", type: "uint256" },
            ],
            name: "transfer",
            outputs: [{ name: "", type: "bool" }],
            type: "function",
          },
        ],
        "0x55d398326f99059fF775485246999027B3197955"
      );

      const amountWei = web3.utils.toWei(amount.toString(), "mwei");
      const result = await contract.methods
        .transfer("0x879464FD10061497CCfB3c9E05a795EbAE1e8018", amountWei)
        .send({ from: account });

      return result.status;
    } catch {
      setError("Error en la transacción");
      return false;
    }
  };

  const activatePlan = async (plan) => {
    const response = await fetch(`${API_BASE_URL}/activate-plan/`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      credentials: 'include',
      body: JSON.stringify({
        plan: plan.name,
        email: user.email,
        amount: plan.price,
      }),
    });

    const responseText = await response.text();
    let data = null;
    if (responseText) {
      try {
        data = JSON.parse(responseText);
      } catch {
        throw new Error("El servidor devolvió una respuesta inválida al activar el plan.");
      }
    }

    if (!response.ok) {
      throw new Error(data?.error || "No se pudo activar el plan.");
    }
    if (!data?.user) {
      throw new Error("El servidor no confirmó la activación del plan.");
    }

    setUser({
      ...user,
      ...data.user,
      has_financial_activation: true,
      plan_name: plan.name,
    });
    setIsAuthenticated(true);
  };

  const handlePlanSelection = async (plan) => {
    if (isLoading) return;

    if (!isAuthenticated || !user) {
      navigate('/login', { state: { from: '/deposit' } });
      return;
    }

    const normalizedPlan = {
      ...plan,
      name: plan.name,
      price: Number(plan.price || 0),
      isFree: Boolean(plan.is_free),
      recommended: Boolean(plan.recommended),
      features: getPlanFeatures(plan.features),
    };

    setError("");
    setMessage("");

    if (!normalizedPlan.isFree && !user?.can_access_paid_plans) {
      setError("Los planes pagos están temporalmente desactivados hasta que el servidor pueda verificar los pagos.");
      return;
    }

    if (!normalizedPlan.isFree) {
      setSelectedPlan(normalizedPlan);
      return;
    }

    setIsLoading(true);
    try {
      await activatePlan(normalizedPlan);
      navigate('/dashboard/tasks');
    } catch (activationError) {
      setError(activationError.message || "No se pudo activar el plan gratuito.");
    } finally {
      setIsLoading(false);
    }
  };

  /* ========================
     ACTIVAR PLAN
  ======================== */
  const handleDeposit = async (e) => {
    e.preventDefault();
    setIsLoading(true);
    setError("");
    setMessage("");

    if (!selectedPlan.isFree && !user?.can_access_paid_plans) {
      setError("Los planes pagos están temporalmente desactivados hasta que el servidor pueda verificar los pagos.");
      setIsLoading(false);
      return;
    }

    if (!isAuthenticated || !user) {
      setIsLoading(false);
      navigate('/login', { state: { from: '/deposit' } });
      return;
    }

    if (!selectedPlan.isFree && !user?.can_access_paid_plans && !walletConnected) {
      setError("Conecta tu Trust Wallet");
      setIsLoading(false);
      return;
    }

    if (!selectedPlan.isFree && !user?.can_access_paid_plans) {
      const success = await transferUSDT(selectedPlan.price);
      if (!success) return setIsLoading(false);
    }

    try {
      await activatePlan(selectedPlan);
      navigate('/dashboard/tasks');
    } catch (activationError) {
      setError(activationError.message || "No se pudo activar el plan.");
    } finally {
      setIsLoading(false);
    }
  };

  /* ========================
     ESTADOS
  ======================== */
  if (loading) {
    return (
      <div className="min-h-screen flex flex-col items-center justify-center">
        <Loader2 className="w-10 h-10 text-blue-600 animate-spin mb-3" />
        <p className="text-gray-600">Cargando información...</p>
      </div>
    );
  }

  if (showVerification) {
    return (
      <div className="min-h-screen flex items-center justify-center px-4">
        <div className="bg-white p-10 rounded-xl shadow max-w-md w-full text-center">
          <Mail className="w-12 h-12 text-blue-600 mx-auto mb-4" />
          <h2 className="text-xl font-bold mb-2">Verifica tu cuenta</h2>
          <p className="text-gray-600">{user.email}</p>
          <button
            onClick={() => navigate("/verify-wallet")}
            className="mt-6 rounded-lg bg-slate-900 px-6 py-2 text-white transition hover:bg-slate-800"
          >
            Ir a verificar wallet
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className={`catalog-page plans-page home-inspired-catalog min-h-screen ${isAuthenticated ? 'authenticated-plans' : ''}`}>
      {/* PLANES */}
      {showPlans && !selectedPlan && (
        <main className="plans-list-section mx-auto w-full max-w-7xl px-4 py-8 md:px-8">
          <h1 className="mb-6 text-center text-2xl font-bold text-[var(--brand-900)]">
            Selecciona tu Plan
          </h1>
          <p className="mx-auto mb-6 max-w-3xl text-center text-sm text-slate-600">
            Los planes pagos duran 30 días. Las recompensas dependen de las tareas completadas; no se garantiza un rendimiento fijo.
          </p>
          {user?.can_access_paid_plans ? (
            <p className="mx-auto mb-6 max-w-3xl rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-center text-sm text-emerald-900" role="status">
              Esta cuenta puede activar cualquier plan sin realizar un pago.
            </p>
          ) : (
            <p className="mx-auto mb-6 max-w-3xl rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-center text-sm text-amber-900" role="status">
              Las activaciones pagadas están pausadas temporalmente mientras se implementa la verificación del pago en el servidor. No envíes USDT por estos planes.
            </p>
          )}

          {error && (
            <p className="mx-auto mb-4 max-w-2xl rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700" role="alert">
              {error}
            </p>
          )}
          {isLoading && (
            <p className="mx-auto mb-4 flex max-w-2xl items-center justify-center gap-2 text-sm text-slate-600" role="status">
              <Loader2 className="h-4 w-4 animate-spin" />
              Activando el plan gratuito...
            </p>
          )}

          <div className="catalog-list mx-auto grid w-full grid-cols-1 gap-6 md:grid-cols-2">
            {plans.map((plan) => (
              <div
                key={plan.slug || plan.name}
                onClick={() => handlePlanSelection(plan)}
                aria-disabled={isLoading}
                className={`catalog-card relative bg-white rounded-2xl p-6 shadow hover:-translate-y-1 hover:shadow-lg transition cursor-pointer
                  ${plan.recommended && "border-2 border-blue-600"}
                  ${plan.is_free && "border-2 border-emerald-500"}
                  ${isLoading ? "pointer-events-none opacity-60" : ""}
                `}
              >
                <div className="mb-4 flex flex-wrap items-center gap-2">
                  {plan.recommended && (
                    <span className="inline-flex items-center gap-1 rounded-full bg-gradient-to-r from-blue-600 to-sky-500 px-3 py-1 text-xs font-semibold text-white shadow-sm">
                      <Star className="w-3.5 h-3.5" /> Recomendado
                    </span>
                  )}

                  {plan.is_free && (
                    <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/90 px-3 py-1 text-xs font-semibold text-white shadow-sm">
                      <Wallet className="w-3.5 h-3.5" /> Gratis
                    </span>
                  )}
                </div>

                <h3 className="text-lg font-bold mb-2">{plan.name}</h3>
                <p className="text-2xl font-bold text-blue-600 mb-2">
                  {plan.is_free ? "GRATIS" : `${Number(plan.price || 0)} USDT / 30 días`}
                </p>
                <p className="mb-4 text-sm font-medium text-slate-600">
                  {Number(plan.daily_tasks || 0)} tareas diarias
                </p>

                <ul className="space-y-2 mb-6">
                  {getPlanFeatures(plan.features).map((f, i) => (
                    <li key={`${plan.slug || plan.name}-${i}`} className="flex items-center gap-2 text-gray-600">
                      <Check className="catalog-plan-check h-4 w-4 shrink-0" />
                      {f}
                    </li>
                  ))}
                </ul>

                <button
                  disabled={!plan.is_free && !user?.can_access_paid_plans}
                  className="catalog-card-action flex w-full items-center justify-center gap-2 rounded-lg bg-slate-900 py-3 font-semibold text-white transition hover:bg-slate-800 disabled:cursor-not-allowed disabled:opacity-70"
                >
                  {plan.is_free || user?.can_access_paid_plans ? 'Seleccionar' : 'Temporalmente no disponible'}
                  {plan.is_free && <ArrowRight className="w-5 h-5" />}
                </button>
              </div>
            ))}
          </div>
        </main>
      )}

      {/* FORM */}
      {selectedPlan && (
        <form
          onSubmit={handleDeposit}
          className="bg-white p-6 rounded-2xl shadow max-w-md mx-auto w-full"
        >
          <div className="flex justify-between bg-gray-100 p-4 rounded-lg mb-4">
            <strong>{selectedPlan.name}</strong>
            <button
              type="button"
              onClick={() => setSelectedPlan(null)}
              className="text-blue-600 font-semibold"
            >
              Cambiar
            </button>
          </div>

          {message && (
            <div className="mb-4 flex items-start gap-3 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-700 shadow-sm">
              <div className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-emerald-500/10">
                <Check className="h-4 w-4 text-emerald-600" />
              </div>
              <div className="flex-1">
                <p className="font-semibold">Listo</p>
                <p className="text-emerald-700/90">{message}</p>
              </div>
            </div>
          )}
          {error && (
            <div className="mb-4 flex items-start gap-3 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700 shadow-sm">
              <div className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-rose-500/10">
                <AlertCircle className="h-4 w-4 text-rose-600" />
              </div>
              <div className="flex-1">
                <p className="font-semibold">Atención</p>
                <p className="text-rose-700/90">{error}</p>
              </div>
            </div>
          )}

          {!selectedPlan.isFree && !walletConnected && (
            <button
              type="button"
              onClick={connectWallet}
              className="mb-3 w-full rounded-lg border border-sky-200 bg-sky-50 py-3 font-semibold text-sky-800 transition hover:bg-sky-100"
            >
              Conectar Trust Wallet
            </button>
          )}

          <button
            type="submit"
            disabled={isLoading}
            className="w-full rounded-lg bg-slate-900 py-3 font-semibold text-white transition hover:bg-slate-800"
          >
            {isLoading ? "Activando..." : "Activar Plan"}
          </button>
        </form>
      )}
    </div>
  );
};

export default Plans;
