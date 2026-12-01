import { useEffect, useRef, useState } from 'react';
import { DollarSign, ExternalLink } from 'lucide-react';

const SCRIPT_URL = 'https://bicea.org/21/40123117b3ab3ca237b48c5b46de869a';
const CONTAINER_ID = 'container-40123117b3ab3ca237b48c5b46de869a';

const AdsterraBanner = () => {
  const containerRef = useRef(null);
  const [scriptFailed, setScriptFailed] = useState(false);

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return undefined;

    const script = document.createElement('script');
    script.async = true;
    script.setAttribute('fetchpriority', 'high');
    script.setAttribute('data-cfasync', 'false');
    script.src = SCRIPT_URL;
    script.onerror = () => setScriptFailed(true);
    document.body.appendChild(script);

    return () => {
      script.remove();
      container.replaceChildren();
    };
  }, []);

  return (
    <article className="w-full overflow-hidden rounded-3xl border border-slate-200 bg-white shadow-sm">
      <div className="flex flex-col gap-4 p-5 md:p-6">
        <div className="flex items-start gap-4">
          <div className="flex h-14 w-14 shrink-0 items-center justify-center rounded-3xl bg-gradient-to-br from-slate-900 to-slate-700 text-white shadow-lg">
            <ExternalLink className="h-6 w-6" />
          </div>
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <h3 className="text-lg font-semibold text-slate-900 md:text-xl">Ver anuncio patrocinado</h3>
              <span className="rounded-full bg-slate-100 px-3 py-1 text-xs font-semibold uppercase tracking-[0.12em] text-slate-700">
                Anuncio
              </span>
            </div>
            <p className="mt-2 text-sm text-slate-600">Contenido publicitario proporcionado por Adsterra.</p>
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3">
          <span className="rounded-full bg-amber-50 px-3 py-2 text-sm font-medium text-amber-700">
            Vista previa
          </span>
          <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-3 py-2 text-sm font-semibold text-emerald-700">
            <DollarSign className="h-4 w-4" />
            +5 puntos
          </span>
        </div>

        <div
          id={CONTAINER_ID}
          ref={containerRef}
          className="flex min-h-[100px] w-full items-center justify-center overflow-hidden rounded-2xl bg-slate-50"
          aria-label="Espacio del anuncio"
        />
        {scriptFailed && (
          <p className="text-center text-sm text-rose-600" role="status">
            No se pudo cargar el anuncio. Revisa que la zona esté activa en Adsterra.
          </p>
        )}
        <p className="text-xs text-slate-500">
          Vista previa: los puntos no se acreditan hasta que el proveedor permita verificar la visualización.
        </p>
      </div>
    </article>
  );
};

export default AdsterraBanner;
