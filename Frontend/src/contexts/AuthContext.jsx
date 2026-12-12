// src/contexts/AuthContext.jsx
import React, { createContext, useContext, useState, useCallback, useEffect, useRef } from 'react';
import { useNavigate, useLocation } from 'react-router-dom';
import { API_BASE_URL } from '../Base';

const AuthContext = createContext();
const AUTH_IDLE_TIMEOUT_MS = 60 * 60 * 1000;
const AUTH_ACTIVITY_STORAGE_KEY = 'boostme-auth-last-activity';

const getLastActivity = () => {
    const storedValue = window.localStorage.getItem(AUTH_ACTIVITY_STORAGE_KEY);
    if (!storedValue) return null;
    const timestamp = Number(storedValue);
    if (!Number.isFinite(timestamp) || timestamp <= 0 || timestamp > Date.now()) {
        window.localStorage.removeItem(AUTH_ACTIVITY_STORAGE_KEY);
        return null;
    }
    return timestamp;
};

const recordLastActivity = () => {
    window.localStorage.setItem(AUTH_ACTIVITY_STORAGE_KEY, String(Date.now()));
};

export const useAuth = () => {
    const context = useContext(AuthContext);
    if (!context) {
        throw new Error('useAuth must be used within an AuthProvider');
    }
    return context;
};

