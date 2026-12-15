document.addEventListener("DOMContentLoaded", function () {
  document.querySelectorAll("form.confirm-order").forEach(function (form) {
    form.addEventListener("submit", function (event) {
      if (!window.confirm("Place this order?")) {
        event.preventDefault();
      }
    });
  });
});
