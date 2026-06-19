(function () {
  function normalize(text) {
    return text
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .toLowerCase()
      .trim();
  }

  async function getIndex() {
    const base = document.querySelector("base")?.getAttribute("href") || "/";
    const indexUrl = new URL("assets/search-index.json", window.location.origin + base);
    const response = await fetch(indexUrl.toString());
    if (!response.ok) {
      throw new Error("Cannot load search index");
    }
    return response.json();
  }

  function bestMatch(entries, keyword) {
    const q = normalize(keyword);
    if (!q) return null;

    const exact = entries.find((entry) => normalize(entry.title) === q);
    if (exact) return exact;

    const starts = entries.find((entry) => normalize(entry.title).startsWith(q));
    if (starts) return starts;

    return entries.find((entry) => normalize(entry.body).includes(q));
  }

  document.addEventListener("DOMContentLoaded", async function () {
    const body = document.body;
    if (!body.classList.contains("home-search-page")) {
      return;
    }

    const form = document.getElementById("home-search-form");
    const input = document.getElementById("home-search-input");
    if (!form || !input) return;

    let entries = [];
    try {
      entries = await getIndex();
    } catch (error) {
      console.error(error);
    }

    form.addEventListener("submit", function (event) {
      event.preventDefault();
      const keyword = input.value || "";
      const target = bestMatch(entries, keyword);

      if (target && target.url) {
        const base = document.querySelector("base")?.getAttribute("href") || "/";
        const targetUrl = new URL(target.url.replace(/^\//, ""), window.location.origin + base);
        window.location.href = targetUrl.toString();
        return;
      }

      const base = document.querySelector("base")?.getAttribute("href") || "/";
      const fallback = new URL("entries/", window.location.origin + base);
      window.location.href = fallback.toString();
    });
  });
})();