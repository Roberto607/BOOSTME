import React, { useState, useEffect } from 'react';
import { Link, useNavigate, useLocation } from 'react-router-dom';
import {
  Instagram,
  Send,
  Twitter,
  Youtube,
  Menu,
  X,
  Rocket,
  ShieldCheck,
  BarChart3,
  Coins,
  Gift,
  ClipboardCheck,
  Headphones,
  Gem,
  Zap,
  ChevronRight
} from 'lucide-react';
import brandLogo from '../../static/815d5f7c-080a-42a9-8b47-e4b4bb175e24.png';
import { useAuth } from '../contexts/AuthContext';

const features = [
  {
    title: 'Plataforma segura',
    description: 'Tus datos y tus recompensas están protegidos con un flujo claro y transparente.',
    icon: '🛡️'
  },
  {
    title: 'Pagos flexibles',
    description: 'Gestiona tus ganancias y retira cuando quieras desde tu panel de usuario.',
    icon: '💳'
  },
  {
    title: 'Niveles y bonos',
    description: 'Cada acción te acerca a mejores recompensas, más beneficios y más motivación.',
    icon: '📈'
  },
  {
    title: 'Tareas rápidas',
    description: 'Completa acciones breves desde cualquier dispositivo y suma progreso en minutos.',
    icon: '⚡'
  }
];

const steps = [
  {
    number: '1',
    title: 'Regístrate gratis',
    description: 'Crea tu cuenta y accede a tu panel en menos de un minuto.'
  },
  {
    number: '2',
    title: 'Completa tareas',
    description: 'Realiza actividades sencillas y acumula recompensas de forma continua.'
  },
  {
    number: '3',
    title: 'Retira y crece',
    description: 'Convierte tu progreso en oportunidades reales y mejora tu nivel.'
  }
];

const stats = [
  { label: 'Usuarios activos', value: '10k+' },
  { label: 'Tareas diarias', value: '24/7' },
  { label: 'Retiro rápido', value: 'En minutos' }
];

const earnWays = [
  {
    badge: 'Quick',
    title: 'Visita sitios',
    description: 'Explora páginas seleccionadas y gana recompensas por cada visita verificada.',
    reward: '20 pts · 10 seg'
  },
  {
    badge: 'Popular',
    title: 'Mira anuncios',
    description: 'Disfruta contenido patrocinado y acumula puntos con tiempos claros.',
    reward: '50 pts · 20 seg'
  },
  {
    badge: 'Premium',
    title: 'Ve videos',
    description: 'Completa videos cortos y recibe recompensas por interacción real.',
    reward: '70 pts · 30 seg'
  }
];

const bonusHighlights = [
  {
    title: 'Bonos semanales',
    description: 'Recibe recompensas extra al completar tus metas de la semana.',
    icon: '🎁'
  },
  {
    title: 'Multiplicadores',
    description: 'Sube tu rendimiento con bonos especiales según tu actividad.',
    icon: '⚡'
  },
  {
    title: 'Recompensas por referidos',
    description: 'Invita a más usuarios y gana comisiones por su progreso.',
    icon: '🤝'
  }
];

const plans = [
  {
    name: 'Free',
    price: 'Gratis',
    description: 'Perfecto para empezar y probar la plataforma.',
    features: ['Tareas básicas', 'Recompensas simples', 'Acceso rápido']
  },
  {
    name: 'Starter',
    price: '50 USDT',
    description: 'Más volumen y mejores beneficios para crecer.',
    features: ['Más tareas diarias', 'Bonos mejorados', 'Mejor frecuencia de recompensas']
  },
  {
    name: 'Pro',
    price: '150 USDT',
    description: 'Ideal para usuarios activos que quieren más alcance.',
    features: ['Prioridad en tareas', 'Beneficios premium', 'Retiros más ágiles']
  }
];

