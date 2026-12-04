import React from 'react'
import ReactDOM from 'react-dom/client'
import App from './App.jsx'
import './index.css'

if ('serviceWorker' in navigator) {
  navigator.serviceWorker.getRegistrations()
    .then((registrations) => Promise.all(registrations.map(async (registration) => {
      const worker = registration.active || registration.waiting || registration.installing;
      if (!worker) return;

      const workerUrl = new URL(worker.scriptURL);
      if (workerUrl.origin !== window.location.origin || workerUrl.pathname !== '/sw.js') return;

      try {
        const subscription = await registration.pushManager.getSubscription();
        if (subscription) await subscription.unsubscribe();
      } finally {
        await registration.unregister();
      }
    })))
    .catch((error) => console.error('No se pudo desactivar el service worker anterior:', error));
}

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
)
