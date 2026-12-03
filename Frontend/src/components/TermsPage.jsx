import { Link } from "react-router-dom";

const TermsPage = () => (
  <main className="min-h-screen bg-slate-950 px-4 py-10 sm:px-6">
    <article className="mx-auto max-w-3xl rounded-3xl bg-white p-6 shadow-2xl sm:p-10">
      <p className="text-sm font-bold uppercase tracking-wider text-sky-600">RiseMe · Versión 1.0</p>
      <h1 className="mt-2 text-3xl font-bold text-slate-900">Términos y condiciones</h1>
      <p className="mt-2 text-sm text-slate-500">Última actualización: 3 de diciembre de 2026</p>

      <p className="mt-6 leading-7 text-slate-700">
        Estos términos explican las reglas para crear una cuenta y usar RiseMe. Al registrarte, debes marcar la casilla de aceptación para confirmar que los has leído.
      </p>

      <section className="mt-6">
        <h2 className="text-lg font-semibold text-slate-900">1. La plataforma y tu cuenta</h2>
        <p className="mt-2 leading-7 text-slate-700">
          RiseMe ofrece funciones de tareas, encuestas, bonos y referidos. Debes proporcionar información correcta, mantener segura tu cuenta y usarla de acuerdo con estos términos y las leyes aplicables.
        </p>
      </section>

      <section className="mt-6">
        <h2 className="text-lg font-semibold text-slate-900">2. Tareas y recompensas</h2>
        <p className="mt-2 leading-7 text-slate-700">
          Las tareas y recompensas están sujetas a disponibilidad y verificación. Iniciar una tarea, hacer clic en un anuncio o abrir una oferta no garantiza una recompensa. Las encuestas y ofertas de terceros también pueden estar sujetas a sus propias reglas de elegibilidad y validación.
        </p>
      </section>

      <section className="mt-6">
        <h2 className="text-lg font-semibold text-slate-900">3. Uso permitido y prevención del fraude</h2>
        <p className="mt-2 leading-7 text-slate-700">
          No uses bots, identidades falsas, cuentas duplicadas ni otros métodos para manipular tareas, encuestas, anuncios, referidos o saldos. Podemos revisar actividad sospechosa y restringir cuentas o recompensas relacionadas con actividad no válida.
        </p>
      </section>

      <section className="mt-6">
        <h2 className="text-lg font-semibold text-slate-900">4. Saldos, planes y retiros</h2>
        <p className="mt-2 leading-7 text-slate-700">
          Los saldos, beneficios, límites y requisitos aplicables se muestran en la plataforma y pueden depender de verificaciones, disponibilidad de proveedores, redes de pago y condiciones de terceros. No se garantizan tareas, ingresos ni tiempos de procesamiento. Revisa los detalles de cada plan antes de activarlo.
        </p>
      </section>

      <section className="mt-6">
        <h2 className="text-lg font-semibold text-slate-900">5. Servicios de terceros</h2>
        <p className="mt-2 leading-7 text-slate-700">
          Algunas tareas, anuncios, encuestas y pagos pueden depender de servicios externos. Su disponibilidad y tratamiento de datos también están sujetos a los términos y políticas de esos proveedores.
        </p>
      </section>

      <section className="mt-6">
        <h2 className="text-lg font-semibold text-slate-900">6. Privacidad, cambios y contacto</h2>
        <p className="mt-2 leading-7 text-slate-700">
          El tratamiento de datos se explica en nuestra{" "}
          <Link to="/privacy" className="font-medium text-blue-700 underline">Política de privacidad</Link>.
          Podemos actualizar estos términos; publicaremos la versión vigente en esta página. Para consultas, visita{" "}
          <Link to="/contact" className="font-medium text-blue-700 underline">Contacto</Link>.
        </p>
      </section>

      <Link to="/" className="mt-8 inline-flex rounded-full border border-slate-300 px-5 py-2.5 text-sm font-semibold text-slate-700 hover:bg-slate-50">
        Volver al inicio
      </Link>
    </article>
  </main>
);

export default TermsPage;
