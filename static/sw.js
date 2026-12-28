
self.addEventListener('install', e=>{
  e.waitUntil(caches.open('v1').then(c=>c.addAll([
    '/static/css/style.css','/static/js/main.js'
  ])));
});
self.addEventListener('fetch', e=>{
  e.respondWith(caches.match(e.request).then(r=> r || fetch(e.request)));
});
