document.addEventListener("DOMContentLoaded", function () {

    // ------------------------------------------
    // STATUS FILTER CHIPS (All / Pending / ...)
    // ------------------------------------------
    const filterBar = document.getElementById("filterBar");
    const rows = document.querySelectorAll("#dataTable tbody tr");
    const emptyMessage = document.getElementById("filterEmpty");

    if (filterBar) {
        filterBar.addEventListener("click", function (event) {
            const chip = event.target.closest(".chip");
            if (!chip) { return; }

            filterBar.querySelectorAll(".chip").forEach(function (c) {
                c.classList.remove("active");
            });
            chip.classList.add("active");

            const filter = chip.dataset.filter;
            let visible = 0;

            rows.forEach(function (row) {
                const show = filter === "all" || row.dataset.status === filter;
                row.style.display = show ? "" : "none";
                if (show) { visible++; }
            });

            if (emptyMessage) {
                emptyMessage.hidden = visible > 0;
            }
        });
    }

    // ------------------------------------------
    // SHOW TIMES IN THE USER'S OWN TIME ZONE (database stores UTC)
    // ------------------------------------------
    document.querySelectorAll(".js-time").forEach(function (element) {
        const raw = element.dataset.utc;
        if (!raw) { return; }

        const date = new Date(raw.replace(" ", "T") + "Z");
        if (isNaN(date.getTime())) { return; }

        const options = {
            month: "short",
            day: "numeric",
            year: "numeric"
        };

        // data-format="date" shows the date only (used in the printable report)
        if (element.dataset.format !== "date") {
            options.hour = "numeric";
            options.minute = "2-digit";
        }

        element.textContent = date.toLocaleString([], options);
    });

});