const Home = () => {
  const navigate = useNavigate();
  const location = useLocation();
  useAuth();
  const [showVerificationMessage, setShowVerificationMessage] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const [navVisible, setNavVisible] = useState(true);

  useEffect(() => {
    if (location.state?.showVerificationMessage) {
      setShowVerificationMessage(true);
    }
  }, [location.state]);

  useEffect(() => {
    let previousScrollY = window.scrollY;

    const handleScroll = () => {
      const currentScrollY = window.scrollY;

      if (menuOpen || currentScrollY <= 24) {
        setNavVisible(true);
      } else if (currentScrollY > previousScrollY + 4) {
        setNavVisible(false);
      } else if (currentScrollY < previousScrollY - 4) {
        setNavVisible(true);
      }

      previousScrollY = currentScrollY;
    };

    window.addEventListener('scroll', handleScroll, { passive: true });
    return () => window.removeEventListener('scroll', handleScroll);
  }, [menuOpen]);

  const handleOpenPlans = () => {
    navigate('/deposit');
  };

  const handleOpenBonuses = () => {
    navigate('/bonuses');
  };

  return (
    <div className="home-page min-h-screen bg-[linear-gradient(180deg,#f8fbff_0%,#eef8ff_100%)] text-slate-900">
      <header className={`home-header sticky top-0 z-50 ${navVisible || menuOpen ? '' : 'home-header-hidden'}`}>
        <div className="home-header-inner mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-3 md:px-6 lg:px-8">
          <div className="home-brand flex items-center gap-3">
            <img src={brandLogo} alt="BoostMe logo" className="h-8 w-auto object-contain sm:h-9 md:h-10" />
            <span className="home-brand-name text-lg font-bold tracking-tight md:text-xl">
              Boost<span>Me</span>
            </span>
          </div>

          <nav className="home-nav hidden items-center gap-1 text-sm font-semibold md:flex" aria-label="Navegación principal">
            <button onClick={() => navigate('/how-it-works')} aria-current={location.pathname === '/how-it-works' ? 'page' : undefined} className={`home-nav-link ${location.pathname === '/how-it-works' ? 'home-nav-link-active' : ''}`}>Cómo funciona</button>
            <button onClick={handleOpenPlans} aria-current={location.pathname === '/deposit' ? 'page' : undefined} className={`home-nav-link ${location.pathname === '/deposit' ? 'home-nav-link-active' : ''}`}>Planes</button>
            <button onClick={handleOpenBonuses} aria-current={location.pathname === '/bonuses' ? 'page' : undefined} className={`home-nav-link ${location.pathname === '/bonuses' ? 'home-nav-link-active' : ''}`}>Bonos</button>
          </nav>

          <button
            className="home-menu-toggle inline-flex h-10 w-10 items-center justify-center rounded-full border border-slate-200 bg-white text-slate-900 transition hover:bg-slate-100 md:hidden"
            onClick={() => setMenuOpen(!menuOpen)}
            aria-label="Abrir menú"
            aria-expanded={menuOpen}
          >
            {menuOpen ? <X size={18} /> : <Menu size={18} />}
          </button>

          <div className="home-header-actions hidden items-center gap-2 md:flex">
            <button
              onClick={() => navigate('/login')}
              className="home-login-button rounded-full border border-slate-300 bg-white px-3 py-2 text-sm font-semibold text-slate-700 transition hover:border-sky-400 hover:text-sky-700 sm:px-4"
            >
              Iniciar Sesión
            </button>
            <button
              onClick={() => navigate('/register')}
              className="home-register-button rounded-full bg-gradient-to-r from-[#0f2a44] to-[#38bdf8] px-3 py-2 text-sm font-semibold text-white shadow-sm transition hover:opacity-90 sm:px-4"
            >
              Registrarse
            </button>
          </div>
        </div>
      </header>

      {menuOpen && (
        <div className="md:hidden">
          <div
            className="fixed inset-0 z-40 bg-slate-950/40"
            onClick={() => setMenuOpen(false)}
          />
          <div className="home-mobile-menu fixed right-0 top-0 z-50 flex h-full w-72 flex-col overflow-hidden rounded-l-3xl border-l border-sky-500/20 bg-white shadow-2xl">
            <div className="flex items-center justify-between border-b border-sky-500/20 bg-sky-600 px-4 py-4">
              <span className="text-base font-semibold text-white">Navegación</span>
              <button
                className="inline-flex h-10 w-10 items-center justify-center rounded-full bg-slate-100 text-slate-900 transition hover:bg-slate-200"
                onClick={() => setMenuOpen(false)}
                aria-label="Cerrar menú"
              >
                <X size={18} />
              </button>
            </div>
            <div className="flex grow flex-col gap-2 px-4 py-4">
              <button
                onClick={() => {
                  navigate('/how-it-works');
                  setMenuOpen(false);
                }}
                className="home-mobile-link rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3 text-left text-sm font-semibold text-slate-900 transition hover:border-sky-200 hover:bg-sky-50"
              >
                Cómo funciona
              </button>
              <button
                onClick={() => {
                  handleOpenPlans();
                  setMenuOpen(false);
                }}
                className="home-mobile-link rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3 text-left text-sm font-semibold text-slate-900 transition hover:border-sky-200 hover:bg-sky-50"
              >
                Planes
              </button>
              <button
                onClick={() => {
                  handleOpenBonuses();
                  setMenuOpen(false);
                }}
                className="home-mobile-link rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3 text-left text-sm font-semibold text-slate-900 transition hover:border-sky-200 hover:bg-sky-50"
              >
                Bonos
              </button>
              <button
                onClick={() => {
                  navigate('/login');
                  setMenuOpen(false);
                }}
                className="home-mobile-link rounded-2xl border border-slate-200 bg-white px-4 py-3 text-left text-sm font-semibold text-slate-900 transition hover:border-sky-500 hover:bg-sky-600 hover:text-white"
              >
                Iniciar Sesión
              </button>
              <button
                onClick={() => {
                  navigate('/register');
                  setMenuOpen(false);
                }}
                className="home-mobile-register rounded-2xl border border-slate-200 bg-gradient-to-r from-[#0f2a44] to-[#38bdf8] px-4 py-3 text-left text-sm font-semibold text-white transition hover:from-[#111c33] hover:to-[#0b5f8a]"
              >
                Registrarse
              </button>
            </div>
          </div>
        </div>
      )}

      {showVerificationMessage && (
        <div className="mx-4 mt-4 rounded-2xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-center text-sm text-emerald-700 md:mx-6 lg:mx-8">
          Tu correo fue verificado correctamente. Ya puedes iniciar sesión.
        </div>
      )}

      <main className="flex flex-col">
        <section className="home-hero relative overflow-hidden px-4 py-12 text-white sm:px-6 md:py-16 lg:px-8">
          <div className="home-hero-glow home-hero-glow-one" />
          <div className="home-hero-glow home-hero-glow-two" />
          <div className="home-hero-inner relative mx-auto grid max-w-7xl items-center gap-10 lg:grid-cols-[1.08fr_0.92fr] lg:gap-12">
            <div className="home-hero-copy flex flex-col justify-center">
              <span className="home-hero-eyebrow mb-5 inline-flex w-fit items-center gap-2 rounded-full px-4 py-2 text-sm font-semibold">
                <Zap size={17} className="text-amber-400" />
                Convierte tu tiempo en recompensas reales
              </span>
              <h1 className="max-w-3xl text-4xl font-extrabold leading-[1.06] tracking-tight text-white sm:text-5xl md:text-6xl xl:text-7xl">
                Convierte tu tiempo libre en <span className="home-hero-highlight">recompensas</span> reales.
              </h1>
              <p className="mt-5 max-w-2xl text-base leading-7 text-blue-100/85 sm:text-lg sm:leading-8">
                Completa tareas simples, desbloquea bonos claros y gestiona tus recompensas desde una experiencia limpia y transparente.
              </p>
              <div className="mt-7 flex flex-wrap items-center gap-3 sm:mt-8">
                <button
                  onClick={() => navigate('/register')}
                  className="home-hero-primary inline-flex items-center gap-2 rounded-full px-6 py-3.5 text-sm font-bold text-white transition"
                >
                  <Rocket size={18} /> Crear cuenta gratis
                </button>
                <button
                  onClick={() => navigate('/login')}
                  className="home-hero-secondary inline-flex items-center gap-2 rounded-full px-6 py-3.5 text-sm font-semibold text-white transition"
                >
                  Iniciar sesión <ChevronRight size={17} />
                </button>
              </div>
            </div>

            <div className="home-hero-visual relative flex items-center justify-center py-3 sm:py-6">
              <div className="home-rocket-orbit" aria-hidden="true">
                <Rocket className="home-rocket-icon" strokeWidth={1.5} />
                <span className="home-orbit-coin home-orbit-coin-one"><Coins size={27} /></span>
                <span className="home-orbit-coin home-orbit-coin-two"><Zap size={23} /></span>
                <span className="home-orbit-gift"><Gift size={34} /></span>
              </div>
              <div className="home-preview-card relative z-10 w-full max-w-xl rounded-[2rem] p-4 sm:p-5">
                <div className="flex items-center justify-between gap-3 px-1 pb-4">
                  <div className="flex items-center gap-3">
                    <span className="home-preview-shield"><ShieldCheck size={23} /></span>
                    <p className="font-bold text-white">Tu panel en un solo lugar</p>
                  </div>
                  <BarChart3 className="text-sky-400" size={25} />
                </div>
                <div className="home-preview-panel rounded-[1.5rem] p-4 sm:p-5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-base font-bold text-white">Panel de control</span>
                    <span className="home-active-badge"><span /> Activo</span>
                  </div>
                  <div className="mt-4 grid grid-cols-3 gap-2 sm:gap-3">
                    {stats.map((stat, index) => {
                      const StatIcon = [Coins, ClipboardCheck, Gift][index];
                      return (
                        <div key={stat.label} className="home-preview-stat rounded-2xl px-2 py-3 text-center sm:px-3">
                          <StatIcon className="mx-auto mb-2 text-sky-400" size={22} />
                          <strong className="block text-lg font-extrabold text-white sm:text-xl">{stat.value}</strong>
                          <span className="mt-1 block text-[0.68rem] leading-tight text-blue-100/75 sm:text-xs">{stat.label}</span>
                        </div>
                      );
                    })}
                  </div>
                  <div className="mt-4 space-y-2">
                    {[
                      { icon: ClipboardCheck, text: 'Tareas verificadas y recompensas visibles' },
                      { icon: Gift, text: 'Bonos y progresos en tiempo real' },
                      { icon: BarChart3, text: 'Retiros y movimientos claros' }
                    ].map((item) => (
                      <div key={item.text} className="home-preview-row flex items-center gap-3 rounded-xl px-3 py-3 text-sm text-blue-50">
                        {React.createElement(item.icon, { className: 'shrink-0 text-sky-400', size: 19 })}
                        <span className="flex-1">{item.text}</span>
                        <ChevronRight className="text-blue-300/70" size={17} />
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            </div>
          </div>

          <div className="home-benefits-bar relative mx-auto mt-10 grid max-w-7xl grid-cols-2 gap-3 rounded-3xl p-4 sm:mt-12 sm:p-5 lg:grid-cols-4 lg:gap-0">
            {[
              { icon: ShieldCheck, title: 'Seguro y confiable', text: 'Tu información siempre protegida' },
              { icon: Zap, title: 'Pagos rápidos', text: 'Recibe tus recompensas sin esperas' },
              { icon: Headphones, title: 'Soporte 24/7', text: 'Estamos aquí para ayudarte' },
              { icon: Gem, title: 'Experiencia única', text: 'Una plataforma pensada para ti' }
            ].map((benefit) => (
              <div key={benefit.title} className="home-benefit flex items-center gap-3 px-2 py-2 sm:gap-4 sm:px-4 lg:px-5">
                {React.createElement(benefit.icon, { className: 'shrink-0 text-sky-400', size: 31, strokeWidth: 1.8 })}
                <div>
                  <p className="text-sm font-bold text-white sm:text-base">{benefit.title}</p>
                  <p className="mt-0.5 text-xs leading-5 text-blue-100/70 sm:text-sm">{benefit.text}</p>
                </div>
              </div>
            ))}
          </div>
        </section>

        <section className="home-section home-earn-section px-4 py-12 sm:px-6 md:py-14 lg:px-8">
          <div className="mx-auto max-w-6xl">
            <div className="mx-auto max-w-3xl text-center">
              <span className="mb-3 inline-flex rounded-full bg-gradient-to-r from-[#0f2a44] via-[#38bdf8] to-[#f59e0b] px-3 py-1 text-sm font-semibold text-white">
                3 formas simples de ganar
              </span>
              <h2 className="text-2xl font-bold text-slate-950 sm:text-3xl md:text-4xl">Elige la tarea que mejor encaja con tu tiempo.</h2>
            </div>
            <div className="mt-8 grid gap-6 sm:mt-10 md:grid-cols-3">
              {earnWays.map((way) => (
                <article key={way.title} className="rounded-[2rem] border border-slate-200 bg-slate-50 p-6 shadow-sm">
                  <div className="mb-4 inline-flex rounded-full bg-[#0f2a44] px-3 py-1 text-xs font-semibold uppercase tracking-[0.2em] text-white">
                    {way.badge}
                  </div>
                  <h3 className="text-xl font-semibold text-slate-950">{way.title}</h3>
                  <p className="mt-3 text-sm leading-7 text-slate-600">{way.description}</p>
                  <div className="mt-5 text-sm font-semibold text-sky-700">{way.reward}</div>
                </article>
              ))}
            </div>
          </div>
        </section>

        <section className="home-section home-process-section px-4 py-12 sm:px-6 md:py-14 lg:px-8">
          <div className="mx-auto grid max-w-6xl gap-8 lg:grid-cols-[0.9fr_1.1fr]">
            <div>
              <span className="mb-3 inline-flex rounded-full bg-gradient-to-r from-[#0f2a44] via-[#38bdf8] to-[#f59e0b] px-3 py-1 text-sm font-semibold text-white">
                Cómo funciona
              </span>
              <h2 className="text-2xl font-bold text-slate-950 sm:text-3xl md:text-4xl">Un flujo claro desde que te registras hasta que retiras.</h2>
              <p className="mt-4 max-w-xl text-base leading-7 text-slate-600 sm:text-lg sm:leading-8">
                Tu progreso queda visible, tus recompensas se explican antes de empezar y tu panel te mantiene en control.
              </p>
            </div>
            <div className="grid gap-4 md:grid-cols-3">
              {steps.map((step) => (
                <div key={step.number} className="rounded-[2rem] border border-slate-200 bg-white p-6 shadow-sm">
                  <div className="mb-4 flex h-10 w-10 items-center justify-center rounded-full bg-[#0f2a44] text-sm font-bold text-white">
                    {step.number}
                  </div>
                  <h3 className="mb-2 text-xl font-semibold text-slate-950">{step.title}</h3>
                  <p className="text-sm leading-7 text-slate-600">{step.description}</p>
                </div>
              ))}
            </div>
          </div>
        </section>

        <section className="home-section home-features-section px-4 py-12 sm:px-6 md:py-14 lg:px-8">
          <div className="mx-auto grid max-w-6xl gap-8 lg:grid-cols-[0.95fr_1.05fr]">
            <div>
              <span className="mb-3 inline-flex rounded-full bg-gradient-to-r from-[#0f2a44] via-[#38bdf8] to-[#f59e0b] px-3 py-1 text-sm font-semibold text-white">
                Transparente y claro
              </span>
              <h2 className="text-2xl font-bold text-slate-950 sm:text-3xl md:text-4xl">Diseñado para que cada acción tenga sentido.</h2>
              <p className="mt-4 text-base leading-7 text-slate-600 sm:text-lg sm:leading-8">
                Desde ver el valor de cada tarea hasta seguir tus bonos y retiros, todo se presenta de forma clara y simple.
              </p>
            </div>
            <div className="grid gap-4 md:grid-cols-2">
              {features.map((feature) => (
                <article key={feature.title} className="rounded-[2rem] border border-slate-200 bg-slate-50 p-6 shadow-sm">
                  <div className="mb-4 flex h-12 w-12 items-center justify-center rounded-2xl bg-gradient-to-br from-[#0f2a44] via-[#38bdf8] to-[#f59e0b] text-2xl text-white shadow-sm">
                    {feature.icon}
                  </div>
                  <h3 className="mb-2 text-xl font-semibold text-slate-950">{feature.title}</h3>
                  <p className="text-sm leading-7 text-slate-600">{feature.description}</p>
                </article>
              ))}
            </div>
          </div>
        </section>

        <section className="home-cta-section px-4 py-12 text-center text-white sm:px-6 md:py-16 lg:px-8">
          <h2 className="text-2xl font-bold sm:text-3xl md:text-4xl">Empieza hoy y convierte tus minutos en oportunidades.</h2>
          <p className="mx-auto mt-4 max-w-2xl text-base leading-7 text-slate-200 sm:text-lg sm:leading-8">Tu tiempo tiene valor. Haz que cada minuto cuente con BoostMe.</p>
          <button
            onClick={() => navigate('/register')}
            className="mt-8 rounded-full bg-white px-6 py-3 text-sm font-semibold text-slate-900 transition hover:bg-slate-100"
          >
            Crear cuenta gratis
          </button>
        </section>
      </main>
      <footer className="home-footer px-4 py-10 text-slate-300 sm:px-6 md:py-12 lg:px-8">
        <div className="mx-auto grid max-w-6xl gap-8 sm:grid-cols-2 lg:grid-cols-4">
          <div className="space-y-4">
            <div className="flex items-center gap-3">
              <img src={brandLogo} alt="BoostMe logo" className="h-10 w-auto" />
              <h3 className="text-xl font-semibold text-white">BoostMe</h3>
            </div>
            <p className="max-w-sm text-sm leading-7 text-slate-400">
              BoostMe convierte tareas, bonos y referencias en una experiencia simple para ganar valor, seguir tus logros y gestionar tus retiros desde un solo lugar.
            </p>
            <div className="rounded-2xl border border-slate-700/70 bg-slate-800/40 p-3 text-sm text-slate-300">
              <p className="font-semibold text-white">¿Qué encontrarás?</p>
              <p className="mt-1">Planes, recompensas, rachas y herramientas para moverte con claridad.</p>
            </div>
            <div className="flex flex-wrap gap-3 pt-2">
              <a href="https://youtube.com" target="_blank" rel="noopener noreferrer" aria-label="YouTube" className="inline-flex h-10 w-10 items-center justify-center rounded-full border border-red-500/40 bg-red-500/10 text-red-400 transition hover:bg-red-500/20 hover:text-red-300">
                <Youtube size={18} />
              </a>
              <a href="https://instagram.com" target="_blank" rel="noopener noreferrer" aria-label="Instagram" className="inline-flex h-10 w-10 items-center justify-center rounded-full border border-pink-500/40 bg-pink-500/10 text-pink-400 transition hover:bg-pink-500/20 hover:text-pink-300">
                <Instagram size={18} />
              </a>
              <a href="https://t.me" target="_blank" rel="noopener noreferrer" aria-label="Telegram" className="inline-flex h-10 w-10 items-center justify-center rounded-full border border-sky-500/40 bg-sky-500/10 text-sky-400 transition hover:bg-sky-500/20 hover:text-sky-300">
                <Send size={18} />
              </a>
              <a href="https://x.com" target="_blank" rel="noopener noreferrer" aria-label="Twitter" className="inline-flex h-10 w-10 items-center justify-center rounded-full border border-slate-200/40 bg-slate-100/10 text-slate-200 transition hover:bg-slate-200/20 hover:text-white">
                <Twitter size={18} />
              </a>
            </div>
          </div>
          <div>
            <h3 className="mb-4 text-lg font-semibold text-white">Explorar</h3>
            <ul className="space-y-2 text-sm text-slate-400">
              <li><Link to="/" className="transition hover:text-white">Inicio</Link></li>
              <li><Link to="/register" className="transition hover:text-white">Crear cuenta</Link></li>
              <li><Link to="/login" className="transition hover:text-white">Iniciar sesión</Link></li>
              <li><Link to="/deposit" className="transition hover:text-white">Planes</Link></li>
            </ul>
          </div>
          <div>
            <h3 className="mb-4 text-lg font-semibold text-white">Ayuda</h3>
            <ul className="space-y-2 text-sm text-slate-400">
              <li><Link to="/quick-help" className="transition hover:text-white">Ayuda rápida</Link></li>
              <li><Link to="/privacy" className="transition hover:text-white">Política de privacidad</Link></li>
            </ul>
          </div>
          <div>
            <h3 className="mb-4 text-lg font-semibold text-white">Cómo empezar</h3>
            <ul className="space-y-2 text-sm text-slate-400">
              <li><Link to="/deposit" className="transition hover:text-white">Elige tu plan y activa tu cuenta</Link></li>
              <li><Link to="/withdraw-info" className="transition hover:text-white">Consulta cómo hacer retiros</Link></li>
              <li><Link to="/help" className="transition hover:text-white">Ver preguntas frecuentes</Link></li>
            </ul>

          </div>
        </div>
        <div className="mt-10 border-t border-slate-800 pt-6 text-center text-sm text-slate-500">
          © 2026 BoostMe. Todos los derechos reservados.
        </div>
      </footer>
    </div>
  );
};

export default Home;
