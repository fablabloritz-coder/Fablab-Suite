(function () {
    'use strict';

    document.querySelectorAll('[data-tool-form]').forEach(function (form) {
        var preview = document.getElementById(form.getAttribute('data-preview'));
        if (!preview) {
            return;
        }
        var urlInput = form.querySelector('[data-bg-url]');
        var library = form.querySelector('[data-bg-library]');
        var fileInput = form.querySelector('[data-bg-file]');
        var filePreview = null;

        function setPhoto(url) {
            preview.classList.toggle('lz-tool--no-photo', !url);
            preview.style.setProperty('--tool-bg', url
                ? 'url("' + url.replace(/"/g, '%22') + '")'
                : 'none');
        }

        function clearFile() {
            if (filePreview) {
                URL.revokeObjectURL(filePreview);
                filePreview = null;
            }
            if (fileInput) {
                fileInput.value = '';
            }
        }

        if (urlInput) {
            urlInput.addEventListener('input', function () {
                clearFile();
                if (library) {
                    library.value = '';
                }
                setPhoto(urlInput.value.trim());
            });
        }

        if (library) {
            library.addEventListener('change', function () {
                if (!library.value) {
                    return;
                }
                clearFile();
                if (urlInput) {
                    urlInput.value = library.value;
                }
                setPhoto(library.value);
            });
        }

        if (fileInput) {
            fileInput.addEventListener('change', function () {
                var file = fileInput.files[0];
                if (!file) {
                    return;
                }
                if (filePreview) {
                    URL.revokeObjectURL(filePreview);
                }
                filePreview = URL.createObjectURL(file);
                setPhoto(filePreview);
            });
        }

        var ranges = [
            ['[data-bg-blur]', '[data-out-blur]', '--tool-blur', ' px'],
            ['[data-bg-vignette]', '[data-out-vignette]', '--tool-vignette', ' %'],
            ['[data-bg-veil]', '[data-out-veil]', '--tool-veil', ' %']
        ];
        ranges.forEach(function (item) {
            var input = form.querySelector(item[0]);
            var output = form.querySelector(item[1]);
            if (!input) {
                return;
            }
            input.addEventListener('input', function () {
                preview.style.setProperty(item[2], input.value + item[3]);
                if (output) {
                    output.textContent = input.value + item[3];
                }
            });
        });

        var color = form.querySelector('[data-bg-color]');
        if (color) {
            color.addEventListener('input', function () {
                preview.style.setProperty('--tool-base', color.value);
            });
        }
    });
})();
