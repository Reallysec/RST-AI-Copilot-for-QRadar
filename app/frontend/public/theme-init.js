// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
// No-flash dark mode: apply the .dark class before first paint. A file, not an
// inline script, so the Content-Security-Policy can stay at script-src 'self'.
(function () {
  try {
    var m = localStorage.getItem('rst-theme') || 'system';
    var dark =
      m === 'dark' ||
      (m === 'system' && window.matchMedia('(prefers-color-scheme: dark)').matches);
    if (dark) document.documentElement.classList.add('dark');
  } catch (e) {}
})();
