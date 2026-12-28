// StoryWorks cookie notice (Task 7) (information only; shown once, 1.5 s after the page loads, so it doesn't slow the first paint)
(function () {
  var KEY = "sw_cookie_notice";
  try { if (localStorage.getItem(KEY)) return; } catch (e) { return; }
  function show() {
    if (document.getElementById("swCookie")) return;
    var bar = document.createElement("div");
    bar.id = "swCookie";
    bar.setAttribute("role", "region");
    bar.setAttribute("aria-label", "Cookie notice");
    bar.style.cssText = "position:fixed;left:16px;right:16px;bottom:16px;z-index:99998;max-width:560px;margin:0 auto;" +
      "background:#111827;color:#f9fafb;border-radius:12px;padding:14px 16px;display:flex;gap:14px;align-items:center;" +
      "font:14px/1.5 -apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Arial,sans-serif;box-shadow:0 8px 24px rgba(0,0,0,.25)";
    bar.innerHTML = '<span style="flex:1">We use cookies for analytics and to measure our ads. ' +
      '<a href="privacy.html" style="color:#fde68a;text-decoration:underline">Privacy Policy</a></span>' +
      '<button type="button" style="flex:none;background:#fef8de;color:#111827;border:0;border-radius:999px;padding:8px 18px;font-weight:600;cursor:pointer">OK</button>';
    bar.querySelector("button").addEventListener("click", function () {
      try { localStorage.setItem(KEY, "1"); } catch (e) {}
      bar.remove();
    });
    document.body.appendChild(bar);
  }
  function later() { setTimeout(show, 1500); }
  if (document.readyState === "complete") later(); else window.addEventListener("load", later);
})();
