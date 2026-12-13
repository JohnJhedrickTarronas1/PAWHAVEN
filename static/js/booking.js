// Booking screen: live slot capacity, boarding dates, promo quote.
(function () {
  var form = document.getElementById('booking-form');
  if (!form) return;
  var services = JSON.parse(document.getElementById('services-data').textContent);
  var $ = function (n) { return form.querySelector('[name="' + n + '"]'); };
  var branch = $('branch'), service = $('service'), date = $('date'), time = $('time'), end = $('end_date'), promo = $('promo_code');
  var grid = document.getElementById('slot-grid'), msg = document.getElementById('slot-msg');
  var endRow = document.getElementById('end-row'), quoteBox = document.getElementById('quote-box'), promoMsg = document.getElementById('promo-msg');
  var chosen = time.value, fmt = function (n) { return Number(n).toLocaleString('en-PH', { minimumFractionDigits: 2, maximumFractionDigits: 2 }); };
  var cur = form.dataset.currency;

  var today = new Date(); today.setMinutes(today.getMinutes() - today.getTimezoneOffset());
  date.min = today.toISOString().slice(0, 10);

  function svc() { return services.filter(function (s) { return String(s.id) === service.value; })[0]; }
  function setEndMin() {
    if (!date.value) return;
    var d = new Date(date.value + 'T00:00'); d.setDate(d.getDate() + 1);
    end.min = d.toISOString().slice(0, 10);
  }

  function renderSlots(slots) {
    grid.innerHTML = '';
    slots.forEach(function (s) {
      var b = document.createElement('button');
      b.type = 'button'; b.dataset.value = s.value; b.disabled = s.remaining < 1;
      b.innerHTML = s.label + '<small>' + (s.remaining < 1 ? 'Full' : s.remaining + ' left') + '</small>';
      if (s.value === chosen && !b.disabled) b.classList.add('sel');
      b.addEventListener('click', function () {
        chosen = s.value; time.innerHTML = '<option value="' + s.value + '" selected>' + s.label + '</option>';
        grid.querySelectorAll('button').forEach(function (x) { x.classList.remove('sel'); }); b.classList.add('sel');
      });
      grid.appendChild(b);
    });
    if (chosen && !slots.some(function (s) { return s.value === chosen && s.remaining > 0; })) { chosen = ''; time.innerHTML = '<option value="">Pick a time</option>'; }
  }

  function loadSlots() {
    var s = svc();
    var isBoarding = !!(s && s.boarding);
    endRow.classList.toggle('d-none', !isBoarding);
    if (!isBoarding) end.value = '';
    setEndMin();
    if (!branch.value || !service.value || !date.value) { grid.innerHTML = ''; msg.textContent = 'Choose a branch, service and date to see live availability.'; return; }
    msg.textContent = 'Checking availability...';
    fetch('/api/slots/?branch=' + branch.value + '&service=' + service.value + '&date=' + date.value)
      .then(function (r) { return r.json(); })
      .then(function (d) { renderSlots(d.slots); msg.textContent = d.message || (isBoarding ? 'Choose a check-in time. Kennel availability is checked for every night of your stay when you book.' : 'Times update live as other owners book.'); });
  }

  function loadQuote() {
    var s = svc();
    if (!s) { quoteBox.classList.add('d-none'); return; }
    var q = '/api/quote/?service=' + service.value + '&date=' + date.value + '&end_date=' + end.value + '&promo=' + encodeURIComponent(promo.value);
    fetch(q).then(function (r) { return r.json(); }).then(function (d) {
      if (!d.ok) return;
      quoteBox.classList.remove('d-none');
      var nights = s.boarding ? ' x ' + d.nights + ' night' + (d.nights === 1 ? '' : 's') : '';
      document.getElementById('q-sub').textContent = cur + fmt(d.subtotal) + nights;
      document.getElementById('q-disc').textContent = '-' + cur + fmt(d.discount);
      document.getElementById('q-total').textContent = cur + fmt(d.total);
      document.getElementById('q-disc-row').classList.toggle('d-none', Number(d.discount) === 0);
      promoMsg.textContent = promo.value ? d.message : '';
      promoMsg.className = 'small mt-1 ' + (d.promo_ok ? 'text-success' : 'text-danger');
    });
  }

  [branch, service, date].forEach(function (el) { el.addEventListener('change', function () { loadSlots(); loadQuote(); }); });
  end.addEventListener('change', loadQuote);
  promo.addEventListener('input', function () { clearTimeout(promo._t); promo._t = setTimeout(loadQuote, 350); });
  loadSlots(); loadQuote();
})();
