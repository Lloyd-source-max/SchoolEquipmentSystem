// ==========================================
// ADMIN DASHBOARD CHARTS
// Reads the data that Flask puts in <script id="chartData">
// ==========================================

document.addEventListener("DOMContentLoaded", function () {

    const dataElement = document.getElementById("chartData");
    const borrowingCanvas = document.getElementById("borrowingChart");
    const equipmentCanvas = document.getElementById("equipmentChart");

    if (!dataElement || !borrowingCanvas || !equipmentCanvas) {
        return;
    }

    // Chart.js comes from a CDN. If it could not load (for example,
    // no internet connection), say so instead of leaving a blank box.
    if (typeof Chart === "undefined") {
        [borrowingCanvas, equipmentCanvas].forEach(function (canvas) {
            const message = document.createElement("p");
            message.textContent =
                "Charts could not load. Check your internet connection and refresh.";
            message.style.cssText =
                "padding:30px;text-align:center;color:#8296b1;font-size:13px;";
            canvas.replaceWith(message);
        });
        return;
    }

    let chartData;
    try {
        chartData = JSON.parse(dataElement.textContent);
    } catch (error) {
        console.error("Could not read chart data:", error);
        return;
    }

    Chart.defaults.font.family = '"Segoe UI", Arial, sans-serif';
    Chart.defaults.color = "#7189a8";

    // ------------------------------------------
    // BORROWING ACTIVITY (last six months)
    // ------------------------------------------
    new Chart(borrowingCanvas, {
        type: "bar",
        data: {
            labels: chartData.months,
            datasets: [
                {
                    label: "Borrowed",
                    data: chartData.borrowed,
                    backgroundColor: "#1976df",
                    borderRadius: 6,
                    maxBarThickness: 34
                },
                {
                    label: "Returned",
                    data: chartData.returned,
                    backgroundColor: "#12a56a",
                    borderRadius: 6,
                    maxBarThickness: 34
                }
            ]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: {
                    position: "bottom",
                    labels: { usePointStyle: true, boxWidth: 8 }
                }
            },
            scales: {
                x: {
                    grid: { display: false }
                },
                y: {
                    beginAtZero: true,
                    ticks: { precision: 0, stepSize: 1 },
                    grid: { color: "#edf1f7" }
                }
            }
        }
    });

    // ------------------------------------------
    // EQUIPMENT STATUS (units)
    // ------------------------------------------
    const equipment = chartData.equipment;
    const total =
        equipment.available + equipment.borrowed + equipment.unavailable;

    const hasData = total > 0;

    new Chart(equipmentCanvas, {
        type: "doughnut",
        data: {
            labels: hasData
                ? ["Available", "Borrowed", "Unavailable"]
                : ["No equipment yet"],
            datasets: [{
                data: hasData
                    ? [equipment.available, equipment.borrowed, equipment.unavailable]
                    : [1],
                backgroundColor: hasData
                    ? ["#12a56a", "#2680eb", "#f43f5e"]
                    : ["#e3ebf6"],
                borderWidth: 0
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            cutout: "68%",
            plugins: {
                legend: { display: false },
                tooltip: { enabled: hasData }
            }
        }
    });

});