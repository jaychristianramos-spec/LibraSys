// Sidebar behaviour: mobile slide-in, desktop collapse (remembered between visits)
document.addEventListener("DOMContentLoaded", function () {
  var toggle = document.getElementById("sidebarToggle");
  var backdrop = document.getElementById("sidebarBackdrop");
  var collapse = document.getElementById("sidebarCollapse");

  try {
    if (localStorage.getItem("librasys.sidebar") === "collapsed") document.body.classList.add("sidebar-collapsed");
  } catch (e) { /* storage may be unavailable; the sidebar simply stays expanded */ }

  if (toggle) toggle.addEventListener("click", function () { document.body.classList.toggle("sidebar-open"); });
  if (backdrop) backdrop.addEventListener("click", function () { document.body.classList.remove("sidebar-open"); });
  if (collapse) collapse.addEventListener("click", function () {
    var collapsed = document.body.classList.toggle("sidebar-collapsed");
    try { localStorage.setItem("librasys.sidebar", collapsed ? "collapsed" : "expanded"); } catch (e) { /* ignore */ }
  });

  // Confirmation modals (delete book, process return): fill in the form action and the item name
  document.querySelectorAll(".js-action-modal").forEach(function (modal) {
    modal.addEventListener("show.bs.modal", function (event) {
      var trigger = event.relatedTarget;
      if (!trigger) return;
      var form = modal.querySelector("form");
      if (form) form.action = trigger.getAttribute("data-action-url");
      var label = modal.querySelector("[data-modal-name]");
      if (label) label.textContent = trigger.getAttribute("data-name");
    });
  });
});
