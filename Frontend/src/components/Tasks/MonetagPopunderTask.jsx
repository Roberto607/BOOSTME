import { useState } from 'react';
import { DollarSign, ExternalLink } from 'lucide-react';

const SCRIPT_URL = 'https://al5sm.com/tag.min.js';
const ZONE_ID = '12397887';

const MonetagPopunderTask = () => {
  const [tagStatus, setTagStatus] = useState('idle');

  const activateTag = () => {
    const existingScript = document.querySelector(
      `script[data-zone="${ZONE_ID}"][src="${SCRIPT_URL}"]`
    );
    if (existingScript) {
      setTagStatus('loaded');
      return;
    }

    setTagStatus('loading');
    const script = document.createElement('script');
    script.async = true;
    script.dataset.zone = ZONE_ID;
    script.src = SCRIPT_URL;
    script.onload = () => setTagStatus('loaded');
    script.onerror = () => {
      script.remove();
      setTagStatus('error');
    };
    document.body.appendChild(script);
  };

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
                Monetag
              </span>
            </div>
            <p className="mt-2 text-sm text-slate-600">Formato Onclick (Popunder), zona {ZONE_ID}.</p>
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

        <button
          type="button"
          onClick={activateTag}
          disabled={tagStatus === 'loading'}
          className="w-full rounded-2xl bg-slate-950 px-4 py-3 text-sm font-semibold text-white transition hover:bg-slate-800 disabled:cursor-not-allowed disabled:opacity-60"
        >
          {tagStatus === 'loading' && 'Cargando tag de Monetag...'}
          {tagStatus === 'loaded' && 'Probar anuncio otra vez'}
          {tagStatus === 'error' && 'Reintentar anuncio'}
          {tagStatus === 'idle' && 'Activar anuncio'}
        </button>

        {tagStatus === 'error' && (
          <p className="text-center text-sm text-rose-600" role="alert">
            No se pudo cargar el tag de Monetag.
          </p>
        )}
        <p className="text-xs text-slate-500">
          Este formato puede abrir una ventana emergente y no se muestra dentro de la tarjeta. Si el primer clic solo carga el tag, pulsa de nuevo para probar. Los 5 puntos son de vista previa y no se acreditan automáticamente.
        </p>
      </div>
    </article>
  );
};

export default MonetagPopunderTask;
