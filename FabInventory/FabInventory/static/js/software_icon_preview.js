(function () {
  'use strict';

  var currentTrigger = null;

  function dialogElement() {
    return document.getElementById('softwareIconDialog');
  }

  function previewTriggers() {
    return Array.prototype.filter.call(
      document.querySelectorAll('[data-icon-preview]'),
      function (trigger) {
        return trigger.offsetParent !== null;
      }
    );
  }

  function showTrigger(trigger) {
    var dialog = dialogElement();
    var source = trigger.getAttribute('data-icon-src') || '';
    if (!dialog || !source) return false;

    var image = dialog.querySelector('.software-icon-large');
    var title = dialog.querySelector('.software-icon-dialog-title');
    var name = trigger.getAttribute('data-icon-name') || 'Logiciel';
    image.src = source;
    image.alt = 'Icône de ' + name;
    if (title) title.textContent = name;
    currentTrigger = trigger;
    return true;
  }

  function openPreview(trigger) {
    var dialog = dialogElement();
    if (!dialog || !showTrigger(trigger)) return;
    if (typeof dialog.showModal !== 'function') return;
    if (!dialog.open) dialog.showModal();
  }

  function movePreview(step) {
    var dialog = dialogElement();
    if (!dialog || !dialog.open) return;
    var triggers = previewTriggers();
    if (!triggers.length) return;
    var index = triggers.indexOf(currentTrigger);
    var next = index < 0 ? 0 : (index + step + triggers.length) % triggers.length;
    showTrigger(triggers[next]);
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
    var dialog = dialogElement();
    if (!dialog || !dialog.open) return;
    if (event.key === 'Escape') {
      dialog.close();
      return;
    }
    if (event.key === 'ArrowRight') {
      event.preventDefault();
      movePreview(1);
    } else if (event.key === 'ArrowLeft') {
      event.preventDefault();
      movePreview(-1);
    }
  });

  var dialog = dialogElement();
  if (dialog) {
    dialog.addEventListener('click', function (event) {
      if (event.target === dialog) dialog.close();
    });
  }
})();
