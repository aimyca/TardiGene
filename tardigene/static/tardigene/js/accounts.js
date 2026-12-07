/* TARDIGEN - ACCOUNTS: SHOW/HIDE PASSWORD AND LIVE PASSWORD CHECK */

document.addEventListener("DOMContentLoaded", function () {

    // Show / hide password (eye button)
    document.querySelectorAll(".password-toggle").forEach(function (button) {
        button.addEventListener("click", function () {
            const input = document.getElementById(button.dataset.target);
            if (!input) return;

            const show = input.type === "password";
            input.type = show ? "text" : "password";
            button.classList.toggle("is-visible", show);

            const label = show ? "Masquer le mot de passe" : "Afficher le mot de passe";
            button.setAttribute("aria-label", label);
            button.setAttribute("title", label);
            input.focus();
        });
    });

    // password check (signup and new password pages)
    const form = document.querySelector("form[data-password-check]");
    const password1 = document.getElementById("signup-password1");
    const password2 = document.getElementById("signup-password2");
    const feedback1 = document.getElementById("password1-feedback");
    const feedback2 = document.getElementById("password2-feedback");
    if (!form || !password1 || !password2 || !feedback1 || !feedback2) return;

    const strengthBox = document.getElementById("password-strength");
    const strengthLabel = document.getElementById("strength-label");

    const checkUrl = form.dataset.passwordCheck;
    const csrfInput = form.querySelector("input[name=csrfmiddlewaretoken]");
    const firstName = document.getElementById("signup-first-name");
    const lastName = document.getElementById("signup-last-name");
    const email = document.getElementById("signup-email");

    let timer = null;
    let lastRequest = 0;

    // Display a list of error messages, or a success message
    function showFeedback(container, input, errors, successText, successClass) {
        container.innerHTML = "";

        errors.forEach(function (text) {
            const line = document.createElement("small");
            line.className = "field-error";
            line.textContent = text;
            container.appendChild(line);
        });

        if (!errors.length && successText) {
            const line = document.createElement("small");
            line.className = successClass || "field-success";
            line.textContent = successText;
            container.appendChild(line);
        }

        input.classList.toggle("input-error", errors.length > 0);
        input.classList.toggle("input-valid", !errors.length && Boolean(successText) && successClass !== "field-hint");
    }

    // Password strength: "weak", "medium" or "strong"
    function localStrength(value) {
        let kinds = 0;
        if (/[a-z]/.test(value)) kinds++;
        if (/[A-Z]/.test(value)) kinds++;
        if (/[0-9]/.test(value)) kinds++;
        if (/[^a-zA-Z0-9]/.test(value)) kinds++;

        if (value.length < 8 || /^\d+$/.test(value)) return "weak";
        if (value.length >= 12 && kinds >= 3) return "strong";
        return "medium";
    }

    const STRENGTH_LABELS = { weak: "Faible", medium: "Moyen", strong: "Fort" };

    //segment strength bar under the password
    function showStrength(level) {
        if (!strengthBox) return;
        if (!level) {
            strengthBox.hidden = true;
            return;
        }
        strengthBox.hidden = false;
        strengthBox.dataset.level = level;
        strengthLabel.textContent = "Sécurité du mot de passe : " + STRENGTH_LABELS[level];
    }

    // Ask the server: same rules as the final check (length, common passwords, similarity...)
    function checkPassword() {
        const value = password1.value;

        if (!value) {
            showStrength(null);
            showFeedback(feedback1, password1, [], "");
            return;
        }

        const data = new FormData();
        data.append("password", value);
        data.append("first_name", firstName ? firstName.value : "");
        data.append("last_name", lastName ? lastName.value : "");
        data.append("email", email ? email.value : "");

        const requestId = ++lastRequest;

        fetch(checkUrl, {
            method: "POST",
            body: data,
            headers: { "X-CSRFToken": csrfInput ? csrfInput.value : "" },
            credentials: "same-origin"
        })
            .then(function (response) { return response.json(); })
            .then(function (result) {
                // Ignore old answers if the user kept typing
                if (requestId !== lastRequest) return;
                const errors = result.errors || [];
                if (errors.length) {
                    // Refused by the rules (too common, too similar...): always weak
                    showStrength("weak");
                    showFeedback(feedback1, password1, errors, "");
                } else if (localStrength(value) === "strong") {
                    showStrength("strong");
                    showFeedback(feedback1, password1, [], "");
                    password1.classList.add("input-valid");
                } else {
                    showStrength("medium");
                    showFeedback(feedback1, password1, [],
                        "Conseil : 12 caractères ou plus, avec majuscules, chiffres et symboles.",
                        "field-hint");
                }
            })
            .catch(function () {
                // If the check fails, the server still validates on submit
            });
    }

    // Confirmation: checked directly in the browser
    function checkConfirmation() {
        if (!password2.value) {
            showFeedback(feedback2, password2, [], "");
            return;
        }
        if (password1.value !== password2.value) {
            showFeedback(feedback2, password2, ["Les deux mots de passe ne correspondent pas."], "");
        } else {
            showFeedback(feedback2, password2, [], "Les mots de passe correspondent.");
        }
    }

    // Wait a short pause in typing before asking the server
    function scheduleCheck() {
        clearTimeout(timer);
        timer = setTimeout(checkPassword, 300);
    }

    password1.addEventListener("input", function () {
        // Instant estimate while typing, then confirmed by the server
        showStrength(password1.value ? localStrength(password1.value) : null);
        scheduleCheck();
        checkConfirmation();
    });
    password2.addEventListener("input", checkConfirmation);

    [firstName, lastName, email].forEach(function (input) {
        if (input) input.addEventListener("input", function () {
            if (password1.value) scheduleCheck();
        });
    });
});