/* TARDIGEN - ANALYSE DE SEQUENCES : BLASTN ET MAFFT */

document.addEventListener("DOMContentLoaded", function () {


    function initSequenceAnalysis() {
        const blastPanel = document.getElementById("blast-panel");
        const mafftPanel = document.getElementById("mafft-panel");
        const blastForm = document.getElementById("blast-form");
        const mafftForm = document.getElementById("mafft-form");

        if (!blastPanel && !mafftPanel && !blastForm && !mafftForm) {
            return;
        }

        const tabButtons = document.querySelectorAll("[data-analysis-tab]");

        function switchAnalysis(tabName) {
            const showBlast = tabName === "blast";

            if (blastPanel) {
                blastPanel.hidden = !showBlast;
            }

            if (mafftPanel) {
                mafftPanel.hidden = showBlast;
            }

            tabButtons.forEach(button => {
                const isActive = button.dataset.analysisTab === tabName;

                button.classList.toggle("active", isActive);
                button.setAttribute("aria-selected", String(isActive));
            });
        }

        tabButtons.forEach(button => {
            button.addEventListener("click", function () {
                switchAnalysis(button.dataset.analysisTab);
            });
        });

        function isValidFasta(text) {
            const lines = text
                .trim()
                .split(/\r?\n/)
                .map(line => line.trim())
                .filter(Boolean);

            if (!lines.length || !lines[0].startsWith(">")) {
                return false;
            }

            let sequenceAfterHeader = false;

            for (const line of lines) {
                if (line.startsWith(">")) {
                    if (line.length === 1) {
                        return false;
                    }

                    if (line !== lines[0] && !sequenceAfterHeader) {
                        return false;
                    }

                    sequenceAfterHeader = false;

                } else {
                    if (/\s/.test(line)) {
                        return false;
                    }

                    sequenceAfterHeader = true;
                }
            }

            return sequenceAfterHeader;
        }

        function countFastaSequences(text) {
            return text
                .split(/\r?\n/)
                .filter(line => line.trim().startsWith(">"))
                .length;
        }

        function initializeAnalysisForm(form, sequenceId, toolName) {
            if (!form) {
                return;
            }

            const sequenceInput = document.getElementById(sequenceId);
            const fileInput = form.querySelector('input[type="file"]');
            const message = form.querySelector(".message");

            form.addEventListener("submit", function (event) {
                const sequence = sequenceInput ? sequenceInput.value.trim() : "";
                const hasFile = fileInput && fileInput.files.length > 0;

                function refuse(text) {
                    event.preventDefault();
                    showMessage(message, text, true);
                }

                if (!sequence && !hasFile) {
                    return refuse("Collez une séquence FASTA ou choisissez un fichier.");
                }

                // La séquence collée est vérifiée ; un fichier est vérifié par le serveur
                if (!hasFile && !isValidFasta(sequence)) {
                    return refuse("Le format FASTA est invalide.");
                }

                if (toolName === "BLASTn") {
                    if (!hasFile && countFastaSequences(sequence) !== 1) {
                        return refuse("BLASTn accepte une seule séquence requête.");
                    }

                    const checked = form.querySelectorAll(
                        'input[name="databases"]:checked'
                    );

                    if (!checked.length) {
                        return refuse("Sélectionnez au moins un génome de référence.");
                    }
                }

                if (toolName === "MAFFT" && !hasFile && countFastaSequences(sequence) < 2) {
                    return refuse("Veuillez fournir au moins deux séquences FASTA.");
                }

                showMessage(
                    message,
                    toolName + " en cours d'exécution… cela peut prendre quelques instants.",
                    false
                );

                const submitButton = form.querySelector('button[type="submit"]');

                if (submitButton) {
                    setTimeout(() => { submitButton.disabled = true; }, 0);
                }
            });
        }

        initializeAnalysisForm(blastForm, "blast-sequence", "BLASTn");
        initializeAnalysisForm(mafftForm, "mafft-sequences", "MAFFT");

        // Téléchargement de l'alignement MAFFT
        const downloadAlignment = document.getElementById("download-alignment");
        const alignmentFasta = document.getElementById("alignment-fasta");

        if (downloadAlignment && alignmentFasta) {
            downloadAlignment.addEventListener("click", function () {
                downloadFile(
                    alignmentFasta.textContent,
                    "tardigen_alignement_mafft.fasta",
                    "text/plain;charset=utf-8"
                );
            });
        }

        // Après un envoi, Django indique quel onglet réafficher
        const tabs = document.querySelector("[data-initial-tab]");

        switchAnalysis(
            tabs && tabs.dataset.initialTab === "mafft" ? "mafft" : "blast"
        );

        // Sequence sent by a gene page ("Lancer un BLAST avec cette séquence"):
        // read once, then removed so it does not come back on the next visit
        const blastSequence = document.getElementById("blast-sequence");
        let pendingQuery = null;

        try {
            pendingQuery = sessionStorage.getItem("tardigen-blast-query");
            sessionStorage.removeItem("tardigen-blast-query");
        } catch (error) {
            pendingQuery = null;
        }

        if (pendingQuery && blastSequence && !blastSequence.value.trim()) {
            blastSequence.value = pendingQuery;
            switchAnalysis("blast");
            blastSequence.focus();
        }
    }


    initSequenceAnalysis();

});
