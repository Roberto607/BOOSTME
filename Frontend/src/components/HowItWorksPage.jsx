import React from 'react';
import { useNavigate } from 'react-router-dom';
import { Rocket } from 'lucide-react';

const steps = [
  {
    title: '1. Crea tu cuenta',
    description: 'Regístrate gratis y accede a tu panel en pocos minutos.'
  },
  {
    title: '2. Completa tareas',
    description: 'Elige tareas simples, sigue instrucciones y acumula progreso diario.'
  },
  {
    title: '3. Recibe recompensas',
    description: 'Gana bonos, sube de nivel y gestiona tus recompensas desde tu panel.'
  },
  {
    title: '4. Retira tus ganancias',
    description: 'Cuando llegues al punto requerido, puedes solicitar tus retiros de forma segura.'
  }
];

const HowItWorksPage = () => {
  const navigate = useNavigate();

  return (
    <div className="how-it-works-page min-h-screen text-slate-900">
      <header className="how-it-works-header">
        <div className="mx-auto flex max-w-7xl items-center justify-between px-4 py-4 md:px-6 lg:px-8">
          <button onClick={() => navigate('/')} className="flex items-center gap-3">
            <span className="inline-flex h-10 w-10 items-center justify-center rounded-full bg-gradient-to-br from-sky-500 to-blue-700 text-white">
              <Rocket size={22} aria-hidden="true" />
            </span>
            <span className="how-it-works-brand text-xl font-bold tracking-tight md:text-2xl">RiseMe</span>
          </button>
          <button
            onClick={() => navigate('/register')}
            className="how-it-works-register rounded-full px-4 py-2 text-sm font-semibold text-white transition"
          >
            Crear cuenta
          </button>
        </div>
      </header>

      <main className="px-4 py-16 md:px-6 lg:px-8">
        <div className="how-it-works-panel mx-auto max-w-6xl rounded-[2rem] p-8 md:p-10">
          <div className="max-w-3xl">
            <span className="mb-3 inline-flex rounded-full bg-gradient-to-r from-slate-900 via-sky-700 to-amber-400 px-3 py-1 text-sm font-semibold text-white">
              Cómo funciona RiseMe
            </span>
            <h1 className="how-it-works-title text-4xl font-bold leading-tight md:text-5xl">
              Una plataforma simple para convertir tu tiempo en recompensas reales.
            </h1>
            <p className="how-it-works-intro mt-5 text-lg leading-8">
              RiseMe está pensada para que cualquier persona pueda empezar fácilmente: registrarse, completar tareas, acumular progreso y acceder a bonos y retiros de forma clara.
            </p>
          </div>

          <div className="mt-10 grid gap-6 md:grid-cols-2">
            {steps.map((step) => (
              <article key={step.title} className="how-it-works-step rounded-[2rem] p-6">
                <h2 className="text-xl font-semibold">{step.title}</h2>
                <p className="mt-3 text-sm leading-7">{step.description}</p>
              </article>
            ))}
          </div>

          <div className="how-it-works-cta mt-10 rounded-[2rem] p-8 text-white">
            <h2 className="text-2xl font-semibold">¿Qué puedes esperar?</h2>
            <p className="mt-3 text-lg leading-8">
              Una experiencia ordenada, recompensas visibles y un camino claro desde el registro hasta el retiro, sin complicaciones.
            </p>
            <button
              onClick={() => navigate('/register')}
              className="how-it-works-cta-button mt-6 rounded-full px-5 py-3 text-sm font-semibold transition"
            >
              Empezar ahora
            </button>
          </div>
        </div>
      </main>
    </div>
  );
};

export default HowItWorksPage;
