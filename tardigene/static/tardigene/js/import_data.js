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

        const NCBI_ACCESSION = /^GC[AF]_\d{9}\.\d+$/;
        const NGDC_ACCESSION = /^GWH[A-Z]{4}\d{8}(\.\d+)?$/;

        const assemblySource = document.getElementById("assembly-source");
        const assemblyIdentifier = document.getElementById("assembly-identifier");
        const publicAssembly = document.querySelector(".public-assembly");
        const assemblyStatus = document.getElementById("assembly-status");
        const assemblyResults = document.getElementById("assembly-results");
        const manualAccession = document.getElementById("manual-accession");
        const showManualButton = document.getElementById("show-manual-accession");
        const fileRequiredMark = document.getElementById("file-required-mark");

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

        /* Taxonomy found automatically on GBIF from the species name.
           If nothing is found, the rank fields are shown to fill by hand. */
        const taxonomyFields = document.getElementById("taxonomy-fields");
        const taxonomyStatus = document.getElementById("taxonomy-status");
        const taxonomyGrid = document.getElementById("taxonomy-grid");
        const editTaxonomy = document.getElementById("edit-taxonomy");
        const RANK_FIELDS = {
            phylum: "taxonomy-phylum",
            class: "taxonomy-class",
            order: "taxonomy-order",
            family: "taxonomy-family",
            genus: "taxonomy-genus"
        };
        let taxonomyRequest = 0;
        let taxonomySearchedName = "";
        let taxonomyTimer = null;

        function setTaxonomyStatus(text, state) {
            if (!taxonomyStatus) {
                return;
            }
            taxonomyStatus.textContent = text;
            taxonomyStatus.classList.toggle("is-found", state === "found");
            taxonomyStatus.classList.toggle("is-warning", state === "warning");
            taxonomyStatus.classList.toggle("is-loading", text.endsWith("…"));
        }

        function fillTaxonomy(ranks) {
            Object.entries(RANK_FIELDS).forEach(([rank, id]) => {
                const field = document.getElementById(id);
                if (field) {
                    field.value = ranks[rank] || "";
                }
            });
            updateTaxonomy();
        }

        function showTaxonomyFields(show) {
            if (taxonomyGrid) {
                taxonomyGrid.hidden = !show;
            }
            if (editTaxonomy) {
                editTaxonomy.hidden = true;
            }
        }

        async function findTaxonomy() {
            const name = newSpeciesName.value.trim();

            if (!taxonomyFields || getSpeciesMode() !== "new" || name === taxonomySearchedName) {
                return;
            }

            taxonomySearchedName = name;
            const currentRequest = ++taxonomyRequest;

            if (!name) {
                fillTaxonomy({});
                showTaxonomyFields(false);
                setTaxonomyStatus(
                    "La taxonomie sera recherchée automatiquement à partir du nom de l'espèce."
                );
                return;
            }

            setTaxonomyStatus("Récupération de la taxonomie en cours…");
            if (editTaxonomy) {
                editTaxonomy.hidden = true;
            }

            let data = null;
            try {
                const url = new URL(taxonomyFields.dataset.taxonomyUrl, window.location.origin);
                url.searchParams.set("name", name);
                const response = await fetch(url, { cache: "no-store" });
                data = response.ok ? await response.json() : null;
            } catch (error) {
                data = null;
            }

            if (currentRequest !== taxonomyRequest) {
                return;
            }

            if (!data) {
                fillTaxonomy({});
                showTaxonomyFields(true);
                setTaxonomyStatus(
                    "Impossible de récupérer la taxonomie pour le moment. " +
                    "Vous pouvez la saisir ci-dessous (facultatif).",
                    "warning"
                );
                return;
            }

            if (!data.found) {
                fillTaxonomy({});
                showTaxonomyFields(true);
                setTaxonomyStatus(
                    "Aucune taxonomie trouvée pour ce nom. " +
                    "Vous pouvez la saisir ci-dessous (facultatif).",
                    "warning"
                );
                return;
            }

            fillTaxonomy(data.ranks);
            showTaxonomyFields(false);
            if (editTaxonomy) {
                editTaxonomy.hidden = false;
            }

            const lineage = Object.keys(RANK_FIELDS)
                .map(rank => data.ranks[rank])
                .filter(Boolean)
                .join(" › ");

            let text = "Taxonomie trouvée (GBIF) : " + lineage;
            if (data.match_type === "HIGHERRANK") {
                text = "Espèce non trouvée sur GBIF, taxonomie du genre : " + lineage;
            } else if (data.match_type === "FUZZY" && data.matched_name) {
                text = "Taxonomie trouvée pour « " + data.matched_name +
                    " » (nom le plus proche) : " + lineage;
            }

            if (!data.is_tardigrade) {
                setTaxonomyStatus(
                    text + ". Attention : GBIF ne classe pas ce nom parmi les tardigrades.",
                    "warning"
                );
            } else {
                setTaxonomyStatus(text, "found");
            }
        }

        /* Description proposed from Wikipedia (French page, else English).
           It stays editable; the page link is saved with it as the source. */
        const descriptionField = document.getElementById("new-species-description");
        const descriptionStatus = document.getElementById("description-status");
        const descriptionSource = document.getElementById("new-species-description-source");
        let descriptionRequest = 0;
        let descriptionSearchedName = "";
        let autoDescription = "";

        function sourceLink(url, text) {
            const link = document.createElement("a");
            link.href = url;
            link.textContent = text;
            link.className = "link";
            link.target = "_blank";
            link.rel = "noopener";
            return link;
        }

        function clearAutoDescription() {
            if (descriptionField && descriptionField.value === autoDescription) {
                descriptionField.value = "";
            }
            autoDescription = "";
            if (descriptionSource) {
                descriptionSource.value = "";
            }
        }

        async function findDescription() {
            const name = newSpeciesName.value.trim();

            if (!descriptionStatus || !descriptionField || getSpeciesMode() !== "new" ||
                name === descriptionSearchedName) {
                return;
            }

            descriptionSearchedName = name;
            const currentRequest = ++descriptionRequest;
            clearAutoDescription();
            descriptionStatus.classList.remove("is-loading");

            // A description typed by the user is never replaced
            if (!name || descriptionField.value.trim()) {
                descriptionStatus.textContent = "";
                return;
            }

            descriptionStatus.textContent = "Recherche d'une description (Wikipédia, puis GBIF)…";
            descriptionStatus.classList.add("is-loading");

            let data = null;
            try {
                const url = new URL(descriptionStatus.dataset.descriptionUrl, window.location.origin);
                url.searchParams.set("name", name);
                const response = await fetch(url, { cache: "no-store" });
                data = response.ok ? await response.json() : null;
            } catch (error) {
                data = null;
            }

            if (currentRequest !== descriptionRequest) {
                return;
            }
            descriptionStatus.classList.remove("is-loading");

            if (!data || !data.found) {
                descriptionStatus.textContent = data
                    ? "Aucune description trouvée sur Wikipédia ni sur GBIF. La description reste à saisir (facultative)."
                    : "Wikipédia et GBIF ne répondent pas pour le moment. La description reste à saisir (facultative).";
                return;
            }

            if (descriptionField.value.trim()) {
                descriptionStatus.textContent = "";
                return;
            }

            descriptionField.value = data.extract;
            autoDescription = data.extract;
            if (descriptionSource) {
                descriptionSource.value = data.url;
            }

            descriptionStatus.textContent = data.source === "GBIF"
                ? "Pas de page Wikipédia : description générée depuis GBIF : "
                : "Description récupérée depuis Wikipédia : ";
            descriptionStatus.appendChild(sourceLink(data.url, "voir la page ↗"));
        }

        if (descriptionField) {
            descriptionField.addEventListener("input", function () {
                // Emptied by the user: no source to cite any more
                if (!descriptionField.value.trim() && descriptionSource) {
                    descriptionSource.value = "";
                }
            });
        }

        if (editTaxonomy) {
            editTaxonomy.addEventListener("click", function () {
                showTaxonomyFields(true);
                const first = document.getElementById(RANK_FIELDS.phylum);
                if (first) {
                    first.focus();
                }
            });
        }

        // Name already in TardiGen (list of the "existing species" menu): no search
        function speciesAlreadyInTardiGen() {
            const name = newSpeciesName.value.trim().toLowerCase();
            return Boolean(name) && [...document.querySelectorAll("#species-name option")]
                .some(option => option.value.trim().toLowerCase() === name);
        }

        newSpeciesName.addEventListener("input", function () {
            clearTimeout(taxonomyTimer);
            taxonomyTimer = setTimeout(function () {
                if (speciesAlreadyInTardiGen()) {
                    checkSpeciesExists();
                    return;
                }
                findTaxonomy();
                findDescription();
                searchForCurrentSpecies();
            }, 800);
        });

        newSpeciesName.addEventListener("blur", function () {
            clearTimeout(taxonomyTimer);
            if (speciesAlreadyInTardiGen()) {
                return;
            }
            findTaxonomy();
            findDescription();
        });

        // Name kept by the browser (back button, form sent again)
        if (newSpeciesName.value.trim()) {
            findTaxonomy();
            findDescription();
        }


        speciesModeRadios.forEach(radio => {
            radio.addEventListener("change", function () {
                updateSpeciesMode();
                resetAssembly();
            });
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

            // Only NCBI numbers can be checked here; Ensembl and NGDC
            // assemblies are checked by the server when the form is sent
            if (!accession || !NCBI_ACCESSION.test(accession)) {
                warnIfNotAccession();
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
                    accessionInput.value.trim().toUpperCase() !== accession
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
                    forgetChosenAssembly();
                    clearFieldMessage(ncbiMessage);
                    clearImportMessage();
                    updateFileRequirement();
                    warnIfNotAccession();
                }
            );
            
            accessionInput.addEventListener("blur", function () {
                const accession = accessionInput.value.trim().toUpperCase();

                if (NGDC_ACCESSION.test(accession)) {
                    searchAssemblies(accession);
                } else {
                    checkNcbiAccession();
                }
            });
            
        }


        /* ----------------------------------------------------------
           ASSEMBLAGE PUBLIC : RECHERCHE DANS NCBI / ENSEMBL / NGDC
           The assemblies of the species are searched as soon as it is
           chosen. NGDC can only be searched with a GWH number, typed in
           the number field (hidden until it is needed).
           ---------------------------------------------------------- */

        /* ----------------------------------------------------------
           PUBLICATION LIÉE À L'ASSEMBLAGE CHOISI (NCBI -> PubMed)
           ---------------------------------------------------------- */

        let publicationRequest = 0;
        const publicationField = document.getElementById("data-doi");

        if (publicationField) {
            publicationField.addEventListener("input", function () {
                publicationField.dataset.autoFilled = "false";
            });
        }

        async function fillPublication(accession) {
            if (!publicationField || !publicationField.dataset.publicationsUrl) {
                return;
            }
            if (!/^GC[AF]_\d{9}\.\d+$/i.test(accession || "")) {
                return;
            }
            if (publicationField.value.trim() && publicationField.dataset.autoFilled !== "true") {
                return;
            }

            const current = ++publicationRequest;
            let status = document.getElementById("publication-status");
            if (!status) {
                status = document.createElement("small");
                status.id = "publication-status";
                status.setAttribute("role", "status");
                publicationField.after(status);
            }
            status.textContent = "Recherche de la publication liée sur NCBI…";
            status.classList.add("is-loading");

            let data = null;
            try {
                const url = new URL(publicationField.dataset.publicationsUrl, window.location.origin);
                url.searchParams.set("accession", accession);
                const response = await fetch(url);
                data = response.ok ? await response.json() : null;
            } catch (error) {
                data = null;
            }

            if (current !== publicationRequest) {
                return;
            }
            status.classList.remove("is-loading");

            if (data && data.pmids && data.pmids.length) {
                publicationField.value = data.pmids[0];
                publicationField.dataset.autoFilled = "true";
                status.textContent = "Publication liée à l'assemblage récupérée depuis NCBI (modifiable).";
            } else if (data) {
                if (publicationField.dataset.autoFilled === "true") {
                    publicationField.value = "";
                }
                status.textContent = "Aucune publication liée à cet assemblage sur NCBI : à saisir si besoin.";
            } else {
                status.textContent = "NCBI ne répond pas : publication à saisir si besoin.";
            }
        }

        let lastSearchedSpecies = "";
        let lastResults = [];

        function hasPublicAssembly() {
            return Boolean(accessionInput && accessionInput.value.trim());
        }

        // The file is optional when a public assembly is given
        function updateFileRequirement() {
            if (fileRequiredMark) {
                fileRequiredMark.textContent = hasPublicAssembly()
                    ? "(facultatif)"
                    : "*";
            }
        }

        // A gene or species name typed here is a common mistake
        function warnIfNotAccession() {
            const value = accessionInput.value.trim().toUpperCase();

            if (value.length >= 3 && !/^(GC[AF]_|GWH)/.test(value)) {
                showFieldMessage(
                    ncbiMessage,
                    "Cette case attend un numéro d'assemblage (ex. GCA_001949185.1). " +
                    "Pour un gène, utilisez la section « Gènes étudiés » plus bas."
                );
            }
        }

        function forgetChosenAssembly() {
            assemblySource.value = "";
            assemblyIdentifier.value = "";
        }

        function setStatus(text) {
            assemblyStatus.textContent = text;
            assemblyStatus.hidden = !text;
            assemblyStatus.classList.toggle("is-loading", text.endsWith("…"));
        }

        function openManualAccession(focus) {
            manualAccession.hidden = false;
            showManualButton.hidden = true;

            if (focus) {
                accessionInput.focus();
            }
        }

        function currentSpeciesName() {
            return getSpeciesMode() === "new"
                ? newSpeciesName.value.trim()
                : existingSpecies.value.trim();
        }

        // A chosen assembly belongs to one species: forget it when the species changes
        function resetAssembly() {
            lastSearchedSpecies = "";
            lastResults = [];
            accessionInput.value = "";
            forgetChosenAssembly();
            assemblyResults.hidden = true;
            assemblyResults.innerHTML = "";
            manualAccession.hidden = true;
            showManualButton.hidden = false;
            showManualButton.textContent = "Saisir un numéro d'assemblage";
            setStatus("Choisissez l'espèce : ses assemblages publics seront recherchés automatiquement.");
            clearFieldMessage(ncbiMessage);
            updateFileRequirement();
        }

        function chooseAssembly(result) {
            accessionInput.value = result.accession || result.identifier;
            assemblySource.value = result.source;
            assemblyIdentifier.value = result.identifier;
            fillPublication(result.accession || result.identifier);

            if (getSpeciesMode() === "new" && !newSpeciesName.value.trim()) {
                newSpeciesName.value = result.species;
            }

            ncbiCheckRequest++;
            clearFieldMessage(ncbiMessage);
            clearImportMessage();

            assemblyResults.hidden = true;
            manualAccession.hidden = true;
            showManualButton.hidden = true;
            showChosenAssembly(result);
            updateFileRequirement();
        }

        function showChosenAssembly(result) {
            assemblyStatus.textContent = "";
            assemblyStatus.classList.remove("is-loading");
            assemblyStatus.hidden = false;

            const text = document.createElement("span");
            text.className = "assembly-chosen";
            text.textContent = "✓ Assemblage choisi : " + accessionInput.value +
                " (" + result.source_label + ")";

            const change = document.createElement("button");
            change.type = "button";
            change.className = "link-button";
            change.textContent = "Changer";
            change.addEventListener("click", function () {
                accessionInput.value = "";
                forgetChosenAssembly();
                updateFileRequirement();
                showAssemblyResults({ results: lastResults, errors: {} });
            });

            assemblyStatus.append(text, " ", change);
        }

        function resultRow(result) {
            const row = document.createElement("div");
            row.className = "assembly-result";

            const description = document.createElement("span");
            const species = document.createElement("em");
            species.textContent = result.species;
            description.append(
                species,
                " — " + result.source_label + " · " + result.accession,
                result.assembly_name ? " · " + result.assembly_name : "",
                result.assembly_level ? " · " + result.assembly_level : ""
            );

            if (result.already_added) {
                const badge = document.createElement("small");
                badge.className = "assembly-known";
                badge.textContent = "déjà dans TardiGen";
                description.append(" ", badge);
            }

            const button = document.createElement("button");
            button.type = "button";
            button.className = "btn secondary";
            button.textContent = "Choisir";
            button.addEventListener("click", () => chooseAssembly(result));

            row.append(description, button);
            return row;
        }

        function showAssemblyResults(data) {
            lastResults = data.results;
            assemblyResults.innerHTML = "";

            Object.entries(data.errors || {}).forEach(([source, error]) => {
                const line = document.createElement("p");
                line.className = "assembly-error";
                line.textContent = source + " ne répond pas pour le moment. Réessayez plus tard.";
                assemblyResults.appendChild(line);
            });

            data.results.forEach(result => assemblyResults.appendChild(resultRow(result)));
            assemblyResults.hidden = assemblyResults.children.length === 0;

            if (data.results.length) {
                setStatus(data.results.length + (data.results.length > 1
                    ? " assemblages publics trouvés"
                    : " assemblage public trouvé") +
                    " : choisissez-en un, le fichier devient facultatif.");
                showManualButton.textContent = "Vous ne trouvez pas le bon ? Saisir un numéro d'assemblage";
            } else if (Object.keys(data.errors || {}).length) {
                setStatus("La recherche n'a pas abouti. Vous pouvez saisir le numéro " +
                          "d'assemblage vous-même, ou déposer votre fichier plus bas.");
                showManualButton.textContent = "Saisir un numéro d'assemblage";
            } else {
                setStatus("Aucun assemblage trouvé dans NCBI ni Ensembl pour cette espèce. " +
                          "Il est peut-être dans NGDC-CNCB (Chine) : saisissez son numéro (GWH…). " +
                          "Sinon, déposez votre propre fichier (génome, protéines…) dans " +
                          "« Importer un fichier » plus bas : ses statistiques seront calculées " +
                          "automatiquement.");
                showManualButton.textContent = "Saisir un numéro NGDC (GWH…)";
            }

            if (manualAccession.hidden) {
                showManualButton.hidden = false;
            }
        }

        // Search automatically when the species is chosen or typed
        function searchForCurrentSpecies() {
            const name = currentSpeciesName();

            if (name && name !== lastSearchedSpecies && !hasPublicAssembly()) {
                searchAssemblies();
            }
        }

        // query: an NGDC number; by default, the name of the chosen species
        async function searchAssemblies(query) {
            const species = currentSpeciesName();
            query = query || species;

            if (!query) {
                return;
            }

            const url = new URL(publicAssembly.dataset.searchUrl, window.location.origin);
            url.searchParams.set("q", query);

            if (query === species) {
                lastSearchedSpecies = species;
            }

            setStatus(NGDC_ACCESSION.test(query.toUpperCase())
                ? "Recherche de " + query + " dans NGDC-CNCB…"
                : "Recherche des assemblages de " + query + " dans NCBI et Ensembl…");
            assemblyResults.hidden = true;
            clearFieldMessage(ncbiMessage);

            try {
                const response = await fetch(url, { cache: "no-store" });
                const data = await response.json();

                if (!response.ok) {
                    throw new Error(data.error || "Erreur serveur");
                }

                // The species changed during the search: this answer is outdated
                if (query === species && currentSpeciesName() !== species) {
                    return;
                }

                showAssemblyResults(data);

            } catch (error) {
                setStatus("La recherche des assemblages n'a pas abouti. " +
                          "Vous pouvez saisir le numéro vous-même, ou déposer votre fichier.");
                showManualButton.hidden = manualAccession.hidden ? false : true;
            }
        }

        if (publicAssembly && accessionInput && assemblyResults) {
            existingSpecies.addEventListener("change", resetAssembly);
            existingSpecies.addEventListener("change", searchForCurrentSpecies);
            newSpeciesName.addEventListener("blur", searchForCurrentSpecies);
            showManualButton.addEventListener("click", () => openManualAccession(true));

            // After a refused import, the number typed before is shown again
            if (hasPublicAssembly()) {
                openManualAccession(false);
                setStatus("");
            } else if (currentSpeciesName()) {
                searchForCurrentSpecies();
            }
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

                if (!file && !hasPublicAssembly()) {
                    markMissingFile(true);
                    showImportMessage(
                        "Ajoutez un fichier, ou choisissez un assemblage " +
                        "public de l'espèce.",
                        true
                    );
                    return;
                }

                if (!fieldsValid) {
                    return;
                }

                if (file && !isAllowedFile(file)) {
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

                // Same limit as MAX_UPLOAD_SIZE in import_forms.py
                if (file && file.size > 500 * 1024 * 1024) {
                    showImportMessage(
                        "Fichier trop volumineux (" +
                        Math.round(file.size / (1024 * 1024)) +
                        " Mo) : la taille maximale est de 500 Mo.",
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
                let sent = false;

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
                        
                    }

                    if (hasPublicAssembly() && !assemblySource.value) {
                        const accession = accessionInput.value.trim().toUpperCase();

                        if (
                            !NCBI_ACCESSION.test(accession) &&
                            !NGDC_ACCESSION.test(accession)
                        ) {
                            showImportMessage(
                                "Numéro d'assemblage non reconnu : utilisez un numéro " +
                                "NCBI (GCA_… ou GCF_…) ou NGDC (GWH…), ou choisissez " +
                                "un assemblage dans la recherche.",
                                true
                            );
                            return;
                        }

                        // Block only if NCBI says the accession is wrong.
                        // If NCBI cannot be reached (null), the import continues.
                        if (await checkNcbiAccession() === false) {
                            showImportMessage(
                                "Veuillez vérifier le numéro d'assemblage NCBI.",
                                true
                            );
                            return;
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
                        file
                            ? "Envoi du fichier en cours… Pour un gros génome, " +
                              "cela peut prendre quelques minutes."
                            : "Récupération des statistiques de l'assemblage…",
                        false
                    );

                    // Checks passed: send the form for real (submit() does not
                    // trigger this handler again)
                    sent = true;
                    form.submit();

                } catch (error) {
                    showImportMessage(
                        "La vérification n'a pas abouti. Réessayez dans un instant.",
                        true
                    );

                } finally {
                    if (!sent) {
                        verificationInProgress = false;

                        if (submitButton) {
                            submitButton.disabled = false;
                        }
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
        updateFileRequirement();
    }


    initImportData();

});
