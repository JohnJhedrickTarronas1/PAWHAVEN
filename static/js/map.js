// Leaflet branch map with live availability and nearest-branch detection.
(function () {
  var el = document.getElementById('branch-map');
  if (!el || !window.L) return;
  var map = L.map(el, { scrollWheelZoom: false }).setView([13.5, 123.4], 9);
  L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
    maxZoom: 19, attribution: '&copy; OpenStreetMap contributors'
  }).addTo(map);

  var markers = {}, branches = [], youMarker = null, line = null;
  var status = document.getElementById('nearest-status');
  var button = document.getElementById('find-nearest');

  function esc(s) { var d = document.createElement('div'); d.textContent = s == null ? '' : s; return d.innerHTML; }
  function icon(cls) { return L.divIcon({ className: '', html: '<div class="map-pin ' + (cls || '') + '"></div>', iconSize: [30, 30], iconAnchor: [15, 30], popupAnchor: [0, -28] }); }
  function km(a, b, c, d) {
    var r = 6371, p = Math.PI / 180, dl = (d - b) * p, dp = (c - a) * p;
    var h = Math.sin(dp / 2) * Math.sin(dp / 2) + Math.cos(a * p) * Math.cos(c * p) * Math.sin(dl / 2) * Math.sin(dl / 2);
    return 2 * r * Math.asin(Math.sqrt(h));
  }
  function popup(b) {
    var open = b.open_today ? '' : '<div class="status status-out mb-1">Closed today</div>';
    return '<strong>' + esc(b.name) + '</strong>' + open +
      '<div class="small text-muted">' + esc(b.address) + ', ' + esc(b.city) + '</div>' +
      '<div class="small mt-1">' + esc(b.hours) + '</div>' +
      '<div class="small mt-1"><b>' + b.kennels_free + '</b> kennels free tonight<br><b>' + b.grooming_slots_left + '</b> grooming slots left today<br><b>' + b.vet_slots_left + '</b> vet slots left today</div>' +
      '<div class="small mt-1"><a href="tel:' + esc(b.phone.replace(/[^0-9+]/g, '')) + '">' + esc(b.phone) + '</a></div>' +
      '<a class="btn btn-sm btn-primary mt-2" href="/book/?branch=' + b.id + '">Book here</a>';
  }

  fetch(el.dataset.api).then(function (r) { return r.json(); }).then(function (data) {
    branches = data.branches;
    var group = [];
    branches.forEach(function (b) {
      var m = L.marker([b.lat, b.lng], { icon: icon() }).addTo(map).bindPopup(popup(b));
      markers[b.id] = m; group.push([b.lat, b.lng]);
    });
    if (group.length) map.fitBounds(group, { padding: [50, 50], maxZoom: 12 });
    document.querySelectorAll('[data-focus-branch]').forEach(function (btn) {
      btn.addEventListener('click', function () {
        var m = markers[btn.dataset.focusBranch];
        if (m) { map.setView(m.getLatLng(), 14); m.openPopup(); el.scrollIntoView({ behavior: 'smooth', block: 'center' }); }
      });
    });
  }).catch(function () { if (status) status.textContent = 'Could not load branch locations. Please refresh.'; });

  function showNearest(lat, lng) {
    if (!branches.length) return;
    var best = null;
    branches.forEach(function (b) { b.dist = km(lat, lng, b.lat, b.lng); if (!best || b.dist < best.dist) best = b; });
    Object.keys(markers).forEach(function (id) { markers[id].setIcon(icon(+id === best.id ? 'nearest' : '')); });
    if (youMarker) map.removeLayer(youMarker);
    if (line) map.removeLayer(line);
    youMarker = L.marker([lat, lng], { icon: icon('you') }).addTo(map).bindTooltip('You are here');
    line = L.polyline([[lat, lng], [best.lat, best.lng]], { color: '#3f4ba8', dashArray: '6 8', weight: 3 }).addTo(map);
    map.fitBounds([[lat, lng], [best.lat, best.lng]], { padding: [60, 60] });
    markers[best.id].openPopup();
    document.querySelectorAll('.branch-card').forEach(function (c) {
      var id = +c.dataset.branchId, b = branches.filter(function (x) { return x.id === id; })[0];
      c.classList.toggle('is-nearest', id === best.id);
      var d = c.querySelector('.dist'); if (d && b) d.textContent = b.dist.toFixed(1) + ' km away';
    });
    if (status) status.innerHTML = 'Nearest branch: <strong>' + esc(best.name) + '</strong> (' + best.dist.toFixed(1) + ' km straight-line).';
  }

  if (button) button.addEventListener('click', function () {
    if (!navigator.geolocation) { if (status) status.textContent = 'Your browser cannot share location. Pick a branch on the map instead.'; return; }
    button.disabled = true; if (status) status.textContent = 'Finding your location...';
    navigator.geolocation.getCurrentPosition(function (pos) {
      button.disabled = false; showNearest(pos.coords.latitude, pos.coords.longitude);
    }, function () {
      button.disabled = false;
      if (status) status.textContent = 'Location is blocked. Allow location access in your browser, or choose a branch on the map.';
    }, { enableHighAccuracy: false, timeout: 10000, maximumAge: 60000 });
  });
})();
