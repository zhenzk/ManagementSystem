/* CSRF 令牌自动注入：读取 <meta name="csrf-token">，给页面中所有
 * method=post 的表单追加 csrf_token 隐藏字段，避免逐模板手工修改。
 * 对动态插入的表单同样生效（提交时再兜底注入一次）。 */
(function () {
  function token() {
    var m = document.querySelector('meta[name="csrf-token"]');
    return m ? m.content : '';
  }
  function inject(form) {
    if (!form || (form.getAttribute('method') || '').toLowerCase() !== 'post') return;
    if (form.querySelector('input[name="csrf_token"]')) return;
    var i = document.createElement('input');
    i.type = 'hidden';
    i.name = 'csrf_token';
    i.value = token();
    form.appendChild(i);
  }
  function injectAll() {
    document.querySelectorAll('form').forEach(inject);
  }
  document.addEventListener('DOMContentLoaded', injectAll);
  // 兜底：任何表单提交前确保带令牌（覆盖动态创建的表单）
  document.addEventListener('submit', function (e) {
    inject(e.target);
  }, true);
})();
