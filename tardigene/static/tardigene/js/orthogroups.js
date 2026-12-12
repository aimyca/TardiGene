// TardiGen - Section 4 : résultats OrthoFinder (tableau + heatmap)
// Données envoyées par Django dans <script id="ortho-data"> (vue comparison)
(function () {
  function init() {
    const source = document.getElementById("ortho-data");
    if (!source) return;
    const data = JSON.parse(source.textContent);
    const head = document.getElementById("orthogroups-table-head");
    const body = document.getElementById("orthogroups-table-body");
    const heat = document.getElementById("orthogroups-heatmap");
    const TOP = 30;  // nombre de familles affichées dans la heatmap
    const esc = s => String(s).replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));

    // Espèces cochées en haut de la page, parmi celles qui ont des résultats OrthoFinder
    function selectedSpecies() {
      const boxes = document.querySelectorAll("#species-selection input[type=checkbox]:checked");
      const chosen = new Set([...boxes].map(b => b.value));
      return data.species.filter(s => chosen.has(s));
    }

    function render() {
      const sp = selectedSpecies();
      if (!data.rows.length || !sp.length) {
        head.innerHTML = "";
        body.innerHTML = "<tr><td>Aucun résultat OrthoFinder pour les espèces sélectionnées.</td></tr>";
        heat.innerHTML = "";
        return;
      }

      const idx = sp.map(s => data.species.indexOf(s));
      const rows = data.rows
        .map(([og, c]) => [og, idx.map(i => c[i])])
        .filter(([, c]) => c.some(v => v > 0));

      // Tableau : répartition par espèce
      head.innerHTML = "<tr><th>Espèce</th><th>Orthogroupes présents</th>" +
                       "<th>Gènes dans un orthogroupe</th><th>Orthogroupes propres à l'espèce</th></tr>";
      const shared = rows.filter(([, c]) => c.every(v => v > 0)).length;
      body.innerHTML = sp.map((s, j) => {
        let present = 0, genes = 0, own = 0;
        rows.forEach(([, c]) => {
          if (c[j] > 0) {
            present++; genes += c[j];
            if (c.filter(v => v > 0).length === 1) own++;
          }
        });
        return `<tr><td><em>${esc(s)}</em></td><td>${present}</td><td>${genes}</td><td>${own}</td></tr>`;
      }).join("") +
      (sp.length > 1
        ? `<tr><td><strong>Partagés par toutes</strong></td><td colspan="3">${shared} orthogroupes</td></tr>`
        : "");

      // Heatmap : les plus grandes familles
      const top = rows
        .map(([og, c]) => [og, c, c.reduce((a, b) => a + b, 0)])
        .sort((a, b) => b[2] - a[2])
        .slice(0, TOP);
      const max = Math.max(...top.flatMap(r => r[1]), 1);
      const cell = v => {
        const t = v ? Math.log(v + 1) / Math.log(max + 1) : 0;  // échelle log
        return `<td title="${v} copie(s)" style="text-align:center;` +
               `background:rgba(109,74,190,${(0.06 + 0.94 * t).toFixed(2)});` +
               `color:${t > 0.55 ? "#fff" : "#222"}">${v}</td>`;
      };
      heat.innerHTML =
        `<div class="table-scroll"><table><thead><tr><th>Orthogroupe</th>` +
        sp.map(s => `<th><em>${esc(s)}</em></th>`).join("") +
        `</tr></thead><tbody>` +
        top.map(([og, c]) => `<tr><td>${esc(og)}</td>${c.map(cell).join("")}</tr>`).join("") +
        `</tbody></table></div>` +
        `<p class="muted">Les ${top.length} plus grandes familles · couleur = nombre de copies (échelle log)</p>`;
    }

    document.getElementById("compare-button")?.addEventListener("click", render);
    document.getElementById("species-selection")?.addEventListener("change", render);
    render();
  }

  // Attend que la page soit chargée avant de remplir la section
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();