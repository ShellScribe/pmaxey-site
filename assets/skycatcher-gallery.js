(() => {
  "use strict";
  const gallery = document.querySelector(".recent-captures");
  const dialog = document.querySelector(".full-view");
  if (!gallery || !dialog || typeof dialog.showModal !== "function") return;
  const image = dialog.querySelector("img");
  const label = dialog.querySelector("p");
  const close = dialog.querySelector("button");
  let opener;
  gallery.addEventListener("click", (event) => {
    const link = event.target.closest(".capture-link");
    if (!link || event.defaultPrevented || event.button !== 0 ||
        event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    opener = link;
    image.src = link.href;
    image.alt = link.getAttribute("aria-label").replace(/^Open /, "");
    label.textContent = image.alt;
    dialog.showModal();
    close.focus();
  });
  dialog.addEventListener("close", () => opener?.focus());
})();
