/**
 * MultiCart Client-Side Utilities
 * Prevents duplicate form submissions, highlights active sidebar routes,
 * and enhances interactive UX states.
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

    // Highlight active sidebar navigation link based on current URL path
    const currentPath = window.location.pathname;
    const sidebarLinks = document.querySelectorAll(".mc-sidebar-link[data-match-path]");
    sidebarLinks.forEach(function (link) {
        const matchPath = link.dataset.matchPath;
        const exact = link.dataset.matchExact === "true";
        if (exact ? currentPath === matchPath : currentPath.startsWith(matchPath)) {
            link.classList.add("active");
        }
    });
});
