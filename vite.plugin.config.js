// Baut die Oberflaeche EINES Plugins: PLUGIN=<name> vite build -c vite.plugin.config.js
// Ergebnis: plugins/<name>/dist/frontend.js (+ frontend.css). Vue kommt vom Kern (window.Vue).
import path from "path";
import vue from "@vitejs/plugin-vue";

const name = process.env.PLUGIN;
if (!name) throw new Error("PLUGIN=<name> fehlt");
const dir = path.join(__dirname, "plugins", name);

export default {
    plugins: [vue()],
    root: dir,
    publicDir: false,
    css: { postcss: { plugins: [require("tailwindcss")({ ...require("./tailwind.plugin.config.js"), content: [path.join(dir, "frontend", "**/*.{vue,js}")] }), require("autoprefixer")()] } },
    define: { "process.env.NODE_ENV": JSON.stringify("production") },
    build: {
        outDir: path.join(dir, "dist"),
        emptyOutDir: true,
        cssCodeSplit: false,
        lib: {
            entry: path.join(dir, "frontend", "index.js"),
            formats: ["iife"],
            name: "BinduPlugin_" + name,
            fileName: () => "frontend.js",
            cssFileName: "frontend",
        },
        rollupOptions: {
            external: ["vue"],
            output: { globals: { vue: "Vue" }, extend: true },
        },
    },
};
