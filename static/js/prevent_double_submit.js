(function () {
    document.addEventListener('submit', function (event) {
        var form = event.target;
        if (!(form instanceof HTMLFormElement)) return;
        if ((form.method || '').toLowerCase() === 'get' || form.target === '_blank') return;
        if (form.dataset.submitted === 'true') {
            event.preventDefault();
            return;
        }
        form.dataset.submitted = 'true';
        // Defer disabling buttons until after the browser serializes the clicked
        // submit button's name/value (e.g. Django Admin _save, _addanother, _continue).
        var buttons = form.querySelectorAll('input[type=submit], button[type=submit]');
        window.setTimeout(function () {
            buttons.forEach(function (btn) {
                btn.disabled = true;
                btn.style.opacity = '0.6';
                btn.style.cursor = 'wait';
            });
        }, 0);
    }, true);

    window.addEventListener('pageshow', function (event) {
        if (!event.persisted) return;
        document.querySelectorAll('form[data-submitted="true"]').forEach(function (form) {
            form.dataset.submitted = '';
            form.querySelectorAll('input[type=submit], button[type=submit]').forEach(function (btn) {
                btn.disabled = false;
                btn.style.opacity = '';
                btn.style.cursor = '';
            });
        });
    });
})();
