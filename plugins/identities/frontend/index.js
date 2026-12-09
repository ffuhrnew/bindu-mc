// Einstiegspunkt der Oberflaeche dieses Plugins; wird zu dist/frontend.js gebaut.
import "../../../src/frontend/plugin.css";
import Page from "./IdentitiesPage.vue";
import { messages } from "./messages.js";

window.BinduPlugins.register({ components: { identities: Page }, messages });
