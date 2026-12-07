document.addEventListener("DOMContentLoaded", function () {

    // ------------------------------------------
    // RETURN DATE: earliest allowed date is tomorrow
    // ------------------------------------------
    function tomorrowISO() {
        const d = new Date();
        d.setDate(d.getDate() + 1);

        const year = d.getFullYear();
        const month = String(d.getMonth() + 1).padStart(2, "0");
        const day = String(d.getDate()).padStart(2, "0");

        return year + "-" + month + "-" + day;
    }

    const minDate = tomorrowISO();

    document.querySelectorAll(".js-return-date").forEach(function (input) {
        input.min = minDate;
    });

    // ------------------------------------------
    // EQUIPMENT SEARCH
    // ------------------------------------------
    const searchInput = document.getElementById("equipmentSearch");
    const noResults = document.getElementById("noResults");

    if (searchInput) {
        searchInput.addEventListener("input", function () {

            const filter = this.value.trim().toLowerCase();
            const cards = document.querySelectorAll("#equipmentGrid .equipment-card");
            let visible = 0;

            cards.forEach(function (card) {
                const match = card.dataset.search.includes(filter);
                card.style.display = match ? "" : "none";
                if (match) { visible++; }
            });

            if (noResults) {
                noResults.hidden = visible > 0;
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

        element.textContent = date.toLocaleString([], {
            month: "short",
            day: "numeric",
            year: "numeric",
            hour: "numeric",
            minute: "2-digit"
        });
    });

});