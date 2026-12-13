// Loader, page transitions, confirm prompts.
(function () {
  var loader = document.getElementById('loader');
  var seen = false;
  try { seen = sessionStorage.getItem('pawLoaded') === '1'; } catch (e) {}
  function reveal() {
    document.body.classList.add('ready');
    if (loader) loader.classList.add('done');
    try { sessionStorage.setItem('pawLoaded', '1'); } catch (e) {}
  }
  if (loader && seen) { loader.style.display = 'none'; }
  window.addEventListener('load', function () { setTimeout(reveal, seen ? 0 : 900); });
  setTimeout(reveal, 3500); // never trap the user behind the loader
  window.addEventListener('pageshow', function (e) { if (e.persisted) document.body.classList.remove('leaving'); });

  document.addEventListener('click', function (e) {
    var a = e.target.closest('a[href]');
    if (!a || e.defaultPrevented || e.metaKey || e.ctrlKey || e.shiftKey || a.target === '_blank' || a.hasAttribute('download')) return;
    var url = new URL(a.href, location.href);
    if (url.origin !== location.origin || url.pathname === location.pathname && url.hash || a.getAttribute('href').charAt(0) === '#') return;
    if (/\.ics$/.test(url.pathname) || a.dataset.bsToggle) return;
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    e.preventDefault();
    document.body.classList.add('leaving');
    setTimeout(function () { location.href = a.href; }, 160);
  });

  document.addEventListener('submit', function (e) {
    var msg = e.target.getAttribute('data-confirm');
    if (msg && !window.confirm(msg)) e.preventDefault();
  });

  // Staff sign-up: show staff/admin-only fields.
  var roleInputs = document.querySelectorAll('input[name="role"]');
  var extra = document.getElementById('staff-fields');
  if (roleInputs.length && extra) {
    var sync = function () {
      var v = document.querySelector('input[name="role"]:checked');
      extra.classList.toggle('d-none', !v || v.value === 'owner');
      var branchRow = document.getElementById('branch-row');
      if (branchRow) branchRow.classList.toggle('d-none', !v || v.value !== 'staff');
    };
    roleInputs.forEach(function (r) { r.addEventListener('change', sync); });
    sync();
  }
})();
