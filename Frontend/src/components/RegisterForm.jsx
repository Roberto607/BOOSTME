import React, { useState, useEffect } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useAuth } from "../contexts/AuthContext";
import { API_BASE_URL } from "../Base";
import GoogleAuthButton from "./auth/GoogleAuthButton";

const RegisterForm = () => {
    const navigate = useNavigate();
    const { user, updateAuthState, loginWithGoogle, markSessionActivity } = useAuth();
    const referralCode = new URLSearchParams(window.location.search).get("ref")?.trim() || "";

    const [email, setEmail] = useState("");
    const [password, setPassword] = useState("");
    const [confirmPassword, setConfirmPassword] = useState("");
    const [firstName, setFirstName] = useState("");
    const [lastName, setLastName] = useState("");
    const [acceptedTerms, setAcceptedTerms] = useState(false);
    const [error, setError] = useState("");
    const [success, setSuccess] = useState("");
    const [loading, setLoading] = useState(false);

    useEffect(() => {
        if (user?.is_verified) navigate("/dashboard", { replace: true });
    }, [user, navigate]);

    if (window.location.pathname.includes("/verify-email/") || window.location.pathname.includes("/verify-wallet")) return null;

    const handleSubmit = async (e) => {
        e.preventDefault();

        if (!firstName.trim() || !lastName.trim() || !email.trim() || !password || !confirmPassword) {
            return setError("Todos los campos son requeridos");
        }

        if (!acceptedTerms) {
            return setError("Debes aceptar los términos y condiciones para crear una cuenta");
        }

        if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())) {
            return setError("Formato de email inválido");
        }

        if (password.length < 8) {
            return setError("La contraseña debe tener al menos 8 caracteres");
        }
        
        if (!/[A-Z]/.test(password)) {
            return setError("La contraseña debe contener al menos una letra mayúscula");
        }
        
        if (!/[a-z]/.test(password)) {
            return setError("La contraseña debe contener al menos una letra minúscula");
        }
        
        if (!/[0-9]/.test(password)) {
            return setError("La contraseña debe contener al menos un número");
        }
        
        if (password !== confirmPassword) {
            return setError("Las contraseñas no coinciden");
        }

        try {
            setError("");
            setSuccess("");
            setLoading(true);

            const response = await fetch(`${API_BASE_URL}/register/`, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    first_name: firstName.trim(),
                    last_name: lastName.trim(),
                    email: email.trim().toLowerCase(),
                    password,
                    password2: confirmPassword,
                    accepted_terms: acceptedTerms,
                    referral_code: referralCode
                }),
                credentials: 'include' // Importante para manejar cookies
            });

            let data = null;
            const contentType = response.headers.get("content-type") || "";
            if (contentType.includes("application/json")) {
                try {
                    data = await response.json();
                } catch {
                    data = null;
                }
            } else {
                try {
                    const text = await response.text();
                    data = text ? { error: text } : null;
                } catch {
                    data = null;
                }
            }

            if (response.ok) {
                if (!data?.user || typeof data.access !== "string" || !data.access) {
                    throw new Error(data?.error || data?.message || "El servidor no devolvió una sesión válida");
                }

                updateAuthState({
                    user: data.user,
                    accessToken: data.access,
                    isAuthenticated: true,
                    loading: false
                });
                markSessionActivity();
                setSuccess(data?.message || "Registro exitoso. Tu cuenta está lista para iniciar sesión.");
            } else {
                // Manejar códigos de error específicos del backend
                switch (data?.code) {
                    case "missing_fields":
                        setError("Todos los campos son requeridos");
                        break;
                    case "invalid_content_type":
                        setError("Error en el formato de la solicitud");
                        break;
                    case "invalid_email":
                        setError("Formato de email inválido");
                        break;
                    case "password_too_short":
                        setError("La contraseña debe tener al menos 8 caracteres");
                        break;
                    case "password_missing_uppercase":
                        setError("La contraseña debe contener al menos una letra mayúscula");
                        break;
                    case "password_missing_lowercase":
                        setError("La contraseña debe contener al menos una letra minúscula");
                        break;
                    case "password_missing_number":
                        setError("La contraseña debe contener al menos un número");
                        break;
                    case "email_exists":
                        setError("Ya existe una cuenta con este email");
                        break;
                    case "password_mismatch":
                        setError("Las contraseñas no coinciden");
                        break;
                    case "terms_not_accepted":
                        setError("Debes aceptar los términos y condiciones para crear una cuenta");
                        break;
                    default:
                        setError(data?.error || data?.detail || "Error al crear la cuenta");
                }
            }
        } catch (err) {
            console.error("Error en el registro:", err);
            if (err.name === 'TypeError' && err.message.includes('Failed to fetch')) {
                setError("No se pudo conectar con el servidor. Verifica tu conexión o intenta más tarde.");
            } else {
                setError(err.message || "Error de conexión. Intenta más tarde.");
            }
        } finally {
            setLoading(false);
        }
    };

    const handleGoogleCredential = async (credential) => {
        if (loading) return;
        if (!acceptedTerms) {
            setError("Debes aceptar los términos y condiciones para crear una cuenta");
            return;
        }

        setError("");
        setLoading(true);
        try {
            const data = await loginWithGoogle(credential, {
                intent: "register",
                acceptedTerms: true,
                referralCode,
            });
            setSuccess(
                data.created
                    ? "Cuenta creada con Google."
                    : "Sesión iniciada con tu cuenta de Google."
            );
            navigate("/dashboard", { replace: true });
        } catch (googleError) {
            setError(googleError.message || "No se pudo registrar con Google.");
        } finally {
            setLoading(false);
        }
    };

    return (
        <div className="auth-page flex items-center justify-center min-h-screen p-5">
            <form
                onSubmit={handleSubmit}
                className="auth-card auth-register-card rounded-2xl p-8 md:p-10 w-full max-w-md animate-fadeIn flex flex-col"
            >
                <h1 className="auth-brand text-center text-3xl font-bold mb-1">RiseMe</h1>
                <h2 className="auth-title text-xl font-semibold mb-6 text-center">Crear Cuenta</h2>

                {(error || success) && (
                    <div className="mb-4 space-y-2">
                        {error && (
                            <div className="bg-red-100 border-l-4 border-red-600 text-red-700 px-4 py-3 rounded flex justify-between items-center animate-fadeIn">
                                <span>{error}</span>
                                <button type="button" className="text-red-600 font-bold text-lg" onClick={() => setError("")}>×</button>
                            </div>
                        )}

                        {success && (
                            <div className="bg-green-100 border-l-4 border-green-600 text-green-700 px-4 py-3 rounded animate-fadeIn">
                                <span>{success}</span>
                            </div>
                        )}
                    </div>
                )}

                <input
                    id="firstName"
                    name="firstName"
                    type="text"
                    autoComplete="given-name"
                    placeholder="Nombre"
                    value={firstName}
                    onChange={(e) => setFirstName(e.target.value)}
                    required
                    disabled={loading}
                    className="auth-input w-full p-3 mb-4 rounded-lg border text-gray-700 focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500 disabled:bg-gray-100 transition"
                />

                <input
                    id="lastName"
                    name="lastName"
                    type="text"
                    autoComplete="family-name"
                    placeholder="Apellidos"
                    value={lastName}
                    onChange={(e) => setLastName(e.target.value)}
                    required
                    disabled={loading}
                    className="auth-input w-full p-3 mb-4 rounded-lg border text-gray-700 focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500 disabled:bg-gray-100 transition"
                />

                <input
                    id="email"
                    name="email"
                    type="email"
                    autoComplete="email"
                    placeholder="Email"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    required
                    disabled={loading}
                    className="auth-input w-full p-3 mb-4 rounded-lg border text-gray-700 focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500 disabled:bg-gray-100 transition"
                />

                <input
                    id="password"
                    name="password"
                    type="password"
                    autoComplete="new-password"
                    placeholder="Contraseña (mínimo 8 caracteres, mayúscula, minúscula y número)"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    required
                    disabled={loading}
                    minLength={8}
                    className="auth-input w-full p-3 mb-4 rounded-lg border text-gray-700 focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500 disabled:bg-gray-100 transition"
                />

                <input
                    id="confirmPassword"
                    name="confirmPassword"
                    type="password"
                    autoComplete="new-password"
                    placeholder="Confirmar Contraseña"
                    value={confirmPassword}
                    onChange={(e) => setConfirmPassword(e.target.value)}
                    required
                    disabled={loading}
                    minLength={8}
                    className="auth-input w-full p-3 mb-4 rounded-lg border text-gray-700 focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500 disabled:bg-gray-100 transition"
                />

                <div className="mb-6 flex items-start gap-3 text-sm text-gray-600">
                    <input
                        id="acceptedTerms"
                        name="acceptedTerms"
                        type="checkbox"
                        checked={acceptedTerms}
                        onChange={(event) => setAcceptedTerms(event.target.checked)}
                        required
                        disabled={loading}
                        className="mt-1 h-4 w-4 shrink-0 accent-blue-600"
                    />
                    <label htmlFor="acceptedTerms">
                        He leído y acepto los{" "}
                        <Link to="/terms" className="font-medium text-blue-700 underline">
                            Términos y condiciones
                        </Link>{" "}
                        y la{" "}
                        <Link to="/privacy" className="font-medium text-blue-700 underline">
                            Política de privacidad
                        </Link>.
                    </label>
                </div>

                <GoogleAuthButton
                    onCredential={handleGoogleCredential}
                    disabled={loading}
                />

                <button
                    type="submit"
                    disabled={loading}
                    className="auth-submit w-full py-3 text-white font-semibold rounded-lg transition disabled:opacity-50 disabled:cursor-not-allowed"
                >
                    {loading ? "Creando Cuenta..." : "Registrarse"}
                </button>

                <div className="auth-helper text-center mt-4 text-sm">
                    ¿Ya tienes una cuenta?
                    <button
                        type="button"
                        onClick={() => navigate("/login")}
                        className="auth-link ml-2 font-medium hover:underline"
                    >
                        Inicia Sesión
                    </button>
                </div>

                <button
                    type="button"
                    onClick={() => navigate("/")}
                    className="auth-home-button mt-5 w-full rounded-lg border px-4 py-2.5 text-sm font-semibold transition"
                >
                    Volver al panel principal
                </button>
            </form>
        </div>
    );
};

export default RegisterForm;
