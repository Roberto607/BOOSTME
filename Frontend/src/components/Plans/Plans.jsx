import React, { useState, useEffect, useRef } from "react";
import { useAuth } from "../../contexts/AuthContext";
import { useNavigate } from "react-router-dom";
import { API_BASE_URL, PLANS_API_BASE_URL } from "../../Base";
import { Wallet, Star, Check, ArrowRight, ArrowLeft, Mail, Loader2, AlertCircle } from "lucide-react";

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
  const [tronWeb, setTronWeb] = useState(null);
  const [account, setAccount] = useState(null);
  const [plans, setPlans] = useState([]);
  const [paymentMethod, setPaymentMethod] = useState(
    () => window.matchMedia("(max-width: 767px)").matches ? "deposit" : "wallet"
  );
  const [invoice, setInvoice] = useState(null);
  const [transactionHash, setTransactionHash] = useState("");
  const invoiceNavigationRef = useRef(false);
  const invoiceRestoreAttemptedRef = useRef(false);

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
    if (!user?.id || !plans.length || invoiceRestoreAttemptedRef.current) return undefined;

    let active = true;
    invoiceRestoreAttemptedRef.current = true;
    const storageKey = `boostme-plan-payment-${user.id}`;
    const restoreInvoice = async () => {
      let savedInvoice;
      try {
        savedInvoice = JSON.parse(window.localStorage.getItem(storageKey) || "null");
      } catch {
        window.localStorage.removeItem(storageKey);
        return;
      }
      if (!savedInvoice?.id || !savedInvoice?.plan_name) return;

      const savedPlan = plans.find((plan) => plan.name === savedInvoice.plan_name);
      if (!savedPlan) {
        window.localStorage.removeItem(storageKey);
        return;
      }

      try {
        const response = await fetch(
          `${API_BASE_URL}/plan-payment-invoices/${savedInvoice.id}/`,
          { credentials: "include" }
        );
        const data = await response.json().catch(() => null);
        if (!response.ok) {
          window.localStorage.removeItem(storageKey);
          return;
        }
        if (!active) return;

        setSelectedPlan({
          ...savedPlan,
          name: savedPlan.name,
          price: Number(savedPlan.price || 0),
          isFree: Boolean(savedPlan.is_free),
          recommended: Boolean(savedPlan.recommended),
          features: getPlanFeatures(savedPlan.features),
        });
        setPaymentMethod(savedInvoice.payment_method === "wallet" ? "wallet" : "deposit");
        setInvoice(data);
      } catch {
        if (active) setError("No se pudo recuperar el pago pendiente. Vuelve a intentarlo.");
      }
    };

    restoreInvoice();
    return () => {
      active = false;
    };
  }, [plans, user?.id]);

  useEffect(() => {
    if (!user?.id || !invoice?.id) return;
    const storageKey = `boostme-plan-payment-${user.id}`;
    if (invoice.status === "confirmed") {
      window.localStorage.removeItem(storageKey);
      return;
    }
    window.localStorage.setItem(storageKey, JSON.stringify({
      id: invoice.id,
      plan_name: invoice.plan_name,
      payment_method: paymentMethod,
    }));
  }, [invoice, paymentMethod, user?.id]);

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
      const tronLink = window.tronLink;
      if (!tronLink && !window.tronWeb) {
        setError("Instala TronLink para pagar desde la computadora o usa la dirección de depósito.");
        return;
      }
      if (tronLink?.request) {
        await tronLink.request({ method: "tron_requestAccounts" });
      }
      const tronWebInstance = window.tronWeb || tronLink?.tronWeb;
      const walletAddress = tronWebInstance?.defaultAddress?.base58;
      if (!tronWebInstance || !walletAddress) {
        throw new Error("No se pudo obtener la dirección de TronLink.");
      }
      setTronWeb(tronWebInstance);
      setAccount(walletAddress);
      setWalletConnected(true);
      setMessage("TronLink conectada en TRON.");
    } catch (connectionError) {
      setError(connectionError.message || "No se pudo conectar TronLink.");
    }
  };

  /* ========================
     TRANSFERENCIA
  ======================== */
  const transferUSDT = async (amount, recipientAddress, tokenAddress, tokenDecimals) => {
    try {
      const [whole, fraction = ""] = String(amount).split(".");
      if (!/^\d+$/.test(whole) || !/^\d*$/.test(fraction) || fraction.length > tokenDecimals) {
        throw new Error("El importe del plan no se puede representar con los decimales del token.");
      }
      const amountUnits = (
        BigInt(whole) * (10n ** BigInt(tokenDecimals))
        + BigInt(fraction.padEnd(tokenDecimals, "0") || "0")
      ).toString();
      const contract = await tronWeb.contract().at(tokenAddress);
      const result = await contract.transfer(recipientAddress, amountUnits).send({ from: account });
      const hash = typeof result === "string"
        ? result
        : result?.txid || result?.txID || result?.transaction?.txID;
      if (!hash) {
        throw new Error("TronLink no devolvió el hash de la transacción.");
      }
      return hash;
    } catch (transferError) {
      setError(transferError.message || "No se pudo enviar USDT por TRON. Revisa la red, el saldo y los TRX para la comisión.");
      return null;
    }
  };

  const createPaymentInvoice = async (method, payerAddress) => {
    const response = await fetch(`${API_BASE_URL}/plan-payment-invoices/`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      credentials: "include",
      body: JSON.stringify({
        plan: selectedPlan.name,
        payment_method: method,
        payer_address: payerAddress,
      }),
    });
    const data = await response.json().catch(() => null);
    if (!response.ok) {
      throw new Error(data?.error || "No se pudo iniciar el pago.");
    }
    return data;
  };

  const sendTransactionHash = async (invoiceId, hash) => {
    const response = await fetch(`${API_BASE_URL}/plan-payment-invoices/${invoiceId}/`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      credentials: "include",
      body: JSON.stringify({ tx_hash: hash }),
    });
    const data = await response.json().catch(() => null);
    if (!response.ok) {
      throw new Error(data?.error || "No se pudo verificar esta transacción.");
    }
    return data;
  };

  useEffect(() => {
    if (!invoice?.id || invoice.status === "confirmed") return undefined;

    let active = true;
    const checkStatus = async () => {
      try {
        const response = await fetch(`${API_BASE_URL}/plan-payment-invoices/${invoice.id}/`, {
          credentials: "include",
        });
        const data = await response.json().catch(() => null);
        if (!response.ok) {
          throw new Error(data?.error || "No se pudo consultar el estado del pago.");
        }
        if (active) setInvoice(data);
      } catch (statusError) {
        if (active) setError(statusError.message);
      }
    };

    checkStatus();
    const intervalId = window.setInterval(checkStatus, 10000);
    return () => {
      active = false;
      window.clearInterval(intervalId);
    };
  }, [invoice?.id, invoice?.status]);

  useEffect(() => {
    if (
      invoice?.status !== "confirmed"
      || !invoice.user
      || invoiceNavigationRef.current
    ) return;

    invoiceNavigationRef.current = true;
    if (user?.id) {
      window.localStorage.removeItem(`boostme-plan-payment-${user.id}`);
    }
    setUser({ ...user, ...invoice.user });
    setIsAuthenticated(true);
    navigate("/dashboard/tasks");
  }, [invoice, navigate, setIsAuthenticated, setUser, user]);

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

    if (!normalizedPlan.isFree) {
      setSelectedPlan(normalizedPlan);
      setInvoice(null);
      setTransactionHash("");
      setPaymentMethod(
        window.matchMedia("(max-width: 767px)").matches ? "deposit" : "wallet"
      );
      invoiceNavigationRef.current = false;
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

  const returnToPlanSelection = () => {
    if (isLoading || invoice?.status === "confirmed") return;

    if (invoice?.tx_hash || invoice?.has_receipt) {
      setError("Ya enviaste datos del pago. Completa o espera la verificación antes de cambiar de plan.");
      return;
    }

    if (invoice) {
      const shouldAbandonInvoice = window.confirm(
        "El pago anterior seguirá pendiente, pero dejarás de verlo aquí. Si ya transferiste dinero, cancela y continúa con ese pago. ¿Quieres volver a elegir el plan?"
      );
      if (!shouldAbandonInvoice) return;

      if (user?.id) {
        window.localStorage.removeItem(`boostme-plan-payment-${user.id}`);
      }
    }

    setSelectedPlan(null);
    setInvoice(null);
    setTransactionHash("");
    setError("");
    setMessage("");
    invoiceNavigationRef.current = false;
  };

  /* ========================
     ACTIVAR PLAN
  ======================== */
  const handleDeposit = async (e) => {
    e.preventDefault();
    setIsLoading(true);
    setError("");
    setMessage("");

    if (!isAuthenticated || !user) {
      setIsLoading(false);
      navigate('/login', { state: { from: '/deposit' } });
      return;
    }

    try {
      if (selectedPlan.isFree || user?.can_access_paid_plans) {
        await activatePlan(selectedPlan);
        navigate('/dashboard/tasks');
        return;
      }

      if (paymentMethod === "deposit") {
        if (!invoice) {
          const createdInvoice = await createPaymentInvoice("deposit", "");
          setInvoice(createdInvoice);
          setMessage("Sigue los pasos de depósito que aparecen abajo. No necesitas conectar ni verificar una wallet antes de pagar.");
        }
        return;
      }

      if (!walletConnected || !account || !tronWeb) {
        throw new Error("Conecta TronLink en la red TRON Mainnet.");
      }

      let activeInvoice = invoice;
      if (!activeInvoice) {
        activeInvoice = await createPaymentInvoice("wallet", account);
        setInvoice(activeInvoice);
      }
      const hash = await transferUSDT(
        activeInvoice.usdt_amount,
        activeInvoice.recipient_address,
        activeInvoice.token_address,
        activeInvoice.token_decimals
      );
      if (!hash) return;

      setInvoice({ ...activeInvoice, tx_hash: hash });
      const data = await sendTransactionHash(activeInvoice.id, hash);
      setInvoice(data);
    } catch (activationError) {
      setError(activationError.message || "No se pudo activar el plan.");
    } finally {
      setIsLoading(false);
    }
  };

  const handlePaymentScreenshotUpload = async (event) => {
    const screenshot = event.target.files?.[0];
    if (!invoice?.id || !screenshot) return;
    if (!screenshot.type.startsWith("image/")) {
      setError("Selecciona una captura en formato de imagen.");
      return;
    }
    if (screenshot.size > 5 * 1024 * 1024) {
      setError("La captura no puede superar los 5 MB.");
      return;
    }

    setIsLoading(true);
    setError("");
    try {
      const formData = new FormData();
      formData.append("screenshot", screenshot);
      const response = await fetch(
        `${API_BASE_URL}/plan-payment-invoices/${invoice.id}/receipt/`,
        {
          method: "POST",
          credentials: "include",
          body: formData,
        }
      );
      const data = await response.json().catch(() => null);
      if (!response.ok) {
        throw new Error(data?.error || "No se pudo subir la captura.");
      }
      setInvoice(data);
      setMessage("Captura enviada. El pago se activará cuando el backend confirme la transacción en TRON.");
    } catch (uploadError) {
      setError(uploadError.message || "No se pudo subir la captura.");
    } finally {
      setIsLoading(false);
      event.target.value = "";
    }
  };

  const handleTransactionHashSubmit = async () => {
    if (!invoice?.id || !invoice.has_receipt || !transactionHash.trim()) return;
    setIsLoading(true);
    setError("");
    try {
      const data = await sendTransactionHash(invoice.id, transactionHash.trim());
      setInvoice(data);
    } catch (verificationError) {
      setError(verificationError.message || "No se pudo verificar esta transacción.");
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
          ) : null}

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
                  disabled={isLoading}
                  className="catalog-card-action flex w-full items-center justify-center gap-2 rounded-lg bg-slate-900 py-3 font-semibold text-white transition hover:bg-slate-800 disabled:cursor-not-allowed disabled:opacity-70"
                >
                  Seleccionar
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
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-lg bg-gray-100 p-4">
            <div className="flex flex-col gap-1">
              <strong>{selectedPlan.name}</strong>
              {invoice && <span className="text-sm font-medium text-slate-600">Pago en proceso</span>}
            </div>
            <button
              type="button"
              onClick={returnToPlanSelection}
              disabled={isLoading}
              className="inline-flex items-center gap-1.5 rounded-lg border border-blue-200 bg-white px-3 py-2 text-sm font-semibold text-blue-700 transition hover:bg-blue-50 disabled:cursor-not-allowed disabled:opacity-60"
            >
              <ArrowLeft className="h-4 w-4" />
              Volver a planes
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

          {!selectedPlan.isFree && !user?.can_access_paid_plans && !invoice && (
            <div className="mb-4 hidden grid-cols-2 gap-2 md:grid">
              <button
                type="button"
                onClick={() => setPaymentMethod("wallet")}
                className={`rounded-lg border px-3 py-3 text-sm font-semibold ${paymentMethod === "wallet" ? "border-blue-600 bg-blue-50 text-blue-800" : "border-slate-200 text-slate-600"}`}
              >
                Pagar con wallet
              </button>
              <button
                type="button"
                onClick={() => setPaymentMethod("deposit")}
                className={`rounded-lg border px-3 py-3 text-sm font-semibold ${paymentMethod === "deposit" ? "border-blue-600 bg-blue-50 text-blue-800" : "border-slate-200 text-slate-600"}`}
              >
                Usar dirección de depósito
              </button>
            </div>
          )}

          {!selectedPlan.isFree && !user?.can_access_paid_plans && paymentMethod === "wallet" && (
            <div className="mb-4">
              {walletConnected ? (
                <p className="mb-2 break-all text-sm text-emerald-700">Wallet conectada: {account}</p>
              ) : (
                <button
                  type="button"
                  onClick={connectWallet}
                  className="w-full rounded-lg border border-sky-200 bg-sky-50 py-3 font-semibold text-sky-800 transition hover:bg-sky-100"
                >
                  Conectar TronLink (TRON)
                </button>
              )}
            </div>
          )}

          {!selectedPlan.isFree && !user?.can_access_paid_plans && paymentMethod === "deposit" && !invoice && (
            <p className="mb-4 rounded-lg bg-slate-50 p-3 text-sm text-slate-700">
              No necesitas conectar ni verificar una wallet antes. Al continuar aparecerán los datos de depósito y los pasos a seguir.
            </p>
          )}

          {invoice && (
            <div className="mb-4 space-y-3 rounded-xl border border-blue-200 bg-blue-50 p-4 text-sm">
              <p><strong>Red:</strong> TRON Mainnet</p>
              <p className="break-all"><strong>Token:</strong> USDT (TRC-20) {invoice.token_address}</p>
              <p><strong>Importe exacto:</strong> {invoice.usdt_amount} USDT</p>
              <p className="break-all"><strong>Dirección para depositar:</strong> {invoice.recipient_address}</p>
              {invoice.payer_address && (
                <p className="break-all"><strong>Wallet de origen:</strong> {invoice.payer_address}</p>
              )}
              {paymentMethod === "deposit" && (
                <div className="space-y-1 rounded-lg bg-white/80 p-3">
                  <p className="font-semibold">Pasos para pagar</p>
                  <p>1. Abre TronLink y selecciona la red TRON Mainnet. Puedes usar otra cartera compatible con TRC-20.</p>
                  <p>2. Envía exactamente {invoice.usdt_amount} USDT (TRC-20) a la dirección indicada. Necesitarás TRX para la comisión de red.</p>
                  <p>3. Después del envío, adjunta la captura y pega el hash de la transacción para verificar el pago.</p>
                </div>
              )}
              <p className="font-semibold" role="status">
                Estado: {invoice.status === "confirmed"
                  ? "Pago confirmado y plan activado"
                  : invoice.tx_hash
                    ? "Transacción recibida; esperando confirmaciones en TRON"
                    : "Pago pendiente; sigue los pasos indicados"}
              </p>
              {invoice.tx_hash && (
                <p className="break-all">Transacción: {invoice.tx_hash}</p>
              )}
              {paymentMethod === "deposit" && (
                <div className="space-y-2">
                  {!invoice.has_receipt && invoice.status !== "confirmed" && (
                    <>
                      <label htmlFor="plan-payment-screenshot" className="block font-medium">
                        Adjunta la captura de la transacción:
                      </label>
                      <input
                        id="plan-payment-screenshot"
                        type="file"
                        accept="image/*"
                        onChange={handlePaymentScreenshotUpload}
                        disabled={isLoading}
                        className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2"
                      />
                    </>
                  )}
                  {invoice.has_receipt && (
                    <p className="text-sm font-medium text-emerald-700" role="status">
                      Captura recibida y disponible para revisión en el administrador.
                    </p>
                  )}
                  {invoice.has_receipt && invoice.status !== "confirmed" && (
                    <div className="space-y-2">
                      <label htmlFor="plan-payment-tx" className="block font-medium">
                        Hash de la transacción:
                      </label>
                      <input
                        id="plan-payment-tx"
                        value={transactionHash}
                        onChange={(event) => setTransactionHash(event.target.value)}
                        placeholder="Hash TRON de 64 caracteres"
                        className="w-full rounded-lg border border-slate-300 px-3 py-2"
                      />
                      <button
                        type="button"
                        onClick={handleTransactionHashSubmit}
                        disabled={isLoading || !transactionHash.trim()}
                        className="w-full rounded-lg border border-blue-300 bg-white py-2 font-semibold text-blue-800 disabled:opacity-60"
                      >
                        Verificar pago en TRON
                      </button>
                    </div>
                  )}
                  <p className="text-xs text-slate-600">
                    El backend verifica en TRON el hash, USDT TRC-20, el importe, el destino y las confirmaciones. La captura queda como comprobante en el administrador.
                  </p>
                </div>
              )}
              {paymentMethod === "wallet" && invoice.status !== "confirmed" && !invoice.tx_hash && (
                <p>Completa el envío desde TronLink; la pantalla comprobará la confirmación automáticamente.</p>
              )}
              <p className="text-xs text-slate-600">
                Se requieren {invoice.confirmations_required} confirmaciones en TRON.
              </p>
            </div>
          )}

          <button
            type="submit"
            disabled={
              isLoading
              || Boolean(invoice && paymentMethod === "deposit")
              || Boolean(invoice?.tx_hash && paymentMethod === "wallet")
            }
            className="w-full rounded-lg bg-slate-900 py-3 font-semibold text-white transition hover:bg-slate-800"
          >
            {isLoading
              ? "Procesando..."
              : selectedPlan.isFree || user?.can_access_paid_plans
                ? "Activar Plan"
                : paymentMethod === "deposit"
                  ? invoice ? "Esperando confirmación..." : "Mostrar datos para transferir"
                  : invoice?.tx_hash
                    ? "Esperando confirmación..."
                    : invoice
                      ? "Reintentar pago"
                      : "Pagar y activar"}
          </button>
        </form>
      )}
    </div>
  );
};

export default Plans;
