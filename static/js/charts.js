// Draws the dashboard and report charts from the data the server embeds in the page.
document.addEventListener("DOMContentLoaded", function () {
  var dataElement = document.getElementById("chart-data");
  if (!dataElement || typeof Chart === "undefined") return;
  var d = JSON.parse(dataElement.textContent);
  var palette = ["#2563EB", "#16A34A", "#F59E0B", "#DC2626", "#7C3AED", "#0891B2", "#DB2777", "#64748B"];

  function draw(id, config) {
    var canvas = document.getElementById(id);
    if (canvas) new Chart(canvas, config);
  }

  draw("chartMonthly", {
    type: "line",
    data: {
      labels: d.months,
      datasets: [
        { label: "Borrowed", data: d.borrowed, borderColor: "#2563EB", backgroundColor: "rgba(37,99,235,.12)", fill: true, tension: 0.3 },
        { label: "Returned", data: d.returned, borderColor: "#16A34A", backgroundColor: "rgba(22,163,74,.10)", fill: true, tension: 0.3 }
      ]
    },
    options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { position: "bottom" } }, scales: { y: { beginAtZero: true, ticks: { precision: 0 } } } }
  });

  // Long book titles are shortened on the axis; the tooltip still shows the full title
  function shorten(text) { return text.length > 26 ? text.slice(0, 25) + "…" : text; }

  draw("chartTop", {
    type: "bar",
    data: { labels: d.top_titles, datasets: [{ label: "Times borrowed", data: d.top_counts, backgroundColor: "#2563EB", borderRadius: 6 }] },
    options: {
      indexAxis: "y", responsive: true, maintainAspectRatio: false,
      plugins: { legend: { display: false }, tooltip: { callbacks: { title: function (items) { return d.top_titles[items[0].dataIndex]; } } } },
      scales: {
        x: { beginAtZero: true, ticks: { precision: 0 } },
        y: { ticks: { callback: function (value) { return shorten(this.getLabelForValue(value)); } } }
      }
    }
  });

  draw("chartCategory", {
    type: "doughnut",
    data: { labels: d.categories, datasets: [{ data: d.category_copies, backgroundColor: palette }] },
    options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { position: "bottom" } } }
  });
});
