// Draw a Chart.js chart for every <canvas data-chart-url>. The page already shows the same
// figures as tables, so without JavaScript nothing is lost. Suppressed values arrive as null.
document.addEventListener("DOMContentLoaded", function () {
  if (typeof Chart === "undefined") return;
  var styles = getComputedStyle(document.documentElement);
  var text = styles.getPropertyValue("--pico-color").trim() || "#555";
  var primary = styles.getPropertyValue("--pico-primary").trim() || "#1095c1";
  Chart.defaults.color = text;

  document.querySelectorAll("canvas[data-chart-url]").forEach(function (canvas) {
    fetch(canvas.dataset.chartUrl, { credentials: "same-origin" })
      .then(function (response) { return response.ok ? response.json() : null; })
      .then(function (data) {
        if (!data) return;
        var type = canvas.dataset.chartType || "bar";
        new Chart(canvas, {
          type: type,
          data: {
            labels: data.labels,
            datasets: [{ label: canvas.dataset.chartLabel, data: data.values, backgroundColor: type === "bar" ? primary : undefined }],
          },
          options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: { legend: { display: type !== "bar" } },
            scales: type === "bar" ? { y: { beginAtZero: true, max: 100 } } : {},
          },
        });
      });
  });
});
