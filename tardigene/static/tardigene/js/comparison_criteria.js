(function () {
    // Critères : nom dans les données -> libellé affiché
    // (doivent correspondre à CRITERIA dans tardigene/comparison.py)
    const CRITERIA = {
        genome_size_mb: "Taille du génome (Mb)",
        genes: "Nombre de gènes codants",
        gene_density: "Densité génique (gènes codants/Mb)",
        n50_mb: "N50 (Mb)",
        gc: "%GC",
        busco: "BUSCO complet (%)",
    };

    // Shorter labels for a phone screen (<br> = line break in Plotly)
    const SHORT_LABELS = {
        genome_size_mb: "Taille du<br>génome (Mb)",
        genes: "Gènes<br>codants",
        gene_density: "Densité<br>(gènes/Mb)",
        n50_mb: "N50 (Mb)",
        gc: "%GC",
        busco: "BUSCO (%)",
    };
 
    // Champ qui contient le nom de l'espèce dans assembly_data
    const SPECIES_KEY = "species";
 
    // Apparence commune des graphiques : police et couleurs de style.css
    const COLORS = ["#6b47be", "#a98ae9", "#281d43", "#177457", "#d6a33a", "#b12b32"];
    const BASE_LAYOUT = {
        font: { family: "Inter, Arial, sans-serif", size: 12, color: "#29253f" },
        colorway: COLORS,
        paper_bgcolor: "#ffffff",
        plot_bgcolor: "#ffffff",
    };
 
    function layout(extra) {
        return Object.assign({}, BASE_LAYOUT, extra);
    }

    // Narrow screen (phone): shorter labels, legend below the chart and no
    // Plotly toolbar, which covered the chart titles there
    const NARROW_WIDTH = 560;

    function isNarrow() {
        return (chartsZone.clientWidth || window.innerWidth) < NARROW_WIDTH;
    }

    function plotConfig() {
        return { responsive: true, displaylogo: false, displayModeBar: isNarrow() ? false : "hover" };
    }

    // "Hypsibius exemplaris" -> "H. exemplaris"
    function shortSpecies(name) {
        const words = String(name).split(" ");
        return words.length > 1 ? words[0].charAt(0) + ". " + words.slice(1).join(" ") : name;
    }
 
    const dataElement = document.getElementById("assembly-data");
    const chartsZone = document.getElementById("criteria-charts");
    if (!dataElement || !chartsZone) {
        return; // la page ne contient pas la section des critères
    }
    const assemblies = JSON.parse(dataElement.textContent) || [];
 
    // --- Lecture des choix de l'utilisateur --------------------------------
 
    function checkedValues(containerId) {
        return Array.from(
            document.querySelectorAll("#" + containerId + " input[type=checkbox]:checked")
        ).map(function (input) { return input.value; });
    }
 
    function selectedRows() {
        const species = new Set(checkedValues("species-selection"));
        return assemblies.filter(function (a) { return species.has(a[SPECIES_KEY]); });
    }
 
    // --- Graphiques ----------------------------------------------------------
 
    function addChartContainer() {
        const div = document.createElement("div");
        chartsZone.appendChild(div);
        return div;
    }
 
    function barChart(rows, key) {
        const usable = rows.filter(function (r) { return r[key] !== null && r[key] !== undefined; });
        if (usable.length === 0) {
            const note = document.createElement("p");
            note.className = "muted";
            note.textContent = CRITERIA[key] + " : aucune valeur disponible.";
            chartsZone.appendChild(note);
            return;
        }
        // 15 % of free space above the highest bar, so that its value
        // (written above the bar) is not cut off
        const highest = Math.max.apply(null, usable.map(function (r) { return Number(r[key]) || 0; }));
        const narrow = isNarrow();
        Plotly.newPlot(addChartContainer(), [{
            type: "bar",
            x: usable.map(function (r) { return narrow ? shortSpecies(r[SPECIES_KEY]) : r[SPECIES_KEY]; }),
            y: usable.map(function (r) { return r[key]; }),
            // same number format as the table: 19 939
            text: usable.map(function (r) { return formatNumber(r[key]); }),
            hovertemplate: "%{x}<br>%{text}<extra></extra>",
            textposition: "outside",
            cliponaxis: false,
            marker: { color: COLORS[0] },
        }], layout({
            title: { text: narrow ? SHORT_LABELS[key].replace("<br>", " ") : CRITERIA[key] },
            separators: ".\u00A0",
            yaxis: {
                title: narrow ? "" : CRITERIA[key],
                tickformat: ",~f",
                gridcolor: "#e2ddec",
                range: [0, (highest || 1) * 1.15],
            },
            height: narrow ? 320 : 360,
            xaxis: { automargin: true },
            margin: narrow ? { t: 50, b: 70, l: 55, r: 35 } : { t: 50, b: 60 },
        }), plotConfig());
    }
 
    /*
     * Radar : les critères n'ont pas les mêmes unités (Mb, %, nombre de gènes).
     * Chaque critère est ramené en % de la plus grande valeur parmi les espèces
     * sélectionnées : l'espèce la plus haute vaut 100 %.
     */
    function radarChart(rows, keys) {
        // A missing value is not 0: only species with a value for every criterion are drawn
        rows = rows.filter(function (r) {
            return keys.every(function (key) { return r[key] !== null && r[key] !== undefined; });
        });
        if (rows.length < 2) {
            const note = document.createElement("p");
            note.className = "muted";
            note.textContent = "Radar non affiché : moins de 2 espèces ont une valeur pour tous les critères choisis.";
            addChartContainer().appendChild(note);
            return;
        }
        const maxima = {};
        keys.forEach(function (key) {
            maxima[key] = Math.max.apply(null, rows.map(function (r) { return r[key] || 0; }));
        });
        const narrow = isNarrow();
        const labels = keys.map(function (key) { return narrow ? SHORT_LABELS[key] : CRITERIA[key]; });
 
        const traces = rows.map(function (r) {
            const values = keys.map(function (key) {
                return maxima[key] ? Math.round((r[key] || 0) / maxima[key] * 1000) / 10 : 0;
            });
            return {
                type: "scatterpolar",
                r: values.concat(values.slice(0, 1)),          // on referme la forme
                theta: labels.concat(labels.slice(0, 1)),
                fill: "toself",
                name: r[SPECIES_KEY],
            };
        });
 
        Plotly.newPlot(addChartContainer(), traces, layout(narrow ? {
            title: { text: "Vue d'ensemble<br>(% de la valeur maximale)", font: { size: 14 } },
            font: Object.assign({}, BASE_LAYOUT.font, { size: 11 }),
            // first criterion at the top, scale between the first spoke and
            // the one on its right (written the right way up)
            polar: {
                radialaxis: {
                    range: [0, 100], gridcolor: "#e2ddec", dtick: 25,
                    tickfont: { size: 9 }, angle: 90 - 180 / keys.length,
                },
                angularaxis: { tickfont: { size: 11 }, rotation: 90 },
            },
            legend: { orientation: "h", x: 0.5, xanchor: "center", y: -0.05, yanchor: "top" },
            height: 420,
            margin: { t: 70, b: 10, l: 70, r: 70 },
        } : {
            title: "Vue d'ensemble (% de la valeur maximale)",
            polar: { radialaxis: { range: [0, 100], gridcolor: "#e2ddec" } },
            height: 480,
        }), plotConfig());
    }
 
    function render() {
        chartsZone.innerHTML = "";
        const rows = selectedRows();
        const keys = checkedValues("criteria-selection");
 
        if (rows.length < 2 || keys.length === 0) {
            const note = document.createElement("p");
            note.className = "muted";
            note.textContent = "Choisissez au moins 2 espèces et 1 critère.";
            chartsZone.appendChild(note);
            return;
        }
        if (keys.length >= 3) {
            radarChart(rows, keys);
        }
        keys.forEach(function (key) { barChart(rows, key); });
    }
 
    // --- Événements ------------------------------------------------------------
 
    const compareButton = document.getElementById("compare-button");
    if (compareButton) {
        compareButton.addEventListener("click", render);
    }
    document.getElementById("criteria-selection").addEventListener("change", render);
    const speciesSelection = document.getElementById("species-selection");
    if (speciesSelection) {
        speciesSelection.addEventListener("change", render);
    }
 
    // Redraw when the screen crosses the phone width (e.g. device rotated)
    let wasNarrow = isNarrow();
    window.addEventListener("resize", function () {
        if (isNarrow() !== wasNarrow) {
            wasNarrow = isNarrow();
            render();
        }
    });

    render();
})();
