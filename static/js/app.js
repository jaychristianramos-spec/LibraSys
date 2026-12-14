// Sidebar toggle for small screens
document.addEventListener("DOMContentLoaded", function () {
  var toggle = document.getElementById("sidebarToggle");
  var backdrop = document.getElementById("sidebarBackdrop");
  if (toggle) toggle.addEventListener("click", function () { document.body.classList.toggle("sidebar-open"); });
  if (backdrop) backdrop.addEventListener("click", function () { document.body.classList.remove("sidebar-open"); });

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
