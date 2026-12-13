// Vet checkup form: live preview of the auto-generated recommendation.
(function () {
  var form = document.getElementById('checkup-form');
  if (!form) return;
  var box = document.getElementById('live-rec');
  function run() {
    var tags = Array.from(form.querySelectorAll('input[name="tags"]:checked')).map(function (i) { return i.value; }).join(',');
    var w = form.querySelector('[name="weight_kg"]').value;
    fetch('/api/recommend/?pet=' + form.dataset.pet + '&tags=' + encodeURIComponent(tags) + '&weight=' + encodeURIComponent(w))
      .then(function (r) { return r.json(); }).then(function (d) {
        var ul = d.reasons.map(function (x) { var li = document.createElement('li'); li.textContent = x; return li.outerHTML; }).join('');
        box.innerHTML = '<strong>Suggested next checkup: ' + d.next_date_label + '</strong><div class="mt-1">Diet: ' + d.diet + '</div><ul>' + ul + '</ul><div class="small muted mt-2">You can adjust both on the next screen before confirming.</div>';
      });
  }
  form.addEventListener('change', run); run();
})();
