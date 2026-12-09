// Plugin-Loader: holt die Manifeste vom Backend, laedt die fertigen Oberflaechen (frontend.js/.css)
// und haengt Routen und Seitenleisten-Eintraege ein. Fehler eines Plugins stoeren den Rest nicht.
import { reactive } from "vue";
import * as Vue from "vue";
import axios from "axios";
import { addMessages } from "./BinduI18n.js";

export const pluginState = reactive({ nav: [], plugins: [] });

const components = {};

// Das Plugin ruft das in seinem frontend.js auf:
//   window.BinduPlugins.register({ components: { <nav-id>: Komponente }, messages: { en: {...}, de: {...} } })
window.Vue = Vue;
window.BinduPlugins = {
    register(def) {
        if (def && def.messages) addMessages(def.messages);
        if (def && def.components) Object.assign(components, def.components);
    },
};

function loadScript(src) {
    return new Promise((resolve, reject) => {
        const el = document.createElement("script");
        el.src = src;
        el.onload = resolve;
        el.onerror = () => reject(new Error("cannot load " + src));
        document.head.appendChild(el);
    });
}

function loadCss(href) {
    const el = document.createElement("link");
    el.rel = "stylesheet";
    el.href = href;
    document.head.appendChild(el);
}

export async function loadPlugins(router) {
    let list = [];
    try {
        list = (await axios.get("/api/v1/plugins")).data.plugins || [];
    } catch (e) {
        return; // aeltere Backends ohne Plugins: einfach ohne
    }
    pluginState.plugins = list;
    for (const p of list) {
        if (p.status !== "ok" || !p.frontend) continue;
        const base = "/plugins/" + p.name + "/";
        const v = "?v=" + encodeURIComponent(p.version + "-" + (p.build || 0));
        try {
            if (p.css) loadCss(base + p.css + v);
            await loadScript(base + p.frontend + v);
        } catch (e) {
            console.error("plugin " + p.name + ":", e);
            continue;
        }
        for (const nav of p.nav || []) {
            const component = components[nav.id];
            if (!component) continue;
            const routeName = "plugin-" + p.name + "-" + nav.id;
            router.addRoute({ name: routeName, path: nav.path, component });
            pluginState.nav.push({ route: routeName, label: nav.label || {}, icon_path: nav.icon_path || "" });
        }
    }
}
