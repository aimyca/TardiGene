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

        function updateSelectedFileName() {
            const file = fileInput.files[0];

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

                if (!form.reportValidity()) {
                    return;
                }

                const file = fileInput.files[0];

                if (!file) {
                    showImportMessage(
                        "Veuillez sélectionner un fichier.",
                        true
                    );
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

        updateAcceptedFormats();
        updateSpeciesMode();
    }


    initImportData();

});
