// Einstiegspunkt der Oberflaeche dieses Plugins; wird zu dist/frontend.js gebaut.
import "../../../src/frontend/plugin.css";
import Page from "./NomadHostPage.vue";
import { messages } from "./messages.js";

window.BinduPlugins.register({ components: { nomadhost: Page }, messages });
