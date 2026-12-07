// ==========================================
// HELPERS
// ==========================================

function tomorrowISO() {
    const d = new Date();
    d.setDate(d.getDate() + 1);

    const year = d.getFullYear();
    const month = String(d.getMonth() + 1).padStart(2, "0");
    const day = String(d.getDate()).padStart(2, "0");

    return year + "-" + month + "-" + day;
}

function showModal(id) {
    document.getElementById(id).style.display = "flex";
}

// ==========================================
// MODALS
// ==========================================

function openApproveModal(button) {
    const form = document.getElementById("approveForm");
    const dueInput = document.getElementById("approveDueDate");

    form.action = button.dataset.action;

    document.getElementById("approveSummary").textContent =
        button.dataset.user + " requested " +
        button.dataset.quantity + " x " +
        button.dataset.equipment + ".";

    dueInput.min = tomorrowISO();
    dueInput.value = button.dataset.due || "";

    form.querySelector("textarea").value = "";

    showModal("approveModal");
}

function openRejectModal(button) {
    const form = document.getElementById("rejectForm");

    form.action = button.dataset.action;

    document.getElementById("rejectSummary").textContent =
        "Rejecting " + button.dataset.user + "'s request for " +
        button.dataset.equipment + ".";

    form.querySelector("textarea").value = "";

    showModal("rejectModal");
}

function openReturnModal(button) {
    const form = document.getElementById("returnForm");

    form.action = button.dataset.action;

    document.getElementById("returnSummary").textContent =
        button.dataset.user + " is returning " +
        button.dataset.quantity + " x " +
        button.dataset.equipment + ".";

    form.querySelector("select").value = "Good";

    // Start with no penalty
    document.getElementById("returnPenaltyAmount").value = "";
    document.getElementById("returnPenaltyReason").value = "";
    document.getElementById("returnPenaltyReason").required = false;

    showModal("returnModal");
}

function openPenaltyModal(button) {
    const form = document.getElementById("penaltyForm");

    form.action = button.dataset.action;

    document.getElementById("penaltySummary").textContent =
        "Adding a penalty for " + button.dataset.user + " (" +
        button.dataset.equipment + ").";

    document.getElementById("penaltyPreset").value = "";
    document.getElementById("penaltyReason").value = "";
    document.getElementById("penaltyAmount").value = "";

    showModal("penaltyModal");
}

function closeModals() {
    document.querySelectorAll(".modal").forEach(function (modal) {
        modal.style.display = "none";
    });
}

// ==========================================
// PAGE SETUP
// ==========================================

document.addEventListener("DOMContentLoaded", function () {

    // TABS
    const tabButtons = document.querySelectorAll(".tab-btn");
    const tabPanels = document.querySelectorAll(".tab-panel");

    tabButtons.forEach(function (button) {
        button.addEventListener("click", function () {

            tabButtons.forEach(function (b) {
                b.classList.remove("active");
            });
            tabPanels.forEach(function (p) {
                p.classList.remove("active");
            });

            button.classList.add("active");
            document
                .getElementById(button.dataset.tab)
                .classList.add("active");
        });
    });

    // SEARCH (one search box per table)
    document.querySelectorAll(".table-search").forEach(function (input) {
        input.addEventListener("input", function () {

            const filter = this.value.toLowerCase();
            const rows = document.querySelectorAll(
                this.dataset.target + " tbody tr"
            );

            rows.forEach(function (row) {
                const text = row.textContent.toLowerCase();
                row.style.display = text.includes(filter) ? "" : "none";
            });
        });
    });

    // PENALTY: quick reasons fill in the details box
    const preset = document.getElementById("penaltyPreset");
    const reasonBox = document.getElementById("penaltyReason");

    if (preset && reasonBox) {
        preset.addEventListener("change", function () {
            if (this.value && this.value !== "other") {
                reasonBox.value = this.value;
            } else if (this.value === "other") {
                reasonBox.value = "";
                reasonBox.focus();
            }
        });
    }

    // RETURN: a reason is only required when an amount is typed
    const returnAmount = document.getElementById("returnPenaltyAmount");
    const returnReason = document.getElementById("returnPenaltyReason");

    if (returnAmount && returnReason) {
        returnAmount.addEventListener("input", function () {
            returnReason.required = this.value.trim() !== "";
        });
    }

    // CLOSE MODAL WHEN CLICKING OUTSIDE
    window.addEventListener("click", function (event) {
        if (event.target.classList.contains("modal")) {
            closeModals();
        }
    });

    // CLOSE MODAL WITH ESCAPE KEY
    document.addEventListener("keydown", function (event) {
        if (event.key === "Escape") {
            closeModals();
        }
    });

});