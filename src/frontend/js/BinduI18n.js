// Minimal i18n for the Bindu pages: English by default, German on demand.
import { reactive } from "vue";
import { messages } from "./binduMessages.js";

const state = reactive({ lang: "en" });
try {
    const saved = localStorage.getItem("bindu-lang");
    if (saved === "de" || saved === "en") state.lang = saved;
} catch (e) { /* storage may be unavailable */ }

export function t(key, params) {
    let text = (messages[state.lang] && messages[state.lang][key]) || messages.en[key] || key;
    if (params) {
        for (const k of Object.keys(params)) text = text.split("{" + k + "}").join(String(params[k]));
    }
    return text;
}

export function setLang(lang) {
    state.lang = lang === "de" ? "de" : "en";
    try { localStorage.setItem("bindu-lang", state.lang); } catch (e) { /* ignore */ }
}

export default {
    install(app) {
        app.config.globalProperties.$t = (key, params) => { void state.lang; return t(key, params); };
        app.config.globalProperties.$setLang = setLang;
        app.config.globalProperties.$binduLang = state;
    },
};
