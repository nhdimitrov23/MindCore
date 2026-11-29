// Turns the pages of the decorative homepage zine.
document.querySelectorAll("[data-zine]").forEach((zine) => {
  const button = zine.querySelector("[data-zine-turn]");
  const text = zine.querySelector("[data-zine-text]");
  const count = zine.querySelector("[data-zine-count]");
  const pages = Array.from(
    zine.querySelector("[data-zine-pages]").content.querySelectorAll("p"),
    (page) => page.textContent,
  );
  let current = 0;

  button.addEventListener("click", () => {
    current = (current + 1) % pages.length;
    text.textContent = pages[current];
    count.textContent = `стр. ${current + 1} / ${pages.length}`;
    zine.classList.add("is-open");
  });
  button.hidden = false;
});
