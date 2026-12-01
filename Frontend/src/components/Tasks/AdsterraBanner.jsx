import { useEffect, useRef } from 'react';

const SCRIPT_URL = 'https://bicea.org/21/40123117b3ab3ca237b48c5b46de869a';
const CONTAINER_ID = 'container-40123117b3ab3ca237b48c5b46de869a';

const AdsterraBanner = () => {
  const containerRef = useRef(null);

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return undefined;

    const script = document.createElement('script');
    script.async = true;
    script.setAttribute('fetchpriority', 'high');
    script.setAttribute('data-cfasync', 'false');
    script.src = SCRIPT_URL;
    document.body.appendChild(script);

    return () => {
      script.remove();
      container.replaceChildren();
    };
  }, []);

  return (
    <aside className="mx-auto mt-8 w-full max-w-6xl" aria-label="Publicidad">
      <p className="mb-2 text-center text-xs text-slate-500">Publicidad</p>
      <div
        id={CONTAINER_ID}
        ref={containerRef}
        className="flex min-h-[100px] w-full justify-center overflow-hidden"
      />
    </aside>
  );
};

export default AdsterraBanner;
