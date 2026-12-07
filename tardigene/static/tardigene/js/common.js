/* TARDIGEN - FONCTIONS COMMUNES (chargé sur toutes les pages) */

    function downloadFile(content, filename, mimeType) {
        const blob = new Blob([content], {
            type: mimeType
        });

        const url = URL.createObjectURL(blob);
        const link = document.createElement("a");

        link.href = url;
        link.download = filename;

        document.body.appendChild(link);
        link.click();
        link.remove();

        URL.revokeObjectURL(url);
    }

    function escapeHtml(value) {
        return String(value ?? "")
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;")
            .replace(/'/g, "&#039;");
    }

    function readJsonScript(id) {
        const element = document.getElementById(id);

        if (!element) {
            return [];
        }

        try {
            const data = JSON.parse(element.textContent);
            return Array.isArray(data) ? data : [];
        } catch (error) {
            console.error("Erreur de lecture des données :", id);
            return [];
        }
    }

    function showMessage(element, text, isError = false) {
        if (!element) {
            return;
        }

        element.textContent = text;
        element.hidden = false;

        element.classList.remove("error", "success");
        element.classList.add(isError ? "error" : "success");
    }

    function hideMessage(element) {
        if (!element) {
            return;
        }

        element.textContent = "";
        element.hidden = true;
        element.classList.remove("error", "success");
    }

    // Numbers written the same way on every page: thousands separated by a
    // non-breaking space (342 180, never cut at the end of a line), decimal
    // point kept as in the rest of the site (45.5).
    function formatNumber(value) {
        if (value === null || value === undefined || value === "") {
            return "—";
        }

        const number = Number(value);

        if (typeof value === "boolean" || !Number.isFinite(number)) {
            return String(value);
        }

        const parts = String(number).split(".");
        parts[0] = parts[0].replace(/\B(?=(\d{3})+(?!\d))/g, " ");

        return parts.join(".");
    }
