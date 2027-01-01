// Lets the site be installed, and open offline with the last list it loaded.
if ('serviceWorker' in navigator) navigator.serviceWorker.register('sw.js').catch(() => {});
