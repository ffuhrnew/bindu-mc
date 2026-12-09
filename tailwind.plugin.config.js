import formsPlugin from "@tailwindcss/forms";
// Plugins: nur die Klassen, die das Plugin nutzt; kein Preflight (der Kern liefert das Basis-CSS).
module.exports = {
    darkMode: "selector",
    content: [],
    corePlugins: { preflight: false },
    theme: { extend: {} },
    plugins: [formsPlugin],
};
