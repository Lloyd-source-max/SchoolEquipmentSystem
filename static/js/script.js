
document.addEventListener("DOMContentLoaded", () => {
    // Show or hide the login password.
    const password = document.getElementById("password");
    const togglePassword = document.getElementById("togglePassword");

    if (password && togglePassword) {
        togglePassword.addEventListener("click", () => {
            const showPassword = password.type === "password";

            password.type = showPassword ? "text" : "password";
            togglePassword.textContent = showPassword ? "Hide" : "Show";
            togglePassword.setAttribute(
                "aria-label",
                showPassword ? "Hide password" : "Show password"
            );
        });
    }

    // Confirm signup passwords before submitting.
    const signupForm = document.getElementById("signupForm");
    const signupPassword = document.getElementById("password");
    const confirmPassword = document.getElementById("confirm_password");
    const passwordMessage = document.getElementById("passwordMessage");

    if (signupForm && signupPassword && confirmPassword) {
        const validatePasswords = () => {
            if (!confirmPassword.value) {
                passwordMessage.textContent = "";
                passwordMessage.className = "field-message";
                confirmPassword.setCustomValidity("");
                return;
            }

            const matches = signupPassword.value === confirmPassword.value;

            passwordMessage.textContent = matches
                ? "Passwords match."
                : "Passwords do not match.";

            passwordMessage.className = matches
                ? "field-message success"
                : "field-message error";

            confirmPassword.setCustomValidity(
                matches ? "" : "Passwords do not match."
            );
        };

        signupPassword.addEventListener("input", validatePasswords);
        confirmPassword.addEventListener("input", validatePasswords);

        signupForm.addEventListener("submit", (event) => {
            validatePasswords();

            if (!signupForm.checkValidity()) {
                event.preventDefault();
                signupForm.reportValidity();
            }
        });
    }
});
