'use strict';
for (const form of document.querySelectorAll('.export-form')) {
 const select=form.querySelector('.period-select'), fields=form.querySelector('.date-fields');
 const start=form.querySelector('input[name=start_date]'), end=form.querySelector('input[name=end_date]');
 function sync(){const custom=select.value==='range';fields.hidden=!custom;start.required=custom;end.required=custom;end.min=start.value||'';start.max=end.value||'';}
 select.addEventListener('change',sync);start.addEventListener('input',sync);end.addEventListener('input',sync);sync();
}
