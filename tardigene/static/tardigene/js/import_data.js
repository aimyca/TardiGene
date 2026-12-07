/* TARDIGEN - IMPORTATION DES DONNEES */

document.addEventListener("DOMContentLoaded", function () {

    function initImportData() {
        const form = document.getElementById("import-form");

        if (!form) {
            return;
        }

        const dataType = document.getElementById("data-type");

        const fileInput = document.getElementById(
            "biological-file"
        );

        const fileName = document.getElementById(
            "selected-file-name"
        );

        const dropzone = fileInput
            ? fileInput.closest(".dropzone")
            : null;

        const acceptedFormatsText = document.getElementById(
            "accepted-formats-text"
        );

        const message = document.getElementById(
            "import-message"
        );

        const speciesModeRadios = document.querySelectorAll(
            'input[name="species_mode"]'
        );

        const existingSpeciesSection = document.getElementById(
            "existing-species-section"
        );

        const newSpeciesSection = document.getElementById(
            "new-species-section"
        );

        const existingSpecies = document.getElementById(
            "species-name"
        );

        const newSpeciesName = document.getElementById(
            "new-species-name"
        );

        const speciesCheckMessage = document.getElementById(
            "species-check-message"
        );

        const accessionInput = document.getElementById(
            "assembly-accession"
        );

        const ncbiMessage = document.getElementById(
            "ncbi-accession-message"
        );

        if (
            !dataType ||
            !fileInput ||
            !existingSpecies ||
            !newSpeciesName
        ) {
            return;
        }

        const allowedExtensions = {
            protein: [".faa", ".fa", ".fasta"],
            genome: [".fna", ".fa", ".fasta"],
            annotation: [".gff3", ".gff", ".gtf"],
            csv: [".csv"]
        };

        let speciesCheckRequest = 0;
        let ncbiCheckRequest = 0;


        /* ----------------------------------------------------------
            MESSAGES DU FORMULAIRE
           ---------------------------------------------------------- */

        function showImportMessage(text, isError = false) {
            showMessage(message, text, isError);
        }

        function clearImportMessage() {
            hideMessage(message);
        }

        function showFieldMessage(element, text, isError = true) {
            if (!element) {
                return;
            }

            element.textContent = text;
            element.style.color = isError
                ? "#a42c32"
                : "#177457";

            element.hidden = false;
        }

        function clearFieldMessage(element) {
            if (!element) {
                return;
            }

            element.textContent = "";
            element.hidden = true;
        }


        /* ----------------------------------------------------------
            FORMATS ACCEPTÉS 
           ---------------------------------------------------------- */

        function updateAcceptedFormats() {
            const type = dataType.value;

            const extensions = allowedExtensions[type] || [];

            if (acceptedFormatsText) {
                acceptedFormatsText.textContent =
                    extensions.join(", ");
            }

            fileInput.accept = extensions.join(",");

            fileInput.value = "";

            if (fileName) {
                fileName.textContent =
                    "Aucun fichier sélectionné";
            }

            clearImportMessage();
        }

        /* Missing file: highlight the drop zone (the file input itself
           is hidden, so the browser cannot show its own warning) */
        function markMissingFile(missing) {
            if (dropzone) {
                dropzone.classList.toggle("is-invalid", missing);
            }

            if (missing) {
                fileInput.setAttribute("aria-invalid", "true");
            } else {
                fileInput.removeAttribute("aria-invalid");
            }
        }

        function updateSelectedFileName() {
            const file = fileInput.files[0];

            if (file) {
                markMissingFile(false);
            }

            if (fileName) {
                fileName.textContent = file
                    ? file.name
                    : "Aucun fichier sélectionné";
            }

            clearImportMessage();
        }

        function isAllowedFile(file) {
            if (!file) {
                return false;
            }

            const extensions =
                allowedExtensions[dataType.value] || [];

            const filename = file.name.toLowerCase();

            return extensions.some(extension =>
                filename.endsWith(extension)
            );
        }

        dataType.addEventListener(
            "change",
            updateAcceptedFormats
        );

        fileInput.addEventListener(
            "change",
            updateSelectedFileName
        );


        /* ----------------------------------------------------------
           ESPÈCE EXISTANTE OU NOUVELLE ESPÈCE
           ---------------------------------------------------------- */

        function getSpeciesMode() {
            const selected = document.querySelector(
                'input[name="species_mode"]:checked'
            );

            return selected
                ? selected.value
                : "existing";
        }

        function updateSpeciesMode() {
            const isNew = getSpeciesMode() === "new";

            if (existingSpeciesSection) {
                existingSpeciesSection.hidden = isNew;
            }

            if (newSpeciesSection) {
                newSpeciesSection.hidden = !isNew;
            }

            existingSpecies.disabled = isNew;
            existingSpecies.required = !isNew;

            if (newSpeciesSection) {
                const fields = newSpeciesSection.querySelectorAll(
                    "input, textarea, select"
                );

                fields.forEach(field => {
                    field.disabled = !isNew;
                });
            }

            newSpeciesName.required = isNew;


            speciesCheckRequest++;
            ncbiCheckRequest++;

            clearFieldMessage(speciesCheckMessage);
            clearFieldMessage(ncbiMessage);
            clearImportMessage();
        }

        /* Taxonomy: join the optional rank fields into one value,
           e.g. "Tardigrada · Eutardigrada · Parachela" */
        const taxonomyRanks = document.querySelectorAll(".taxonomy-rank");
        const taxonomyValue = document.getElementById("new-species-taxonomy");

        function updateTaxonomy() {
            if (!taxonomyValue) {
                return;
            }

            taxonomyValue.value = Array.from(taxonomyRanks)
                .map(field => field.value.trim())
                .filter(Boolean)
                .join(" · ");
        }

        taxonomyRanks.forEach(field => {
            field.addEventListener("input", updateTaxonomy);
        });


        speciesModeRadios.forEach(radio => {
            radio.addEventListener(
                "change",
                updateSpeciesMode
            );
        });


        /* ----------------------------------------------------------
           VÉRIFICATION DES ESPÈCES DANS DJANGO
           ---------------------------------------------------------- */

        async function checkSpeciesExists() {
            const name = newSpeciesName.value.trim();

            const currentRequest = ++speciesCheckRequest;

            clearFieldMessage(speciesCheckMessage);

            if (
                !name ||
                newSpeciesName.disabled ||
                getSpeciesMode() !== "new"
            ) {
                return null;
            }

            const endpoint = newSpeciesName.dataset.checkUrl;

            if (!endpoint) {
                showFieldMessage(
                    speciesCheckMessage,
                    "Impossible de vérifier cette espèce."
                );

                return null;
            }

            const url = new URL(
                endpoint,
                window.location.origin
            );

            url.searchParams.set("name", name);

            try {
                const response = await fetch(url, {
                    cache: "no-store"
                });

                if (!response.ok) {
                    throw new Error("Erreur serveur");
                }

                const data = await response.json();

                if (
                    currentRequest !== speciesCheckRequest ||
                    newSpeciesName.value.trim() !== name ||
                    getSpeciesMode() !== "new"
                ) {
                    return null;
                }

                if (data.exists === true) {
                    showFieldMessage(
                        speciesCheckMessage,
                        "Espèce invalide : veuillez renseigner " +
                        "une espèce qui n’existe pas encore " +
                        "dans TardiGen."
                    );

                    return true;
                }

                if (data.exists === false) {
                    clearFieldMessage(speciesCheckMessage);
                    return false;
                }

                throw new Error("Réponse invalide");

            } catch (error) {
                if (currentRequest !== speciesCheckRequest) {
                    return null;
                }

                showFieldMessage(
                    speciesCheckMessage,
                    "Impossible de vérifier cette espèce " +
                    "pour le moment."
                );

                return null;
            }
        }

        newSpeciesName.addEventListener(
            "input",
            function () {
                speciesCheckRequest++;
                clearFieldMessage(speciesCheckMessage);
                clearImportMessage();
            }
        );

        newSpeciesName.addEventListener(
            "blur",
            checkSpeciesExists
        );


        /* ----------------------------------------------------------
           VÉRIFICATION DES ACCESSIONS NCBI
           ---------------------------------------------------------- */

        async function checkNcbiAccession() {
            if (!accessionInput) {
                return true;
            }

            const accession = accessionInput.value
                .trim()
                .toUpperCase();

            const currentRequest = ++ncbiCheckRequest;

            clearFieldMessage(ncbiMessage);

            if (
                !accession ||
                accessionInput.disabled ||
                getSpeciesMode() !== "new"
            ) {
                return true;
            }

            const endpoint = accessionInput.dataset.checkUrl;

            if (!endpoint) {
                showFieldMessage(
                    ncbiMessage,
                    "NCBI ne répond pas pour le moment : " +
                    "l'accession n'a pas pu être vérifiée, " +
                    "mais l'importation reste possible."
                );

                return null;
            }

            const url = new URL(
                endpoint,
                window.location.origin
            );

            url.searchParams.set(
                "accession",
                accession
            );

            try {
                const response = await fetch(url, {
                    cache: "no-store"
                });

                const data = await response.json();

                if (
                    currentRequest !== ncbiCheckRequest ||
                    accessionInput.value.trim().toUpperCase() !== accession ||
                    getSpeciesMode() !== "new"
                ) {
                    return null;
                }

                if (data.valid === false) {
                    showFieldMessage(
                        ncbiMessage,
                        data.message ||
                        "Numéro d'accession invalide."
                    );

                    return false;
                }

                if (!response.ok) {
                    throw new Error("Erreur NCBI");
                }

                if (data.valid === true) {
                    const details = [
                        data.scientific_name,
                        data.assembly_name
                    ].filter(Boolean);

                    const text = details.length
                        ? "Accession vérifiée dans NCBI : " +
                          details.join(" — ")
                        : "Accession vérifiée dans NCBI.";

                    showFieldMessage(
                        ncbiMessage,
                        text,
                        false
                    );

                    return true;
                }

                throw new Error("Réponse NCBI invalide");

            } catch (error) {
                if (currentRequest !== ncbiCheckRequest) {
                    return null;
                }

                showFieldMessage(
                    ncbiMessage,
                    "Impossible de vérifier cette accession " +
                    "pour le moment."
                );

                return null;
            }
        }

        if (accessionInput) {
            accessionInput.addEventListener(
                "input",
                function () {
                    ncbiCheckRequest++;
                    clearFieldMessage(ncbiMessage);
                    clearImportMessage();
                }
            );
            
            accessionInput.addEventListener(
                "blur",
                checkNcbiAccession
            );
            
        }


        /* ----------------------------------------------------------
           GÈNES ÉTUDIÉS (FACULTATIF)
           Rows use the Django formset names "studied_genes-<i>-<field>":
           indexes are renumbered after each removal and TOTAL_FORMS
           is kept equal to the number of rows.
           ---------------------------------------------------------- */

        const studiedGenesList = document.getElementById("studied-genes-list");
        const studiedGeneTemplate = document.getElementById("studied-gene-template");
        const addStudiedGeneButton = document.getElementById("add-studied-gene");
        const studiedGenesEmpty = document.getElementById("studied-genes-empty");
        const studiedGenesTotal = form.querySelector('input[name="studied_genes-TOTAL_FORMS"]');
        const studiedGenesMaxInput = form.querySelector('input[name="studied_genes-MAX_NUM_FORMS"]');
        const studiedGenesMax = studiedGenesMaxInput
            ? parseInt(studiedGenesMaxInput.value, 10) || 20
            : 20;

        // "studied_genes-3-" or "studied_genes-__prefix__-" inside a name, id or for
        const STUDIED_GENE_INDEX = /studied_genes-(\d+|__prefix__)-/;

        // DOI (optionally as a doi.org link or with "doi:") or PMID (optionally "PMID:")
        const DOI_PATTERN = /^(?:https?:\/\/(?:dx\.)?doi\.org\/|doi:\s*)?10\.\d{4,9}\/\S+$/i;
        const PMID_PATTERN = /^(?:PMID:?\s*)?\d{1,9}$/i;

        function studiedGeneRows() {
            return studiedGenesList
                ? Array.from(studiedGenesList.querySelectorAll(".studied-gene-row"))
                : [];
        }

        function renumberStudiedGenes() {
            const rows = studiedGeneRows();

            rows.forEach((row, index) => {
                row.querySelectorAll("[name], [id], label[for]").forEach(element => {
                    ["name", "id", "for"].forEach(attribute => {
                        const value = element.getAttribute(attribute);

                        if (value && STUDIED_GENE_INDEX.test(value)) {
                            element.setAttribute(
                                attribute,
                                value.replace(STUDIED_GENE_INDEX, "studied_genes-" + index + "-")
                            );
                        }
                    });
                });

                const removeButton = row.querySelector(".studied-gene-remove");

                if (removeButton) {
                    removeButton.setAttribute(
                        "aria-label",
                        "Retirer le gène n° " + (index + 1)
                    );
                }
            });

            if (studiedGenesTotal) {
                studiedGenesTotal.value = rows.length;
            }

            if (studiedGenesEmpty) {
                studiedGenesEmpty.hidden = rows.length > 0;
            }

            if (addStudiedGeneButton) {
                addStudiedGeneButton.disabled = rows.length >= studiedGenesMax;
                addStudiedGeneButton.title = rows.length >= studiedGenesMax
                    ? studiedGenesMax + " gènes au maximum."
                    : "";
            }
        }

        function addStudiedGene() {
            if (!studiedGenesList || !studiedGeneTemplate) {
                return;
            }

            if (studiedGeneRows().length >= studiedGenesMax) {
                return;
            }

            const fragment = studiedGeneTemplate.content.cloneNode(true);
            const row = fragment.querySelector(".studied-gene-row");

            studiedGenesList.appendChild(fragment);
            renumberStudiedGenes();
            clearImportMessage();

            const firstField = row.querySelector("input");

            if (firstField) {
                firstField.focus();
            }
        }

        function removeStudiedGene(row) {
            const rows = studiedGeneRows();
            const index = rows.indexOf(row);

            row.remove();
            renumberStudiedGenes();
            clearImportMessage();

            // Keep the keyboard focus nearby
            const remaining = studiedGeneRows();
            const next = remaining[Math.min(index, remaining.length - 1)];

            if (next) {
                next.querySelector("input").focus();
            } else if (addStudiedGeneButton) {
                addStudiedGeneButton.focus();
            }
        }

        function studiedGeneField(row, field) {
            return row.querySelector('input[name$="-' + field + '"]');
        }

        /* Returns null if the rows are valid, otherwise
           { message, field } for the first problem found.
           Empty rows are ignored. */
        function validateStudiedGenes() {
            const rows = studiedGeneRows();

            for (let index = 0; index < rows.length; index++) {
                const name = studiedGeneField(rows[index], "gene_name");
                const role = studiedGeneField(rows[index], "observed_role");
                const reference = studiedGeneField(rows[index], "reference");

                const values = [name, role, reference].map(field => field.value.trim());

                if (!values.some(Boolean)) {
                    continue;
                }

                const label = "Gène étudié n° " + (index + 1) + " : ";

                if (!values[0]) {
                    return { message: label + "indiquez le nom du gène.", field: name };
                }

                if (!values[1]) {
                    return { message: label + "indiquez le rôle observé.", field: role };
                }

                if (
                    values[2] &&
                    !DOI_PATTERN.test(values[2]) &&
                    !PMID_PATTERN.test(values[2])
                ) {
                    return {
                        message: label + "la référence doit être un DOI " +
                                 "(ex. 10.1038/ncomms12808) ou un PMID " +
                                 "(ex. 27649274).",
                        field: reference
                    };
                }
            }

            return null;
        }

        if (addStudiedGeneButton) {
            addStudiedGeneButton.addEventListener("click", addStudiedGene);
        }

        if (studiedGenesList) {
            studiedGenesList.addEventListener("click", function (event) {
                const button = event.target.closest(".studied-gene-remove");

                if (button) {
                    removeStudiedGene(button.closest(".studied-gene-row"));
                }
            });

            studiedGenesList.addEventListener("input", function (event) {
                event.target.removeAttribute("aria-invalid");
                clearImportMessage();
            });
        }


        /* ----------------------------------------------------------
           VALIDATION DU FORMULAIRE D'IMPORTATION
           ---------------------------------------------------------- */

        let verificationInProgress = false;

        form.addEventListener(
            "submit",
            async function (event) {

                event.preventDefault();

                if (verificationInProgress) {
                    return;
                }

                clearImportMessage();

                const file = fileInput.files[0];

                // The browser checks the other required fields
                // (the hidden file input is checked here)
                const fieldsValid = form.reportValidity();

                if (!file) {
                    markMissingFile(true);
                    showImportMessage(
                        "Veuillez sélectionner un fichier.",
                        true
                    );
                    return;
                }

                if (!fieldsValid) {
                    return;
                }

                if (!isAllowedFile(file)) {
                    const extensions =
                        allowedExtensions[dataType.value] || [];

                    showImportMessage(
                        "Format de fichier non accepté. " +
                        "Formats autorisés : " +
                        extensions.join(", "),
                        true
                    );
                    return;
                }

                const studiedGenesError = validateStudiedGenes();

                if (studiedGenesError) {
                    studiedGenesError.field.setAttribute("aria-invalid", "true");
                    studiedGenesError.field.focus();
                    showImportMessage(studiedGenesError.message, true);
                    return;
                }

                verificationInProgress = true;

                const submitButton = form.querySelector(
                    'button[type="submit"]'
                );

                if (submitButton) {
                    submitButton.disabled = true;
                }

                try {
                    if (getSpeciesMode() === "new") {
                        const exists = await checkSpeciesExists();

                        if (exists === true) {
                            showImportMessage(
                                "Espèce invalide : veuillez renseigner " +
                                "une espèce qui n’existe pas encore " +
                                "dans TardiGen.",
                                true
                            );

                            return;
                        }

                        if (exists === null) {
                            showImportMessage(
                                "La vérification de l'espèce " +
                                "n'a pas abouti.",
                                true
                            );

                            return;
                        }
                        
                        if (accessionInput && accessionInput.value.trim()) {
                            const validAccession =
                                await checkNcbiAccession();

                            // Block only if NCBI says the accession is wrong.
                            // If NCBI cannot be reached (null), the import continues.
                            if (validAccession === false) {
                                showImportMessage(
                                    "Veuillez vérifier le numéro " +
                                    "d'accession NCBI.",
                                    true
                                );

                                return;
                            }
                        }
                    }

                    if (getSpeciesMode() === "existing") {
                        if (!existingSpecies.value) {
                            showImportMessage(
                                "Veuillez sélectionner une espèce.",
                                true
                            );

                            return;
                        }
                    }

                    showImportMessage(
                        "Les champs et les références ont été " +
                        "vérifiés. L'analyse du contenu et " +
                        "l'enregistrement du fichier nécessitent " +
                        "le traitement côté serveur.",
                        false
                    );

                } finally {
                    verificationInProgress = false;

                    if (submitButton) {
                        submitButton.disabled = false;
                    }
                }
            }
        );


        /* ----------------------------------------------------------
           INITIALISATION DE L'IMPORTATION
           ---------------------------------------------------------- */

        // The file is checked by the submit handler: a required hidden
        // input would block the form without any visible message
        fileInput.required = false;

        updateAcceptedFormats();
        updateSpeciesMode();
        renumberStudiedGenes();
    }


    initImportData();

});
