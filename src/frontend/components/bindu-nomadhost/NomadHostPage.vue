<template>
    <div class="flex flex-col flex-1 overflow-hidden min-w-0 sm:min-w-[500px] dark:bg-zinc-950">
        <div class="overflow-y-auto p-3 space-y-3 text-gray-900 dark:text-zinc-100">
            <h1 class="text-lg font-semibold">Mein Node</h1>
            <div class="text-sm text-gray-600 dark:text-zinc-400">
                Bindu MC kann einen eigenen NomadNet-Node betreiben. Andere rufen deine Seiten mit jedem NomadNet-Client ab
                (NomadNet, MeshChat, Bindu MC). Es werden nur feste Seiten ausgeliefert, keine Skripte.
                Node-Adresse und LXMF-Adresse gehören zur aktiven Identity: Sie darf nicht gleichzeitig auf einem zweiten Server laufen.
            </div>

            <div v-if="loadError" class="rounded bg-red-100 dark:bg-red-950 text-red-800 dark:text-red-200 p-2 text-sm">{{ loadError }}</div>
            <div v-if="error" class="rounded bg-red-100 dark:bg-red-950 text-red-800 dark:text-red-200 p-2 text-sm break-words">{{ error }}</div>

            <div v-if="st && !st.announce_erlaubt" class="rounded bg-yellow-100 dark:bg-yellow-950 text-yellow-900 dark:text-yellow-100 p-2 text-sm">
                Die laufende Identity darf nicht announcen (Sperre). Der Node bleibt unsichtbar und unerreichbar.
                Zum Hosten die Identity unter „Identitäten“ freigeben oder eine andere Identity verwenden.
            </div>
            <div v-if="st" class="rounded border border-gray-200 dark:border-zinc-700 p-3 space-y-3">
                <div class="flex items-center gap-2">
                    <span class="font-semibold">Node</span>
                    <span class="rounded px-2 text-xs"
                          :class="st.enabled ? 'bg-green-100 dark:bg-green-950 text-green-800 dark:text-green-200' : 'bg-gray-200 dark:bg-zinc-800'">
                        {{ st.enabled ? "an" : "aus" }}
                    </span>
                    <button type="button" :disabled="busy" class="ml-auto rounded bg-gray-600 dark:bg-zinc-700 px-3 py-2 text-sm font-semibold text-white disabled:opacity-40"
                            @click="setEnabled(!st.enabled)">{{ st.enabled ? "Ausschalten" : "Einschalten und announcen" }}</button>
                </div>

                <div class="text-xs text-gray-600 dark:text-zinc-400">Node-Adresse (NomadNet-Destination)</div>
                <div class="break-all font-mono text-xs">{{ st.destination_hash }}</div>

                <div class="grid gap-2 sm:grid-cols-2">
                    <label class="text-xs text-gray-600 dark:text-zinc-400">Name im Announce
                        <input v-model="form.name" type="text" maxlength="64"
                               class="mt-1 w-full rounded border border-gray-300 dark:border-zinc-600 bg-white dark:bg-zinc-900 px-2 py-2 text-sm text-gray-900 dark:text-zinc-100"/>
                    </label>
                    <label class="text-xs text-gray-600 dark:text-zinc-400">Automatisch announcen alle … Minuten (0 = nur von Hand, sonst ab {{ st.min_interval_min }})
                        <input v-model.number="form.interval_min" type="number" min="0" step="1"
                               class="mt-1 w-full rounded border border-gray-300 dark:border-zinc-600 bg-white dark:bg-zinc-900 px-2 py-2 text-sm text-gray-900 dark:text-zinc-100"/>
                    </label>
                </div>
                <div class="flex flex-wrap gap-2">
                    <button type="button" :disabled="busy" class="rounded border border-gray-400 dark:border-zinc-600 px-3 py-2 text-sm" @click="saveConfig">Speichern</button>
                    <button type="button" :disabled="busy || !st.enabled" class="rounded border border-gray-400 dark:border-zinc-600 px-3 py-2 text-sm disabled:opacity-40" @click="announce">Jetzt announcen</button>
                </div>
                <div class="text-xs text-gray-600 dark:text-zinc-400">
                    Letzter Announce: {{ st.last_announce ? fmt(st.last_announce) : "noch keiner seit dem Start" }}
                    · Announces: {{ st.announce_count }} · ausgelieferte Anfragen: {{ st.requests_served }}
                    <br/>Funk: nicht zu oft announcen, jeder Announce kostet Sendezeit.
                </div>
            </div>

            <div v-if="st" class="rounded border border-gray-200 dark:border-zinc-700 p-3 space-y-2">
                <div class="flex items-center gap-2">
                    <div class="font-semibold text-sm">Seiten</div>
                    <button type="button" class="ml-auto rounded border border-gray-400 dark:border-zinc-600 px-3 py-2 text-sm" @click="newPage">Neue Seite</button>
                </div>
                <ul class="divide-y divide-gray-200 dark:divide-zinc-800">
                    <li v-for="p in st.pages" :key="p.name" class="flex items-center gap-2 py-2">
                        <span class="font-mono text-sm break-all">{{ p.name }}</span>
                        <span class="text-xs text-gray-500 dark:text-zinc-500">{{ p.size }} B</span>
                        <button type="button" class="ml-auto rounded border border-gray-400 dark:border-zinc-600 px-3 py-1 text-sm" @click="openPage(p.name)">Bearbeiten</button>
                        <button type="button" :disabled="busy" class="rounded border border-gray-400 dark:border-zinc-600 px-3 py-1 text-sm" @click="delPage(p.name)">Löschen</button>
                    </li>
                </ul>
            </div>

            <div v-if="editing" class="rounded border border-gray-200 dark:border-zinc-700 p-3 space-y-2">
                <div class="flex flex-wrap items-center gap-2">
                    <input v-model="editName" type="text" :disabled="!editNew" maxlength="64" placeholder="seite.mu"
                           class="rounded border border-gray-300 dark:border-zinc-600 bg-white dark:bg-zinc-900 px-2 py-2 text-sm font-mono"/>
                    <button type="button" class="rounded px-3 py-2 text-sm" :class="tab === 'edit' ? 'bg-gray-600 dark:bg-zinc-700 text-white' : 'border border-gray-400 dark:border-zinc-600'" @click="tab = 'edit'">Quelltext</button>
                    <button type="button" class="rounded px-3 py-2 text-sm" :class="tab === 'preview' ? 'bg-gray-600 dark:bg-zinc-700 text-white' : 'border border-gray-400 dark:border-zinc-600'" @click="tab = 'preview'">Vorschau</button>
                </div>
                <textarea v-show="tab === 'edit'" v-model="editText" rows="18" spellcheck="false" autocomplete="off" autocapitalize="off"
                          class="w-full rounded border border-gray-300 dark:border-zinc-600 bg-white dark:bg-zinc-900 px-2 py-2 text-sm font-mono"></textarea>
                <div v-show="tab === 'preview'" class="min-h-[12rem] overflow-x-auto rounded border border-gray-300 dark:border-zinc-600 bg-black p-2 text-sm" v-html="previewHtml"></div>
                <div class="flex flex-wrap gap-2">
                    <button type="button" :disabled="busy || !editName.trim()" class="rounded bg-gray-600 dark:bg-zinc-700 px-3 py-2 text-sm font-semibold text-white disabled:opacity-40" @click="savePage">Speichern</button>
                    <button type="button" class="rounded border border-gray-400 dark:border-zinc-600 px-3 py-2 text-sm" @click="editing = false">Schließen</button>
                </div>
                <div class="text-xs text-gray-600 dark:text-zinc-400">
                    Micron: <span class="font-mono">&gt;Überschrift</span>, <span class="font-mono">`!fett`!</span>, <span class="font-mono">`[Text`abcdef…:/page/seite.mu]</span> für Links, <span class="font-mono">-</span> für eine Linie. Speichern wirkt sofort.
                </div>
            </div>

            <div v-if="st" class="rounded border border-gray-200 dark:border-zinc-700 p-3 space-y-2">
                <div class="font-semibold text-sm">Dateien zum Herunterladen</div>
                <ul class="divide-y divide-gray-200 dark:divide-zinc-800">
                    <li v-for="f in st.files" :key="f.name" class="flex items-center gap-2 py-2">
                        <span class="font-mono text-sm break-all">{{ f.name }}</span>
                        <span class="text-xs text-gray-500 dark:text-zinc-500">{{ f.size }} B</span>
                        <button type="button" :disabled="busy" class="ml-auto rounded border border-gray-400 dark:border-zinc-600 px-3 py-1 text-sm" @click="delFile(f.name)">Löschen</button>
                    </li>
                </ul>
                <input ref="upload" type="file" class="block w-full text-sm" @change="uploadFile"/>
                <div class="text-xs text-gray-600 dark:text-zinc-400">Aufruf in Seiten: <span class="font-mono">`[Text`:/file/name.ext]</span>. Bis 8 MB, aber über LoRa dauert Großes lange.</div>
            </div>

            <div v-if="st && st.recent_requests.length" class="rounded border border-gray-200 dark:border-zinc-700 p-3 space-y-1">
                <div class="font-semibold text-sm">Letzte Abrufe</div>
                <div v-for="(r, i) in st.recent_requests" :key="i" class="font-mono text-xs break-all">
                    {{ fmt(r.t) }} {{ r.path }} von {{ r.from ? r.from.slice(0, 12) + "…" : "unbekannt" }}
                </div>
            </div>

            <div v-if="st" class="text-xs text-gray-500 dark:text-zinc-500 break-all">Ordner auf dem Gerät: {{ st.folder }}</div>
        </div>
    </div>
