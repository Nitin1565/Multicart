/**
 * MultiCart Client-Side Utilities
 * Prevents accidental double form submissions and handles interactive UI states.
 */
document.addEventListener("DOMContentLoaded", function () {
    // Prevent double submission on forms marked with data-prevent-double-submit
    const protectedForms = document.querySelectorAll("form[data-prevent-double-submit]");
    protectedForms.forEach(function (form) {
        form.addEventListener("submit", function (event) {
            if (form.dataset.submitted === "true") {
                event.preventDefault();
                return false;
            }
            form.dataset.submitted = "true";
            const submitBtn = form.querySelector('button[type="submit"], input[type="submit"]');
            if (submitBtn) {
                const loadingText = submitBtn.dataset.loadingText || "Processing...";
                submitBtn.disabled = true;
                submitBtn.innerHTML = `<span class="spinner-border spinner-border-sm me-2" role="status" aria-hidden="true"></span>${loadingText}`;
            }
        });
    });
});
