/* TARDIGEN - COMPARAISON DES ESPECES */

document.addEventListener("DOMContentLoaded", function () {

    function initComparison() {
        const speciesSelection = document.getElementById(
            "species-selection"
        );

        if (!speciesSelection) {
            return;
        }

        const speciesData = readJsonScript("species-data");
        const assemblyData = readJsonScript("assembly-data");

        const comparisonTableBody = document.getElementById(
            "comparison-table-body"
        );

        const comparisonFunctionsBody = document.getElementById(
            "comparison-functions-body"
        );

        const assemblyBars = document.getElementById(
            "assembly-bars"
        );

        const comparisonResults = document.getElementById(
            "comparison-results"
        );

        const exportButton =
            document.getElementById("export-comparison") ||
            document.getElementById("export-csv");

        const exportMessage = document.getElementById(
            "export-message"
        );

        function getSelectedSpecies() {
            return Array.from(
                speciesSelection.querySelectorAll(
                    'input[type="checkbox"]:checked'
                )
            ).map(input => input.value);
        }

        function getSelectedAssemblies() {
            const selected = getSelectedSpecies();

            return assemblyData.filter(assembly =>
                selected.includes(assembly.species)
            );
        }

        function formatValue(value) {
            if (
                value === null ||
                value === undefined ||
                value === ""
            ) {
                return "—";
            }

            return String(value);
        }

        function speciesWithoutAssembly(assemblies) {
            const withAssembly = assemblies.map(assembly => assembly.species);

            return getSelectedSpecies().filter(name =>
                !withAssembly.includes(name)
            );
        }

        function renderComparisonTable(assemblies) {
            if (!comparisonTableBody) {
                return;
            }

            comparisonTableBody.innerHTML = "";

            assemblies.forEach(assembly => {
                const row = document.createElement("tr");

                [
                    formatValue(assembly.species),
                    formatValue(assembly.id),
                    formatValue(assembly.classe),
                    formatNumber(assembly.genes),
                    formatNumber(assembly.proteins),
                    formatNumber(assembly.gc),
                    formatNumber(assembly.n50),
                    formatNumber(assembly.busco)
                ].forEach(text => {
                    const cell = document.createElement("td");

                    cell.textContent = text;
                    row.appendChild(cell);
                });

                comparisonTableBody.appendChild(row);
            });

            speciesWithoutAssembly(assemblies).forEach(name => {
                const row = document.createElement("tr");
                const nameCell = document.createElement("td");
                const emptyCell = document.createElement("td");

                nameCell.textContent = name;
                emptyCell.colSpan = 7;
                emptyCell.textContent = "Aucun assemblage dans TardiGen";
                row.appendChild(nameCell);
                row.appendChild(emptyCell);
                comparisonTableBody.appendChild(row);
            });
        }

        function renderAssemblyBars(assemblies) {
            if (!assemblyBars) {
                return;
            }

            assemblyBars.innerHTML = "";

            const validAssemblies = assemblies.filter(assembly =>
                Number.isFinite(Number(assembly.n50)) &&
                Number(assembly.n50) > 0
            );

            const missing = assemblies
                .filter(assembly => !validAssemblies.includes(assembly))
                .map(assembly => assembly.species)
                .concat(speciesWithoutAssembly(assemblies));

            const maxN50 = Math.max(
                ...validAssemblies.map(assembly =>
                    Number(assembly.n50)
                )
            );

            validAssemblies.forEach(assembly => {
                const value = Number(assembly.n50);

                const percentage = maxN50 > 0
                    ? (value / maxN50) * 100
                    : 0;

                const row = document.createElement("div");

                const name = document.createElement("em");
                name.textContent = assembly.species;

                const barContainer = document.createElement("span");
                const bar = document.createElement("i");

                bar.style.width = percentage + "%";
                barContainer.appendChild(bar);

                const number = document.createElement("strong");
                number.textContent = formatNumber(value);

                row.appendChild(name);
                row.appendChild(barContainer);
                row.appendChild(number);

                assemblyBars.appendChild(row);
            });

            missing.forEach(name => {
                const row = document.createElement("div");
                const species = document.createElement("em");
                const number = document.createElement("strong");

                species.textContent = name;
                number.textContent = "Non disponible";
                row.appendChild(species);
                row.appendChild(document.createElement("span"));
                row.appendChild(number);
                assemblyBars.appendChild(row);
            });
        }

        function renderComparison() {
            const selected = getSelectedSpecies();

            if (selected.length) {
                hideMessage(exportMessage);
            }

            const assemblies = getSelectedAssemblies();

            renderComparisonTable(assemblies);
            renderAssemblyBars(assemblies);

            if (comparisonFunctionsBody) {
                comparisonFunctionsBody.innerHTML = "";
            }

            if (comparisonResults) {
                comparisonResults.hidden = selected.length === 0;
            }
        }

        function exportComparisonCsv() {
            const assemblies = getSelectedAssemblies();

            if (!assemblies.length) {
                showMessage(
                    exportMessage,
                    getSelectedSpecies().length
                        ? "Les espèces sélectionnées n'ont aucun assemblage à exporter."
                        : "Sélectionnez au moins une espèce à exporter.",
                    true
                );
                return;
            }

            hideMessage(exportMessage);

            const columns = [
                ["species", "Espèce"],
                ["id", "Assemblage"],
                ["classe", "Classe"],
                ["genes", "Gènes"],
                ["proteins", "Protéines"],
                ["gc", "GC"],
                ["n50", "N50"],
                ["busco", "BUSCO"]
            ];

            function csvValue(value) {
                // French Excel: decimal comma, since the separator is ";"
                let text = String(value ?? "");
                if (/^-?\d+\.\d+$/.test(text)) {
                    text = text.replace(".", ",");
                }

                return '"' + text.replace(/"/g, '""') + '"';
            }

            const rows = [
                columns.map(column => csvValue(column[1])).join(";")
            ];

            assemblies.forEach(assembly => {
                rows.push(
                    columns.map(column =>
                        csvValue(assembly[column[0]])
                    ).join(";")
                );
            });

            downloadFile(
                "\uFEFF" + rows.join("\r\n"),
                "tardigen_comparaison.csv",
                "text/csv;charset=utf-8"
            );
        }

        speciesSelection.addEventListener(
            "change",
            renderComparison
        );

        if (exportButton) {
            exportButton.addEventListener(
                "click",
                exportComparisonCsv
            );
        }

        renderComparison();
    }


    initComparison();

});
