import { useEffect, useRef, useState } from "react";

const GOOGLE_IDENTITY_SCRIPT = "https://accounts.google.com/gsi/client";
const GOOGLE_CLIENT_ID = import.meta.env.VITE_GOOGLE_CLIENT_ID?.trim() || "";

const GoogleAuthButton = ({ onCredential, disabled = false }) => {
    const buttonRef = useRef(null);
    const onCredentialRef = useRef(onCredential);
    const [error, setError] = useState("");

    useEffect(() => {
        onCredentialRef.current = onCredential;
    }, [onCredential]);

    useEffect(() => {
        if (!GOOGLE_CLIENT_ID) return undefined;

        let mounted = true;
        const handleScriptError = () => {
            if (mounted) setError("No se pudo cargar el inicio de sesión de Google.");
        };
        const renderButton = () => {
            if (!mounted || !buttonRef.current || !window.google?.accounts?.id) return;
            window.google.accounts.id.initialize({
                client_id: GOOGLE_CLIENT_ID,
                callback: (response) => {
                    if (mounted && response?.credential) {
                        onCredentialRef.current(response.credential);
                    }
                },
                cancel_on_tap_outside: true,
            });
            window.google.accounts.id.renderButton(buttonRef.current, {
                theme: "outline",
                size: "large",
                text: "continue_with",
                shape: "pill",
                width: Math.min(400, buttonRef.current.clientWidth || 400),
            });
            setError("");
        };

        const existingScript = document.querySelector(`script[src="${GOOGLE_IDENTITY_SCRIPT}"]`);
        if (window.google?.accounts?.id) {
            renderButton();
        } else if (existingScript) {
            existingScript.addEventListener("load", renderButton);
            existingScript.addEventListener("error", handleScriptError);
        } else {
            const script = document.createElement("script");
            script.src = GOOGLE_IDENTITY_SCRIPT;
            script.async = true;
            script.defer = true;
            script.onload = renderButton;
            script.onerror = handleScriptError;
            document.head.appendChild(script);
        }

        return () => {
            mounted = false;
            if (existingScript) {
                existingScript.removeEventListener("load", renderButton);
                existingScript.removeEventListener("error", handleScriptError);
            }
        };
    }, []);

    return (
        <div className={`mt-5 ${disabled ? "pointer-events-none opacity-60" : ""}`}>
            {GOOGLE_CLIENT_ID ? (
                <>
                    <div className="mb-4 flex items-center gap-3 text-xs font-medium uppercase tracking-[0.16em] text-blue-200/75" aria-hidden="true">
                        <span className="h-px flex-1 bg-blue-300/25" />
                        <span>O continúa con</span>
                        <span className="h-px flex-1 bg-blue-300/25" />
                    </div>
                    <div ref={buttonRef} className="flex min-h-12 w-full justify-center" />
                    {error && <p className="mt-2 text-center text-sm text-red-600" role="alert">{error}</p>}
                </>
            ) : (
                <p className="text-center text-sm text-slate-500" role="status">
                    El acceso con Google estará disponible cuando se configure en el servicio.
                </p>
            )}
        </div>
    );
};

export default GoogleAuthButton;