export const AuthProvider = ({ children }) => {
    const navigate = useNavigate();
    const location = useLocation();
    const expirationInProgressRef = useRef(false);
    const lastActivityWriteRef = useRef(0);
    const accessTokenRef = useRef(null);
    const [authState, setAuthState] = useState(() => {
        if (typeof window === 'undefined') {
            return { isAuthenticated: false, user: null, accessToken: null, loading: true };
        }

        return {
            isAuthenticated: false,
            user: null,
            accessToken: null,
            loading: true
        };
    });

    useEffect(() => {
        accessTokenRef.current = authState.accessToken;
    }, [authState.accessToken]);

    // Función para actualizar el estado de autenticación
    const updateAuthState = useCallback((updates) => {
        setAuthState(prevState => ({
            ...prevState,
            ...updates
        }));
    }, []);

    const clearAuthData = useCallback(() => {
        updateAuthState({
            isAuthenticated: false,
            user: null,
            accessToken: null,
            loading: false
        });
    }, [updateAuthState]);

    const markSessionActivity = useCallback(() => {
        recordLastActivity();
        lastActivityWriteRef.current = Date.now();
        expirationInProgressRef.current = false;
    }, []);

    const expireSession = useCallback(async (redirectToLogin = true) => {
        if (expirationInProgressRef.current) return;
        expirationInProgressRef.current = true;

        try {
            const response = await fetch(`${API_BASE_URL}/logout/`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                credentials: 'include',
                body: JSON.stringify({})
            });
            if (!response.ok) {
                throw new Error(`Error al invalidar la sesión (${response.status})`);
            }
        } catch (error) {
            console.error('No se pudo invalidar la sesión vencida:', error);
        } finally {
            window.localStorage.removeItem(AUTH_ACTIVITY_STORAGE_KEY);
            expirationInProgressRef.current = false;
            clearAuthData();
            if (redirectToLogin) navigate('/login', { replace: true });
        }
    }, [clearAuthData, navigate]);

    const buildAuthHeaders = useCallback((headers = {}) => {
        const finalHeaders = { ...headers };
        if (accessTokenRef.current) {
            finalHeaders.Authorization = `Bearer ${accessTokenRef.current}`;
        }
        return finalHeaders;
    }, []);

    // Helpers para exponer setters compatibles con componentes existentes
    const setUser = useCallback((user) => updateAuthState({ user }), [updateAuthState]);
    const setAccessToken = useCallback((accessToken) => updateAuthState({ accessToken }), [updateAuthState]);
    const setIsAuthenticated = useCallback((isAuthenticated) => {
        if (isAuthenticated) markSessionActivity();
        updateAuthState({ isAuthenticated });
    }, [markSessionActivity, updateAuthState]);

    const updateUserProfile = useCallback(async (formData) => {
        try {
            const response = await fetch(`${API_BASE_URL}/profile/`, {
                method: 'PATCH',
                credentials: 'include',
                headers: buildAuthHeaders(),
                body: formData
            });

            const parseJsonSafe = async (res) => {
                const text = await res.text();
                if (!text) return null;
                try {
                    return JSON.parse(text);
                } catch {
                    console.error('Invalid JSON response:', text);
                    return null;
                }
            };

            if (!response.ok) {
                const errorData = await parseJsonSafe(response);
                throw new Error((errorData && (errorData.error || errorData.detail)) || 'Error al actualizar el perfil');
            }

            const result = await parseJsonSafe(response);
            if (!result || typeof result !== 'object') {
                throw new Error('Respuesta inválida del servidor al actualizar el perfil');
            }

            const updatedUser = result.user || result;
            if (!updatedUser || typeof updatedUser !== 'object') {
                throw new Error('No se recibió el usuario actualizado');
            }

            // Actualizar el usuario solo en el estado en memoria
            updateAuthState({ user: updatedUser });

            return result;
        } catch (error) {
            console.error('Error al actualizar perfil:', error);
            throw error;
        }
    }, [buildAuthHeaders, updateAuthState]);

    const refreshToken = useCallback(async () => {
        try {
            // Usar cookie HttpOnly: realizar llamada al endpoint de refresh con credentials
            const response = await fetch(`${API_BASE_URL}/token/refresh/`, {
                method: 'POST',
                headers: buildAuthHeaders({
                    'Content-Type': 'application/json',
                }),
                credentials: 'include',
                body: JSON.stringify({})
            });
            const parseJsonSafe = async (res) => {
                const text = await res.text();
                if (!text) return null;
                try {
                    return JSON.parse(text);
                } catch {
                    console.error('Invalid JSON response:', text);
                    return null;
                }
            };

            if (!response.ok) {
                const errData = await parseJsonSafe(response);
                if (errData?.code !== 'missing_refresh_token') {
                    console.error('Refresh token failed:', errData);
                }
                return null;
            }

            const data = await parseJsonSafe(response);
            updateAuthState({
                accessToken: data?.access || null,
                user: data?.user || null,
                isAuthenticated: Boolean(data?.access)
            });
            return data?.access || null;
        } catch (error) {
            console.error("Error al refrescar token:", error);
            clearAuthData();
            throw error;
        }
    }, [buildAuthHeaders, clearAuthData, updateAuthState]);

    const login = useCallback(async (credentials) => {
        try {
            const response = await fetch(`${API_BASE_URL}/login/`, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                },
                credentials: 'include',
                body: JSON.stringify({
                    username: credentials.username.trim(),
                    password: credentials.password
                })
            });

            const parseJsonSafe = async (res) => {
                const text = await res.text();
                if (!text) return null;
                try {
                    return JSON.parse(text);
                } catch {
                    console.error('Invalid JSON response:', text);
                    return null;
                }
            };

            const data = await parseJsonSafe(response);

            if (!response.ok) {
                if (data && data.code === 'invalid_credentials') {
                    throw new Error('Credenciales inválidas');
                } else if (data && data.code === 'account_not_verified') {
                    throw new Error('Debes verificar tu cuenta antes de iniciar sesión');
                } else {
                    throw new Error((data && (data.error || data.detail)) || 'Error de autenticación');
                }
            }

            // Backend setea cookies HttpOnly; actualizar estado en memoria
            updateAuthState({
                isAuthenticated: true,
                user: data.user,
                accessToken: data.access || null,
                loading: false
            });
            markSessionActivity();

            return data;
        } catch (error) {
            console.error("Error en login:", error);
            throw error;
        }
    }, [markSessionActivity, updateAuthState]);

    const loginWithGoogle = useCallback(async (credential, options = {}) => {
        const response = await fetch(`${API_BASE_URL}/google-auth/`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            credentials: 'include',
            body: JSON.stringify({
                credential,
                intent: options.intent || 'login',
                accepted_terms: Boolean(options.acceptedTerms),
                referral_code: options.referralCode || ''
            })
        });
        const data = await response.json().catch(() => null);

        if (!response.ok) {
            throw new Error(data?.error || 'No se pudo iniciar sesión con Google.');
        }
        if (!data?.user || typeof data.access !== 'string' || !data.access) {
            throw new Error('El servidor no devolvió una sesión válida de Google.');
        }

        updateAuthState({
            isAuthenticated: true,
            user: data.user,
            accessToken: data.access,
            loading: false
        });
        markSessionActivity();
        return data;
    }, [markSessionActivity, updateAuthState]);

    const logout = useCallback(async () => {
        const response = await fetch(`${API_BASE_URL}/logout/`, {
            method: 'POST',
            headers: buildAuthHeaders({
                'Content-Type': 'application/json',
            }),
            credentials: 'include',
            body: JSON.stringify({})
        });

        if (!response.ok) {
            const errorText = await response.text();
            throw new Error(errorText || `Error al cerrar sesión (${response.status})`);
        }

        clearAuthData();
        window.localStorage.removeItem(AUTH_ACTIVITY_STORAGE_KEY);
        navigate('/');
    }, [buildAuthHeaders, navigate, clearAuthData]);

    // Inicialización: comprobar sesión usando cookies en el backend
    useEffect(() => {
        const redirectAfterExpiration = !['/login', '/register'].includes(location.pathname);
        const expireIfIdle = () => {
            const lastActivity = getLastActivity();
            if (!lastActivity) return false;
            if (Date.now() - lastActivity < AUTH_IDLE_TIMEOUT_MS) return false;

            updateAuthState({
                isAuthenticated: false,
                user: null,
                accessToken: null,
                loading: false
            });
            void expireSession(redirectAfterExpiration);
            return true;
        };

        if (expireIfIdle()) return undefined;

        const expiryInterval = window.setInterval(expireIfIdle, 15 * 1000);
        window.addEventListener('focus', expireIfIdle);
        const recordActivity = () => {
            const lastActivity = getLastActivity();
            if (!lastActivity) return;
            const now = Date.now();
            if (now - lastActivity >= AUTH_IDLE_TIMEOUT_MS) {
                expireIfIdle();
                return;
            }
            if (now - lastActivityWriteRef.current >= 30 * 1000) {
                recordLastActivity();
                lastActivityWriteRef.current = now;
            }
        };
        const activityEvents = ['pointerdown', 'keydown', 'mousemove', 'scroll', 'touchstart'];
        activityEvents.forEach((eventName) => {
            window.addEventListener(eventName, recordActivity, { passive: true });
        });

        const initializeAuth = async () => {
            try {
                let res = await fetch(`${API_BASE_URL}/status/`, {
                    method: 'GET',
                    credentials: 'include',
                    headers: buildAuthHeaders()
                });

                if (res.status === 401) {
                    try {
                        await refreshToken();
                        res = await fetch(`${API_BASE_URL}/status/`, {
                            method: 'GET',
                            credentials: 'include',
                            headers: buildAuthHeaders()
                        });
                    } catch (refreshError) {
                        console.error('Refresh token failed during initialization:', refreshError);
                    }
                }

                if (!res.ok) {
                    updateAuthState({ loading: false, isAuthenticated: false, user: null, accessToken: null });
                    return;
                }

                const data = await res.json();
                if (!getLastActivity()) {
                    await expireSession(redirectAfterExpiration);
                    return;
                }
                if (expireIfIdle()) return;
                updateAuthState({
                    isAuthenticated: true,
                    user: data.user || null,
                    accessToken: null,
                    loading: false
                });
                recordLastActivity();
                lastActivityWriteRef.current = Date.now();
            } catch (error) {
                console.error("Error al inicializar autenticación:", error);
                updateAuthState({ loading: false, isAuthenticated: false, user: null, accessToken: null });
            }
        };

        const publicPaths = [
            '/',
            '/login',
            '/register',
            '/revisar-correo',
            '/forgot-password',
            '/contact',
            '/verify-wallet',
            '/about',
            '/how-it-works',
            '/help',
            '/privacy-policy',
            '/terms'
        ];

        const isPublicPath = (publicPaths.includes(location.pathname)
            && location.pathname !== '/') ||
            location.pathname.startsWith('/verify-email/') ||
            location.pathname.startsWith('/reset-password/') ||
            location.pathname.startsWith('/contact') ||
            location.pathname.startsWith('/plans') ||
            location.pathname.startsWith('/about') ||
            location.pathname.startsWith('/help') ||
            location.pathname.startsWith('/how-it-works');

        if (isPublicPath) {
            updateAuthState({ loading: false });
        } else {
            initializeAuth();
        }

        return () => {
            window.clearInterval(expiryInterval);
            window.removeEventListener('focus', expireIfIdle);
            activityEvents.forEach((eventName) => {
                window.removeEventListener(eventName, recordActivity);
            });
        };
    }, [location.pathname, refreshToken, updateAuthState, expireSession, buildAuthHeaders]);

    useEffect(() => {
        if (!authState.isAuthenticated || authState.loading) {
            return;
        }

        const initialActivity = getLastActivity();
        if (!initialActivity) {
            void expireSession();
            return undefined;
        }
        lastActivityWriteRef.current = initialActivity;

        const refreshWhileActive = () => {
            const lastActivity = getLastActivity();
            if (!lastActivity || Date.now() - lastActivity >= AUTH_IDLE_TIMEOUT_MS) {
                void expireSession();
                return;
            }
            refreshToken().catch((error) => {
                console.error('No se pudo renovar la sesión activa:', error);
            });
        };

        const interval = window.setInterval(refreshWhileActive, 4 * 60 * 1000);
        return () => window.clearInterval(interval);
    }, [authState.isAuthenticated, authState.loading, refreshToken, expireSession]);

    return (
        <AuthContext.Provider value={{
            ...authState,
            updateAuthState,
            verifyToken: () => authState.isAuthenticated,
            refreshToken,
            login,
            loginWithGoogle,
            markSessionActivity,
            logout,
            updateUserProfile,
            // Backwards-compatible setters
            setUser,
            setAccessToken,
            setIsAuthenticated
        }}>
            {children}
        </AuthContext.Provider>
    );
};

export default AuthProvider;
