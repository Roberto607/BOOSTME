import React, { useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { useAuth } from '../contexts/AuthContext';
import GoogleAuthButton from './auth/GoogleAuthButton';

const Login = () => {
    const navigate = useNavigate();
    const location = useLocation();
    const { login, loginWithGoogle } = useAuth();
    
    const [formData, setFormData] = useState({
        username: '',
        password: ''
    });
    const [errors, setErrors] = useState({});
    const [isSubmitting, setIsSubmitting] = useState(false);

    const handleChange = (e) => {
        const { name, value, type, checked } = e.target;
        setFormData(prev => ({
            ...prev,
            [name]: type === 'checkbox' ? checked : value
        }));
        
        if (errors[name]) {
            setErrors(prev => ({ ...prev, [name]: null }));
        }
    };

    const validateForm = () => {
        const newErrors = {};
        if (!formData.username) newErrors.username = 'El correo o usuario es requerido';
        if (!formData.password) newErrors.password = 'La contraseña es requerida';
        setErrors(newErrors);
        return Object.keys(newErrors).length === 0;
    };

    const handleSubmit = async (e) => {
        e.preventDefault();
        if (!validateForm()) return;

        setIsSubmitting(true);
        setErrors({});
        try {
            await login(formData);
            if (location.state?.from) {
                navigate(location.state.from);
            } else {
                navigate('/dashboard');
            }
        } catch (error) {
            setErrors({ general: error.message });
        } finally {
            setIsSubmitting(false);
        }
    };

    const handleGoogleCredential = async (credential) => {
        if (isSubmitting) return;
        setIsSubmitting(true);
        setErrors({});
        try {
            await loginWithGoogle(credential, { intent: 'login' });
            navigate(location.state?.from || '/dashboard');
        } catch (error) {
            setErrors({ general: error.message || 'No se pudo iniciar sesión con Google.' });
        } finally {
            setIsSubmitting(false);
        }
    };

    return (
        <div className="auth-page min-h-screen flex items-center justify-center p-4">
            <div className="w-full max-w-md">
                <form 
                    onSubmit={handleSubmit} 
                    className="auth-card auth-login-card p-8 rounded-2xl flex flex-col"
                >
                    <h1 className="auth-brand text-center text-3xl font-bold mb-1">RiseMe</h1>
                    <h2 className="auth-title text-center text-xl mb-6 font-semibold">Iniciar Sesión</h2>

                    {errors.general && (
                        <div className="bg-red-100 text-red-700 p-3 rounded mb-4 text-center text-sm">
                            {errors.general}
                        </div>
                    )}

                    {/* Email or username */}
                    <div className="mb-4 flex flex-col">
                        <label htmlFor="username" className="auth-label text-sm mb-1">Correo electrónico o usuario</label>
                        <input
                            type="text"
                            id="username"
                            name="username"
                            value={formData.username}
                            onChange={handleChange}
                            disabled={isSubmitting}
                            placeholder="Ingresa tu correo o usuario"
                            autoComplete="username"
                            className="auth-input px-3 py-2 border rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500 disabled:bg-gray-100"
                        />
                        {errors.username && (
                            <span className="text-red-600 text-sm mt-1">{errors.username}</span>
                        )}
                    </div>

                    {/* Password */}
                    <div className="mb-4 flex flex-col">
                        <label htmlFor="password" className="auth-label text-sm mb-1">Contraseña</label>
                        <input
                            type="password"
                            id="password"
                            name="password"
                            value={formData.password}
                            onChange={handleChange}
                            disabled={isSubmitting}
                            placeholder="Ingresa tu contraseña"
                            autoComplete="current-password"
                            className="auth-input px-3 py-2 border rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500 disabled:bg-gray-100"
                        />
                        {errors.password && (
                            <span className="text-red-600 text-sm mt-1">{errors.password}</span>
                        )}
                    </div>

                    {/* Submit */}
                    <button
                        type="submit"
                        disabled={isSubmitting}
                        className="auth-submit w-full py-2 rounded-lg font-semibold text-white transition-all disabled:opacity-50 disabled:cursor-not-allowed"
                    >
                        {isSubmitting ? 'Iniciando sesión...' : 'Iniciar sesión'}
                    </button>

                    <GoogleAuthButton
                        onCredential={handleGoogleCredential}
                        disabled={isSubmitting}
                    />

                    {/* Links */}
                    <div className="mt-4 text-center space-y-2">
                        <p className="auth-helper text-sm">
                            ¿No tienes cuenta?{' '}
                            <button
                                type="button"
                                onClick={() => navigate('/register')}
                                className="auth-link font-medium hover:underline"
                            >
                                Regístrate
                            </button>
                        </p>
                        <p className="auth-helper text-sm">
                            <button
                                type="button"
                                onClick={() => navigate('/forgot-password')}
                                className="auth-link font-medium hover:underline"
                            >
                                ¿Olvidaste tu contraseña?
                            </button>
                        </p>
                    </div>

                    <button
                        type="button"
                        onClick={() => navigate('/')}
                        className="auth-home-button mt-5 w-full rounded-lg border px-4 py-2.5 text-sm font-semibold transition"
                    >
                        Volver al panel principal
                    </button>
                </form>
            </div>
        </div>
    );
};

export default Login;
