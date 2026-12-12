/* TARDIGEN - FICHE GÈNE (copier la séquence, télécharger le FASTA, lancer un BLAST) */

// Key read by sequence_analysis.js to fill the BLAST query
const BLAST_QUERY_KEY = "tardigen-blast-query";

// FASTA text: ">header" then lines of 60 letters
function formatFasta(header, sequence, width = 60) {
    const lines = [">" + header];

    for (let start = 0; start < sequence.length; start += width) {
        lines.push(sequence.slice(start, start + width));
    }

    return lines.join("\n") + "\n";
}

// Data written by the view with json_script (readJsonScript only returns arrays)
function readSequenceData(id) {
    const element = document.getElementById(id);

    if (!element) {
        return null;
    }

    try {
        const data = JSON.parse(element.textContent);
        return data && typeof data.sequence === "string" ? data : null;
    } catch (error) {
        console.error("Erreur de lecture de la séquence du gène");
        return null;
    }
}

// Fallback for browsers without the Clipboard API (or outside HTTPS / localhost)
function copyWithTextarea(text) {
    const textarea = document.createElement("textarea");

    textarea.value = text;
    textarea.setAttribute("readonly", "");
    textarea.style.position = "fixed";
    textarea.style.opacity = "0";

    document.body.appendChild(textarea);
    textarea.select();

    let copied = false;
    try {
        copied = document.execCommand("copy");
    } catch (error) {
        copied = false;
    }

    textarea.remove();
    return copied;
}

function copyText(text) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
        return navigator.clipboard.writeText(text).catch(function () {
            if (!copyWithTextarea(text)) {
                throw new Error("copy failed");
            }
        });
    }

    return copyWithTextarea(text) ? Promise.resolve() : Promise.reject(new Error("copy failed"));
}


// One block of buttons per sequence (protein and/or DNA)
function setupSequenceActions(actions) {

    const data = readSequenceData(actions.dataset.sequenceSource);

    if (!data) {
        return;
    }

    const message = actions.querySelector(".sequence-message");
    let hideTimer = null;

    function flash(text, isError) {
        clearTimeout(hideTimer);
        showMessage(message, text, isError);

        // Success messages disappear after 2 s, errors stay
        if (!isError) {
            hideTimer = setTimeout(function () {
                hideMessage(message);
            }, 2000);
        }
    }

    actions.hidden = false;

    actions.addEventListener("click", function (event) {
        const button = event.target.closest("[data-sequence-action]");

        if (!button) {
            return;
        }

        if (button.dataset.sequenceAction === "copy") {
            copyText(data.sequence).then(
                function () {
                    flash("Copiée !", false);
                },
                function () {
                    flash("Impossible de copier la séquence : sélectionnez-la et copiez-la à la main.", true);
                }
            );
        }

        if (button.dataset.sequenceAction === "download") {
            downloadFile(formatFasta(data.header, data.sequence), data.filename, "text/plain");
        }

        // The link then opens the analysis page normally
        if (button.dataset.sequenceAction === "blast") {
            try {
                sessionStorage.setItem(BLAST_QUERY_KEY, formatFasta(data.header, data.sequence));
            } catch (error) {
                console.error("Impossible de transmettre la séquence à la page Analyse");
            }
        }
    });
}


document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll(".sequence-actions[data-sequence-source]").forEach(setupSequenceActions);
});
