
// ==========================================
// ADD EQUIPMENT MODAL
// ==========================================

function openAddModal() {
    document.getElementById("addModal").style.display = "flex";
}

// ==========================================
// EDIT EQUIPMENT MODAL
// ==========================================

function openEditModal(button) {

    const id = button.dataset.id;
    const name = button.dataset.name;
    const description = button.dataset.description;
    const quantity = button.dataset.quantity;
    const condition = button.dataset.condition;

    document.getElementById("editForm").action =
        "/admin/equipment/edit/" + id;

    document.getElementById("editName").value = name;
    document.getElementById("editDescription").value = description;
    document.getElementById("editQuantity").value = quantity;
    document.getElementById("editCondition").value = condition;

    document.getElementById("editModal").style.display = "flex";
}

// ==========================================
// CLOSE MODALS
// ==========================================

function closeModals() {
    document.getElementById("addModal").style.display = "none";
    document.getElementById("editModal").style.display = "none";
}

// ==========================================
// SEARCH EQUIPMENT
// ==========================================

document.addEventListener("DOMContentLoaded", function () {

    const searchInput = document.getElementById("searchEquipment");

    if (searchInput) {

        searchInput.addEventListener("input", function () {

            const filter = this.value.toLowerCase();

            const rows = document.querySelectorAll(
                "#equipmentTable tbody tr"
            );

            rows.forEach(function (row) {

                const text = row.textContent.toLowerCase();

                row.style.display = text.includes(filter) ? "" : "none";

            });

        });

    }

    // DELETE CONFIRMATION
    document.querySelectorAll(".delete-form").forEach(function (form) {

        form.addEventListener("submit", function (event) {

            const equipmentName = this.dataset.name;

            const confirmed = confirm(
                "Are you sure you want to delete " +
                equipmentName + "?"
            );

            if (!confirmed) {
                event.preventDefault();
            }

        });

    });

    // CLOSE MODAL WHEN CLICKING OUTSIDE
    window.addEventListener("click", function (event) {

        const addModal = document.getElementById("addModal");
        const editModal = document.getElementById("editModal");

        if (event.target === addModal || event.target === editModal) {
            closeModals();
        }

    });

});