</template>

<script>
import MicronParser from "micron-parser";

export default {
    name: "NomadHostPage",
    data() {
        return {
            st: null, loadError: "", error: "", busy: false,
            form: { name: "", interval_min: 0 },
            editing: false, editNew: false, editName: "", editText: "", tab: "edit",
            timer: null,
        };
    },
    computed: {
        previewHtml() {
            try {
                return new MicronParser().convertMicronToHtml(this.editText || "");
            } catch (e) {
                return "Vorschau nicht möglich: " + e.message;
            }
        },
    },
    mounted() {
        this.load(true);
        this.timer = setInterval(() => this.load(false), 10000);
    },
    beforeUnmount() {
        if (this.timer) clearInterval(this.timer);
    },
    methods: {
        message(e) {
            return e?.response?.data?.error || e?.response?.data || e?.message || String(e);
        },
        fmt(t) {
            return new Date(t * 1000).toLocaleString();
        },
        async load(first) {
            try {
                const res = await window.axios.get("/api/v1/bindu/nomadnode");
                this.st = res.data;
                this.loadError = "";
                if (first) this.form = { name: res.data.name, interval_min: res.data.interval_min };
            } catch (e) {
                this.loadError = this.message(e);
            }
        },
        async call(fn) {
            this.busy = true;
            this.error = "";
            try {
                return await fn();
            } catch (e) {
                this.error = this.message(e);
                return null;
            } finally {
                this.busy = false;
            }
        },
        async saveConfig() {
            const res = await this.call(() => window.axios.post("/api/v1/bindu/nomadnode/config",
                { name: this.form.name, interval_min: this.form.interval_min }));
            if (res) this.st = res.data;
        },
        async setEnabled(on) {
            const res = await this.call(() => window.axios.post("/api/v1/bindu/nomadnode/config",
                { enabled: on, name: this.form.name, interval_min: this.form.interval_min }));
            if (res) this.st = res.data;
        },
        async announce() {
            const res = await this.call(() => window.axios.post("/api/v1/bindu/nomadnode/announce"));
            if (res) this.st = res.data;
        },
        newPage() {
            this.editing = true;
            this.editNew = true;
            this.editName = "";
            this.editText = ">Neue Seite\n\n";
            this.tab = "edit";
        },
        async openPage(name) {
            const res = await this.call(() => window.axios.get("/api/v1/bindu/nomadnode/pages/" + encodeURIComponent(name)));
            if (!res) return;
            this.editing = true;
            this.editNew = false;
            this.editName = res.data.name;
            this.editText = res.data.content;
            this.tab = "edit";
        },
        async savePage() {
            let name = this.editName.trim();
            if (!name.endsWith(".mu")) name += ".mu";
            const res = await this.call(() => window.axios.put("/api/v1/bindu/nomadnode/pages/" + encodeURIComponent(name),
                { content: this.editText }));
            if (!res) return;
            this.editName = res.data.name;
            this.editNew = false;
            await this.load(false);
        },
        async delPage(name) {
            if (!window.confirm(name + " löschen?")) return;
            await this.call(() => window.axios.delete("/api/v1/bindu/nomadnode/pages/" + encodeURIComponent(name)));
            if (this.editing && this.editName === name) this.editing = false;
            await this.load(false);
        },
        async uploadFile(ev) {
            const file = ev.target.files && ev.target.files[0];
            if (!file) return;
            const buf = new Uint8Array(await file.arrayBuffer());
            let bin = "";
            for (let i = 0; i < buf.length; i += 0x8000) bin += String.fromCharCode(...buf.subarray(i, i + 0x8000));
            await this.call(() => window.axios.put("/api/v1/bindu/nomadnode/files/" + encodeURIComponent(file.name),
                { base64: btoa(bin) }));
            ev.target.value = "";
            await this.load(false);
        },
        async delFile(name) {
            if (!window.confirm(name + " löschen?")) return;
            await this.call(() => window.axios.delete("/api/v1/bindu/nomadnode/files/" + encodeURIComponent(name)));
            await this.load(false);
        },
    },
};
</script>
