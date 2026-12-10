(function () {
    const SEARCHES = [
        {
            match: /assembl/i,
            text: "Recherche des assemblages publics dans NCBI et Ensembl Metazoa…",
            anchor: () => legend("Assemblage public"),
        },
        {
            match: /taxonom/i,
            text: "Recherche de la taxonomie dans GBIF…",
            anchor: () => legend("Taxonomie"),
        },
        {
            match: /description|wikipedia/i,
            text: "Recherche d'une description sur Wikipédia…",
            anchor: () => document.getElementById("new-species-description"),
        },
    ];

    function legend(text) {
        return [...document.querySelectorAll("fieldset legend")]
            .find((element) => element.textContent.includes(text)) || null;
    }

    const style = document.createElement("style");
    style.textContent = `
        .search-loading { display: flex; align-items: center; gap: 8px; margin: 8px 0; font-size: .9em; color: #6b46c1; }
        .search-loading[hidden] { display: none; }
        .search-loading::before { content: ""; width: 14px; height: 14px; border: 2px solid #d6ccf5;
            border-top-color: #6b46c1; border-radius: 50%; animation: search-spin .8s linear infinite; }
        @keyframes search-spin { to { transform: rotate(360deg); } }`;
    document.head.appendChild(style);

    function loaderFor(search) {
        if (search.element && document.body.contains(search.element)) {
            return search.element;
        }
        const anchor = search.anchor();
        if (!anchor) {
            return null;
        }
        search.element = document.createElement("div");
        search.element.className = "search-loading";
        search.element.setAttribute("role", "status");
        search.element.hidden = true;
        search.element.textContent = search.text;
        anchor.after(search.element);
        return search.element;
    }

    const originalFetch = window.fetch.bind(window);

    window.fetch = function (input, init) {
        const url = typeof input === "string" ? input : (input && input.url) || "";
        const search = SEARCHES.find((item) => item.match.test(url));
        if (!search) {
            return originalFetch(input, init);
        }
        search.pending = (search.pending || 0) + 1;
        const loader = loaderFor(search);
        if (loader) {
            loader.hidden = false;
        }
        return originalFetch(input, init).finally(() => {
            search.pending -= 1;
            if (loader && search.pending <= 0) {
                loader.hidden = true;
            }
        });
    };
})();
