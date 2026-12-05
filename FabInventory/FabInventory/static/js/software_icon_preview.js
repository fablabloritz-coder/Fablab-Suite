(function () {
  'use strict';

  function dialogElement() {
    return document.getElementById('softwareIconDialog');
  }

  function openPreview(trigger) {
    var dialog = dialogElement();
    var source = trigger.getAttribute('data-icon-src') || '';
    if (!dialog || !source || typeof dialog.showModal !== 'function') return;

    var image = dialog.querySelector('.software-icon-large');
    var title = dialog.querySelector('.software-icon-dialog-title');
    var name = trigger.getAttribute('data-icon-name') || 'Logiciel';
    image.src = source;
    image.alt = 'Icône de ' + name;
    if (title) title.textContent = name;
    dialog.showModal();
  }

  document.addEventListener('click', function (event) {
    var trigger = event.target.closest('[data-icon-preview]');
    if (trigger) {
      event.preventDefault();
      openPreview(trigger);
      return;
    }
    if (event.target.closest('[data-icon-close]')) {
      var dialog = dialogElement();
      if (dialog && dialog.open) dialog.close();
    }
  });

  document.addEventListener('keydown', function (event) {
    if (event.key !== 'Escape') return;
    var dialog = dialogElement();
    if (dialog && dialog.open) dialog.close();
  });

  var dialog = dialogElement();
  if (dialog) {
    dialog.addEventListener('click', function (event) {
      if (event.target === dialog) dialog.close();
    });
  }
})();
