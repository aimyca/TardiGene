/* TARDIGEN - GENES D'INTERET (liste des genes) */

document.addEventListener("DOMContentLoaded", function () {

    const section = document.querySelector(".goi-card");

    if (!section) {
        return;
    }

    // Without JavaScript the "Lire la suite" summary stays visible when open
    section.classList.add("goi-js");


    /* ----------------------------------------------------------
       RÔLE UNIPROT : « Réduire ↑ » en bas du texte déplié
       ---------------------------------------------------------- */

    section.addEventListener("click", function (event) {
        const closeButton = event.target.closest(".goi-more-close");

        if (!closeButton) {
            return;
        }

        const details = closeButton.closest("details");

        if (!details) {
            return;
        }

        details.open = false;

        const summary = details.querySelector("summary");

        if (summary) {
            summary.focus();
        }
    });


    /* ----------------------------------------------------------
       ONGLETS PAR CATÉGORIE DE STRESS (filtrage sans rechargement)
       ---------------------------------------------------------- */

    const tabs = section.querySelector(".goi-tabs");
    const rows = Array.from(section.querySelectorAll("tbody tr[data-category]"));

    if (!tabs || !rows.length) {
        return;
    }

    const buttons = Array.from(tabs.querySelectorAll("button[data-category]"));

    // "" = Tous
    function showCategory(category) {
        buttons.forEach(button => {
            const active = button.dataset.category === category;

            button.classList.toggle("active", active);
            button.setAttribute("aria-pressed", active ? "true" : "false");
        });

        rows.forEach(row => {
            row.hidden = category !== "" && row.dataset.category !== category;
        });
    }

    tabs.addEventListener("click", function (event) {
        const button = event.target.closest("button[data-category]");

        if (button) {
            showCategory(button.dataset.category);
        }
    });

    tabs.hidden = false;
    showCategory("");

});
