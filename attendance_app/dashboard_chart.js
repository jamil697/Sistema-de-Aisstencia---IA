(function () {
    // Verifica que existan los datos inyectados desde el template
    if (!window._chartData) {
        console.error("❌ No se encontró window._chartData. Falta inyección desde el template.");
        return;
    }

    const dias = window._chartData.dias || [];
    const asistencias = window._chartData.asistencias || [];

    const canvas = document.getElementById('chartAsistencias');
    if (!canvas) {
        console.warn("⚠️ No existe el canvas #chartAsistencias");
        return;
    }

    const ctx = canvas.getContext('2d');

    // Validación mínima
    if (!dias.length || !asistencias.length || dias.length !== asistencias.length) {
        canvas.insertAdjacentHTML(
            "afterend",
            '<p class="text-gray-500 text-sm mt-2">No hay datos suficientes para mostrar la tendencia.</p>'
        );
        return;
    }

    // Crear gráfico
    new Chart(ctx, {
        type: "bar",
        data: {
            labels: dias,
            datasets: [
                {
                    label: "Asistencias",
                    data: asistencias,
                    backgroundColor: "rgba(37, 99, 235, 0.8)",
                    borderRadius: 6,
                },
            ],
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                tooltip: { enabled: true },
                legend: { display: false },
            },
            scales: {
                y: {
                    beginAtZero: true,
                    ticks: { stepSize: 1 },
                },
            },
        },
    });

    // Accesibilidad: resumen
    const total = asistencias.reduce((a, b) => a + b, 0);
    const peakIndex = asistencias.indexOf(Math.max(...asistencias));
    const peakText = peakIndex >= 0 ? `${dias[peakIndex]} (${asistencias[peakIndex]})` : "—";

    const descEl = document.getElementById("descChart");
    if (descEl) descEl.textContent = `Total ${total} asistencias en 7 días. Pico: ${peakText}.`;
})();
