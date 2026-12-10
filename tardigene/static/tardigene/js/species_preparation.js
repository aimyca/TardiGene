/* TARDIGEN - FICHE ESPÈCE : AVANCEMENT DE LA PRÉPARATION DU GÉNOME */

// While the genome is being prepared, the status is read every 2 seconds;
// the page reloads once it is finished, to show the genes of interest.

document.addEventListener("DOMContentLoaded", function () {

    const box = document.getElementById("preparation-progress");

    if (!box) {
        return;
    }

    const text = document.getElementById("preparation-text");
    const bar = box.querySelector(".progress");
    const fill = box.querySelector(".progress-bar");
    const detail = box.querySelector(".progress-detail");

    const REFRESH_DELAY = 2000;

    function show(status) {
        text.textContent = "⏳ " + status.text;
        detail.textContent = status.detail || "";

        if (status.percent === null || status.percent === undefined) {
            bar.classList.add("indeterminate");
            bar.removeAttribute("aria-valuenow");
            fill.style.width = "";
        } else {
            bar.classList.remove("indeterminate");
            bar.setAttribute("aria-valuenow", status.percent);
            fill.style.width = status.percent + "%";
        }
    }

    async function refresh() {
        try {
            const response = await fetch(box.dataset.statusUrl, { cache: "no-store" });
            const status = await response.json();

            if (status.state !== "running") {
                window.location.reload();
                return;
            }

            show(status);
        } catch (error) {
            // Network hiccup: try again at the next refresh
        }

        setTimeout(refresh, REFRESH_DELAY);
    }

    setTimeout(refresh, REFRESH_DELAY);

});
